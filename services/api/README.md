# wIoT API (`services/api`)

Portal FastAPI: JWT auth, Atlas fleet reads, alerts/CEP, command delivery to OS agent webhooks, and `portal_commands` history.

## What this service owns vs the OS agent

| Concern | Owner |
|---------|--------|
| Live telemetry **write** to Atlas | **osagent** backend (separate branch) |
| Device register (`webhook_url`) | **osagent** backend → Mongo `devices` |
| Fleet **read**, alerts, CEP, portal commands | **this API** |
| Demo ingest `POST /api/v1/telemetry/batch` | this API — **in-memory only** (smoke/demo) |

Contract for the agent teammate: [`docs/AGENT_API_CONTRACT.md`](docs/AGENT_API_CONTRACT.md).

## Layout

```
app/
  routers/        # HTTP adapters
  services/       # use-cases (devices, commands, alerts, diagnostics, …)
  repositories/   # memory + mongo (telemetry reader, alerts, portal_commands)
  schemas/        # Pydantic contracts (camelCase aliases for portal)
  security/       # passwords + JWT
  deps.py         # composition / auth dependencies
```

## Run

```powershell
cd services\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env   # if needed; or use repo-root MONGODB_URI
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API docs: http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health  
- Fleet diagnostics (admin): `GET /api/v1/diagnostics/fleet` or `python scripts/diagnose_fleet.py`

## Demo accounts

| Email | Password | Role | Display name |
|-------|----------|------|--------------|
| `admin@wiot.app` | `Admin@1233` | admin | Vishnu |
| `viewer@wiot.app` | `Viewer@123` | viewer | Ram |

Portal demo agent key (batch ingest only): `X-API-Key: wiot-agent-dev-key`

## Important env

See `.env.example`. Common keys:

- `WIOT_MONGODB_URI` / root `MONGODB_URI` — Atlas reads + `portal_commands` + `portal_users` + webhook registry
- `WIOT_WEBHOOK_AUTH_TOKEN` — must match agent `WEBHOOK_AUTH_TOKEN` when set
- `WIOT_OTA_ALLOWED_HOSTS` — optional portal pre-check for OTA package hosts
- `WIOT_SECRET_KEY` — **must match** realtime (JWT + Socket.IO); changing it logs everyone out
- `WIOT_REALTIME_URL` / `WIOT_REALTIME_NOTIFY_KEY`
- `NOTEIFY_API_KEY` / `NOTEIFY_EMAIL_URL` — email OTP + forgot-password temp mail (server-side only; never `VITE_*`)
- `WIOT_OTP_DRY_RUN=true` — local smoke only (never production)

## Endpoints (v1, selected)

| Method | Path | Auth |
|--------|------|------|
| GET | `/health` | public |
| POST | `/api/v1/auth/login` | public |
| POST | `/api/v1/auth/register` | public (sends email OTP; no user yet) |
| POST | `/api/v1/auth/register/verify` | public (creates user after OTP) |
| POST | `/api/v1/auth/register/resend` | public |
| POST | `/api/v1/auth/forgot-password` | public (emails temporary password) |
| POST | `/api/v1/auth/otp/request` | public |
| POST | `/api/v1/auth/otp/verify` | public |
| GET/PATCH | `/api/v1/auth/me` | JWT (PATCH = display name) |
| POST | `/api/v1/auth/change-password` | JWT |
| GET | `/api/v1/portal/branding` | public |
| PATCH | `/api/v1/portal/branding` | JWT admin |
| GET | `/api/v1/devices` | JWT |
| GET/PATCH/DELETE | `/api/v1/devices/{id}` | JWT (mutate admin) |
| GET | `/api/v1/devices/{id}/metrics` | JWT |
| GET | `/api/v1/devices/{id}/apps` | JWT |
| GET/POST | `/api/v1/devices/{id}/commands` | JWT (POST admin) |
| DELETE | `/api/v1/devices/{id}/commands/{commandId}` | JWT admin (history only) |
| POST | `/api/v1/telemetry/batch` | `X-API-Key` (memory demo) |
| GET | `/api/v1/alerts` | JWT |
| POST | `/api/v1/alerts/{id}/acknowledge` | JWT admin |
| GET/POST/PATCH | `/api/v1/cep/rules` | JWT admin |
| GET | `/api/v1/diagnostics/fleet` | JWT admin |
| GET | `/api/v1/users` | JWT admin |

Response envelope: `{ "ok": true, "data": ... }` or `{ "ok": false, "error": { "code", "message" } }`.

## Smoke check

With the API running on port 8000:

```powershell
$env:PYTHONPATH='.'
python scripts/smoke.py
python scripts/diagnose_fleet.py
```

## Assistant

`POST`-backed chat is **data-backed** (devices/alerts intents). Generative LLM is out of scope until a provider is chosen; the service interface stays swappable.

Stability notes: repo-root `docs/STABILITY.md`.
