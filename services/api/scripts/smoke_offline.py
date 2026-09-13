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
os.environ["WIOT_OTP_DRY_RUN"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

# dotenv loads with override=True — re-assert smoke flags after import.
os.environ["WIOT_OTP_DRY_RUN"] = "true"
os.environ["MONGODB_URI"] = ""
os.environ["WIOT_MONGODB_URI"] = ""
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

    from app.services import otp_store

    otp_store.clear_all()
    otp_req = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "admin@wiot.app"},
    )
    assert otp_req.status_code == 200 and otp_req.json()["ok"] is True, otp_req.text
    assert otp_req.json()["data"]["dryRun"] is True
    code = otp_store.peek_dry_run_code("admin@wiot.app")
    assert code and len(code) == 6, "dry-run should keep a 6-digit code"
    otp_bad = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "admin@wiot.app", "code": "000000"},
    )
    assert otp_bad.status_code == 401
    otp_ok = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "admin@wiot.app", "code": code},
    )
    assert otp_ok.status_code == 200 and otp_ok.json()["ok"] is True, otp_ok.text
    assert otp_ok.json()["data"]["user"]["email"] == "admin@wiot.app"
    assert otp_ok.json()["data"]["token"]
    # Unknown email still returns generic ack (no enumeration)
    ghost = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "ghost@wiot.app"},
    )
    assert ghost.status_code == 200 and ghost.json()["data"]["sent"] is True
    print("otp dry-run request/verify ok")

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

    # Phase 5 — register (viewer) via email OTP, then second admin blocked, forgot temp password
    from app.services.auth_service import peek_dry_run_temp_password
    from app.services import otp_store
    from app.services import registration_pending

    otp_store.clear_all()
    registration_pending.clear_all()

    reg_viewer = client.post(
        "/api/v1/auth/register",
        json={
            "email": "newviewer@wiot.app",
            "password": "ViewerNew@1",
            "displayName": "New Viewer",
            "role": "viewer",
        },
    )
    assert reg_viewer.status_code == 200 and reg_viewer.json()["ok"] is True, reg_viewer.text
    assert reg_viewer.json()["data"]["dryRun"] is True
    reg_code = registration_pending.peek_dry_run_code("newviewer@wiot.app")
    assert reg_code and len(reg_code) == 6
    # Simulate API reload: in-memory OTP store wiped; durable pending OTP must remain.
    otp_store.clear_all()
    reg_verify = client.post(
        "/api/v1/auth/register/verify",
        json={"email": "newviewer@wiot.app", "code": reg_code},
    )
    assert reg_verify.status_code == 200, reg_verify.text
    assert reg_verify.json()["data"]["user"]["email"] == "newviewer@wiot.app"
    new_viewer_id = reg_verify.json()["data"]["user"]["id"]
    print("register viewer via OTP ok")

    listed_after = client.get("/api/v1/users", headers=auth)
    assert listed_after.status_code == 200
    assert len(listed_after.json()["data"]) == 3

    admin_id = next(
        u["id"] for u in listed_after.json()["data"] if u["role"] == "admin"
    )
    forbid_admin = client.delete(
        f"/api/v1/users/{admin_id}",
        headers=auth,
    )
    assert forbid_admin.status_code == 403, forbid_admin.text

    remove_viewer = client.delete(
        f"/api/v1/users/{new_viewer_id}",
        headers=auth,
    )
    assert remove_viewer.status_code == 200, remove_viewer.text
    assert remove_viewer.json()["data"]["deleted"] is True
    listed_final = client.get("/api/v1/users", headers=auth)
    assert listed_final.status_code == 200
    assert len(listed_final.json()["data"]) == 2
    assert all(u["email"] != "newviewer@wiot.app" for u in listed_final.json()["data"])
    print("admin remove viewer ok")

    # Re-register same viewer for later forgot-password / OTP tests.
    otp_store.clear_all()
    registration_pending.clear_all()
    reg_viewer2 = client.post(
        "/api/v1/auth/register",
        json={
            "email": "newviewer@wiot.app",
            "password": "ViewerNew@1",
            "displayName": "New Viewer",
            "role": "viewer",
        },
    )
    assert reg_viewer2.status_code == 200, reg_viewer2.text
    reg_code2 = registration_pending.peek_dry_run_code("newviewer@wiot.app")
    assert reg_code2
    reg_verify2 = client.post(
        "/api/v1/auth/register/verify",
        json={"email": "newviewer@wiot.app", "code": reg_code2},
    )
    assert reg_verify2.status_code == 200, reg_verify2.text

    reg_admin = client.post(
        "/api/v1/auth/register",
        json={
            "email": "secondadmin@wiot.app",
            "password": "AdminNew@12",
            "displayName": "Second Admin",
            "role": "admin",
        },
    )
    assert reg_admin.status_code == 409
    assert reg_admin.json()["error"]["code"] == "ADMIN_EXISTS"
    print("second admin blocked ok")

    forgot = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "viewer@wiot.app"},
    )
    assert forgot.status_code == 200 and forgot.json()["ok"] is True, forgot.text
    temp = peek_dry_run_temp_password("viewer@wiot.app")
    assert temp, "expected dry-run temp password"
    temp_login = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@wiot.app", "password": temp},
    )
    assert temp_login.status_code == 200, temp_login.text
    assert temp_login.json()["data"]["user"]["mustChangePassword"] is True
    vtoken2 = temp_login.json()["data"]["token"]
    change = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {vtoken2}"},
        json={"currentPassword": temp, "newPassword": "Viewer@Changed1"},
    )
    assert change.status_code == 200, change.text
    assert change.json()["data"]["mustChangePassword"] is False
    print("forgot-password + change-password ok")

    # OTP after forgot: may not know temp password — allow change with empty current.
    forgot2 = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "newviewer@wiot.app"},
    )
    assert forgot2.status_code == 200, forgot2.text
    from app.services import otp_store as otp_store_mod

    otp_store_mod.clear_all()
    otp_req2 = client.post(
        "/api/v1/auth/otp/request",
        json={"email": "newviewer@wiot.app"},
    )
    assert otp_req2.status_code == 200, otp_req2.text
    code2 = otp_store_mod.peek_dry_run_code("newviewer@wiot.app")
    assert code2
    otp_session = client.post(
        "/api/v1/auth/otp/verify",
        json={"email": "newviewer@wiot.app", "code": code2},
    )
    assert otp_session.status_code == 200, otp_session.text
    assert otp_session.json()["data"]["user"]["mustChangePassword"] is True
    nv_token = otp_session.json()["data"]["token"]
    change_blank = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {nv_token}"},
        json={"currentPassword": "", "newPassword": "Viewer@AfterOtp1"},
    )
    assert change_blank.status_code == 200, change_blank.text
    assert change_blank.json()["data"]["mustChangePassword"] is False
    print("otp-after-forgot change without temp password ok")

    brand = client.get("/api/v1/portal/branding")
    assert brand.status_code == 200
    patch_brand = client.patch(
        "/api/v1/portal/branding",
        headers=auth,
        json={"portalName": "wIoT Lab"},
    )
    assert patch_brand.status_code == 200
    assert patch_brand.json()["data"]["portalName"] == "wIoT Lab"
    # restore default for other runs
    client.patch(
        "/api/v1/portal/branding",
        headers=auth,
        json={"portalName": "wIoT"},
    )
    print("portal branding ok")

    actions_get = client.get(
        "/api/v1/portal/device-actions",
        headers=auth,
    )
    assert actions_get.status_code == 200, actions_get.text
    assert "overrides" in actions_get.json()["data"]

    actions_put = client.put(
        "/api/v1/portal/device-actions",
        headers=auth,
        json={
            "overrides": [
                {
                    "id": "restart",
                    "label": "Reboot host",
                    "enabled": True,
                    "platforms": ["windows", "linux"],
                },
                {"id": "not-a-real-action", "label": "Nope"},
            ]
        },
    )
    assert actions_put.status_code == 200, actions_put.text
    saved_ids = [row["id"] for row in actions_put.json()["data"]["overrides"]]
    assert saved_ids == ["restart"]
    assert actions_put.json()["data"]["overrides"][0]["label"] == "Reboot host"

    actions_clear = client.put(
        "/api/v1/portal/device-actions",
        headers=auth,
        json={"overrides": []},
    )
    assert actions_clear.status_code == 200, actions_clear.text
    assert actions_clear.json()["data"]["overrides"] == []
    print("portal device-actions ok")

    # Phase 4 — server catalog policy (legacy-safe)
    from app.schemas import (
        CommandType,
        DeviceOut,
        DevicePlatform,
        DeviceStatus,
        DeviceVitals,
        UserOut,
        UserRole,
    )
    from app.services.device_action_policy import (
        assert_command_allowed,
        clear_policy_cache,
        command_allowed_for_device,
    )
    from app.errors import AppError

    clear_policy_cache()
    now = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    )
    vitals = DeviceVitals(
        cpuPercent=1,
        memoryPercent=1,
        threadCount=1,
        networkLatencyMs=1,
        runningAppCount=1,
    )
    admin_user = UserOut(
        id="user-admin",
        email="admin@wiot.app",
        displayName="Admin",
        role=UserRole.ADMIN,
        createdAt=now,
    )
    linux = DeviceOut(
        id="dev-lin-policy",
        name="Policy Linux",
        hostname="lin",
        platform=DevicePlatform.LINUX,
        status=DeviceStatus.ONLINE,
        lastSeenAt=now,
        tags=[],
        vitals=vitals,
        capabilities=None,
    )
    windows = DeviceOut(
        id="dev-win-policy",
        name="Policy Windows",
        hostname="win",
        platform=DevicePlatform.WINDOWS,
        status=DeviceStatus.ONLINE,
        lastSeenAt=now,
        tags=[],
        vitals=vitals,
        capabilities=None,
    )
    gated = linux.model_copy(
        update={"capabilities": {"restart": False, "ota": True, "shell": True}}
    )

    ok_rdp_win, _ = command_allowed_for_device(
        device=windows,
        command_type=CommandType.RDP_RESET,
        requested_by=admin_user,
    )
    assert ok_rdp_win is True
    ok_rdp_lin, reason_rdp = command_allowed_for_device(
        device=linux,
        command_type=CommandType.RDP_RESET,
        requested_by=admin_user,
    )
    assert ok_rdp_lin is False and reason_rdp

    ok_shutdown, reason_sd = command_allowed_for_device(
        device=windows,
        command_type=CommandType.SHUTDOWN,
        requested_by=admin_user,
    )
    assert ok_shutdown is False and "disabled" in (reason_sd or "").lower()

    ok_restart_legacy, _ = command_allowed_for_device(
        device=linux,
        command_type=CommandType.RESTART,
        requested_by=admin_user,
    )
    assert ok_restart_legacy is True

    ok_restart_gated, reason_rs = command_allowed_for_device(
        device=gated,
        command_type=CommandType.RESTART,
        requested_by=admin_user,
    )
    assert ok_restart_gated is False and "restart" in (reason_rs or "").lower()

    viewer_user = UserOut(
        id="user-viewer",
        email="viewer@wiot.app",
        displayName="Viewer",
        role=UserRole.VIEWER,
        createdAt=now,
    )
    partial_caps = windows.model_copy(
        update={"capabilities": {"restart": True, "ota": True}}
    )
    ok_rdp_partial, _ = command_allowed_for_device(
        device=partial_caps,
        command_type=CommandType.RDP_RESET,
        requested_by=viewer_user,
    )
    assert ok_rdp_partial is True
    denied_rdp = windows.model_copy(update={"capabilities": {"rdp": False}})
    ok_rdp_false, reason_rdp_false = command_allowed_for_device(
        device=denied_rdp,
        command_type=CommandType.RDP_RESET,
        requested_by=viewer_user,
    )
    assert ok_rdp_false is False and reason_rdp_false

    # Non-catalog command remains allowed by policy layer
    ok_stop, _ = command_allowed_for_device(
        device=linux,
        command_type=CommandType.STOP_PROCESS,
        requested_by=admin_user,
    )
    assert ok_stop is True

    try:
        assert_command_allowed(
            device=linux,
            command_type=CommandType.RDP_RESET,
            requested_by=admin_user,
        )
        raise AssertionError("expected COMMAND_NOT_ALLOWED")
    except AppError as exc:
        assert exc.code == "COMMAND_NOT_ALLOWED"

    # HTTP: RDP on a real seeded Linux device must 400
    lin_id = next(
        d["id"]
        for d in devices.json()["data"]
        if d.get("platform") == "linux"
    )
    rdp_blocked = client.post(
        f"/api/v1/devices/{lin_id}/commands",
        headers=auth,
        json={"type": "rdp_reset"},
    )
    assert rdp_blocked.status_code == 400, rdp_blocked.text
    assert rdp_blocked.json()["error"]["code"] == "COMMAND_NOT_ALLOWED"

    shutdown_blocked = client.post(
        f"/api/v1/devices/{device_id}/commands",
        headers=auth,
        json={"type": "shutdown"},
    )
    assert shutdown_blocked.status_code == 400, shutdown_blocked.text
    assert shutdown_blocked.json()["error"]["code"] == "COMMAND_NOT_ALLOWED"
    print("device action policy ok")

    # Admin email change (OTP to new address) + force re-sign-in
    from app.services import email_change_pending

    otp_store.clear_all()
    email_change_pending.clear_all()

    viewer_login = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@wiot.app", "password": "Viewer@Changed1"},
    )
    assert viewer_login.status_code == 200, viewer_login.text
    vauth = {
        "Authorization": f"Bearer {viewer_login.json()['data']['token']}"
    }
    viewer_forbid = client.post(
        "/api/v1/auth/change-email/request",
        headers=vauth,
        json={"newEmail": "not-allowed@wiot.app"},
    )
    assert viewer_forbid.status_code == 403, viewer_forbid.text
    print("viewer email-change forbidden ok")

    email_req = client.post(
        "/api/v1/auth/change-email/request",
        headers=auth,
        json={"newEmail": "admin.new@wiot.app"},
    )
    assert email_req.status_code == 200 and email_req.json()["ok"] is True, email_req.text
    assert email_req.json()["data"]["dryRun"] is True
    email_code = otp_store.peek_dry_run_code(
        "admin.new@wiot.app", purpose="email_change"
    )
    assert email_code and len(email_code) == 6
    email_verify = client.post(
        "/api/v1/auth/change-email/verify",
        headers=auth,
        json={"newEmail": "admin.new@wiot.app", "code": email_code},
    )
    assert email_verify.status_code == 200, email_verify.text
    assert email_verify.json()["data"]["email"] == "admin.new@wiot.app"
    assert email_verify.json()["data"]["loggedOut"] is True

    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@wiot.app", "password": "Admin@1233"},
    )
    assert old_login.status_code == 401, old_login.text
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin.new@wiot.app", "password": "Admin@1233"},
    )
    assert new_login.status_code == 200, new_login.text
    assert new_login.json()["data"]["user"]["email"] == "admin.new@wiot.app"
    print("admin email-change + re-login ok")

    print("ALL OFFLINE SMOKE CHECKS PASSED")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print("OFFLINE SMOKE FAILED:", exc, file=sys.stderr)
        raise SystemExit(1) from exc
