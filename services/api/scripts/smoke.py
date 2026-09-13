import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"


def req(method: str, path: str, data=None, headers=None):
    body = None if data is None else json.dumps(data).encode()
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    request = urllib.request.Request(BASE + path, data=body, headers=h, method=method)
    try:
        with urllib.request.urlopen(request) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def main() -> None:
    status, health = req("GET", "/health")
    assert status == 200 and health["ok"] is True, health
    print("health ok")

    status, bad = req(
        "POST",
        "/api/v1/auth/login",
        {"email": "nope@wiot.app", "password": "x"},
    )
    assert status == 401 and bad["ok"] is False, bad
    print("bad login ok")

    status, login = req(
        "POST",
        "/api/v1/auth/login",
        {"email": "admin@wiot.app", "password": "Admin@1233"},
    )
    assert status == 200 and login["ok"] is True, login
    token = login["data"]["token"]
    print("admin login ok")

    auth = {"Authorization": f"Bearer {token}"}
    status, devices = req("GET", "/api/v1/devices", headers=auth)
    if status == 503:
        raise AssertionError(
            "Devices unavailable (Mongo configured but unreachable). "
            "Allowlist your public IP in Atlas Network Access, or clear "
            "MONGODB_URI / WIOT_MONGODB_URI for memory-mode smoke. "
            f"Detail: {devices}"
        )
    assert status == 200 and len(devices["data"]) >= 1, devices
    print("devices ok", len(devices["data"]))

    # Prefer the freshest device so metrics?hours=… is meaningful on stale fleets.
    device = max(
        devices["data"],
        key=lambda d: d.get("lastSeenAt") or "",
    )
    device_id = device["id"]
    # Cover lastSeen age with a little headroom (API max 168h).
    try:
        from datetime import datetime, timezone

        last_seen = datetime.fromisoformat(
            str(device["lastSeenAt"]).replace("Z", "+00:00")
        )
        age_hours = max(
            1,
            int((datetime.now(timezone.utc) - last_seen).total_seconds() // 3600) + 2,
        )
    except (TypeError, ValueError):
        age_hours = 48
    metrics_hours = min(168, max(1, age_hours))

    status, detail = req("GET", f"/api/v1/devices/{device_id}", headers=auth)
    assert status == 200, detail
    status, metrics = req(
        "GET",
        f"/api/v1/devices/{device_id}/metrics?hours={metrics_hours}",
        headers=auth,
    )
    assert status == 200 and len(metrics["data"]) > 0, metrics
    status, apps = req("GET", f"/api/v1/devices/{device_id}/apps", headers=auth)
    assert status == 200, apps
    print("device detail/metrics/apps ok", device_id, f"hours={metrics_hours}")

    status, alerts = req("GET", "/api/v1/alerts", headers=auth)
    assert status == 200, alerts
    open_alerts = [a for a in alerts["data"] if not a["acknowledged"]]
    if open_alerts:
        status, acked = req(
            "POST",
            f"/api/v1/alerts/{open_alerts[0]['id']}/acknowledge",
            headers=auth,
        )
        assert status == 200 and acked["data"]["acknowledged"] is True, acked
        print("ack alert ok")
    else:
        print("ack alert skipped (no open alerts)")

    status, users = req("GET", "/api/v1/users", headers=auth)
    assert status == 200 and len(users["data"]) == 2, users
    print("users ok")

    status, cmd = req(
        "POST",
        f"/api/v1/devices/{device_id}/commands",
        {"type": "restart"},
        headers=auth,
    )
    assert status == 200 and cmd["data"]["status"] == "queued", cmd
    print("command queue ok")

    status, deleted = req(
        "DELETE",
        f"/api/v1/devices/{device_id}/commands/{cmd['data']['id']}",
        headers=auth,
    )
    assert status == 200 and deleted["data"]["commandId"] == cmd["data"]["id"], deleted
    print("command delete ok")

    status, tel = req(
        "POST",
        "/api/v1/telemetry/batch",
        {
            "deviceId": "dev-win-01",
            "status": "online",
            "vitals": {
                "cpuPercent": 40,
                "memoryPercent": 55,
                "threadCount": 1000,
                "networkLatencyMs": 22,
                "runningAppCount": 10,
                "rdpSessionCount": 0,
            },
            "readings": [{"kind": "cpu", "value": 40, "unit": "%"}],
            "batchId": "smoke-batch-1",
        },
        headers={"X-API-Key": "wiot-agent-dev-key"},
    )
    assert status == 200 and tel["data"]["accepted"] is True, tel

    status, tel2 = req(
        "POST",
        "/api/v1/telemetry/batch",
        {
            "deviceId": "dev-win-01",
            "readings": [{"kind": "cpu", "value": 41, "unit": "%"}],
            "batchId": "smoke-batch-1",
        },
        headers={"X-API-Key": "wiot-agent-dev-key"},
    )
    assert status == 200 and tel2["data"]["duplicate"] is True, tel2
    print("telemetry ingest + idempotency ok")

    status, viewer_login = req(
        "POST",
        "/api/v1/auth/login",
        {"email": "viewer@wiot.app", "password": "Viewer@123"},
    )
    assert status == 200, viewer_login
    vtoken = viewer_login["data"]["token"]
    status, forbidden = req(
        "GET",
        "/api/v1/users",
        headers={"Authorization": f"Bearer {vtoken}"},
    )
    assert status == 403, forbidden
    print("viewer forbidden on users ok")

    # Phase P3 — CEP rules (admin); 503 if Mongo URI missing/unreachable
    status, cep = req("GET", "/api/v1/cep/rules", headers=auth)
    if status == 200:
        assert isinstance(cep["data"], list) and len(cep["data"]) >= 1, cep
        rule = cep["data"][0]
        status, patched = req(
            "PATCH",
            f"/api/v1/cep/rules/{rule['id']}",
            {"threshold": rule["threshold"]},
            headers=auth,
        )
        assert status == 200, patched
        status, created = req(
            "POST",
            "/api/v1/cep/rules",
            {
                "name": "smoke-temp-delete",
                "metric": "cpu_percent",
                "operator": "gte",
                "threshold": 99.5,
                "severity": "info",
                "enabled": False,
                "consecutiveEvals": 1,
            },
            headers=auth,
        )
        assert status == 200 and created["data"]["id"], created
        temp_id = created["data"]["id"]
        status, deleted = req(
            "DELETE",
            f"/api/v1/cep/rules/{temp_id}",
            headers=auth,
        )
        assert status == 200 and deleted["data"]["deleted"] is True, deleted
        status, missing = req(
            "DELETE",
            f"/api/v1/cep/rules/{temp_id}",
            headers=auth,
        )
        assert status == 404, missing
        status, viewer_cep = req(
            "GET",
            "/api/v1/cep/rules",
            headers={"Authorization": f"Bearer {vtoken}"},
        )
        assert status == 403, viewer_cep
        print("cep rules ok", len(cep["data"]))
    elif status == 503:
        print("cep rules skipped (Mongo unavailable):", cep.get("error", {}).get("message", cep))
    else:
        raise AssertionError(f"unexpected CEP status {status}: {cep}")

    # Phase P4 — assistant
    status, help_msg = req(
        "POST",
        "/api/v1/assistant/chat",
        {"message": "help"},
        headers=auth,
    )
    assert status == 200 and help_msg["data"]["intent"] == "help", help_msg

    status, offline = req(
        "POST",
        "/api/v1/assistant/chat",
        {"message": "which devices are offline?"},
        headers=auth,
    )
    if status == 200:
        assert offline["data"]["intent"] == "offline_devices", offline
        print("assistant ok")
    elif status == 503:
        print("assistant data query skipped (Mongo unavailable):", offline)
    else:
        raise AssertionError(f"unexpected assistant status {status}: {offline}")

    print("ALL PHASE SMOKE CHECKS PASSED")

if __name__ == "__main__":
    main()
