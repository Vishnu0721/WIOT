from __future__ import annotations

import logging
import secrets
import threading
import uuid
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError, PyMongoError

from app.config import Settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork, UserRecord
from app.repositories.mongo.client import explain_mongo_error
from app.schemas import (
    AuthSessionOut,
    ChangeEmailPendingOut,
    ChangeEmailRequestIn,
    ChangeEmailVerifyIn,
    ChangeEmailVerifyOut,
    ChangePasswordRequest,
    ForgotPasswordOut,
    ForgotPasswordRequest,
    LoginRequest,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    RegisterPendingOut,
    RegisterRequest,
    RegisterResendIn,
    RegisterVerifyIn,
    UpdateProfileRequest,
    UserOut,
    UserRole,
)
from app.security.passwords import hash_password, verify_password
from app.security.tokens import create_access_token
from app.services import email_change_pending
from app.services import otp_store
from app.services import registration_pending
from app.services.noteify_client import (
    send_email_change_verification,
    send_registration_verification_email,
    send_temporary_password_email,
    send_verification_email,
)
from app.services.user_access import resolve_user_repository

logger = logging.getLogger("wiot.api.auth")

# Offline smoke only — never returned by production APIs.
_dry_run_temp_passwords: dict[str, str] = {}

# Serialize register check+create within a process (Mongo unique indexes cover multi-worker).
_register_lock = threading.Lock()


def peek_dry_run_temp_password(email: str) -> str | None:
    return _dry_run_temp_passwords.get(email.strip().lower())


def _generate_temp_password() -> str:
    # Readable temp password — user must change it in Settings.
    return secrets.token_urlsafe(9)


