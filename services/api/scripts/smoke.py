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
        {"email": "admin@wiot.app", "password": "wiot-demo"},
    )
    assert status == 200 and login["ok"] is True, login
    token = login["data"]["token"]
    print("admin login ok")

    auth = {"Authorization": f"Bearer {token}"}
    status, devices = req("GET", "/api/v1/devices", headers=auth)
    assert status == 200 and len(devices["data"]) >= 4, devices
    print("devices ok", len(devices["data"]))

    device_id = devices["data"][0]["id"]
    status, detail = req("GET", f"/api/v1/devices/{device_id}", headers=auth)
    assert status == 200, detail
    status, metrics = req(
        "GET",
        f"/api/v1/devices/{device_id}/metrics?hours=1",
        headers=auth,
    )
    assert status == 200 and len(metrics["data"]) > 0, metrics
    status, apps = req("GET", f"/api/v1/devices/{device_id}/apps", headers=auth)
    assert status == 200, apps
    print("device detail/metrics/apps ok")

    status, alerts = req("GET", "/api/v1/alerts", headers=auth)
    assert status == 200, alerts
    open_alert = next(a for a in alerts["data"] if not a["acknowledged"])
    status, acked = req(
        "POST",
        f"/api/v1/alerts/{open_alert['id']}/acknowledge",
        headers=auth,
    )
    assert status == 200 and acked["data"]["acknowledged"] is True, acked
    print("ack alert ok")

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
        {"email": "viewer@wiot.app", "password": "wiot-demo"},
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
    print("ALL PHASE 1 SMOKE CHECKS PASSED")


if __name__ == "__main__":
    main()
