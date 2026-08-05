# wIoT OS-Level Agent

A lightweight desktop utility (PySide6) that collects system telemetry and
uploads it to MongoDB, and hosts a local webhook so the Unified Web Platform
can remotely command the device. Not a dashboard — a compact system utility,
similar in spirit to Docker Desktop's settings page.

## Folder Structure

```
WIOT_os_agent/
├── main.py          # Entry point — builds QApplication + MainWindow
├── gui.py            # PySide6 UI only — no business logic
├── icons.py           # Inline SVG icon assets + DPI-aware rendering helpers
├── collector.py        # Background asyncio loop: collect metrics, upload to MongoDB
├── webhook.py           # FastAPI + uvicorn command listener, runs in a background thread
├── config.py             # config.json (user settings) + .env (secrets) management
├── guardrails.py           # Allowlist validation for every remote command
├── metrics.py               # Individual psutil/ping3-based metric collectors
├── logger.py                 # Thread-safe activity logger with pub/sub for the GUI
├── requirements.txt
├── .env.example
├── config.json        # auto-created on first run (gitignored)
└── agent.log           # rotating log file (gitignored)
```

## Architecture

```
                       ┌─────────────┐
                       │   gui.py    │  Qt GUI thread
                       │ (MainWindow)│
                       └──────┬──────┘
                 starts/stops │ configures
              ┌────────────────┼────────────────┐
              ▼                                 ▼
     ┌──────────────────┐             ┌──────────────────┐
     │   collector.py    │             │    webhook.py     │
     │ background thread │             │ background thread │
     │  + asyncio loop   │             │ + asyncio/uvicorn │
     └─────────┬─────────┘             └─────────┬─────────┘
               │ uses                             │ uses
               ▼                                  ▼
        ┌─────────────┐                   ┌───────────────┐
        │ metrics.py   │                   │ guardrails.py  │
        │ (psutil,     │                   │ (allow/deny    │
        │  ping3)      │                   │  policy)        │
        └──────┬───────┘                   └────────┬────────┘
               │ inserts                             │ approves → executes
               ▼                                      ▼
         MongoDB Atlas                        subprocess / psutil
                                              (restart, shutdown,
                                          shell, start/stop process)

        Both threads publish events to logger.py, which the GUI
        subscribes to and renders in the Activity Log (thread-safe
        via Qt signals in gui.SignalBridge).
```

Each background service (collector, webhook) owns its own thread and its
own asyncio event loop — this keeps the Qt event loop on the main thread
completely unblocked. `gui.py` never calls into psutil, pymongo, subprocess,
or FastAPI directly; it only calls `collector.start()/stop()/configure()`
and `webhook.start()/stop()`.

## UI Wireframe

Two columns inside a custom frameless window: agent controls on the left,
webhook + live log on the right.

```
┌───────────────────────────────────────────────────────────────────────┐
│ 🛡 wIoT Agent                                                 ─  □  ✕ │
├─────────────────────────────────────┬─────────────────────────────────┤
│ Agent Status                        │ Webhook Listener                │
│                                     │ Webhook URL                     │
│ ● Running        Device Name    ┌──┐│ [ http://localhost:5000       ] │
│                  MYPC-01        │🛡 ││ Example: http://localhost:5000  │
│ [▶ Start Agent] [■ Stop Agent]  └──┘│                                 │
│                  Last Upload        │ Status                          │
│                  12:45:18 PM        │ ● Listening                     │
├─────────────────────────────────────┤                                 │
│ Metrics to Track                    │ Listening URL                   │
│ ┌───────────────┐ ┌───────────────┐ │ http://localhost:5000/command ⧉ │
│ │▣ CPU Util  ●━ │ │▣ Running A ●━ │ │                                 │
│ ├───────────────┤ ├───────────────┤ │ Last Command                    │
│ │▣ Memory    ●━ │ │▣ Network   ●━ │ │ restart            12:44:08 PM  │
│ ├───────────────┤ ├───────────────┤ ├─────────────────────────────────┤
│ │▣ Threads   ●━ │ │▣ Remote D  ●━ │ │ Activity Log           [🗑 Clear]│
│ └───────────────┘ └───────────────┘ │ ● 12:45:18 PM  Telemetry Upl... │
├─────────────────────────────────────┤ ● 12:44:08 PM  Command Recei... │
│ Collection Interval            ┌──┐ │ ● 12:44:08 PM  Command Execu... │
│ Collect every [ 5 ] seconds    │🕐│ │ ● 12:43:50 PM  Webhook Started  │
│ Changes are applied immediately└──┘ │ ● 12:43:45 PM  Application st.. │
├─────────────────────────────────────┴─────────────────────────────────┤
│ ⚙ Settings                              v1.0.0  |  ● Connected to Srv │
└───────────────────────────────────────────────────────────────────────┘
```

