# wIoT OS Agent

A lightweight Windows/Linux desktop agent that collects system telemetry,
stores it locally in SQLite, and ships it to a FastAPI backend which owns all
MongoDB Atlas access. It also hosts a guarded webhook so the platform can run
approved commands on the device.

**End-user experience: run the executable. That is the whole procedure.**

```
User receives wIoT Agent.exe (+ .env from the operator)
        ↓
Opens it
        ↓
Agent generates its device ID, enrolls, receives its own token,
stores it with DPAPI, creates its local database, and starts collecting
        ↓
Closes the window → agent keeps running in the system tray
```

No Python, no pip, no SQLite install, no MongoDB, no manually generated
token, and no button to press — collection starts on launch (`auto_start`,
on by default). Start/Stop remain in the window and the tray for when
someone wants manual control.

## Architecture

```
                              telemetry  (agent ─► backend, HTTPS)
   PC 1 ──┐                 ┌─────────────────────────────────────┐
   PC 2 ──┤                 │                                     ▼
   PC 3 ──┼──►  FastAPI  ──►│  MongoDB Atlas    wiot.telemetry
   PC N ──┘     (owns all   │                   wiot.devices
                 DB creds)  │                   wiot.portal_commands
                            └─────────────────────────────────────┘
                              commands  (backend ─► agent, WebSocket)
```

The agent **never** connects to MongoDB. It has no database driver in its
dependency closure and no connection string in its source, its `.env`, or the
packaged `.exe` — all verified by tests.

Telemetry flows up; commands flow down. Both directions use connections the
**agent** opens, because a device behind NAT or a corporate firewall has no
address the backend could dial.

### Command flow

```
Unified Web Platform
   │  insert { id, deviceId, type, status: "pending", requestedBy, createdAt, note }
   ▼
wiot.portal_commands
   │  change stream (or 1s polling fallback)
   ▼
FastAPI command watcher
   │  atomic claim: pending ─► dispatching     (one dispatcher wins; no duplicates)
   ▼
ws_manager  ──► the device's open WebSocket ──► Agent
                                                  │
                                       command_handler.handle_command()
                                                  │
                                        guardrails.validate()
                                                  │
                                        execute_normalized()
                                                  │
   wiot.portal_commands  ◄── status: completed | failed, result ◄──┘
```

If the device is offline the command simply stays `pending`; it is delivered
when that agent reconnects. Nothing is lost and nothing is marked failed
merely because a laptop was shut.

### Agent internals

```
wIoT Agent
   │
   ├── Device Identity        WIOT-<uuid4>, generated once, never hostname/IP/MAC
   │
   ├── DPAPI Token            per-device token, OS keystore, never displayed
   │
   ├── SQLite (wiot.db)
   │      ├── telemetry       local source of truth until acknowledged
   │      ├── activity_logs   local history, no secrets
   │      └── agent_state     should_auto_resume, last started/stopped — no secrets
   │
   ├── Collector              metrics + per-process CPU/memory
   │
   ├── Webhook                guarded remote commands, inbound on the LAN
   │
   └── Command Channel        persistent outbound WebSocket, works anywhere
          │                   (auto-reconnect, exponential backoff)
          │
          ├──────────────► command_handler ──► guardrails ──► execute
          ▼
      FastAPI  ──►  MongoDB Atlas
```

The webhook and the command channel are two transports into **one** handler.
Whichever a command arrives on, it passes the same device-targeting check,
the same guardrails allowlist and the same executor — there is deliberately
no second execution path.

**SQLite is local storage; MongoDB Atlas is central storage.** A sample is
written to SQLite *before* any upload is attempted, and marked `uploaded = 1`
only after the backend confirms ingestion.

### Per-machine files

```
%LOCALAPPDATA%\wIoT\
├── device_id            WIOT-<uuid4>
├── device_token.bin     DPAPI-encrypted device token
└── wiot.db              telemetry + activity logs + agent_state
```

On Linux these live in `~/.local/share/wIoT/`.

## Folder Structure