class AuthService:
    def __init__(self, uow: UnitOfWork, settings: Settings) -> None:
        self._uow = uow
        self._settings = settings

    def login(self, payload: LoginRequest) -> AuthSessionOut:
        try:
            users = resolve_user_repository(self._uow, self._settings)
            user = users.get_by_email(str(payload.email))
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if user is None or not verify_password(payload.password, user.password_hash):
            raise AppError("AUTH_INVALID", "Invalid email or password.", status_code=401)

        return self._session_for_user(user)

    def register(self, payload: RegisterRequest) -> RegisterPendingOut:
        """Start registration: pending request + OTP email. No user row yet."""
        email = str(payload.email).strip().lower()
        display_name = payload.display_name.strip()
        role = payload.role
        dry_run = self._settings.resolved_otp_dry_run

        if not display_name:
            raise AppError(
                "VALIDATION_ERROR",
                "Display name is required.",
                status_code=400,
            )
        if dry_run and self._settings.env.strip().lower() == "production":
            raise AppError(
                "OTP_MISCONFIGURED",
                "Email dry-run cannot be enabled in production.",
                status_code=500,
            )
        if not dry_run and not self._settings.noteify_configured:
            raise AppError(
                "NOTEIFY_NOT_CONFIGURED",
                "Registration email is not configured on this API.",
                status_code=503,
            )

        with _register_lock:
            try:
                users = resolve_user_repository(self._uow, self._settings)
                if users.get_by_email(email) is not None:
                    raise AppError(
                        "EMAIL_IN_USE",
                        "An account with that email already exists.",
                        status_code=409,
                    )
                if role == UserRole.ADMIN and users.count_admins() >= 1:
                    raise AppError(
                        "ADMIN_EXISTS",
                        "This portal already has an admin. Register as Viewer, "
                        "or ask the admin for access.",
                        status_code=409,
                    )
            except AppError:
                raise
            except PyMongoError as exc:
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    f"Could not read users: {explain_mongo_error(exc)}",
                    status_code=503,
                ) from exc

            registration_pending.upsert_pending(
                email=email,
                display_name=display_name,
                role=role,
                password_hash=hash_password(payload.password),
                settings=self._settings,
            )

            code = otp_store.generate_code()
            try:
                registration_pending.issue_otp(
                    email,
                    code=code,
                    ttl_seconds=self._settings.otp_ttl_seconds,
                    pepper=self._settings.secret_key,
                    min_interval_seconds=self._settings.otp_min_interval_seconds,
                    dry_run=dry_run,
                    settings=self._settings,
                )
            except ValueError as exc:
                raise AppError("OTP_RATE_LIMITED", str(exc), status_code=429) from exc

        # Noteify outside the register lock — Continue must send here (not only on resend).
        if dry_run:
            logger.info("Register OTP: dry-run (code issued, Noteify skipped)")
            return RegisterPendingOut(
                email=email,
                dryRun=True,
                expiresInSeconds=self._settings.otp_ttl_seconds,
                message=f"We sent a verification code to {email}.",
            )

        try:
            send_registration_verification_email(
                settings=self._settings,
                to_email=email,
                display_name=display_name,
                code=code,
            )
        except ValueError as exc:
            registration_pending.clear_otp(email, settings=self._settings)
            # Pending request left in place (UniSup behavior) for retry/resend.
            raise AppError(
                "NOTEIFY_SEND_FAILED",
                str(exc),
                status_code=502,
            ) from exc

        logger.info("Register OTP: Noteify accepted send to %s", email)
        return RegisterPendingOut(
            email=email,
            dryRun=False,
            expiresInSeconds=self._settings.otp_ttl_seconds,
            message=f"We sent a verification code to {email}.",
        )

    def verify_register(self, payload: RegisterVerifyIn) -> AuthSessionOut:
        """Complete registration after OTP — create user row only here."""
        email = str(payload.email).strip().lower()
        pending = registration_pending.get_pending(email, settings=self._settings)
        ok = registration_pending.verify_otp(
            email,
            payload.code,
            pepper=self._settings.secret_key,
            max_attempts=self._settings.otp_max_attempts,
            settings=self._settings,
        )
        if pending is None or not ok or not pending.password_hash:
            raise AppError(
                "AUTH_INVALID",
                "Invalid or expired verification code.",
                status_code=401,
            )

        with _register_lock:
            try:
                users = resolve_user_repository(self._uow, self._settings)
                if users.get_by_email(email) is not None:
                    registration_pending.delete_pending(email, settings=self._settings)
                    raise AppError(
                        "EMAIL_IN_USE",
                        "An account with that email already exists.",
                        status_code=409,
                    )
                if (
                    pending.role == UserRole.ADMIN
                    and users.count_admins() >= 1
                ):
                    raise AppError(
                        "ADMIN_EXISTS",
                        "This portal already has an admin. Register as Viewer, "
                        "or ask the admin for access.",
                        status_code=409,
                    )
                record = UserRecord(
                    id=f"user-{uuid.uuid4().hex[:12]}",
                    email=email,
                    displayName=pending.display_name,
                    role=pending.role,
                    createdAt=datetime.now(timezone.utc),
                    passwordHash=pending.password_hash,
                    mustChangePassword=False,
                )
                users.upsert(record)
            except AppError:
                raise
            except DuplicateKeyError as exc:
                details = str(exc).lower()
                if "role" in details or "unique_admin" in details:
                    raise AppError(
                        "ADMIN_EXISTS",
                        "This portal already has an admin. Register as Viewer, "
                        "or ask the admin for access.",
                        status_code=409,
                    ) from exc
                raise AppError(
                    "EMAIL_IN_USE",
                    "An account with that email already exists.",
                    status_code=409,
                ) from exc
            except PyMongoError as exc:
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    f"Could not create user: {explain_mongo_error(exc)}",
                    status_code=503,
                ) from exc

            registration_pending.delete_pending(email, settings=self._settings)
            return self._session_for_user(record)

    def resend_register_otp(self, payload: RegisterResendIn) -> RegisterPendingOut:
        email = str(payload.email).strip().lower()
        dry_run = self._settings.resolved_otp_dry_run
        pending = registration_pending.get_pending(email, settings=self._settings)
        # Generic ack — do not reveal whether a pending request exists.
        ack = RegisterPendingOut(
            email=email,
            dryRun=dry_run,
            expiresInSeconds=self._settings.otp_ttl_seconds,
            message="If a registration is pending for that email, a new code was sent.",
        )
        if pending is None:
            return ack
        if dry_run and self._settings.env.strip().lower() == "production":
            raise AppError(
                "OTP_MISCONFIGURED",
                "Email dry-run cannot be enabled in production.",
                status_code=500,
            )
        if not dry_run and not self._settings.noteify_configured:
            raise AppError(
                "NOTEIFY_NOT_CONFIGURED",
                "Registration email is not configured on this API.",
                status_code=503,
            )

        code = otp_store.generate_code()
        try:
            registration_pending.issue_otp(
                email,
                code=code,
                ttl_seconds=self._settings.otp_ttl_seconds,
                pepper=self._settings.secret_key,
                min_interval_seconds=self._settings.otp_min_interval_seconds,
                dry_run=dry_run,
                settings=self._settings,
            )
        except ValueError as exc:
            raise AppError("OTP_RATE_LIMITED", str(exc), status_code=429) from exc

        if dry_run:
            return ack

        try:
            send_registration_verification_email(
                settings=self._settings,
                to_email=email,
                display_name=pending.display_name,
                code=code,
            )
        except ValueError as exc:
            registration_pending.clear_otp(email, settings=self._settings)
            raise AppError(
                "NOTEIFY_SEND_FAILED",
                str(exc),
                status_code=502,
            ) from exc

        logger.info("Register OTP resend: Noteify accepted send to %s", email)
        return RegisterPendingOut(
            email=email,
            dryRun=dry_run,
            expiresInSeconds=self._settings.otp_ttl_seconds,
            message=f"We sent a new verification code to {email}.",
        )

    def forgot_password(self, payload: ForgotPasswordRequest) -> ForgotPasswordOut:
        email = str(payload.email).strip().lower()
        dry_run = self._settings.resolved_otp_dry_run
        ack = ForgotPasswordOut()

        if dry_run and self._settings.env.strip().lower() == "production":
            raise AppError(
                "OTP_MISCONFIGURED",
                "Email dry-run cannot be enabled in production.",
                status_code=500,
            )
        if not dry_run and not self._settings.noteify_configured:
            raise AppError(
                "NOTEIFY_NOT_CONFIGURED",
                "Password recovery email is not configured on this API.",
                status_code=503,
            )

        try:
            users = resolve_user_repository(self._uow, self._settings)
            user = users.get_by_email(email)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if user is None:
            return ack

        temp = _generate_temp_password()
        updated = user.model_copy(
            update={
                "password_hash": hash_password(temp),
                "must_change_password": True,
            }
        )
        try:
            users.upsert(updated)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not reset password: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if dry_run:
            _dry_run_temp_passwords[email] = temp
            return ack

        recipient = email
        test_inbox = self._settings.resolved_noteify_test_email
        if self._settings.env == "development" and test_inbox:
            recipient = test_inbox

        try:
            send_temporary_password_email(
                settings=self._settings,
                to_email=recipient,
                account_email=email,
                temp_password=temp,
            )
        except ValueError as exc:
            # Roll back password change if email failed.
            try:
                users.upsert(user)
            except PyMongoError:
                pass
            raise AppError(
                "NOTEIFY_SEND_FAILED",
                str(exc),
                status_code=502,
            ) from exc

        return ack

    def change_password(
        self,
        *,
        user_id: str,
        payload: ChangePasswordRequest,
    ) -> UserOut:
        try:
            users = resolve_user_repository(self._uow, self._settings)
            record = users.get_record_by_id(user_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if record is None:
            raise AppError("AUTH_INVALID", "User not found.", status_code=401)

        must_change = bool(record.must_change_password)
        current = payload.current_password
        if must_change:
            # Session already proves identity (password or OTP). Temp email may
            # not have been opened yet — only verify current if the user typed it.
            if current and not verify_password(current, record.password_hash):
                raise AppError(
                    "AUTH_INVALID",
                    "Current password is incorrect.",
                    status_code=401,
                )
        else:
            if not current:
                raise AppError(
                    "VALIDATION_ERROR",
                    "Current password is required.",
                    status_code=400,
                )
            if not verify_password(current, record.password_hash):
                raise AppError(
                    "AUTH_INVALID",
                    "Current password is incorrect.",
                    status_code=401,
                )

        if verify_password(payload.new_password, record.password_hash):
            raise AppError(
                "VALIDATION_ERROR",
                "New password must be different from the current password.",
                status_code=400,
            )

        updated = record.model_copy(
            update={
                "password_hash": hash_password(payload.new_password),
                "must_change_password": False,
            }
        )
        try:
            users.upsert(updated)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not update password: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc
        return UserOut.model_validate(updated.model_dump(by_alias=True))

    def update_profile(
        self,
        *,
        user_id: str,
        payload: UpdateProfileRequest,
    ) -> UserOut:
        name = payload.display_name.strip()
        if not name:
            raise AppError(
                "VALIDATION_ERROR",
                "Display name is required.",
                status_code=400,
            )

        avatar: str | None
        if payload.clear_avatar:
            avatar = None
        elif payload.avatar_data_url is not None:
            avatar = payload.avatar_data_url.strip() or None
            if avatar and not avatar.startswith("data:image/"):
                raise AppError(
                    "VALIDATION_ERROR",
                    "Profile photo must be a data:image/... URL.",
                    status_code=400,
                )
            if avatar and len(avatar) > 350_000:
                raise AppError(
                    "VALIDATION_ERROR",
                    "Profile photo is too large (max ~250KB encoded).",
                    status_code=400,
                )
        else:
            avatar = None  # placeholder; replaced below if keeping current

        try:
            users = resolve_user_repository(self._uow, self._settings)
            record = users.get_record_by_id(user_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc
        if record is None:
            raise AppError("AUTH_INVALID", "User not found.", status_code=401)

        if not payload.clear_avatar and payload.avatar_data_url is None:
            avatar = record.avatar_data_url

        updated = record.model_copy(
            update={"display_name": name, "avatar_data_url": avatar}
        )
        try:
            users.upsert(updated)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not update profile: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc
        return UserOut.model_validate(updated.model_dump(by_alias=True))

    def request_email_change(
        self,
        *,
        user: UserOut,
        payload: ChangeEmailRequestIn,
    ) -> ChangeEmailPendingOut:
        """Admin-only: send OTP to the new address. Email updates only after verify."""
        if user.role != UserRole.ADMIN:
            raise AppError(
                "FORBIDDEN",
                "Only the admin can change the portal email.",
                status_code=403,
            )

        new_email = str(payload.new_email).strip().lower()
        current = str(user.email).strip().lower()
        dry_run = self._settings.resolved_otp_dry_run

        if new_email == current:
            raise AppError(
                "VALIDATION_ERROR",
                "New email must be different from the current email.",
                status_code=400,
            )
        if dry_run and self._settings.env.strip().lower() == "production":
            raise AppError(
                "OTP_MISCONFIGURED",
                "Email dry-run cannot be enabled in production.",
                status_code=500,
            )
        if not dry_run and not self._settings.noteify_configured:
            raise AppError(
                "NOTEIFY_NOT_CONFIGURED",
                "Email change is not configured on this API.",
                status_code=503,
            )

        try:
            users = resolve_user_repository(self._uow, self._settings)
            if users.get_by_email(new_email) is not None:
                raise AppError(
                    "EMAIL_IN_USE",
                    "That email already belongs to another account.",
                    status_code=409,
                )
            record = users.get_record_by_id(user.id)
        except AppError:
            raise
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if record is None:
            raise AppError("AUTH_INVALID", "User not found.", status_code=401)

        email_change_pending.upsert_pending(
            user_id=user.id,
            current_email=current,
            new_email=new_email,
            settings=self._settings,
        )

        code = otp_store.generate_code()
        try:
            otp_store.issue(
                new_email,
                code=code,
                ttl_seconds=self._settings.otp_ttl_seconds,
                pepper=self._settings.secret_key,
                min_interval_seconds=self._settings.otp_min_interval_seconds,
                dry_run=dry_run,
                purpose="email_change",
            )
        except ValueError as exc:
            raise AppError("OTP_RATE_LIMITED", str(exc), status_code=429) from exc

        if dry_run:
            logger.info("Email-change OTP: dry-run (Noteify skipped)")
            return ChangeEmailPendingOut(
                newEmail=new_email,
                dryRun=True,
                expiresInSeconds=self._settings.otp_ttl_seconds,
            )

        try:
            send_email_change_verification(
                settings=self._settings,
                to_email=new_email,
                display_name=record.display_name,
                code=code,
            )
        except ValueError as exc:
            otp_store.revoke(new_email, purpose="email_change")
            raise AppError(
                "NOTEIFY_SEND_FAILED",
                str(exc),
                status_code=502,
            ) from exc

        logger.info("Email-change OTP: Noteify accepted send")
        return ChangeEmailPendingOut(
            newEmail=new_email,
            dryRun=False,
            expiresInSeconds=self._settings.otp_ttl_seconds,
        )

    def verify_email_change(
        self,
        *,
        user: UserOut,
        payload: ChangeEmailVerifyIn,
    ) -> ChangeEmailVerifyOut:
        if user.role != UserRole.ADMIN:
            raise AppError(
                "FORBIDDEN",
                "Only the admin can change the portal email.",
                status_code=403,
            )

        new_email = str(payload.new_email).strip().lower()
        pending = email_change_pending.get_pending(
            user.id, settings=self._settings
        )
        ok = otp_store.verify(
            new_email,
            payload.code,
            pepper=self._settings.secret_key,
            max_attempts=self._settings.otp_max_attempts,
            purpose="email_change",
        )
        if (
            pending is None
            or pending.new_email != new_email
            or pending.user_id != user.id
            or not ok
        ):
            raise AppError(
                "AUTH_INVALID",
                "Invalid or expired verification code.",
                status_code=401,
            )

        try:
            users = resolve_user_repository(self._uow, self._settings)
            if users.get_by_email(new_email) is not None:
                email_change_pending.delete_pending(
                    user.id, settings=self._settings
                )
                raise AppError(
                    "EMAIL_IN_USE",
                    "That email already belongs to another account.",
                    status_code=409,
                )
            record = users.get_record_by_id(user.id)
            if record is None:
                raise AppError("AUTH_INVALID", "User not found.", status_code=401)
            updated = record.model_copy(update={"email": new_email})
            users.upsert(updated)
        except AppError:
            raise
        except DuplicateKeyError as exc:
            raise AppError(
                "EMAIL_IN_USE",
                "That email already belongs to another account.",
                status_code=409,
            ) from exc
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not update email: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        email_change_pending.delete_pending(user.id, settings=self._settings)
        logger.info("Admin email changed; client must sign in again")
        return ChangeEmailVerifyOut(email=new_email)

    def request_otp(self, payload: OtpRequestIn) -> OtpRequestOut:
        email = str(payload.email).strip().lower()
        dry_run = self._settings.resolved_otp_dry_run

        if dry_run and self._settings.env.strip().lower() == "production":
            raise AppError(
                "OTP_MISCONFIGURED",
                "OTP dry-run cannot be enabled in production.",
                status_code=500,
            )

        if not dry_run and not self._settings.noteify_configured:
            raise AppError(
                "NOTEIFY_NOT_CONFIGURED",
                "Email login is not configured on this API.",
                status_code=503,
            )

        try:
            users = resolve_user_repository(self._uow, self._settings)
            user = users.get_by_email(email)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        ack = OtpRequestOut(
            sent=True,
            dryRun=dry_run,
            expiresInSeconds=self._settings.otp_ttl_seconds,
        )

        if user is None:
            # Same generic ack as a real send — do not reveal whether the email exists.
            logger.info("OTP request: no matching user — ack only (no email sent)")
            return ack

        code = otp_store.generate_code()
        try:
            otp_store.issue(
                email,
                code=code,
                ttl_seconds=self._settings.otp_ttl_seconds,
                pepper=self._settings.secret_key,
                min_interval_seconds=self._settings.otp_min_interval_seconds,
                dry_run=dry_run,
            )
        except ValueError as exc:
            raise AppError("OTP_RATE_LIMITED", str(exc), status_code=429) from exc

        if dry_run:
            logger.info("OTP request: dry-run (code issued, Noteify skipped)")
            return ack

        recipient = email
        test_inbox = self._settings.resolved_noteify_test_email
        if self._settings.env == "development" and test_inbox:
            recipient = test_inbox
            logger.info(
                "OTP request: development NOTEIFY_TEST_EMAIL redirect active"
            )

        try:
            send_verification_email(
                settings=self._settings,
                to_email=recipient,
                account_email=email,
                code=code,
            )
        except ValueError as exc:
            otp_store.revoke(email)
            raise AppError(
                "NOTEIFY_SEND_FAILED",
                str(exc),
                status_code=502,
            ) from exc

        logger.info("OTP request: Noteify accepted send")
        return ack

    def verify_otp(self, payload: OtpVerifyIn) -> AuthSessionOut:
        email = str(payload.email).strip().lower()
        try:
            users = resolve_user_repository(self._uow, self._settings)
            user = users.get_by_email(email)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read users: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        ok = otp_store.verify(
            email,
            payload.code,
            pepper=self._settings.secret_key,
            max_attempts=self._settings.otp_max_attempts,
        )
        if user is None or not ok:
            raise AppError(
                "AUTH_INVALID",
                "Invalid or expired verification code.",
                status_code=401,
            )
        return self._session_for_user(user)

    def _session_for_user(self, user: UserRecord | UserOut) -> AuthSessionOut:
        token, expires_at = create_access_token(
            subject=user.id,
            role=user.role.value,
            settings=self._settings,
        )
        public_user = UserOut.model_validate(user.model_dump(by_alias=True))
        return AuthSessionOut(user=public_user, token=token, expiresAt=expires_at)