Dark navy theme, 10–14px rounded corners, blue accent (#3b82f6) with green
for healthy state, no sidebar and no charts. The window sizes itself to the
available desktop on launch, so it stays usable on small or DPI-scaled
displays; drag the title bar to move, and the grip in the bottom-right
corner to resize.

The status-bar indicator reflects real upload state — it reads
"Not connected" until the first telemetry upload actually succeeds, then
"Connected to Server", and "Upload failed" if an upload errors.
"Settings" opens the folder holding `config.json` and `agent.log`.

## Setup

```bash
pip install -r requirements.txt
```

`.env` (already present in this project, see `.env.example` for the full
list of keys) must define `MONGODB_URI`. Everything else has a sane default.

```bash
python main.py
```

## Configuration

- **`config.json`** (auto-created, local to the machine): enabled metrics,
  collection interval, webhook URL. Reloaded automatically on startup and
  rewritten every time you change a setting in the GUI.
- **`.env`** (secrets / deployment values, never committed): `MONGODB_URI`,
  `DATABASE_NAME`, `COLLECTION_NAME`, `WEBHOOK_AUTH_TOKEN`, `PING_TARGET_HOST`.

## Remote Commands

`POST` a JSON body to `http://<host>:<port>/command`:

```json
{ "command": "restart" }
```

```json
{ "command": "execute_shell", "target": "ipconfig", "args": [] }
```

```json
{ "command": "start_process", "executable": "notepad.exe", "args": [] }
```

```json
{ "command": "stop_process", "name": "notepad.exe" }
```

If `WEBHOOK_AUTH_TOKEN` is set in `.env`, requests must include header
`X-Auth-Token: <token>`.

### Guardrails

`guardrails.py` is the single choke point every command passes through
before touching the OS:

- **Allowed commands**: `restart`, `shutdown`, `execute_shell`,
  `start_process`, `stop_process` — anything else is rejected outright.
- **Allowed arguments**: `execute_shell` only runs symbolic targets listed
  in `ALLOWED_SHELL_COMMANDS` (e.g. `ipconfig`, `systeminfo`) mapped to a
  fixed argv — a caller can never supply an arbitrary executable. Execution
  always uses argv lists (`shell=False`), so shell metacharacters in an
  argument can't chain a second command.
- **Dangerous command filtering**: every argument is additionally scanned
  for shell metacharacters, `..` traversal, and known-destructive
  substrings (`rm -rf`, `format c:`, fork bombs, etc.) as defense in depth.
- **Protected processes**: `stop_process` refuses to terminate a denylist
  of OS-critical process names, even if asked to by pid.
- Rejected commands are logged as `Command Rejected` with the reason, both
  to `agent.log` and the Activity Log panel.

Edit the `ALLOWED_*` sets at the top of `guardrails.py` to match what your
fleet actually needs — nothing is allowed by default except a couple of
harmless example entries (`notepad.exe`, `calc.exe`, `ipconfig`) so the
end-to-end path is testable out of the box.

## Security notes

- The webhook has no authentication unless you set `WEBHOOK_AUTH_TOKEN` in
  `.env`. That's fine for `localhost` testing; set it before pointing the
  URL at `0.0.0.0` or a LAN address, since `restart`/`shutdown`/shell/process
  commands are reachable by anyone who can hit the port.
- **`mongo.py`** in this folder hardcodes a live MongoDB Atlas username and
  password in plaintext, and — unlike `.env` — it is **not** covered by
  `.gitignore`. It's a leftover one-off test script (its `from app import
  metrics` import doesn't actually work, since `app.py` never defines a
  module-level `metrics`). Recommend deleting it and rotating that DB
  password, since it's already been pasted in plaintext outside of `.env`.
  `app.py` is superseded by the new `collector.py`/`metrics.py`; both are
  left untouched in case you still need them for reference.