```
WIOT_os_agent/
├── agent/
│   ├── main.py               entry point, single-instance guard, tray
│   ├── gui.py                PySide6 light-theme UI (presentation only)
│   ├── runtime.py            background agent, independent of the window
│   ├── enrollment.py         first-run enrollment client
│   ├── local_db.py           SQLite storage (stdlib sqlite3)
│   ├── collector.py          collection loop + upload worker
│   ├── telemetry_client.py   httpx client for the backend API
│   ├── device_identity.py    persistent WIOT-<uuid4>
│   ├── secure_store.py       DPAPI-encrypted token storage
│   ├── process_monitor.py    per-process CPU/memory sampling
│   ├── metrics.py            psutil / ping3 collectors
│   ├── metric_catalog.py     which metrics exist on this platform
│   ├── webhook.py            local FastAPI command listener + executor
│   ├── command_channel.py    persistent outbound WebSocket to the backend
│   ├── command_handler.py    the one path every command takes
│   ├── guardrails.py         command allowlist and validation
│   ├── autostart.py          start at logon (task / Run key / .desktop)
│   ├── config.py             config.json + .env (no DB credentials)
│   ├── logger.py             activity log -> file + SQLite + UI
│   ├── single_instance.py    one agent per machine
│   ├── icons.py              inline SVG assets
│   └── .env                  WIOT_SERVER_URL
│
├── backend/
│   ├── main.py               FastAPI app + /api/health + lifespan
│   ├── database.py           the ONLY MongoDB connection
│   ├── command_watcher.py    continuous watch over wiot.portal_commands
│   ├── ws_manager.py         live agent connections + result routing
│   ├── models.py             pydantic request/response models
│   ├── auth.py               per-device token auth + admin auth
│   ├── routes/               devices.py, telemetry.py, commands.py, agent_ws.py
│   ├── services/             telemetry_service.py
│   └── .env                  MONGODB_URI, ADMIN_TOKEN
│
├── requirements.txt
└── .gitignore
```

## Installation

### Backend (operator)

```bash
pip install -r requirements.txt
```

`backend/.env`:

```env
MONGODB_URI=mongodb+srv://<user>:<password>@<cluster-host>/
DATABASE_NAME=wiot
ADMIN_TOKEN=<generate one>
```

Generate the admin token with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Run it:

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

### Agent (from source)

```bash
python agent/main.py
```

## First-Run Setup

For the end user:

1. Download `wIoT Agent.exe`
2. Open the application
3. Click **Start** (or let it start itself — `auto_start` is on by default)

Everything after that is automatic:

4. The agent generates a device identity if it has none.
5. It enrolls itself with the FastAPI server.
6. The server issues a token unique to that device.
7. The token is stored securely using DPAPI.
8. Local SQLite storage is initialised.
9. Telemetry begins.

```
Open wIoT Agent.exe
        ↓
Device ID exists?  ── no ──▶ generate WIOT-<uuid4>, save to %LOCALAPPDATA%\wIoT
        ↓
SQLite database created automatically
        ↓
Token in keystore?  ── yes ──▶ start collecting
        │ no
        ▼
POST /api/devices/enroll   (device_id + hostname/platform/version)
        ↓
backend issues a unique token, stores only its SHA-256 hash
        ↓
token returned once ──▶ Windows DPAPI
        ↓
Agent starts: collect ▶ SQLite ▶ upload ▶ FastAPI ▶ MongoDB Atlas
```

There is no enrollment code, no token to generate and nothing for the
operator to hand out. The only thing the `.env` beside the EXE needs is the
server URL.

## Multi-Device Deployment

Every installation generates its own identity, so the same EXE can be copied
to any number of machines:

```
PC 1 → WIOT-A… → Token A → its own wiot.db ─┐
PC 2 → WIOT-B… → Token B → its own wiot.db ─┼─► FastAPI → MongoDB Atlas
PC 3 → WIOT-C… → Token C → its own wiot.db ─┘
```

A device's token authorises only that device: the authenticated identity must
match the `device_id` in the request body, so one machine cannot write
telemetry as another.

## EXE Creation

```bash
pyinstaller --noconfirm --windowed --clean --name "wIoT Agent" --paths agent --collect-submodules uvicorn --collect-submodules websockets --hidden-import PySide6.QtNetwork agent/main.py
```

- `--collect-submodules uvicorn` — uvicorn imports its loop/protocol backends
  dynamically, which PyInstaller cannot see.
- `--collect-submodules websockets` — same problem for the command channel's
  client; without it the agent packages cleanly and then never connects.
