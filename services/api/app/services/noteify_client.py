"""Noteify email delivery for portal OTP (server-side only)."""

from __future__ import annotations

import logging
from html import escape
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger("wiot.api.noteify")


def build_registration_email_html(*, display_name: str, code: str, ttl_minutes: int) -> str:
    """Match login OTP HTML shape — that template delivers reliably via Noteify."""
    safe_name = escape(display_name.strip() or "there")
    safe_code = escape(code)
    return (
        "<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'>"
        f"<p>Hello {safe_name},</p>"
        "<p>Your wIoT registration verification code:</p>"
        f"<p style='font-size:28px;letter-spacing:4px;font-weight:700'>{safe_code}</p>"
        f"<p>This code expires in {ttl_minutes} minutes.</p>"
        "<p>If you did not start registration, you can ignore this email.</p>"
        "<p style='color:#64748b;font-size:13px;margin-top:28px'>"
        "This message was sent by wIoT.</p>"
        "</body></html>"
    )


def build_email_change_html(*, display_name: str, new_email: str, code: str, ttl_minutes: int) -> str:
    safe_name = escape(display_name.strip() or "there")
    safe_email = escape(new_email)
    safe_code = escape(code)
    return (
        "<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'>"
        "<h1 style='font-size:22px;margin:0 0 12px'>Verify your new email</h1>"
        f"<p>Hello {safe_name},</p>"
        f"<p>Use this code to confirm <strong>{safe_email}</strong> "
        "as your wIoT admin sign-in address:</p>"
        f"<p style='font-size:32px;letter-spacing:6px;font-weight:700;margin:20px 0'>"
        f"{safe_code}</p>"
        f"<p>This code expires in {ttl_minutes} minutes.</p>"
        "<p style='color:#64748b;font-size:13px;margin-top:28px'>"
        "This message was sent by wIoT.</p>"
        "</body></html>"
    )


