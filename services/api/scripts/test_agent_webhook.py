"""Offline asserts for agent webhook URL helpers (no Mongo / agent required)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.agent_webhook import (  # noqa: E402
    webhook_command_url,
    webhook_host_is_loopback,
    webhook_url_is_usable,
)


def main() -> int:
    assert webhook_command_url("http://127.0.0.1:5000") == "http://127.0.0.1:5000/command"
    assert (
        webhook_command_url("http://127.0.0.1:5000/") == "http://127.0.0.1:5000/command"
    )
    assert (
        webhook_command_url("http://127.0.0.1:5000/command")
        == "http://127.0.0.1:5000/command"
    )
    assert (
        webhook_command_url("http://127.0.0.1:5000/command/")
        == "http://127.0.0.1:5000/command"
    )
    assert webhook_url_is_usable("http://127.0.0.1:5000")
    assert webhook_url_is_usable("https://agent.example:8443")
    assert not webhook_url_is_usable("")
    assert not webhook_url_is_usable("not-a-url")
    assert webhook_host_is_loopback("http://localhost:5000/command")
    assert webhook_host_is_loopback("http://127.0.0.1:5000")
    assert not webhook_host_is_loopback("http://192.168.1.20:5000")
    print("agent webhook helpers ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
