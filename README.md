# wIoT

Centralized device monitoring and remote management. Planned domain: [wiot.app](https://wiot.app).

## Unified Web Portal — run locally

Three terminals. Start **API first**, then optional realtime, then the portal.

| Service | URL | Required? |
|---------|-----|-----------|
| API (`services/api`) | http://127.0.0.1:8000 | Yes (for live fleet) |
| Realtime (`services/realtime`) | http://127.0.0.1:8010 | Optional (live updates) |
| Portal (`apps/web`) | http://127.0.0.1:5173 | Yes |

Prefer **`127.0.0.1`** over `localhost` so the Vite proxy to the API works reliably.

---

### 1. Prerequisites

- Node.js 20+ and npm
- Python 3.11+
- MongoDB Atlas URI (for live agent devices). Without it the API serves **demo seed** devices (Build Server, Edge Gateway, …).

---

### 2. Environment

**Repo root** (gitignored) — Atlas connection used by the API:

```env
MONGODB_URI=mongodb+srv://...
COLLECTION_NAME=telemetry
```

Or set `WIOT_MONGODB_URI` in `services/api/.env` (copy from `services/api/.env.example`).

**Portal** — from `apps/web`:

```powershell
copy .env.example .env
```

Ensure `.env` contains:

```env
VITE_USE_API=true
VITE_API_BASE_URL=
VITE_REALTIME_ENABLED=true
VITE_REALTIME_URL=http://127.0.0.1:8010
```

Leave `VITE_API_BASE_URL` empty so Vite proxies `/api` and `/health` to port 8000.

Keep `WIOT_SECRET_KEY` the same in `services/api/.env` and `services/realtime/.env` if you run realtime.

---

### 3. Start the API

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

Check:

- Health: http://127.0.0.1:8000/health  
- Docs: http://127.0.0.1:8000/docs  

Startup log should say `storage=mongo+memory` when Atlas is configured.  
`storage=memory` means demo devices only — fix `MONGODB_URI` / `WIOT_MONGODB_URI` and restart the API.

---

### 4. Start realtime (optional)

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

The portal still works if realtime is down (HTTP only; status may show degraded).

---

### 5. Start the portal

```powershell
cd apps\web
npm install
npm run dev
```

Open **http://127.0.0.1:5173**

#### Demo login

| Email | Password | Role | Name |
|-------|----------|------|------|
| `admin@wiot.app` | `wiot-demo` | admin | Vishnu |
| `viewer@wiot.app` | `wiot-demo` | viewer | Ram |

---

### 6. Confirm it is live

1. Devices list shows **your agent hosts** from Atlas (not Build Server / Edge Gateway).
2. `GET http://127.0.0.1:8000/health` → `storageDetail.mongoConfigured: true`.
3. Optional admin check: `GET /api/v1/diagnostics/fleet` or:

```powershell
cd services\api
.\.venv\Scripts\python.exe scripts\diagnose_fleet.py
```

**Commands (admin):** Devices → ⋮ → **Webhook** (Restart, Shutdown, OTA, RDP) · device detail → **Running apps** (stop / suspend / resume).

---

### Smoke / stability

```powershell
.\scripts\smoke-all.ps1
```

More detail: [`docs/STABILITY.md`](docs/STABILITY.md)

---

## How the pieces connect

```text
OS agent → osagent backend → MongoDB Atlas (telemetry, devices, …)
Portal    → services/api   → reads same Atlas
              └── commands POST → agent webhook_url/command
```

| Path | Purpose |
|------|---------|
| `apps/web` | Unified Web Portal (React) |
| `services/api` | JWT auth, Atlas reads, alerts/CEP, command delivery |
| `services/realtime` | Socket.IO gateway (API → browsers) |
| `osagent` branch | OS agent + agent backend (writes Atlas / registers `webhook_url`) |

Agent contract: [`services/api/docs/AGENT_API_CONTRACT.md`](services/api/docs/AGENT_API_CONTRACT.md)

Live fleet data comes from **Atlas**. Portal `POST /api/v1/telemetry/batch` is demo/smoke only (in-memory), not production agent ingest.

---

## Troubleshooting

| Symptom | Likely cause |
|---------|----------------|
| Demo devices (Build Server, …) | API in memory mode — set `MONGODB_URI`, restart API, confirm `storage=mongo+memory` |
| Login / API fetch fails | API not on :8000, or open portal at `localhost` instead of `127.0.0.1` |
| Commands fail | Device has no `webhook_url` in Mongo, or agent listener unreachable from the API host |
| Realtime “unreachable” | Realtime not running — optional; portal still works over HTTP |

---

## Status (portal track)

| Area | State |
|------|--------|
| Portal UI + HTTP (`VITE_USE_API=true`) | Done |
| Atlas device / metrics / apps reads | Done |
| Threshold alerts + CEP UI | Done |
| Realtime Socket.IO | Done |
| Commands (restart, shutdown, OTA, RDP, process stop/suspend/resume) | Done |
| Durable users (`portal_users`) | Done when Mongo is set |
| Generative LLM assistant | Out of scope (data-backed Q&A only) |
