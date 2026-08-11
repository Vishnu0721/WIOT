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

## Commands

Portal/admin:

`POST /api/v1/devices/{deviceId}/commands`

```json
{ "type": "restart" }
```

| Portal `type` | Delivered to agent? | Notes |
|---------------|---------------------|-------|
| `restart` | **Yes** | POSTs to the agent `webhook_url` → `/command` with `{ "command": "restart", "device_id": "<WIOT-…>" }` |
| `ota` | No | Agent needs `ota_update` + version/url/sha256; portal does not collect these yet |
| `rdp_reset` | No | Not in the OS agent allow-list |

### Live delivery requirements

1. `MONGODB_URI` configured on the portal API
2. Device row in Mongo `devices` collection with `device_id` + `webhook_url` (from OS agent register)
3. Optional shared secret: portal `WIOT_WEBHOOK_AUTH_TOKEN` / `WEBHOOK_AUTH_TOKEN` must match the agent `WEBHOOK_AUTH_TOKEN` (`X-Auth-Token` header)
4. Agent webhook listener running and reachable from the API host

On success the command status becomes `sent`. On unreachable agent / missing registry / agent rejection: `failed` and HTTP 502.

Memory mode (no Mongo): command stays `queued` locally only.

## Storage note

- Portal JWT auth/users remain in-memory for local demo.
- Fleet inventory/alerts read MongoDB Atlas when `MONGODB_URI` / `WIOT_MONGODB_URI` is set.
- Device webhook targets are read from the Mongo `devices` collection (same registry the OS agent backend writes on register).
- `POST /api/v1/telemetry/batch` still uses in-memory storage in this API unless a later phase wires it to Atlas.
