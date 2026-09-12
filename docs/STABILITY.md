# Stability notes (current stack)

## Goals
- API stays up even if realtime is down
- Memory store is safe under concurrent requests
- Consistent error envelopes
- Predictable local startup (port checks)
- Command delivery fails clearly when the agent webhook is missing/unreachable

## Hardening applied
- API `.env` resolved from package root (not process cwd)
- Shared httpx client + batched realtime notify
- Thread lock on in-memory repositories
- Global API exception handler (no raw stack traces to clients)
- API lifespan closes realtime HTTP client cleanly
- `/health` reports realtime reachability (`ok` | `degraded`)
- Realtime validates notify payloads (single or `events[]`)
- Socket.IO ping/timeouts + graceful shutdown
- Start scripts refuse busy ports instead of silent bind failures
- Command delivery default: **queue** mode (pending in `portal_commands`; agent poll + ACK). Set `WIOT_COMMAND_DELIVERY_MODE=webhook` for legacy push-only.
- Fleet diagnostics notes include webhook registry readiness (`devices` collection)
- Realtime notify uses a 20s circuit breaker so a down socket service does not stall commands
- Fleet disk cache survives OneDrive file locks (in-place overwrite + rate-limited warnings)
- Device registry index ensure ignores an existing unique `device_id` index
- Portal HTTP client: GET coalescing, request timeouts, 401 clears the session
- Command path (Render): browser → portal API (JWT + admin role) → Render with
  server-side `WIOT_COMMAND_BACKEND_TOKEN`; never put the admin token in `VITE_*`
- Command backend proxy: shared httpx client, connect retries, POST retries only on
  gateway blips without a `command_id` (Render cold start), warm-up on API start
- Vite proxy returns JSON `API_UNAVAILABLE` instead of opaque Bad Gateway when :8000 is down
- Portal `ApiClient` auto-retries GET on 502/503/network blips
- `useAsyncResource` keeps last good data on background refresh failures (poll blips)
- Email OTP (Noteify): hashed single-use codes, TTL, rate limit, max attempts; failed sends revoke the challenge; dry-run blocked when `WIOT_ENV=production`
- Forgot password: temporary password emailed via Noteify; `mustChangePassword` until Settings change; dry-run stores temp for offline smoke
- Register: Admin or Viewer only; at most one Admin; anyone may register as Viewer
- Settings: profile + password for all; portal name/logo for Admin
- Public home (`/`) + Password/Code login; Noteify keys only in `services/api/.env`

## Stable run order
1. `.\scripts\start-api.ps1`
2. `.\scripts\start-realtime.ps1`
3. Portal: `cd apps\web; npm run dev` (with `VITE_USE_API=true`)
4. Verify: `.\scripts\smoke-all.ps1`
5. Optional: `GET /api/v1/diagnostics/fleet` (admin) — check webhook_url / `device_name` notes

## Restart delivery checklist
1. `MONGODB_URI` / `WIOT_MONGODB_URI` set on the API
2. Mongo `devices` row has non-empty `webhook_url` for the target agent
3. Agent webhook listener is running and **reachable from the API host**
4. If the agent sets `WEBHOOK_AUTH_TOKEN`, set the same value as `WIOT_WEBHOOK_AUTH_TOKEN` (or root `WEBHOOK_AUTH_TOKEN`)
5. Portal login as admin → device page → **Send command**

## Still temporary (by design)
- Portal `POST /api/v1/telemetry/batch` is not the Atlas write path (agents use osagent ingest)
- No user invite / password-change UI yet (demo accounts only; durable in Mongo when configured)
- Assistant route is not mounted in the portal UI
- OTA succeeds only when the agent allow-lists the package host; RDP succeeds only when the agent allow-lists `rdp_reset`
- Shell / start_process / free_cpu require matching agent allow-list entries or delivery fails clearly
- OTP challenges are in-process (single API worker); multi-instance deploys need sticky sessions or a shared store

## Phase map (portal track)

| Phase | Topic | Status |
|-------|--------|--------|
| 0 | Restart ops readiness + recent commands | Done |
| 1 | `portal_commands` history | Done |
| 2 | Dual-backend identity / docs | Done |
| 3 | Durable `portal_users` | Done |
| 4 | CEP UI + `cep_streaks` | Done |
| 5 | OTA / RDP portal delivery | Done |
| 6 | Docs / copy polish | Done |
| — | Public home + Noteify email code login | Done |
| — | Register (1 admin) + forgot temp password + Settings branding | Done |

## Auth durability (Phase 3)
- With Mongo configured, users live in **`portal_users`** (seeded once with admin/viewer when empty)
- Without Mongo, users stay in the in-memory demo seed (reset on API restart)
- Keep **`WIOT_SECRET_KEY` identical** on API and realtime — changing it invalidates all JWTs / Socket.IO sessions
- Demo passwords: `Admin@1233` (admin) / `Viewer@123` (viewer) for seeded accounts; existing Mongo rows are only upgraded from the old shared `wiot-demo` password and never overwritten if the client already changed them
- Email code login: `POST /api/v1/auth/otp/request` + `/otp/verify` via Noteify (`NOTEIFY_API_KEY` in API `.env` only)

## Command history (Phase 1)
- With Mongo configured, commands are stored in `portal_commands` (portal-owned; separate from osagent `commands`)
- Memory mode still keeps commands in-process only
- Device page **Recent commands** reads `GET /api/v1/devices/{id}/commands`

## Identity / dual backend (Phase 2)
- Live telemetry is written by the **osagent** stack to Atlas; this API **reads** the same DB
- Agents must send **`device_name`** (hostname) on every upload — UUID-only docs show as Unnamed device
- Verify: `python services/api/scripts/diagnose_fleet.py` or `GET /api/v1/diagnostics/fleet`
- Do **not** treat portal `POST /telemetry/batch` as production ingest (memory-only demo)

## CEP UI + durable streaks (Phase 4)
- Admins manage rules under Settings → CEP alert rules (`/api/v1/cep/rules`)
- Consecutive-eval counters persist in Mongo `cep_streaks` (survives API restart; memory fallback on write errors)
- Supported metrics remain CPU %, memory %, offline seconds only

## Commands OTA / RDP / process (Phase 5)
- OTA: portal collects version / HTTPS URL / sha256 → agent `ota_update` (agent `ALLOWED_OTA_HOSTS` still required)
- Optional portal pre-check: `WIOT_OTA_ALLOWED_HOSTS`
- RDP: portal sends `rdp_reset` on Windows devices; agent must allow-list/implement that command or delivery fails clearly
- Shutdown + all process commands + shell/start/free_cpu map 1:1 to agent webhook commands
