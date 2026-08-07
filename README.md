# wIoT

Centralized device monitoring and remote management platform. Planned domain: [wiot.app](https://wiot.app).

## Repository layout

| Path | Purpose |
|------|---------|
| `apps/web` | Part 1 — Unified Web Portal (React) |
| `services/api` | Part 2 Phase 1 — FastAPI (in-memory) |
| `services/realtime` | Part 2 Phase 3 — Socket.IO gateway |

## Part 1 status

**Phase A / B / C** — portal complete (mock data)

## Part 2 status

**Phase 1** — FastAPI foundation complete  
**Phase 2** — MongoDB Atlas device reads + Phase P1 threshold alerts (`wiot.alerts`) when URI is set  
**Phase 3** — Realtime complete (API notify → Socket.IO)  
**Phase 4** — Portal HTTP wiring (`VITE_USE_API=true`) + live Socket.IO (`VITE_REALTIME_URL`)  
**Stability pass** — see `docs/STABILITY.md`

### Show Atlas devices in the portal

1. Keep repo-root `.env` with `MONGODB_URI` (gitignored), or set `WIOT_MONGODB_URI` in `services/api/.env`.
2. Start API: `.\scripts\start-api.ps1` (or `uvicorn` from `services/api`).
3. Portal: `cd apps/web` → ensure `.env` has `VITE_USE_API=true` → `npm run dev`.
4. Login: `admin@wiot.app` / `wiot-demo` — Devices/Dashboard load latest agent telemetry from Atlas.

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

Open the printed local URL (usually `http://localhost:5173`).

### Demo login

| Email | Password | Role |
|-------|----------|------|
| `admin@wiot.app` | `wiot-demo` | admin |
| `viewer@wiot.app` | `wiot-demo` | viewer |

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
