"""P0 verify: print Atlas fleet diagnostics via the running API.

Usage (API must be up on :8000):
  python scripts/diagnose_fleet.py
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def _post_json(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(path: str, token: str) -> dict:
    req = urllib.request.Request(
        BASE + path,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    try:
        login = _post_json(
            "/api/v1/auth/login",
            {"email": "admin@wiot.app", "password": "wiot-demo"},
        )
    except urllib.error.URLError as exc:
        print(f"API unreachable at {BASE}: {exc}", file=sys.stderr)
        return 1

    token = login["data"]["token"]
    devices = _get_json("/api/v1/devices", token)
    diag = _get_json("/api/v1/diagnostics/fleet", token)

    print("=== GET /api/v1/devices (meta) ===")
    print(json.dumps(devices.get("meta"), indent=2, default=str))
    print(f"portal rows: {len(devices.get('data') or [])}")
    for d in devices.get("data") or []:
        print(
            f"  - {d.get('name')}: status={d.get('status')} "
            f"lastSeen={d.get('lastSeenAt')} "
            f"cpu={d.get('vitals', {}).get('cpuPercent')}"
        )

    print("\n=== GET /api/v1/diagnostics/fleet ===")
    print(json.dumps(diag.get("data"), indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