- `--hidden-import PySide6.QtNetwork` — used by the single-instance guard.

Ship the executable with a `.env` beside it:

```
wIoT Agent/
├── wIoT Agent.exe
├── .env                 WIOT_SERVER_URL
└── _internal/
```

SQLite comes from Python's standard library and is bundled automatically; the
database is created at runtime under `%LOCALAPPDATA%\wIoT\`, never beside the
EXE, so an install under Program Files still works. `config.json` and
`agent.log` sit beside the EXE when that directory is writable and fall back
to `%LOCALAPPDATA%\wIoT\` when it is not.

## Environment Variables

**agent/.env** — no database credentials, no device token:

| Variable | Purpose |
|---|---|
| `WIOT_SERVER_URL` | backend base URL |
| `WEBHOOK_AUTH_TOKEN` | optional shared secret for the local webhook |
| `PING_TARGET_HOST` | host used for the network-latency metric |

**backend/.env** — the only place database credentials exist:

| Variable | Purpose |
|---|---|
| `MONGODB_URI` | Atlas connection string |
| `DATABASE_NAME` | database name |
| `ADMIN_TOKEN` | lists devices, revokes/disables them, sends commands, reads telemetry |
| `PORTAL_COMMANDS_COLLECTION` | command queue, default `portal_commands` |
| `COMMAND_POLL_INTERVAL` | polling fallback interval in seconds, default `1.0` |
| `COMMAND_SWEEP_INTERVAL` | backstop sweep in seconds, default `15.0` |
| `COMMAND_CLAIM_TIMEOUT` | seconds before a stalled claim returns to `pending`, default `180` |
| `COMMAND_WATCH_RECONNECT_DELAY` | seconds between watch reconnects, default `5.0` |

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | none | liveness + database reachability |
| POST | `/api/devices/enroll` | none (rate limited) | issue this device its own token |
| POST | `/api/devices/register` | device | refresh own metadata |
| GET | `/api/devices` | admin | list the registry |
| POST | `/api/devices/{id}/revoke` | admin | revoke a device |
| POST | `/api/devices/{id}/disable` | admin | disable a device (temporary hold) |
| POST | `/api/devices/{id}/reactivate` | admin | restore a device |
| POST | `/api/telemetry` | device | ingest one sample |
| GET | `/api/telemetry/{id}` | admin | recent telemetry |
| POST | `/api/commands/{id}` | admin | send a command now, wait for the result |
| POST | `/api/commands` | admin | queue a command into `wiot.portal_commands` |
| GET | `/api/commands/{id}/queue` | admin | that device's command queue |
| WS | `/api/agent/ws` | device | the agent's persistent command channel |
| GET | `/api/agent/connections` | admin | which devices are reachable now |

## Telemetry Flow and Offline Storage

```
Collect metrics
      ↓
INSERT into SQLite (uploaded = 0)     ← durable before any network call
      ↓
upload pending, oldest first
      ↓
FastAPI 200 OK
      ↓
UPDATE uploaded = 1                    ← only after acknowledgement
```

If the backend is unreachable the agent keeps collecting and everything stays
`uploaded = 0`. Nothing is deleted before confirmation, and a record is never
marked uploaded on a failed request. Telemetry therefore survives an
application restart, GUI close, Windows restart, network outage, FastAPI
outage and MongoDB outage.

Retention is bounded at `MAX_LOCAL_TELEMETRY` (10,000 rows). Already-uploaded
rows are discarded first; unsent telemetry is dropped only when nothing else
can be freed, and that is logged as a warning rather than done silently.

### Schema

```sql
CREATE TABLE telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    cpu_percent REAL,
    memory_total INTEGER, memory_used INTEGER,
    memory_available INTEGER, memory_percent REAL,
    total_threads INTEGER,
    running_applications_count INTEGER,
    running_applications TEXT,        -- JSON
    network_latency_ms REAL,
    rdp_sessions TEXT,                -- JSON
    process_count INTEGER,
    top_processes TEXT,               -- JSON
    payload TEXT NOT NULL,            -- full sample, uploaded verbatim
    uploaded INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_telemetry_uploaded  ON telemetry(uploaded);
CREATE INDEX idx_telemetry_timestamp ON telemetry(timestamp);
CREATE INDEX idx_telemetry_device    ON telemetry(device_id);

