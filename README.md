# wIoT OS-Level Agent

A lightweight PySide6 desktop agent that collects system telemetry and ships
it to a FastAPI backend, which owns all MongoDB access. The agent also hosts
a local webhook so the platform can push guarded commands to the device.

## Architecture

```
┌─────────────────────────┐
│      wIoT OS Agent      │   agent/
│      Python/PySide6     │
│                         │
│  Metric Collection      │
│  Device Identity        │
│  Webhook Listener       │
│  Guardrails             │
└────────────┬────────────┘
             │  HTTP(S) telemetry + Bearer device token
             ▼
┌─────────────────────────┐
│     FastAPI Backend     │   backend/
│                         │
│  Telemetry API          │
│  Device Registry        │
│  Command API            │
│  Authentication         │
└────────────┬────────────┘
             │  MongoDB driver (motor)
             ▼
┌─────────────────────────┐
│      MongoDB Atlas      │
└─────────────────────────┘
```

**The agent never connects to MongoDB.** It has no database driver in its
dependency closure and no connection string in its source or its `.env` —
both are verified by tests.

## Folder Structure

```
WIOT_os_agent/
├── agent/
│   ├── main.py               # entry point
│   ├── gui.py                # PySide6 light-theme UI (presentation only)
│   ├── collector.py          # background asyncio loop, HTTP upload
│   ├── telemetry_client.py   # httpx client for the backend API
│   ├── device_identity.py    # persistent WIOT-<uuid4> device ID
│   ├── secure_store.py       # DPAPI-encrypted device token
│   ├── metrics.py            # psutil / ping3 collectors
│   ├── metric_catalog.py     # which metrics exist on this platform
│   ├── webhook.py            # local FastAPI command listener
│   ├── guardrails.py         # allowlist validation for every command
│   ├── config.py             # config.json + .env (no DB credentials)
│   ├── logger.py             # activity log with pub/sub
│   ├── icons.py              # inline SVG assets
│   └── .env                  # WIOT_SERVER_URL, DEVICE_TOKEN  (gitignored)
│
├── backend/
│   ├── main.py               # FastAPI app + /api/health
│   ├── database.py           # the ONLY MongoDB connection
│   ├── models.py             # pydantic request/response models
│   ├── auth.py               # Bearer device-token validation
│   ├── routes/               # devices.py, telemetry.py, commands.py
│   ├── services/             # telemetry_service.py
│   └── .env                  # MONGODB_URI, DEVICE_TOKENS  (gitignored)
│
├── requirements.txt
└── .gitignore
```

## Platform Support

The agent runs on **Windows** and **Linux (Ubuntu)**; the backend runs
anywhere Python does. `agent/metric_catalog.py` is the single source of truth
for which metrics exist on the host, so config defaults, collection, and the
UI can never disagree.

| | Windows | Ubuntu / Linux |
|---|---|---|
| CPU, Memory, Threads, Applications, Network latency | yes | yes |
| **Remote Desktop Connections** | yes | **not offered** — no tile, not collected, absent from the payload |
| Device ID | `%LOCALAPPDATA%\wIoT\device_id` | `~/.local/share/wIoT/device_id` |
| Device token at rest | DPAPI-encrypted | `0600` file (`is_encrypted()` reports False) |
| Platform shown | `Windows 11 Pro` | `Ubuntu 24.04.1 LTS` |
| `execute_shell` → `systeminfo` | `systeminfo` | `uname -a` |
| `execute_shell` → `tasklist` | `tasklist` | `ps -eo pid,comm,%cpu,%mem` |
| `execute_shell` → `ipconfig` | `ipconfig` | `ip addr` |
| `execute_shell` → `disk_usage` | `wmic logicaldisk …` | `df -h` |
| Protected processes | `lsass`, `csrss`, `winlogon`, … | `systemd`, `init`, `sshd`, `dbus`, … |

The symbolic command names are identical on both platforms, so the Unified
Web Platform can issue one command to a mixed fleet and each agent maps it to
the right native tool. A `config.json` copied from Windows will not enable
Remote Desktop Connections on Linux — unsupported keys are dropped on load.

### Running on Ubuntu

```bash
sudo apt install python3-venv
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 agent/main.py
```

PySide6 needs a few system libraries on a minimal/server install:

```bash
sudo apt install libglib2.0-0t64 libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1
```

Notes for Linux:
- Network Response Time uses ICMP, which needs privileges on Linux. Without
  them the metric reports `null` and logs a warning rather than failing the
  upload.
- `restart` / `shutdown` require root; without it the command is rejected with
  a permission error instead of silently failing.

## Setup

```bash
pip install -r requirements.txt
```

Copy each `.env.example` to `.env` and fill it in:

- `backend/.env` — `MONGODB_URI`, `DATABASE_NAME`, `DEVICE_TOKENS`
- `agent/.env` — `WIOT_SERVER_URL`, `DEVICE_TOKEN`

