# wIoT

Centralized device monitoring and remote management platform. Planned domain: [wiot.app](https://wiot.app).

## Repository layout

| Path | Purpose |
|------|---------|
| `apps/web` | Unified Web Portal (React) |
| `services/api` | Portal API — JWT auth, Atlas fleet reads, alerts/CEP, Restart → agent webhook |
| `services/realtime` | Socket.IO gateway (API notify → browsers) |
| `osagent` branch | OS agent + agent backend (writes Atlas telemetry / registers `webhook_url`) |

## How the pieces connect

```text
OS agent → osagent backend → MongoDB Atlas (telemetry, devices, …)
Portal    → services/api   → reads same Atlas; Restart / OTA / RDP POST to agent webhook
```

Live fleet data comes from **Atlas**. Portal `POST /api/v1/telemetry/batch` is a **demo/smoke** path (in-memory), not production agent ingest. See `services/api/docs/AGENT_API_CONTRACT.md`.

## Status

| Area | State |
|------|--------|
| Portal UI + HTTP (`VITE_USE_API=true`) | Done |
| Atlas device / metrics / apps reads | Done |
| Threshold alerts + CEP API | Done |
| Realtime Socket.IO | Done |
| Restart webhook delivery + `portal_commands` history | Done |
| Durable users (`portal_users`) | Done when Mongo is set |
| CEP rules UI + durable streaks | Done |
| OTA / RDP portal delivery | Done (OTA needs agent host allow-list; RDP needs agent `rdp_reset`) |
| Docs / copy polish | Done |
| Generative LLM assistant | Out of scope (data-backed Q&A only) |
| OS agent always sends `device_name` | Teammate action — verify with diagnostics |

**Stability:** `docs/STABILITY.md`

### Show Atlas devices in the portal

1. Keep repo-root `.env` with `MONGODB_URI` (gitignored), or set `WIOT_MONGODB_URI` in `services/api/.env`.
2. Start API: `.\scripts\start-api.ps1` (or `uvicorn` from `services/api`).
3. Portal: `cd apps/web` → ensure `.env` has `VITE_USE_API=true` → `npm run dev`.
4. Login: `admin@wiot.app` / `wiot-demo` — Devices/Dashboard load latest agent telemetry from Atlas.
5. Optional: `python services/api/scripts/diagnose_fleet.py` — check `device_name` / webhook notes.

### Stable local runners

```powershell
.\scripts\start-api.ps1
.\scripts\start-realtime.ps1
.\scripts\smoke-all.ps1
```

## Quick start (portal)

```bash
cd apps/web
npm install
npm run dev
```

Open the printed local URL (usually `http://localhost:5173`). Prefer `http://127.0.0.1:5173` if using the Vite proxy.

### Demo login

| Email | Password | Role | Display name |
|-------|----------|------|--------------|
| `admin@wiot.app` | `wiot-demo` | admin | Vishnu |
| `viewer@wiot.app` | `wiot-demo` | viewer | Ram |

The header shows each account’s stored `displayName`. Real users keep their own names.

## Quick start (API)

```bash
cd services/api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- Docs: http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health  

## Quick start (Realtime)

```bash
cd services/realtime
npm install
npm run dev
```

- Health: http://127.0.0.1:8010/health  
- Smoke (API + realtime running): `npm run smoke`  
- Keep `WIOT_SECRET_KEY` identical in API and realtime `.env` files