CREATE TABLE activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);

-- Lifecycle state that must survive a reboot or a power cut.
-- Operational facts only; credentials live in the OS keystore.
CREATE TABLE agent_state (
    key TEXT PRIMARY KEY,             -- should_auto_resume
    value TEXT,                       -- agent_last_started_at
    updated_at TEXT NOT NULL          -- agent_last_stopped_at
);
```

`journal_mode=WAL` with `synchronous=FULL`, all statements parameterised, one
connection per thread.

## Background Operation

```
Start Agent ─▶ collection + upload worker + webhook + command channel start
Close window ─▶ hides to the system tray; the agent keeps running
Reopen (tray or relaunch) ─▶ same agent, live state
Stop Agent ─▶ every background worker, the webhook and the channel stop
Exit (tray) ─▶ confirms first if the agent is running
```

Start and Stop both run on a worker thread, not the Qt thread. Stopping means
joining the collector, webhook and channel threads, and doing that on the GUI
thread stops the window painting — which Windows renders as a greyed-out
"(Not Responding)" pane, so the agent looks like it has crashed when it is
merely busy. Both buttons are disabled and the status reads *Stopping…* until
the teardown completes.

`runtime.AgentRuntime` owns the collector, the webhook and the command
channel; the window is only a view over it. `single_instance.py` claims a
named local socket, so launching the EXE twice raises the existing window
instead of starting a second agent — one telemetry loop, one webhook and one
command channel per machine.

### Auto-resume after a reboot

The agent records whether it is *meant* to be running, in the SQLite
`agent_state` table:

| key | set to `1` by | set to `0` by |
| --- | --- | --- |
| `should_auto_resume` | Start Agent | **only** Stop Agent |

Closing the window, exiting from the tray, logging off, Windows shutting
down, a crash and a power cut all leave it untouched — none of them mean the
operator wanted telemetry off. The row is written with `synchronous=FULL` on
an autocommit connection, so it has reached the disk before Start returns and
a power cut a moment later cannot lose it.

`agent_last_started_at` and `agent_last_stopped_at` are recorded alongside
it. The table holds operational state only; the device token stays in the OS
keystore.

### Starting with Windows

Enable **Settings ▸ Start with Windows**. What gets registered depends on
whether the agent is running elevated:

| Installed as | Mechanism | Extras |
| --- | --- | --- |
| Administrator (MSI, deployment tool) | Task Scheduler task `wIoT Agent`, `ONLOGON` | 30s startup delay, restart-on-failure |
| Ordinary user (double-clicked the exe) | `HKCU\...\CurrentVersion\Run` | — |

Windows requires elevation to create a logon-triggered scheduled task, so for
a per-user install `schtasks` is refused and the Run key is what actually runs
the agent. That fallback is the expected path, not an error.

Either way the registered command is:

```
"...\wIoT Agent.exe" --background
```

`--background` means *started by the OS*: no window is shown, nothing steals
focus, and the agent goes straight to the tray. It then resumes collecting
**only** if `should_auto_resume` is true — so an operator who deliberately
stopped the agent before shutting down does not find it collecting again
after the reboot. A manual launch, with no flag, opens the window and honours
the ordinary `auto_start` preference instead.

## Process Monitoring

One process-table scan per cycle serves `running_threads`,
`running_applications` and `top_processes`. Per-process CPU is a delta
measurement, so psutil handles are kept alive between cycles and a baseline is
primed at start-up (the priming scan is discarded, not cached — otherwise the
first document would report 0% everywhere). Values are divided by the logical
CPU count so they are comparable with system CPU.

`AccessDenied`, `NoSuchProcess` and `ZombieProcess` are handled per process;
an unreadable process is skipped, never fatal.

### What reaches MongoDB

Every running application is sent **with its own metrics**, not just its
name, alongside the busiest processes and the system-wide figures:

```json
{
  "cpu_percent": 24.6,
  "memory": {"total": 16868499456, "used": 12473487360,
             "available": 4395012096, "percent": 73.9},
  "total_threads": 4274,
  "running_applications_count": 229,
  "process_count": 339,
  "running_applications": [
    {"name": "chrome.exe", "pid": 1234, "cpu_percent": 12.5,
     "memory_percent": 3.2, "memory_rss_mb": 512.4,
     "memory_vms_mb": 890.1, "threads": 18, "status": "running"}
  ],
  "top_processes": [
    {"name": "chrome.exe", "pid": 1234, "cpu_percent": 12.5, "...": "..."}
  ],
  "network_latency_ms": 28.4,
  "rdp_sessions": []
}
```

- `running_applications` — one object per user application, busiest first,
  capped by `applications_limit` (default 200, max 500).
- `top_processes` — busiest processes of any kind, capped by
  `top_processes_limit` (default 10, max 50).
- `running_applications_count` is the true total even when the list is
  truncated; `process_count` includes OS infrastructure.

Executable paths, usernames and command lines are deliberately **not**
uploaded — they identify people and add nothing to capacity monitoring.

Agents that sent `running_applications` as a list of names are still
accepted, so a mixed fleet keeps working.

### Storage cost — read before lowering the interval

A full sample with 200 applications measures **~35 KB**. Per device:

| Interval | Per device per day |
|---|---|
| 5 s | ~585 MB |
| 30 s | ~98 MB |
| 60 s (default) | ~49 MB |

An Atlas free tier is 512 MB **total**, so a 5-second interval fills it in
under a day with one device. New installs default to 60 s; existing installs
keep whatever is already in `config.json`. Lower `applications_limit` for
detail on fewer applications, or raise the interval — both live in
`config.json`.

## Unattended Operation

The deployed agent needs no interaction:

| Setting | Default | Effect |
|---|---|---|
| `auto_start` | `true` | Begins collecting as soon as the app opens |
| `start_with_os` | `false` | Relaunches the agent when the user signs in |

`start_with_os` is off by default because it writes a per-user login entry
(`HKCU\…\CurrentVersion\Run` on Windows, `~/.config/autostart/` on Linux) —
persistence should be a deliberate choice, not a side effect of opening the
app once. Turn it on from the tray menu → **Settings**, or set it in
`config.json`. It applies to the packaged executable only; a source checkout
has no stable path worth registering.

## Webhook — Remote Commands

The agent hosts a local listener (default `http://localhost:5000`) that
accepts one command per request:

