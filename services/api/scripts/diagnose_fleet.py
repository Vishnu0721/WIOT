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
            {"email": "admin@wiot.app", "password": "Admin@1233"},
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
    data = diag.get("data") or {}
    print(json.dumps(data, indent=2, default=str))

    print("\n=== Phase 2 identity summary ===")
    print(f"  portalStyleDocCount (has device_name): {data.get('portalStyleDocCount')}")
    print(f"  osagentStyleDocCount (id only):        {data.get('osagentStyleDocCount')}")
    print(
        f"  missingOrInvalidDeviceNameCount:       "
        f"{data.get('missingOrInvalidDeviceNameCount')}"
    )
    notes = data.get("notes") or []
    if notes:
        print("  notes:")
        for note in notes:
            print(f"    - {note}")
    if int(data.get("osagentStyleDocCount") or 0) > 0:
        print(
            "\nAction: ask the OS agent teammate to always send device_name "
            "(hostname) on telemetry uploads.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
