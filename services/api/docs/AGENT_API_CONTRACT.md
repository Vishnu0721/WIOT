# Agent API + Atlas telemetry contract

For the teammate building the OS agent. Portal JWT is **not** used by agents.

## Architecture (Phase 2 — dual backend)

```text
OS agent ──HTTP──► osagent backend ──write──► MongoDB Atlas
                                              (telemetry, devices, …)
Portal web ──JWT──► services/api ──read──────► same Atlas
                         │
                         └── Commands ──POST──► agent webhook_url/command
```

| Path | Role |
|------|------|
| **osagent backend** | Live agent ingest + device register (`webhook_url`) |
| **`services/api` (this repo, `main`)** | Portal auth, fleet reads, alerts/CEP, command delivery, `portal_commands` |
| **`POST /api/v1/telemetry/batch`** | Demo / smoke ingest into **memory only** — not the Atlas write path agents use in production |

Shared truth for the fleet UI is **Atlas**, not a single HTTP ingest API.

## Auth (HTTP ingest to portal API — demo path only)

All **portal** agent write endpoints require:

```http
X-API-Key: wiot-agent-dev-key
```

(Configurable via `WIOT_AGENT_API_KEY`.)

Production OS agents authenticate to the **osagent** backend (device token), not this header.

## Ingest telemetry (portal API — demo / smoke)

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
- This path does **not** write Atlas. Live fleet rows come from documents the OS agent (via osagent backend) already stored in `telemetry`.

## Atlas documents the portal reads (required naming — D)

The portal fleet view reads MongoDB collection `telemetry` (DB `wiot` by default).

### Required on every upload

| Field | Required | Purpose |
|-------|----------|---------|
| **`device_name`** | **YES** | Stable **human** name (PC hostname). Portal list key + display name. |
| `timestamp` | YES | Sample time (BSON Date preferred; ISO-8601 string accepted) |
| `device_id` | Recommended | Stable technical id (`WIOT-<uuid>`). Keep forever per install. |

**Do not** send only `device_id`. Without `device_name`, the portal shows **Unnamed device** and treats each UUID as a separate row.

**Teammate action (Phase 2.2):** OS agent collector should always set `device_name` to the machine hostname (same value as `hostname` is fine).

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

### Delivery model (pull — recommended)

```text
Portal POST /api/v1/devices/{id}/commands  →  portal_commands (status=queued)
Agent  GET  /api/v1/agent/commands/pending?deviceId=…  (X-API-Key)
Agent  POST /api/v1/agent/commands/{commandId}/claim?deviceId=…  → status=sent
Agent  executes, then
Agent  POST /api/v1/agent/commands/{commandId}/ack?deviceId=…  → acked|failed
Portal GET  /api/v1/devices/{id}/commands  (poll UI every few seconds)
```

Status mapping for the portal UI:

| Stored status | UI label |
|---------------|----------|
| `queued` | Pending |
| `sent` | Dispatched |
| `acked` | Completed |
| `failed` | Failed |

Set `WIOT_COMMAND_DELIVERY_MODE=queue` (default). The portal does **not** contact the agent PC. Optional best-effort webhook push may upgrade `queued` → `sent` if `webhook_url` is reachable; unreachable webhook no longer fails the admin POST.

ACK body:

```json
{ "success": true, "message": "Restart executed successfully" }
```

### Portal admin routes (unchanged paths)

`POST /api/v1/devices/{deviceId}/commands`

Portal maps all agent allow-list commands:

| Portal `type` | Agent `command` | UI surface |
|---------------|-----------------|------------|
| `restart` | `restart` | Webhook page |
| `shutdown` | `shutdown` | Webhook page |
| `ota` | `ota_update` | Webhook page |
| `rdp_reset` | `rdp_reset` | Webhook page (Windows) |
| `execute_shell` | `execute_shell` | Webhook → Advanced |
| `start_process` | `start_process` | Webhook → Advanced |
| `free_cpu` | `free_cpu` | Webhook → Advanced |
| `stop_process` | `stop_process` | Device detail → Running apps |
| `suspend_process` | `suspend_process` | Device detail → Running apps |
| `resume_process` | `resume_process` | Device detail → Running apps |
| `set_process_priority` | `set_process_priority` | Device detail → Running apps |

### Restart

```json
{ "type": "restart" }
```

Delivered as `{ "command": "restart", "device_id": "<WIOT-…>", "command_id": "<portal-cmd-id>" }`.

The agent should treat `command_id` as optional and **ignore a duplicate id**.

Delivery waits up to `WIOT_AGENT_WEBHOOK_TIMEOUT_SECONDS` (default **20s**): connect failures are retried inside that window; after the POST may have reached the agent (read timeout), the portal does **not** re-send.

`webhook_url` in Mongo should be the listener **base** (`http://127.0.0.1:5000`) **or** already include `/command`. The portal posts to `/command` once — it will not produce `/command/command`.