```
POST http://<agent-host>:5000/command
Content-Type: application/json
X-Auth-Token: <WEBHOOK_AUTH_TOKEN>     # only if configured in agent/.env
```

Responses are `200` with `{"success": bool, "message": "...", "device_id": "..."}`,
`403` when guardrails reject the command, `409` when the payload is addressed
to a different device, and `401` when the auth token is wrong.

Send commands either directly to the agent, or through the backend so the
platform picks the right machine:

```bash
# via the backend (admin-authenticated, routed by device ID)
curl -X POST http://localhost:8000/api/commands/WIOT-8f4c2a91-... \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"command": "stop_process", "name": "notepad.exe"}'

# straight to the agent
curl -X POST http://localhost:5000/command \
  -H "Content-Type: application/json" \
  -d '{"command": "stop_process", "pid": 1234}'
```

Add `"device_id": "WIOT-…"` to any payload to assert which machine it is
meant for; an agent refuses (409) anything addressed to another device.

### Queued commands (the platform's path)

The webhook needs the backend to be able to reach the device. For a fleet
that is generally false, so the durable path is the queue: insert a document
into `wiot.portal_commands` and the backend delivers it.

This is not hypothetical. `portal_commands` already contained commands that
failed with:

> Could not reach agent webhook at `http://localhost:5000/command` … The
> registered URL is localhost — that only works when the portal API runs on
> the same machine as the agent.

That is precisely what the persistent channel fixes: the agent's registered
webhook URL is meaningless outside its own machine, so delivery now goes down
the connection the agent itself opened.

```javascript
db.portal_commands.insertOne({
  id:          "CMD-7f3a…",
  deviceId:    "WIOT-8f4c2a91-…",
  type:        "rdp_reset",
  status:      "pending",
  requestedBy: "admin@wiot.io",
  createdAt:   new Date(),
  note:        "User reported a frozen RDP session"
})
```

or over HTTP:

```bash
curl -X POST http://localhost:8000/api/commands \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"deviceId": "WIOT-8f4c2a91-…", "type": "free_cpu",
       "requestedBy": "admin@wiot.io", "note": "Box is pegged",
       "threshold": 40, "action": "deprioritize"}'
```