def send_email_change_verification(
    *,
    settings: Settings,
    to_email: str,
    display_name: str,
    code: str,
) -> None:
    api_key = settings.resolved_noteify_api_key
    url = settings.resolved_noteify_email_url
    if not api_key or not url:
        raise ValueError("Noteify is not configured")

    ttl_minutes = max(1, settings.otp_ttl_seconds // 60)
    payload = {
        "apikey": api_key,
        "email": to_email.strip().lower(),
        "subject": "Verify your new wIoT admin email",
        "body": build_email_change_html(
            display_name=display_name,
            new_email=to_email,
            code=code,
            ttl_minutes=ttl_minutes,
        ),
    }
    _post_noteify(
        url=url,
        payload=payload,
        timeout=settings.resolved_noteify_timeout_seconds,
    )


def build_login_otp_email_html(*, account_email: str, code: str, ttl_minutes: int) -> str:
    safe_account = escape(account_email)
    safe_code = escape(code)
    return (
        "<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'>"
        "<p>Your wIoT verification code:</p>"
        f"<p style='font-size:28px;letter-spacing:4px;font-weight:700'>{safe_code}</p>"
        f"<p>This code expires in {ttl_minutes} minutes. "
        f"Requested for <strong>{safe_account}</strong>.</p>"
        "<p>If you did not request this, you can ignore this email.</p>"
        "<p style='color:#64748b;font-size:13px;margin-top:28px'>"
        "This message was sent by wIoT.</p>"
        "</body></html>"
    )


def send_registration_verification_email(
    *,
    settings: Settings,
    to_email: str,
    display_name: str,
    code: str,
) -> None:
    """POST registration OTP — UniSup-compatible Noteify JSON (4 fields only)."""
    api_key = settings.resolved_noteify_api_key
    url = settings.resolved_noteify_email_url
    if not api_key or not url:
        raise ValueError("Noteify is not configured")

    ttl_minutes = max(1, settings.otp_ttl_seconds // 60)
    payload = {
        "apikey": api_key,
        "email": to_email.strip().lower(),
        # Same subject family as login OTP — delivers more reliably than a
        # separate "registration" subject for some inboxes.
        "subject": "Your wIoT verification code",
        "body": build_registration_email_html(
            display_name=display_name,
            code=code,
            ttl_minutes=ttl_minutes,
        ),
    }
    _post_noteify(
        url=url,
        payload=payload,
        timeout=settings.resolved_noteify_timeout_seconds,
    )


def send_verification_email(
    *,
    settings: Settings,
    to_email: str,
    account_email: str,
    code: str,
) -> None:
    """POST login OTP. Raises ValueError on config/HTTP failure (no secrets logged)."""
    api_key = settings.resolved_noteify_api_key
    url = settings.resolved_noteify_email_url
    if not api_key or not url:
        raise ValueError("Noteify is not configured")

    ttl_minutes = max(1, settings.otp_ttl_seconds // 60)
    payload = {
        "apikey": api_key,
        "email": to_email.strip().lower(),
        "subject": "Your wIoT verification code",
        "body": build_login_otp_email_html(
            account_email=account_email,
            code=code,
            ttl_minutes=ttl_minutes,
        ),
    }
    _post_noteify(
        url=url,
        payload=payload,
        timeout=settings.resolved_noteify_timeout_seconds,
    )


def build_temp_password_email_html(*, account_email: str, temp_password: str) -> str:
    safe_account = escape(account_email)
    safe_password = escape(temp_password)
    return (
        "<html><body style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'>"
        "<p>Your wIoT temporary password:</p>"
        f"<p style='font-size:22px;font-weight:700'>{safe_password}</p>"
        f"<p>Sign in with <strong>{safe_account}</strong>, then change this "
        "password under Settings.</p>"
        "<p>If you did not request this, contact your portal admin.</p>"
        "<p style='color:#64748b;font-size:13px;margin-top:28px'>"
        "This message was sent by wIoT.</p>"
        "</body></html>"
    )


def send_temporary_password_email(
    *,
    settings: Settings,
    to_email: str,
    account_email: str,
    temp_password: str,
) -> None:
    api_key = settings.resolved_noteify_api_key
    url = settings.resolved_noteify_email_url
    if not api_key or not url:
        raise ValueError("Noteify is not configured")

    payload = {
        "apikey": api_key,
        "email": to_email.strip().lower(),
        "subject": "Your wIoT temporary password",
        "body": build_temp_password_email_html(
            account_email=account_email,
            temp_password=temp_password,
        ),
    }
    _post_noteify(
        url=url,
        payload=payload,
        timeout=settings.resolved_noteify_timeout_seconds,
    )


def _noteify_rejected(data: Any) -> str | None:
    """Return error message if Noteify body reports failure (often HTTP 200)."""
    if not isinstance(data, dict):
        return None
    success = data.get("success")
    if success in (True, "true", "True", 1, "1"):
        return None
    if success in (False, "false", "False", 0, "0"):
        message = data.get("message") or data.get("error") or "Email service rejected the request"
        return str(message)
    if "required" in str(data.get("message") or "").lower():
        return str(data.get("message"))
    return None


def _post_noteify(*, url: str, payload: dict, timeout: float) -> None:
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(url, json=payload)
    except httpx.TimeoutException as exc:
        logger.warning("Noteify request timed out after %.1fs", timeout)
        raise ValueError("Email service timed out") from exc
    except httpx.HTTPError as exc:
        logger.warning("Noteify request failed: %s", type(exc).__name__)
        raise ValueError("Email service unreachable") from exc

    body_text = (response.text or "")[:300]
    data: Any = None
    try:
        data = response.json()
    except ValueError:
        data = None

    if response.status_code >= 400:
        logger.warning(
            "Noteify rejected send (HTTP %s): %s",
            response.status_code,
            body_text,
        )
        raise ValueError("Email service rejected the request")

    rejected = _noteify_rejected(data)
    if rejected:
        logger.warning("Noteify rejected send (body): %s", rejected)
        raise ValueError(rejected)
