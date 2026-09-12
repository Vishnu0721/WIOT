"""Offline unit checks for OTP store (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services import otp_store  # noqa: E402


def main() -> int:
    otp_store.clear_all()
    pepper = "test-pepper"
    email = "admin@wiot.app"
    code = "123456"
    otp_store.issue(
        email,
        code=code,
        ttl_seconds=600,
        pepper=pepper,
        min_interval_seconds=60,
        dry_run=True,
    )
    assert otp_store.peek_dry_run_code(email) == code
    assert otp_store.verify(email, "999999", pepper=pepper, max_attempts=5) is False
    assert otp_store.verify(email, code, pepper=pepper, max_attempts=5) is True
    # Consumed — second verify fails
    assert otp_store.verify(email, code, pepper=pepper, max_attempts=5) is False

    otp_store.issue(
        email,
        code="111222",
        ttl_seconds=600,
        pepper=pepper,
        min_interval_seconds=0,
        dry_run=True,
    )
    assert otp_store.verify(email, "111 222", pepper=pepper, max_attempts=5) is True

    otp_store.issue(
        email,
        code="654321",
        ttl_seconds=600,
        pepper=pepper,
        min_interval_seconds=60,
        dry_run=False,
    )
    otp_store.revoke(email)
    assert otp_store.verify(email, "654321", pepper=pepper, max_attempts=5) is False

    otp_store.issue(
        email,
        code="654321",
        ttl_seconds=600,
        pepper=pepper,
        min_interval_seconds=60,
        dry_run=False,
    )
    try:
        otp_store.issue(
            email,
            code="111111",
            ttl_seconds=600,
            pepper=pepper,
            min_interval_seconds=60,
        )
        raise AssertionError("expected rate limit")
    except ValueError:
        pass

    print("otp_store ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