Generate a device token with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Run Backend

```bash
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

## Run Agent

```bash
python agent/main.py
```

## Background Operation

The agent is a background service with a window attached, not a window that
happens to collect telemetry.

```
Start Agent ─▶ telemetry loop + webhook + retry worker start
Close window ─▶ window hides to the system tray; the agent keeps running
Reopen (tray or relaunch) ─▶ same agent, live state
Stop Agent ─▶ every background worker and the webhook listener stop
Exit (tray) ─▶ confirms first if the agent is running, then quits
```

`runtime.AgentRuntime` owns the collector and the webhook listener;
`gui.MainWindow` is only a view over it and is passed the runtime by
`main.py`. Closing the window destroys widgets, not the runtime, which is
why a reopened window shows live state (agent uptime, last upload, current
readings) rather than a stale snapshot.

`single_instance.py` claims a named local socket at startup. A second launch
finds it, asks the running instance to raise its window, and exits — so a
device never runs two telemetry loops or two webhook servers. If QtNetwork
is unavailable (some trimmed Linux images lack the Kerberos libraries it
links against) the guard degrades to a logged warning instead of blocking
startup; install `libgssapi-krb5-2` to enable it.

## Process Monitoring

`process_monitor.py` performs **one** process-table scan per collection
cycle, shared by `running_threads`, `running_applications` and
`top_processes` (a 2-second cache dedupes the concurrent collectors).

Per-process CPU is a delta measurement: `psutil.Process.cpu_percent()`
returns 0.0 the first time it is called on a handle. The sampler therefore
keeps handles alive between cycles, and primes a baseline when the agent
starts — the priming scan is deliberately discarded rather than cached, so
the first uploaded document carries real percentages instead of zeros.

Values are divided by the logical CPU count, so a process using two cores of
eight reads ~25% (as Task Manager shows) and is directly comparable with the
system-wide `cpu_percent`.

Cost control on Windows, where `status`, `username` and `create_time` each
require opening every process (~1s per attribute across ~300 processes):
only `pid`, `name`, `num_threads` and `memory_info` are read for all
processes; the expensive attributes are fetched for the reported top rows
only. Windows' *System Idle Process* is excluded — it measures unused CPU
and would otherwise top every list.

New telemetry fields (all optional and backward compatible):

```json
"process_count": 326,
"top_processes": [
  {"name": "chrome.exe", "pid": 1234, "cpu_percent": 12.5,
   "memory_percent": 3.2, "memory_rss_mb": 512.4, "threads": 18,
   "status": "running"}
]
```

`running_applications_count` counts user-level applications; `process_count`
is every process on the machine. The upload limit is
`top_processes_limit` in `config.json` (default 10, clamped to 50).

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/api/health` | none | liveness + database reachability |
| POST | `/api/devices/register` | Bearer | idempotent device registration |
| GET | `/api/devices` | Bearer | list the device registry |
| POST | `/api/telemetry` | Bearer | ingest one telemetry document |
| GET | `/api/telemetry/{device_id}` | Bearer | recent telemetry for a device |
| POST | `/api/commands/{device_id}` | Bearer | forward a command to that device |

Telemetry payload — only enabled metrics are present:

```json
{
  "device_id": "WIOT-8f4c2a91-7d31-4b52-a9e8-91d3c5f72abc",
  "timestamp": "2026-08-07T12:00:00+00:00",
  "cpu_percent": 17.5,
  "memory": { "total": 16000000000, "used": 8000000000,
              "available": 8000000000, "percent": 50 },
  "total_threads": 3500,
  "running_applications_count": 120,
  "running_applications": [],
  "network_latency_ms": 28.4,
  "rdp_sessions": "Unavailable"
}
```

## Device Identity

Each installation generates `WIOT-<uuid4>` once, on first run, and stores it
at `%LOCALAPPDATA%\wIoT\device_id` (`~/.local/share/wIoT/device_id`
elsewhere). Restarts reuse it; a different installation gets a different ID.
Hostname and IP are reported as metadata only — never as identity.

## Guardrails

Every command passes `guardrails.validate()` before touching the OS:

- **Allowed commands**: `restart`, `shutdown`, `execute_shell`,
  `start_process`, `stop_process`, `ota_update` — anything else is rejected.
- **Allowed arguments**: `execute_shell` only runs symbolic targets mapped to
  a fixed argv. Execution always uses argv lists (`shell=False`), so shell
  metacharacters cannot chain a second command.
- **Dangerous filtering**: arguments are scanned for shell metacharacters,
  `..` traversal, and destructive patterns as defense in depth.
- **Protected processes**: `stop_process` refuses OS-critical process names.
- **Device targeting**: a payload whose `device_id` isn't this device's is
  refused with HTTP 409, so a command for Device A cannot run on Device B.
- **OTA**: requires HTTPS, a SHA-256 digest, and a host in
  `ALLOWED_OTA_HOSTS` (empty by default, so all OTA is rejected until an
  operator opts a host in).

