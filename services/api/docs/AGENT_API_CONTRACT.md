# Agent API + Atlas telemetry contract

For the teammate building the OS agent. Portal JWT is **not** used by agents.

## Auth (HTTP ingest to portal API)

All agent write endpoints require:

```http
X-API-Key: wiot-agent-dev-key
```

(Configurable via `WIOT_AGENT_API_KEY`.)

## Ingest telemetry (portal API)

`POST /api/v1/telemetry/batch`

```json
{
  "deviceId": "dev-win-01",
  "hostname": "WIN-OPS-01",
  "platform": "windows",
  "status": "online",
  "vitals": {
    "cpuPercent": 42,
    "memoryPercent": 61,
    "threadCount": 1800,
    "networkLatencyMs": 30,
    "runningAppCount": 20,
    "rdpSessionCount": 1
  },
  "readings": [
    { "kind": "cpu", "value": 42, "unit": "%" },
    { "kind": "memory", "value": 61, "unit": "%" }
  ],
  "runningApps": [
    { "name": "chrome.exe", "pid": 4212, "cpuPercent": 12.4, "memoryMb": 820 }
  ],
  "batchId": "optional-idempotency-key"
}
```

- New device: `hostname`, `platform`, and `vitals` are required.
- `batchId` makes retries safe (duplicate batches are ignored).

## Atlas documents the portal reads (required naming — D)

The portal fleet view reads MongoDB collection `telemetry` (DB `wiot` by default).

### Required on every upload

| Field | Required | Purpose |
|-------|----------|---------|
| **`device_name`** | **YES** | Stable **human** name (PC hostname). Portal list key + display name. |
| `timestamp` | YES | Sample time (BSON Date preferred; ISO-8601 string accepted) |
| `device_id` | Recommended | Stable technical id (`WIOT-<uuid>`). Keep forever per install. |

**Do not** send only `device_id`. Without `device_name`, the portal shows **Unnamed device** and treats each UUID as a separate row.

Example (recommended):

```json
{
  "device_name": "TEAMMATE-LAPTOP",
  "device_id": "WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55",
  "hostname": "TEAMMATE-LAPTOP",
  "timestamp": "2026-08-10T15:05:37.456165+00:00",
  "cpu_percent": 22.5,
  "memory": { "percent": 61.0, "total": 16000000000, "used": 9760000000, "available": 6240000000 },
  "total_threads": 2100,
  "network_latency_ms": 28.4,
  "running_applications_count": 40,
  "running_applications": []
}
```

Identity resolution order for inventory grouping:

1. `device_name` (preferred — **set this**)
2. else `device_id`
3. else `hostname`

### Metric field aliases (dual-schema)

| Concept | Portal-style field | OS-agent-style field |
|---------|--------------------|----------------------|
| CPU % | `cpu_utilization` | `cpu_percent` |
| Memory % | `memory_utilization` (number or `{percent}`) | `memory.percent` |
| Threads | `running_threads` | `total_threads` |
| Network ms | `network_response_time` | `network_latency_ms` |
| Apps | `running_applications` `{count,apps}` | list + `running_applications_count` |
| RDP | `remote_desktop_connections.count` | `rdp_sessions` (number; `"Unavailable"` → null) |

Verify with:

```bash
python scripts/diagnose_fleet.py
```

or `GET /api/v1/diagnostics/fleet` (admin JWT). Check `osagentStyleDocCount` — should trend toward 0 once agents always send `device_name`.

## Commands (Phase 1 stub)

Portal/admin can queue:

`POST /api/v1/devices/{deviceId}/commands`

```json
{ "type": "restart" }
```

Types: `restart` | `ota` | `rdp_reset` (Windows only).

Status is stored as `queued`. **Signed webhook delivery to the agent is not implemented yet.**

## Storage note

- Portal JWT auth/users remain in-memory for local demo.
- Fleet inventory/alerts read MongoDB Atlas when `MONGODB_URI` / `WIOT_MONGODB_URI` is set.
- `POST /api/v1/telemetry/batch` still uses in-memory storage in this API unless a later phase wires it to Atlas.
