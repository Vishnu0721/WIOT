from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.deps import AuthenticatedUser, get_current_user, get_uow, require_roles
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    AuthSessionOut,
    ChangeEmailPendingOut,
    ChangeEmailRequestIn,
    ChangeEmailVerifyIn,
    ChangeEmailVerifyOut,
    ChangePasswordRequest,
    DeviceActionOverridesOut,
    DeviceActionOverridesUpdate,
    ForgotPasswordOut,
    ForgotPasswordRequest,
    LoginRequest,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    PortalBrandingOut,
    PortalBrandingUpdate,
    RegisterPendingOut,
    RegisterRequest,
    RegisterResendIn,
    RegisterVerifyIn,
    SuccessEnvelope,
    UpdateProfileRequest,
    UserOut,
    UserRole,
)
from app.services.auth_service import AuthService
from app.services.portal_branding import get_branding, update_branding
from app.services.portal_device_actions import (
    get_device_action_overrides,
    replace_device_action_overrides,
)
from app.errors import AppError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=SuccessEnvelope[AuthSessionOut])
def login(
    payload: LoginRequest,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[AuthSessionOut]:
    session = AuthService(uow, settings).login(payload)
    return SuccessEnvelope(data=session)


@router.post("/register", response_model=SuccessEnvelope[RegisterPendingOut])
def register(
    payload: RegisterRequest,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[RegisterPendingOut]:
    result = AuthService(uow, settings).register(payload)
    return SuccessEnvelope(data=result)


@router.post("/register/verify", response_model=SuccessEnvelope[AuthSessionOut])
def register_verify(
    payload: RegisterVerifyIn,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[AuthSessionOut]:
    session = AuthService(uow, settings).verify_register(payload)
    return SuccessEnvelope(data=session)


@router.post("/register/resend", response_model=SuccessEnvelope[RegisterPendingOut])
def register_resend(
    payload: RegisterResendIn,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[RegisterPendingOut]:
    result = AuthService(uow, settings).resend_register_otp(payload)
    return SuccessEnvelope(data=result)


@router.post("/forgot-password", response_model=SuccessEnvelope[ForgotPasswordOut])
def forgot_password(
    payload: ForgotPasswordRequest,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[ForgotPasswordOut]:
    result = AuthService(uow, settings).forgot_password(payload)
    return SuccessEnvelope(data=result)


@router.post("/otp/request", response_model=SuccessEnvelope[OtpRequestOut])
def request_otp(
    payload: OtpRequestIn,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[OtpRequestOut]:
    result = AuthService(uow, settings).request_otp(payload)
    return SuccessEnvelope(data=result)


@router.post("/otp/verify", response_model=SuccessEnvelope[AuthSessionOut])
def verify_otp(
    payload: OtpVerifyIn,
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[AuthSessionOut]:
    session = AuthService(uow, settings).verify_otp(payload)
    return SuccessEnvelope(data=session)


@router.get("/me", response_model=SuccessEnvelope[UserOut])
def me(current: AuthenticatedUser = Depends(get_current_user)) -> SuccessEnvelope[UserOut]:
    return SuccessEnvelope(data=current.user)


@router.patch("/me", response_model=SuccessEnvelope[UserOut])
def update_me(
    payload: UpdateProfileRequest,
    current: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[UserOut]:
    user = AuthService(uow, settings).update_profile(
        user_id=current.user.id,
        payload=payload,
    )
    return SuccessEnvelope(data=user)


@router.post("/change-password", response_model=SuccessEnvelope[UserOut])
def change_password(
    payload: ChangePasswordRequest,
    current: AuthenticatedUser = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[UserOut]:
    user = AuthService(uow, settings).change_password(
        user_id=current.user.id,
        payload=payload,
    )
    return SuccessEnvelope(data=user)


@router.post(
    "/change-email/request",
    response_model=SuccessEnvelope[ChangeEmailPendingOut],
)
def change_email_request(
    payload: ChangeEmailRequestIn,
    current: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[ChangeEmailPendingOut]:
    result = AuthService(uow, settings).request_email_change(
        user=current.user,
        payload=payload,
    )
    return SuccessEnvelope(data=result)


@router.post(
    "/change-email/verify",
    response_model=SuccessEnvelope[ChangeEmailVerifyOut],
)
def change_email_verify(
    payload: ChangeEmailVerifyIn,
    current: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    uow: UnitOfWork = Depends(get_uow),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[ChangeEmailVerifyOut]:
    result = AuthService(uow, settings).verify_email_change(
        user=current.user,
        payload=payload,
    )
    return SuccessEnvelope(data=result)


@router.post("/logout", response_model=SuccessEnvelope[dict])
def logout(
    _: AuthenticatedUser = Depends(get_current_user),
) -> SuccessEnvelope[dict]:
    return SuccessEnvelope(data={"loggedOut": True})


branding_router = APIRouter(prefix="/portal", tags=["portal"])


@branding_router.get("/branding", response_model=SuccessEnvelope[PortalBrandingOut])
def read_branding(
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[PortalBrandingOut]:
    return SuccessEnvelope(data=get_branding(settings))


@branding_router.patch(
    "/branding",
    response_model=SuccessEnvelope[PortalBrandingOut],
)
def patch_branding(
    payload: PortalBrandingUpdate,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[PortalBrandingOut]:
    clear_logo = False
    if "logo_data_url" in payload.model_fields_set:
        # Explicit null or "" clears; omitted field leaves logo unchanged.
        clear_logo = (
            payload.logo_data_url is None or payload.logo_data_url == ""
        )
    try:
        branding = update_branding(
            portal_name=payload.portal_name,
            logo_data_url=None if clear_logo else payload.logo_data_url,
            clear_logo=clear_logo,
            settings=settings,
        )
    except ValueError as exc:
        raise AppError("VALIDATION_ERROR", str(exc), status_code=400) from exc
    return SuccessEnvelope(data=branding)


@branding_router.get(
    "/device-actions",
    response_model=SuccessEnvelope[DeviceActionOverridesOut],
)
def read_device_actions(
    _: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[DeviceActionOverridesOut]:
    return SuccessEnvelope(data=get_device_action_overrides(settings))


@branding_router.put(
    "/device-actions",
    response_model=SuccessEnvelope[DeviceActionOverridesOut],
)
def put_device_actions(
    payload: DeviceActionOverridesUpdate,
    _: AuthenticatedUser = Depends(require_roles(UserRole.ADMIN)),
    settings: Settings = Depends(get_settings),
) -> SuccessEnvelope[DeviceActionOverridesOut]:
    if len(payload.overrides) > 64:
        raise AppError(
            "VALIDATION_ERROR",
            "Too many action overrides (max 64).",
            status_code=400,
        )
    try:
        saved = replace_device_action_overrides(
            payload.overrides,
            settings=settings,
        )
    except Exception as exc:
        raise AppError(
            "STORAGE_ERROR",
            "Could not save device action overrides.",
            status_code=503,
        ) from exc
    return SuccessEnvelope(data=saved)