Edit the `ALLOWED_*` sets at the top of `agent/guardrails.py` for your fleet.

## Packaging

```bash
pyinstaller --noconfirm --windowed --clean --name "wIoT Agent" --paths agent --collect-submodules uvicorn --hidden-import PySide6.QtNetwork agent/main.py
```

- `--collect-submodules uvicorn` — uvicorn imports its loop/protocol backends
  dynamically, which PyInstaller cannot see.
- `--hidden-import PySide6.QtNetwork` — used by the single-instance guard.

Then place `.env` beside the executable:

```
dist/wIoT Agent/
├── wIoT Agent.exe
├── .env
└── _internal/
```

When frozen, the agent reads `.env` and writes `config.json` and `agent.log`
next to the executable, falling back to `%LOCALAPPDATA%\wIoT\` if that
directory is read-only (e.g. an install under Program Files). The agent
bundles no database driver, so no MongoDB credential can end up in the
`.exe`; it needs only `WIOT_SERVER_URL` and `DEVICE_TOKEN`.

## Security Notes

- MongoDB credentials exist only in `backend/.env`, which is gitignored.
  The agent has no DB driver and no connection string.
- The device token is stored encrypted with Windows DPAPI
  (`%LOCALAPPDATA%\wIoT\device_token.bin`), not in plain text.
- The agent's local webhook is unauthenticated unless `WEBHOOK_AUTH_TOKEN`
  is set in `agent/.env`. Set it before binding to anything but localhost —
  restart/shutdown/shell commands are reachable by anyone who can hit the port.

## Known Issues

### Choosing a database target (and never allowlisting IPs again)

`backend/.env` holds two `MONGODB_URI` lines; exactly one is uncommented.
The backend logs which one it used at startup, with credentials stripped:

```
[INFO] Connected to MongoDB: mongodb://localhost:27017/wiot
```

**Local (default, no IP management).** A Docker container holds the data:

```bash
docker run -d --name wiot-mongo --restart unless-stopped -p 27017:27017 -v wiot-mongo-data:/data/db mongo:7
```

`--restart unless-stopped` brings it back automatically after a reboot, and
the named volume keeps data even if the container is recreated. Nothing to
allowlist, and it works offline. Point **MongoDB Compass** at
`mongodb://localhost:27017` to browse the `wiot` database.

**Atlas.** Reachable only from IPs on its Network Access list, which is why a
changing home IP breaks it. To stop re-allowlisting, add `0.0.0.0/0` in
Atlas → Network Access. That exposes the cluster to any source IP, leaving
the database user's password as the only protection — **rotate the password
first**, since the current one has been exposed. Compass uses the same
`mongodb+srv://…` string.

### Atlas refuses the TLS handshake — fix in the Atlas console

The backend cannot reach Atlas from this network. Evidence gathered:

| Check | Result |
|---|---|
| DNS (system, 8.8.8.8, 1.1.1.1, **and** DNS-over-HTTPS) | all agree — no interception |
| Resolved IP ownership | `AS8011 MongoDB, Inc.`, Mumbai — genuinely Atlas |
| TCP to `:27017` | connects |
| TLS via Python/OpenSSL | `TLSV1_ALERT_INTERNAL_ERROR`, no certificate presented |
| TLS via `openssl s_client` (independent stack) | **fails identically**, alert 80 |
| TLS to unrelated hosts (`google.com:443`) | works (TLS 1.3) |

Two independent TLS stacks fail the same way and the server sends an alert
*before* presenting a certificate. That rules out any client, Python,
OpenSSL, or application-code cause — the server is rejecting the connection.
For a live cluster, that means the source IP is not on the Atlas
**Network Access** IP Access List.

**To fix:** Atlas → Network Access → IP Access List → Add IP Address, and
add this machine's public IP (`223.185.45.10` at time of writing; it changes
on most home connections — "Add Current IP Address" is safer).

For offline development, `backend/.env` carries a commented local fallback:

```
MONGODB_URI=mongodb://localhost:27017/
```

Nothing is lost while Atlas is unreachable — the agent spools telemetry (see
below) and the backend reports `"database": "unavailable"` on `/api/health`
rather than pretending to be healthy.

### Other

- **OTA update is validated and staged, not auto-installed.** Downloading a
  remote binary and executing it on webhook command is a remote-code-execution
  path, so the handler verifies host/HTTPS/digest and records the request for
  an operator-driven installer instead of running it.

## Offline Resilience

If the backend (or its database) is unavailable, the agent keeps collecting
and spools undelivered samples in memory, replaying them oldest-first once
the backend returns — an outage costs no telemetry. The spool is bounded at
`MAX_SPOOLED` (500) samples and drains `FLUSH_PER_TICK` (20) per interval, so
a long outage drops the oldest samples rather than growing until the agent
runs out of memory, and catching up never stalls live collection. Both
buffering and draining are reported in the Activity Log.
