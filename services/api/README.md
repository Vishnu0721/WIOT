# wIoT API (Part 2 — Phase 1)

FastAPI foundation with **in-memory** storage, JWT auth, and agent ingest stubs.

MongoDB = Phase 2 · Realtime = Phase 3 · Portal wiring = Phase 4.

## SOLID layout

```
app/
  routers/        # HTTP adapters only
  services/       # application use-cases
  repositories/   # interfaces + memory impl (Mongo later)
  schemas/        # Pydantic contracts (camelCase aliases for portal)
  security/       # passwords + JWT
  deps.py         # composition / auth dependencies
```

## Run

```powershell
cd C:\Users\bv793\OneDrive\Documents\GitHub\WIOT\services\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # if needed
uvicorn app.main:app --reload --port 8000
```

- API docs: http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health  

## Demo accounts

| Email | Password | Role |
|-------|----------|------|
| `admin@wiot.app` | `wiot-demo` | admin |
| `viewer@wiot.app` | `wiot-demo` | viewer |

Agent key header: `X-API-Key: wiot-agent-dev-key`

## Quick curl checks

```powershell
# Health
curl http://127.0.0.1:8000/health

# Login
curl -X POST http://127.0.0.1:8000/api/v1/auth/login -H "Content-Type: application/json" -d "{\"email\":\"admin@wiot.app\",\"password\":\"wiot-demo\"}"

# Devices (replace TOKEN)
curl http://127.0.0.1:8000/api/v1/devices -H "Authorization: Bearer TOKEN"
```

## Endpoints (v1)

| Method | Path | Auth |
|--------|------|------|
| GET | `/health` | public |
| POST | `/api/v1/auth/login` | public |
| GET | `/api/v1/auth/me` | JWT |
| POST | `/api/v1/auth/logout` | JWT |
| GET | `/api/v1/devices` | JWT |
| GET | `/api/v1/devices/{id}` | JWT |
| GET | `/api/v1/devices/{id}/metrics` | JWT |
| GET | `/api/v1/devices/{id}/apps` | JWT |
| GET/POST | `/api/v1/devices/{id}/commands` | JWT (POST admin) |
| POST | `/api/v1/telemetry/batch` | `X-API-Key` |
| GET | `/api/v1/alerts` | JWT |
| POST | `/api/v1/alerts/{id}/acknowledge` | JWT admin |
| GET | `/api/v1/users` | JWT admin |

Response envelope: `{ "ok": true, "data": ... }` or `{ "ok": false, "error": { "code", "message" } }`.

See `docs/AGENT_API_CONTRACT.md` for teammate agent integration notes.

## Smoke check

With the API running on port 8000:

```powershell
.\.venv\Scripts\python.exe scripts\smoke.py
```

## Realtime (Phase 3)

API notifies `services/realtime` after writes when:

```
WIOT_REALTIME_ENABLED=true
WIOT_REALTIME_URL=http://127.0.0.1:8010
WIOT_REALTIME_NOTIFY_KEY=wiot-realtime-notify-dev-key
```

If realtime is down, API writes still succeed (notify failures are logged only).

Events published: `device.updated`, `telemetry.batch`, `alert.acknowledged`, `command.updated`.
