# wIoT

Centralized device monitoring and remote management for a Windows/Linux agent fleet. Planned domain: [wiot.app](https://wiot.app).

This repo is the **Unified Web Portal** track: React UI, FastAPI backend, optional Socket.IO realtime, and MongoDB Atlas reads of agent telemetry.

### Will it work the same after I push?

**Same app behavior for anyone who runs this commit** — UI, routes, catalog rules, and command flows are in the repo.

**Not automatically the same data or secrets.** These stay local (gitignored) and must be configured on each machine / host:

| Local-only | Effect if missing |
|------------|-------------------|
| Atlas `MONGODB_URI` / `WIOT_MONGODB_URI` | Empty or incomplete fleet |
| `WIOT_COMMAND_BACKEND_TOKEN` | Commands may fail (if using Render path) |
| `WIOT_SECRET_KEY` (+ matching realtime) | Auth / Socket.IO issues |
| `WIOT_AGENT_API_KEY` / `WIOT_WEBHOOK_AUTH_TOKEN` | Agent poll / webhook auth mismatch |
| Noteify keys | Email OTP / forgot-password unavailable |

Teammates: clone → set env (see **Share with teammates** below) → start API then portal → log in. Prefer **`http://127.0.0.1:5173`**. Do **not** commit `.env` files or tokens.

---

## Share with teammates (deployment / local parity)

**Do not commit `.env` files.** Share secrets out-of-band (1Password, sealed chat, host secrets UI). Teammates copy from `.env.example` and fill values.

### Must share (same Atlas + API = same fleet)

| Where | Variables | Why |
|-------|-----------|-----|
| Repo root `.env` **or** `services/api/.env` | `MONGODB_URI` / `WIOT_MONGODB_URI`, `DATABASE_NAME` / `WIOT_MONGODB_DATABASE` | Live devices from Atlas |
| `services/api/.env` | `WIOT_SECRET_KEY` | JWT signing |
| `services/api/.env` | `WIOT_AGENT_API_KEY` | Agent poll / claim / ACK |
| `services/api/.env` | `WIOT_WEBHOOK_AUTH_TOKEN` (must match agent `WEBHOOK_AUTH_TOKEN`) | Webhook auth when enabled |
| `services/api/.env` | `WIOT_COMMAND_DELIVERY_MODE=queue` (recommended for cloud) | Reliable command delivery |
| `services/api/.env` | `WIOT_COMMAND_BACKEND_URL` + `WIOT_COMMAND_BACKEND_TOKEN` | Only if you use the Render command backend |
| `services/api/.env` | `NOTEIFY_API_KEY`, `NOTEIFY_EMAIL_URL` | Email OTP / register / forgot-password |
| `services/realtime/.env` | **Same** `WIOT_SECRET_KEY` + `WIOT_REALTIME_NOTIFY_KEY` as API | Socket.IO (optional) |

### Agent machines (each device)

Share the **agent** config that points at the same Atlas DB and portal API (tokens above). Poll `deviceId` must be the portal inventory id (usually hostname / `device_name`). Agent code lives on the **`osagent`** branch / install, not this portal repo alone.

### Production / hosted portal (`my.wiot.app`)

| Where | Variables | Notes |
|-------|-----------|--------|
| Hosted API | Same Atlas + secrets as above | Set `WIOT_ENV=production`, strong `WIOT_SECRET_KEY`, non-default agent key |
| Hosted API | `WIOT_CORS_ORIGINS` | Include the real portal origin (e.g. `https://my.wiot.app`) |
| Hosted web build | `VITE_API_BASE_URL`, `VITE_REALTIME_URL` | Public HTTPS URLs of API / realtime (empty Vite proxy is local-dev only) |
| Hosted web | `VITE_USE_API=true` | Never ship mock fleet to production |

### Safe to omit / local-only

| Variable | Notes |
|----------|--------|
| `NOTEIFY_TEST_EMAIL` | Dev inbox override — leave empty in production |
| `WIOT_OTP_DRY_RUN` | Must be `false` in production |
| `WIOT_DEMO_FLEET` | Must stay `false` for real fleets |
| `VITE_API_BASE_URL=` (empty) | Local Vite proxy only |

Full templates: [`apps/web/.env.example`](apps/web/.env.example), [`services/api/.env.example`](services/api/.env.example), [`services/realtime/.env.example`](services/realtime/.env.example).

---

## Architecture

```text
┌─────────────────┐     writes      ┌──────────────────────┐
│  OS agent       │ ──────────────► │ MongoDB Atlas        │
│  (osagent branch)│                 │  telemetry, devices, │
└────────┬────────┘                 │  alerts, …           │
         │                           └──────────┬───────────┘
         │ poll / webhook                       │ read
         ▼                                      ▼
┌─────────────────┐     JWT + REST    ┌──────────────────────┐
│ Render command  │ ◄──────────────── │ services/api         │
│ backend (opt.)  │                   │ FastAPI              │
└─────────────────┘                   └──────────┬───────────┘
                                                 │
                    ┌────────────────────────────┼────────────────────────────┐
                    │                            │                            │
                    ▼                            ▼                            ▼
           ┌────────────────┐          ┌────────────────┐          ┌────────────────┐
           │ services/      │          │ apps/web       │          │ Local disk     │
           │ realtime       │ ────────►│ React portal   │          │ fleet cache    │
           │ Socket.IO      │  events  │                │          │ (Atlas blips)  │
           └────────────────┘          └────────────────┘          └────────────────┘
```

| Layer | Path | Role |
|-------|------|------|
| **Portal UI** | `apps/web` | Login, dashboard, devices, alerts, CEP rules, device commands |
| **Portal API** | `services/api` | JWT auth, Atlas fleet reads, alerts/CEP, command queue + Render proxy |
| **Realtime** | `services/realtime` | Socket.IO gateway (API notifies → browsers refresh) — optional |
| **Agent stack** | `osagent` branch (separate) | Collects telemetry, writes Atlas, polls commands, webhook listener |

**Data paths**

- **Live telemetry** → agent/osagent backend → **Atlas** → portal API → browser.
- **Portal ingest** `POST /api/v1/telemetry/batch` is **demo/smoke only** (in-memory), not production agent ingest.
- **Commands** → browser → portal API (admin JWT) → Render pull backend (`WIOT_COMMAND_BACKEND_TOKEN`, server-side) and/or queued `portal_commands` for agent poll.
- **Device detail refresh** → HTTP poll every **10 seconds** while the page is open (agent writes Atlas directly; no Socket.IO event for every telemetry doc).

Agent contract: [`services/api/docs/AGENT_API_CONTRACT.md`](services/api/docs/AGENT_API_CONTRACT.md)

---

## Repository layout

```text
WIOT/
├── apps/web/              # React + Vite portal
├── services/api/          # FastAPI (fleet reads, auth, commands, alerts)
├── services/realtime/     # Socket.IO gateway
├── scripts/               # start-api.ps1, start-realtime.ps1, smoke-all.ps1
├── docs/STABILITY.md      # Hardening notes and phase map
├── docs/UNIFIED_WEB_PORTAL.md  # Client submission overview
└── README.md              # this file
```

---

## Prerequisites

| Requirement | Notes |
|-------------|--------|
| **Node.js 20+** and npm | Portal + realtime |
| **Python 3.11+** | API |
| **MongoDB Atlas URI** | Required for **real agent devices**. Without it the device list stays **empty** (not fake data). |
| **PowerShell** (Windows) | Helper scripts under `scripts/` |

---

## Quick start (fresh clone)

Use **three terminals**. Start the **API first**, then optional realtime, then the portal.

| Service | URL | Required? |
|---------|-----|-----------|
| API (`services/api`) | http://127.0.0.1:8000 | **Yes** (live fleet) |
| Realtime (`services/realtime`) | http://127.0.0.1:8010 | Optional |
| Portal (`apps/web`) | http://127.0.0.1:5173 | **Yes** |

> **Important:** Open the portal at **`http://127.0.0.1:5173`**, not `localhost`.  
> With an empty `VITE_API_BASE_URL`, Vite proxies `/api` and `/health` to port 8000 on the same origin. Mixing `localhost` and `127.0.0.1` can cause browser fetch failures (Private Network Access).

### Step 1 — Configure environment

`.env` files are **gitignored**. After clone you must set Atlas locally (share URIs securely with teammates — see **Share with teammates**).

**Option A — repo root** (recommended for Atlas):

Create `.env` at the repo root:

```env
MONGODB_URI=mongodb+srv://USER:PASS@cluster.example.mongodb.net/?retryWrites=true&w=majority
DATABASE_NAME=wiot
COLLECTION_NAME=telemetry
```

**Option B — API package:**

```powershell
cd services\api
copy .env.example .env
```

Set `WIOT_MONGODB_URI=` to the same Atlas connection string.

**Portal** — live API is the **default** even without a local `.env`:

- Committed defaults: `apps/web/.env.development` (`VITE_USE_API=true`)
- On first `npm run dev`, `apps/web/.env` is auto-created from `.env.example` if missing

Optional local override (`apps/web/.env`):

```env
VITE_USE_API=true
VITE_API_BASE_URL=
VITE_REALTIME_ENABLED=true
VITE_REALTIME_URL=http://127.0.0.1:8010
```

Leave `VITE_API_BASE_URL` empty for the Vite dev proxy.

**Commands (Render backend)** — server-side only in `services/api/.env`:

```env
WIOT_COMMAND_BACKEND_URL=https://wiot-backend.onrender.com
WIOT_COMMAND_BACKEND_TOKEN=<your-admin-token>
```

Never put this token in `apps/web` `VITE_*` variables — Vite exposes them in the browser bundle.

**Realtime (optional)** — copy `services/realtime/.env.example` → `.env` and keep **`WIOT_SECRET_KEY` identical** to `services/api/.env`.

### Step 2 — Start the API

```powershell
.\scripts\start-api.ps1
```

Or manually:

```powershell
cd services\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify:

- Health: http://127.0.0.1:8000/health  
- OpenAPI: http://127.0.0.1:8000/docs  

Expect **`storage=mongo+memory`** when Atlas is configured.  
`storage=memory` means no Atlas URI — fleet list will be empty until Mongo is set.

### Step 3 — Start realtime (optional)

```powershell
.\scripts\start-realtime.ps1
```

Or:

```powershell
cd services\realtime
npm install
npm run dev
```

Health: http://127.0.0.1:8010/health  

The portal works without realtime (HTTP + **10s** device-detail polling still updates data).

### Step 4 — Start the portal

```powershell
cd apps\web
npm install
npm run dev
```

Open **http://127.0.0.1:5173**

- Guests land on the **public home** (`/`)
- **Sign in** → `/login` (password or email code)
- After login → **Devices** (`/devices`)

#### Demo login

| Email | Password | Role | Display name |
|-------|----------|------|--------------|
| `admin@wiot.app` | `Admin@1233` | admin | Vishnu |
| `viewer@wiot.app` | `Viewer@123` | viewer | Ram |

With Mongo configured, users are stored in Atlas `portal_users` (seeded once when empty).  
Accounts still on the old shared password `wiot-demo` are upgraded automatically on API start; if you already changed a password, it is left alone.

Password field on the login page starts **empty** (type it, or use a password saved in the browser).

**Email code login (optional):** set Noteify keys in **`services/api/.env`** only (never `VITE_*`):

```env
NOTEIFY_API_KEY=<your-key>
NOTEIFY_EMAIL_URL=https://noteify.org/email/
NOTEIFY_TIMEOUT_MS=10000
# Optional in development: force delivery to your inbox
NOTEIFY_TEST_EMAIL=you@example.com
```

Then use the **Code** tab on `/login`. Restart the API after editing `.env`.

### Step 5 — Confirm live fleet

1. **Devices** shows agent hosts from Atlas (hostnames like `B_Vishnu`, `myThinkPad5G`) — **not** Build Server / Edge Gateway.
2. `GET http://127.0.0.1:8000/health` → `storageDetail.mongoConfigured: true`.
3. Admin diagnostics:

```powershell
cd services\api
.\.venv\Scripts\python.exe scripts\diagnose_fleet.py
```

Or `GET /api/v1/diagnostics/fleet` with an admin JWT.

---

## Portal features (where things live)

| Feature | Location |
|---------|----------|
| Public product home | **`/`** (guests); signed-in users redirect to Devices |
| Fleet overview + expand-in-place commands | **Devices** (welcome header; masonry cards) |
| Status / alerts / event logs views | **Devices** metric cards (Active, Alerts, Event logs) |
| Vitals, metric chart, running apps | **Device detail** (auto-refresh every **10s** while open) |
| Rename / remove device | **Devices** → expand card → Rename / Remove |
| Restart, OTA, Reset RDP, shell, start process, Free CPU | **Devices** → expand card (catalog allow list) |
| Advanced webhook queue / history | **Devices** → expand → **Advanced** |
| Process priority | **Device detail** → Running apps → **Set** |
| Alerts inbox + acknowledge | **Alerts** (Devices Alerts view is triage → open device) |
| CEP rules | **Settings** → CEP rules (admin) |
| Per-device command allow list | **Settings** → Device Action Catalog (admin; searchable) |
| Account profile / password / branding | **Settings** (Admin email change is under **Profile**) |
| Ops notes (webhook + CEP metrics) | **Settings** → Ops notes (admin) |

**Device Action Catalog:** Controls which catalog commands appear per device. It does **not** invent new command types. **Shutdown** is retired from the portal catalog UI (historical API/agent shutdown may still exist; it is not offered in the matrix).

**Rename behavior:** Admin rename updates a portal display label only (`portal_device_aliases` in Atlas). The inventory **ID** stays the agent identity (`device_name` / hostname). Agents can upload repeatedly without creating duplicate rows. Do **not** confuse this with rewriting telemetry `device_name`.

Running apps show **only what the agent uploaded** to Atlas — no portal default list. Legacy name-only process rows display without PID; full rows include CPU and RSS memory.

---

## Environment reference

### Portal (`apps/web`)

| Variable | Default | Purpose |
|----------|---------|---------|
| `VITE_USE_API` | `true` (via `.env.development`) | `false` = browser mock devices (offline UI dev only) |
| `VITE_API_BASE_URL` | empty | Empty = Vite proxy to `:8000`. Set full URL only for direct API access / production builds. |
| `VITE_REALTIME_ENABLED` | `true` | Socket.IO client |
| `VITE_REALTIME_URL` | `http://127.0.0.1:8010` | Realtime gateway |

### API (`services/api` or repo root)

| Variable | Purpose |
|----------|---------|
| `MONGODB_URI` / `WIOT_MONGODB_URI` | Atlas connection — **required for live devices** |
| `WIOT_MONGODB_DATABASE` | Default `wiot` |
| `WIOT_MONGODB_COLLECTION` | Default `telemetry` |
| `WIOT_SECRET_KEY` | JWT signing — **must match realtime** |
| `WIOT_AGENT_API_KEY` | Shared agent poll key — change from default outside local dev |
| `WIOT_COMMAND_BACKEND_TOKEN` | Render admin token (server-side commands) |
| `WIOT_WEBHOOK_AUTH_TOKEN` | Must match agent when webhook auth is enabled |
| `WIOT_COMMAND_DELIVERY_MODE` | Prefer `queue` for cloud hosts |
| `NOTEIFY_API_KEY` / `NOTEIFY_EMAIL_URL` | Email OTP + temporary password recovery — **API `.env` only** |
| `WIOT_OTP_DRY_RUN` | `true` only for local smoke (skips Noteify HTTP for OTP and forgot-password) |
| `WIOT_MONGODB_PORTAL_DEVICE_ALIASES_COLLECTION` | Default `portal_device_aliases` — admin display names |
| `WIOT_DEMO_FLEET` | Default `false`. Set `true` only for offline demo devices (Build Server, …) |

Full list: [`services/api/.env.example`](services/api/.env.example)

**Dummy data only appears when:** `VITE_USE_API=false` (browser mock) or `WIOT_DEMO_FLEET=true` (API seed).

---

## Smoke / stability checks

With API running on `:8000`:

```powershell
.\scripts\smoke-all.ps1
```

Individual checks:

```powershell
# API offline (memory + demo fleet)
cd services\api
python scripts\smoke_offline.py
python scripts\test_mapper_contract.py
python scripts\test_otp_store.py

# API live (needs running server + login)
python scripts\smoke.py
python scripts\diagnose_fleet.py

# Portal
cd apps\web
npm run typecheck
npm run smoke
```

More detail: [`docs/STABILITY.md`](docs/STABILITY.md)

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| **Empty devices** after clone | No Atlas URI on API | Set `MONGODB_URI` / `WIOT_MONGODB_URI`, restart API, check `/health` → `storage=mongo+memory` |
| **Build Server / Edge Gateway** | Browser mock or demo fleet | Remove `VITE_USE_API=false`; set `WIOT_DEMO_FLEET=false`; restart Vite + API |
| **Login or fetch fails** | API not running, or wrong host | Start API on `:8000`; use **127.0.0.1:5173** not localhost |
| **Login page empty bottom scroll** | Decorative orbs past viewport (fixed in current CSS) | Hard-refresh; desktop auth locks to `100dvh` |
| **Bad Gateway** in UI | API restarting or Render cold start | Wait a few seconds; portal retries GETs; command proxy retries 502s |
| **Cached / stale banner** | Atlas briefly unreachable | API serves last disk cache; fix connectivity; click Refresh |
| **Commands fail** | Missing Render token or device not enrolled | Set `WIOT_COMMAND_BACKEND_TOKEN` in `services/api/.env`; confirm agent poll id |
| **Realtime unreachable** | Gateway not running | Optional — portal still works over HTTP + polling |
| **Unnamed device** rows | Agent missing `device_name` | Agent must send hostname as `device_name` on every upload |
| **Duplicate device after rename** | Old bug rewrote agent `device_name` | Current builds rename via `portal_device_aliases` only. Remove the orphan row (⋮ → Remove). New renames stay stable. |
| **Login fails after password change** | Still using `wiot-demo`, or API not restarted | Use `Admin@1233` / `Viewer@123`; restart API once so migration can run |
| **Code login: Email login is not configured** | Missing Noteify key on API | Set `NOTEIFY_API_KEY` (+ URL) in `services/api/.env`, restart API |
| **Code login: rate limited** | Requested another code too soon | Wait ~60s (`WIOT_OTP_MIN_INTERVAL_SECONDS`) or use Password tab |
| **Code never arrives** | Noteify/test inbox / spam | Check API logs; in development `NOTEIFY_TEST_EMAIL` overrides recipient |
| **Running apps empty** but count > 0 | Latest snapshot omitted process list, or name-only legacy shape | Check Atlas doc; agent should upload `{ name, pid, cpu_percent, memory_rss_mb }` objects |
| **Apps capped at ~200** | Agent truncates upload array | Portal shows what agent stored; raise limit in agent collector |
| **JWT / Socket.IO auth errors** after config change | `WIOT_SECRET_KEY` mismatch | Use same key in API and realtime `.env`; log in again |

### Fresh clone checklist (teammates / client)

1. Clone repo.
2. Add **Atlas URI** (root `.env` or `services/api/.env`) — share securely, never commit.
3. Add agent + command secrets from **Share with teammates**.
4. `.\scripts\start-api.ps1` → confirm `/health`.
5. `cd apps\web && npm install && npm run dev` → open **127.0.0.1:5173**.
6. Log in as `admin@wiot.app` / `Admin@1233` (or your seeded admin).
7. Devices list should match your agent fleet in Atlas.

### Intentional offline / demo mode

| Goal | Setting |
|------|---------|
| UI dev without API | `VITE_USE_API=false` in `apps/web/.env` |
| API smoke with fake devices | `WIOT_DEMO_FLEET=true` in `services/api/.env` (used by `smoke_offline.py`) |

Do **not** enable these for production or client demos of live agents.

---

## Related docs

| Doc | Contents |
|-----|----------|
| [`apps/web/README.md`](apps/web/README.md) | Portal scripts and `src/` layout |
| [`services/api/README.md`](services/api/README.md) | API endpoints and env |
| [`services/api/docs/AGENT_API_CONTRACT.md`](services/api/docs/AGENT_API_CONTRACT.md) | Agent telemetry + command contract |
| [`docs/STABILITY.md`](docs/STABILITY.md) | Hardening, phases, command delivery |
| [`docs/UNIFIED_WEB_PORTAL.md`](docs/UNIFIED_WEB_PORTAL.md) | Client-facing portal overview |

---

## Status (portal track)

| Area | State |
|------|--------|
| Portal UI + live API default | Done |
| Atlas device / metrics / running apps reads | Done |
| Device detail 10s HTTP poll | Done |
| Devices expand commands + masonry fleet layout | Done |
| Device Action Catalog (per-device allow list + search) | Done |
| Shutdown retired from portal catalog UI | Done |
| Mobile: Active card stack, catalog scroll, home neurons | Done |
| Auth pages: no empty desktop bottom scroll | Done |
| Admin rename (display name only; stable agent ID) | Done |
| Public home + Password/Code login (Noteify OTP) | Done |
| Register (Admin/Viewer; one admin max) + email verify before user create | Done |
| Forgot temp password + Settings profile/password/branding | Done |
| Admin email change under Profile (OTP → forced re-sign-in) | Done |
| Threshold alerts + CEP UI | Done |
| Event logs (fleet command history) | Done |
| Realtime Socket.IO | Done (optional) |
| Commands (restart, OTA, RDP, process control) | Done |
| Render command backend proxy | Done |
| Durable users (`portal_users`) | Done when Mongo is set |
| No dummy fleet on fresh clone (by default) | Done |
| Generative LLM assistant | Out of scope |