### Shutdown

```json
{ "type": "shutdown" }
```

Delivered as `{ "command": "shutdown", "device_id": "<WIOT-…>", "command_id": "<portal-cmd-id>" }`.

### OTA update

```json
{
  "type": "ota",
  "otaVersion": "1.2.3",
  "otaUrl": "https://updates.example.com/pkg.zip",
  "otaSha256": "<64-char-hex>"
}
```

Delivered as agent `ota_update` with `version` / `url` / `sha256` and optional `command_id`.

Requirements:

1. HTTPS package URL
2. Version shape `x.y.z`
3. 64-char hex sha256
4. Package host must be in the **agent** `ALLOWED_OTA_HOSTS` set
5. Optional portal pre-check: `WIOT_OTA_ALLOWED_HOSTS` (comma-separated); if set, host must match before delivery

Agent OTA remains **stage-only** (does not auto-install) per osagent guardrails.

### RDP reset (Windows)

```json
{ "type": "rdp_reset" }
```

Delivered as `{ "command": "rdp_reset", "device_id": "<WIOT-…>", "command_id": "<portal-cmd-id>" }`.

**Teammate action required:** add `rdp_reset` to the OS agent `ALLOWED_COMMANDS` / validators and implement a safe Windows RDP listener reset. Until then the agent returns 403 and the portal shows that rejection.

### Process stop / suspend / resume

From device detail Running apps (admin):

```json
{
  "type": "stop_process",
  "processPid": 4212,
  "processName": "chrome.exe",
  "processForce": false
}
```

```json
{ "type": "suspend_process", "processPid": 4212, "processName": "chrome.exe" }
```

```json
{ "type": "resume_process", "processPid": 4212, "processName": "chrome.exe" }
```

Delivered with agent fields `pid` and/or `name`, plus `force` for `stop_process` only. At least one of pid/name is required.

### Set process priority

```json
{
  "type": "set_process_priority",
  "processPid": 4212,
  "processName": "chrome.exe",
  "processPriority": "low"
}
```

`processPriority`: `idle` | `low` | `normal` | `high`.

### Execute shell (advanced)

```json
{
  "type": "execute_shell",
  "shellTarget": "disk-usage",
  "shellArgs": ""
}
```

Target must be in the agent allow-list.

### Start process (advanced)

```json
{
  "type": "start_process",
  "processExecutable": "C:\\Tools\\diag.exe",
  "processArgs": ""
}
```

### Free CPU (advanced)

```json
{
  "type": "free_cpu",
  "freeCpuThreshold": 90,
  "freeCpuLimit": 3,
  "freeCpuAction": "suspend"
}
```

`freeCpuAction`: `suspend` | `stop` | `kill`.

### Live delivery requirements

1. `MONGODB_URI` configured on the portal API
2. Device row in Mongo `devices` collection with `device_id` + `webhook_url` (from OS agent register)
3. Optional shared secret: portal `WIOT_WEBHOOK_AUTH_TOKEN` / `WEBHOOK_AUTH_TOKEN` must match the agent `WEBHOOK_AUTH_TOKEN` (`X-Auth-Token` header)
4. Agent webhook listener running and reachable from the API host

On success the command status becomes `sent`. On unreachable agent / missing registry / agent rejection: `failed` and HTTP 502.

Memory mode (no Mongo): command stays `queued` locally only.

### Phase 0 verify (before blaming the UI)

1. `GET /api/v1/diagnostics/fleet` (admin JWT) — notes should show registry rows with `webhook_url`.
2. From the **API host**, `POST` to the resolved command URL must be reachable.
   - Registry `webhook_url` of `http://127.0.0.1:5000` → `POST http://127.0.0.1:5000/command`
   - Registry `webhook_url` of `http://127.0.0.1:5000/command` → same URL (not doubled)
   - `localhost` only works when the portal API runs on that same PC.
3. Align tokens: agent `WEBHOOK_AUTH_TOKEN` ↔ portal `WIOT_WEBHOOK_AUTH_TOKEN` (see `services/api/.env.example`).
4. Agents should send stable **`device_name`** on every telemetry upload (see Required naming above).

## Storage note

- With Mongo configured, portal users live in **`portal_users`** (demo admin/viewer seeded once when empty; never overwrite existing rows).
- Without Mongo, JWT auth/users remain the in-memory demo seed for local smoke.
- Keep `WIOT_SECRET_KEY` the same on API and realtime services.
- Fleet inventory/alerts read MongoDB Atlas when `MONGODB_URI` / `WIOT_MONGODB_URI` is set.
- Device webhook targets are read from the Mongo `devices` collection (same registry the OS agent backend writes on register).
- `POST /api/v1/telemetry/batch` still uses in-memory storage in this API unless a later phase wires it to Atlas.
- Portal command history is stored in Mongo collection **`portal_commands`** (Option A — not the osagent `commands` collection). Memory mode still keeps commands in-process only.