The field names are the platform's and are never rewritten. `deviceId`,
`requestedBy`, `createdAt` and `note` come back exactly as they went in; the
backend only ever writes `status`, `result`, `dispatchedAt` and
`completedAt`. Action-specific fields (`threshold`, `pid`, `name`, …) are
forwarded to the agent as the command payload.

`status` moves `pending → dispatching → completed | failed`. A failed
delivery returns the document to `pending` rather than losing it, and a
command claimed by a backend that then crashed is returned to `pending`
after three minutes.

`note` and `requestedBy` travel all the way to the device and are written to
its own activity log, so the machine records who asked for the action and
why — not just the platform that issued it.

Watch the queue and the delivery path:

```bash
curl http://localhost:8000/api/commands/WIOT-…/queue -H "Authorization: Bearer $ADMIN_TOKEN"
curl http://localhost:8000/api/agent/connections    -H "Authorization: Bearer $ADMIN_TOKEN"
curl http://localhost:8000/api/health   # includes command_watcher mode and stats
```

A command sitting at `pending` with the device absent from
`/api/agent/connections` is not stuck — it is waiting for that device.

### Allowed commands

| Command | Payload | Effect |
|---|---|---|
| `restart` | — | Schedules a reboot (5s / +1min) |
| `shutdown` | — | Schedules a shutdown |
| `execute_shell` | `target`, `args` | Runs one allowlisted diagnostic |
| `start_process` | `executable`, `args` | Launches an allowlisted executable |
| `stop_process` | `pid` or `name`, `force` | Terminates (or kills) a process |
| `suspend_process` | `pid` or `name` | Freezes a process — frees CPU, keeps state |
| `resume_process` | `pid` or `name` | Unfreezes it |
| `set_process_priority` | `pid`/`name`, `priority` | `idle` \| `low` \| `normal` \| `high` |
| `free_cpu` | `threshold`, `limit`, `action` | Acts on the busiest processes |
| `ota_update` | `version`, `url`, `sha256` | Validates and stages an update |
| `rdp_reset` | — | Restarts the remote-desktop service (needs admin) |

A queued document's `type` is the command name. A few aliases are accepted
(`reboot` → `restart`, `kill_process` → `stop_process`, `run_command` →
`execute_shell`); anything else is passed through unchanged and rejected by
the guardrails allowlist, so the alias table cannot reach a command that is
not already permitted.

`rdp_reset` restarts `TermService` on Windows or `xrdp` on Linux with a fixed
argv and no caller-supplied arguments. It disconnects any live RDP session —
that is what it is for — and it needs administrator rights. The agent runs
unelevated by default, so an unelevated agent reports the refusal rather than
silently doing nothing.

### Killing a process

```json
{"command": "stop_process", "pid": 1234}
{"command": "stop_process", "name": "notepad.exe"}
{"command": "stop_process", "name": "notepad.exe", "force": true}
```

`force: false` (default) sends a polite terminate (SIGTERM / WM_CLOSE-class);
`force: true` kills immediately (SIGKILL / TerminateProcess). Targeting by
name acts on every match and reports each PID separately.

### Freeing CPU

Least destructive first — suspending or deprioritising a runaway process
usually solves the problem without losing the user's work:

```json
{"command": "set_process_priority", "pid": 1234, "priority": "idle"}
{"command": "suspend_process", "pid": 1234}
{"command": "resume_process", "pid": 1234}
```

`free_cpu` finds the offenders itself, using the same per-process CPU
measurement as telemetry:

```json
{"command": "free_cpu"}
{"command": "free_cpu", "threshold": 25, "limit": 3, "action": "deprioritize"}
{"command": "free_cpu", "threshold": 40, "limit": 2, "action": "suspend"}
{"command": "free_cpu", "threshold": 50, "limit": 1, "action": "terminate"}
```

| Field | Default | Bounds |
|---|---|---|
| `threshold` | `20` (% CPU) | at least `5` |
| `limit` | `3` | at most `5` |
| `action` | `deprioritize` | `deprioritize` \| `suspend` \| `terminate` |

The reply names exactly what it acted on, e.g.
`deprioritize: chrome.exe (pid 1234, 31.2% CPU) priority set to idle`.

**`action: "terminate"` kills whatever is at the top of the list at that
moment** — the agent chooses the targets, not you. Use the default
`deprioritize` unless you specifically mean to kill work.

