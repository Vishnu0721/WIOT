# Agent API contract (Phase 1)

For the teammate building the OS agent. Portal JWT is **not** used by agents.

## Auth

All agent write endpoints require:

```http
X-API-Key: wiot-agent-dev-key
```

(Configurable via `WIOT_AGENT_API_KEY`.)

## Ingest telemetry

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

## Commands (Phase 1 stub)

Portal/admin can queue:

`POST /api/v1/devices/{deviceId}/commands`

```json
{ "type": "restart" }
```

Types: `restart` | `ota` | `rdp_reset` (Windows only).

Status is stored as `queued`. **Signed webhook delivery to the agent is not implemented yet** — agent pull/push arrives with later phases.

## Storage note

Phase 1 uses **in-memory** storage (resets on API restart). MongoDB persistence is Phase 2.
