"""
Offline API smoke (no live server, no Atlas).

Forces memory storage by clearing Mongo env *before* app import, then exercises
auth, devices, alerts, assistant, and CEP (expects 503 without Mongo).

Run from services/api:
  python scripts/smoke_offline.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

# Must run before importing app.config / app.main (dotenv won't override these).
os.environ["MONGODB_URI"] = ""
os.environ["WIOT_MONGODB_URI"] = ""
os.environ["WIOT_DEMO_FLEET"] = "true"
os.environ["WIOT_ALERT_EVALUATOR_ENABLED"] = "false"
os.environ["WIOT_REALTIME_ENABLED"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

get_settings.cache_clear()


def main() -> None:
    settings = get_settings()
    assert not settings.resolved_mongodb_uri, "expected memory mode (no Mongo URI)"

    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200 and health.json()["ok"] is True, health.text
    assert health.json()["data"]["storage"] == "memory", health.json()
    print("health ok (memory)")

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "nope@wiot.app", "password": "x"},
    )
    assert bad.status_code == 401 and bad.json()["ok"] is False
    print("bad login ok")

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@wiot.app", "password": "Admin@1233"},
    )
    assert login.status_code == 200 and login.json()["ok"] is True, login.text
    token = login.json()["data"]["token"]
    auth = {"Authorization": f"Bearer {token}"}
    print("admin login ok")

    devices = client.get("/api/v1/devices", headers=auth)
    assert devices.status_code == 200, devices.text
    assert len(devices.json()["data"]) >= 4, devices.json()
    device_id = devices.json()["data"][0]["id"]
    print("devices ok", len(devices.json()["data"]))

    detail = client.get(f"/api/v1/devices/{device_id}", headers=auth)
    assert detail.status_code == 200, detail.text
    metrics = client.get(f"/api/v1/devices/{device_id}/metrics?hours=1", headers=auth)
    assert metrics.status_code == 200 and len(metrics.json()["data"]) > 0
    apps = client.get(f"/api/v1/devices/{device_id}/apps", headers=auth)
    assert apps.status_code == 200
    print("device detail/metrics/apps ok")

    alerts = client.get("/api/v1/alerts", headers=auth)
    assert alerts.status_code == 200, alerts.text
    open_alerts = [a for a in alerts.json()["data"] if not a["acknowledged"]]
    assert open_alerts, "expected seeded open alerts in memory mode"
    acked = client.post(
        f"/api/v1/alerts/{open_alerts[0]['id']}/acknowledge",
        headers=auth,
    )
    assert acked.status_code == 200 and acked.json()["data"]["acknowledged"] is True
    print("ack alert ok")

    # P3 — CEP requires Mongo
    cep = client.get("/api/v1/cep/rules", headers=auth)
    assert cep.status_code == 503 and cep.json()["ok"] is False, cep.text
    assert cep.json()["error"]["code"] == "MONGO_REQUIRED"
    print("cep without mongo -> 503 ok")

    viewer = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@wiot.app", "password": "Viewer@123"},
    )
    assert viewer.status_code == 200
    vauth = {"Authorization": f"Bearer {viewer.json()['data']['token']}"}
    forbidden = client.get("/api/v1/cep/rules", headers=vauth)
    assert forbidden.status_code == 403, forbidden.text
    print("viewer forbidden on cep ok")

    # P4 — assistant (data-backed)
    help_resp = client.post(
        "/api/v1/assistant/chat",
        headers=auth,
        json={"message": "help"},
    )
    assert help_resp.status_code == 200, help_resp.text
    assert help_resp.json()["data"]["intent"] == "help"
    assert help_resp.json()["data"]["provider"] == "data-backed"

    offline = client.post(
        "/api/v1/assistant/chat",
        headers=auth,
        json={"message": "which devices are offline?"},
    )
    assert offline.status_code == 200, offline.text
    assert offline.json()["data"]["intent"] == "offline_devices"

    listed = client.post(
        "/api/v1/assistant/chat",
        headers=auth,
        json={"message": "list devices"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["data"]["intent"] == "list_devices"
    assert len(listed.json()["data"]["devices"]) >= 4

    status = client.post(
        "/api/v1/assistant/chat",
        headers=auth,
        json={"message": "status of edge"},
    )
    assert status.status_code == 200, status.text
    assert status.json()["data"]["intent"] == "device_status"

    alerts_q = client.post(
        "/api/v1/assistant/chat",
        headers=auth,
        json={"message": "show open alerts"},
    )
    assert alerts_q.status_code == 200, alerts_q.text
    assert alerts_q.json()["data"]["intent"] == "open_alerts"
    print("assistant intents ok")

    no_auth = client.post(
        "/api/v1/assistant/chat",
        json={"message": "help"},
    )
    assert no_auth.status_code == 401
    print("assistant auth required ok")

    users = client.get("/api/v1/users", headers=auth)
    assert users.status_code == 200 and len(users.json()["data"]) == 2
    print("users ok")

    print("ALL OFFLINE SMOKE CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print("OFFLINE SMOKE FAILED:", exc, file=sys.stderr)
        raise SystemExit(1) from exc