## Guardrails

Every webhook command passes `guardrails.validate()` before touching the OS:
allowlisted commands only; `execute_shell` limited to symbolic targets mapped
to fixed argv (`shell=False`); dangerous-pattern filtering; device targeting;
OTA requires HTTPS, a SHA-256 digest and an allowlisted host.

Process-control commands add two protections:

- **OS-critical processes are refused** (`PROTECTED_PROCESS_NAMES` in
  `agent/guardrails.py` — `explorer.exe`, `lsass.exe`, `svchost.exe`,
  `systemd`, `sshd`, …). Edit that set for your fleet.
- **The agent refuses to act on itself.** Its own PID and its ancestors are
  excluded, so a command can never suspend or kill the process serving it.
  This is by PID, not by name — the Python interpreter is deliberately *not*
  blanket-protected, so a runaway Python job can still be managed.

`free_cpu` re-checks both rules for every target it selects, since it picks
them at execution time.

### Platform notes

- **Raising priority needs privileges on Linux.** `nice` can only increase
  for an unprivileged process, so `normal`/`high` on a process that was
  already deprioritised will fail unless the agent runs as root. Lowering
  priority (`idle`, `low`) always works.
- Windows maps `idle/low/normal/high` onto priority classes; Linux maps them
  onto nice values `19 / 10 / 0 / -5`.
- `suspend_process` uses `SuspendThread` on Windows and `SIGSTOP` on Linux. A
  suspended process holds its memory and handles — resume it, or it stays
  frozen until it is killed.

## Security

- MongoDB credentials exist only in `backend/.env`.
- The agent has no database driver; the EXE contains no Mongo URI.
- Device tokens are generated with `secrets.token_urlsafe(32)`, returned once
  at enrollment, and stored only as SHA-256 hashes. Plain SHA-256 is correct
  here: these are 256-bit random values, not user-chosen passwords.
- The plaintext token is never written to MongoDB, SQLite, `.env`,
  `config.json`, logs, telemetry, or the UI.
- Every device gets a different token; a device token authorises only its own
  `device_id`, so one machine cannot read or write another's data. Commands
  are admin-authenticated, never device-authenticated.
- Devices can be revoked or disabled individually (`403`) without affecting
  others, and a locked device **cannot enroll its way back in**.

### What open enrollment does and does not protect

`POST /api/devices/enroll` takes no secret. That is a deliberate trade: the
alternative is a shared credential inside an executable handed to end users,
which anyone who receives the EXE can extract — a secret that cannot be kept
is worse than no secret, because it invites being trusted.

What this design still guarantees:

- A caller only ever receives a token for a `device_id` **it supplied**.
  Enrolling grants no access to any other device's telemetry or commands.
- Device IDs are uuid4, so another device's ID cannot be guessed.
- Revocation and disablement survive re-enrollment.

What it does not stop, and how it is bounded:

- **Registry pollution.** Anyone who can reach the endpoint can create device
  records. Bounded by rate limits (120/hour per source IP, 5/hour per
  `device_id`), and an operator can disable the junk.
- **Impersonation of a known device ID.** If a `device_id` leaks — it appears
  in telemetry and in the admin API — re-enrolling with it rotates that
  device's token, cutting the real machine off until it re-enrolls. Detected
  rather than prevented: every re-enrollment is logged at WARNING with an
  `enrollment_count` on the device record.

For an internet-facing deployment, put the backend behind HTTPS and restrict
`/api/devices/enroll` to networks your fleet actually enrolls from. If you
later need cryptographic proof of identity at enrollment, the natural upgrade
is mutual TLS or signed device attestation, not a shared code.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Status shows **Error** after a fresh install | the server refused enrollment — check the URL, or whether an admin revoked this device |
| Status shows **Offline** | backend unreachable; telemetry is buffering in SQLite and will upload on recovery |
| Status shows **Error** | token rejected or revoked; ask an admin to reactivate the device |
| "Too many enrollment attempts" | rate limited; wait for the `Retry-After` window |
| `database: unavailable` on `/api/health` | Atlas unreachable — usually this IP is not on the Atlas Network Access list |
| Webhook not listening | port already in use, or another agent is running |
| Second launch does nothing | by design — it raises the running instance |
| Command stays `pending` | that device is not in `/api/agent/connections`; it is queued until the agent reconnects |
| Command stuck at `dispatching` | a backend died mid-dispatch; it returns to `pending` after `COMMAND_CLAIM_TIMEOUT` |
| `command_watcher.mode` is `polling` on Atlas | the change stream failed — check `last_error`; delivery still works |
| Agent did not restart after a reboot | `should_auto_resume` is `0` (the agent was stopped deliberately), or "Start with Windows" is off |
| "Start at login" logged as needing admin | expected on a per-user install; the Run key is used instead |
| Stop takes a second or two | normal: an in-flight process scan cannot be interrupted. The window stays responsive and the status reads *Stopping…* |
| Commands failed with "Could not reach agent webhook at localhost" | old behaviour — the registered URL only works on the agent's own machine. Queue into `portal_commands` and delivery uses the persistent channel |

## Testing

Executed on Windows 11 against a live Atlas backend:

- enrollment / per-device auth / revocation — 25 checks
- SQLite schema, WAL, retention, threading, injection safety — 30 checks
- multi-device isolation (two simulated PCs) — 12 checks
- restart persistence (ID, token, database) — 7 checks
- offline → restart → recovery — 8 checks
- process monitoring and token validation — 42 checks
- first-sample CPU baseline — 7 checks
- packaging (no DB driver in the agent) — 8 checks
- GUI/interaction bug hunt — 42 checks
- packaged EXE first-run on a clean machine
- continuous command listening, delivery, offline queueing, reconnect after
  agent restart and after a backend outage — 36 checks
- auto-resume, shutdown safety, GUI-close survival, `agent_state` contents —
  28 checks
- queued command executed end-to-end on the packaged EXE — 11 checks
- Stop responsiveness and the runtime-lock deadlock — 12 checks, plus a
  `IsHungAppWindow` measurement on the real packaged window: 2550 ms hung
  before the fix, 0 ms after
- collector restart across event loops — 5 checks

## Known Limitations

- **Linux was not re-verified in this round** (the container host was
  unavailable). The new code is platform-neutral — stdlib `sqlite3` and
  `httpx` — and paths already resolve to the XDG data directory, but that has
  not been re-run since these changes.
- Uploads are one HTTP request per sample. A batch endpoint would cut
  overhead when draining a large backlog; the current design was kept to
  minimise architectural disruption.
- `running_applications_count` is a name-based heuristic; bulk `username`
  lookup costs about a second per scan on Windows and was left out.
- Remote Desktop Connections remains Windows-only in the metric catalogue.
- `free_cpu` with `action: "terminate"` chooses its own targets and will kill
  whatever is busiest at that moment, including unsaved work. It is bounded
  (threshold floor, target cap, protected processes and the agent excluded)
  but it is still destructive by request.
- Raising process priority on Linux needs root; lowering it never does.
- Enrollment is open by design (see Security). The built-in rate limiter is
  per-process, so a load-balanced deployment should also throttle
  `/api/devices/enroll` at the proxy.
- The Atlas password previously committed in an example file should still be
  rotated.
- **The connection registry is per backend process.** A device's WebSocket
  lives in whichever worker it dialled, so a multi-worker or multi-replica
  deployment needs a shared dispatch bus (Redis pub/sub or similar) for a
  watcher in one process to reach a socket in another. The atomic claim
  already makes running several watchers safe — they will not double-dispatch
  — but a worker that cannot see the device leaves the command pending for
  whichever worker can. Single-process deployments are unaffected.
- **Change streams need a replica set.** Atlas is one; a standalone `mongod`
  is not, and the watcher falls back to one-second polling automatically. The
  fallback is functionally identical, only slightly less immediate.
- `rdp_reset` needs administrator rights, and the agent runs unelevated by
  default, so it will report an access-denied refusal on a normal install.
  Running the agent elevated makes it work but grants those rights to
  everything else the agent does — a deliberate trade, not a default.
- Command results are delivered back over the same socket the command went
  out on. If the agent executes a command and the connection drops before the
  result gets back, the backend returns the command to `pending` and it will
  run **again** when the device reconnects. Delivery is therefore at-least-
  once, not exactly-once; the allowlisted commands are all safe to repeat,
  but a future non-idempotent command would need a de-duplication key.
