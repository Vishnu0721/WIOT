# Stability notes (current stack)

## Goals
- API stays up even if realtime is down
- Memory store is safe under concurrent requests
- Consistent error envelopes
- Predictable local startup (port checks)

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

## Stable run order
1. `.\scripts\start-api.ps1`
2. `.\scripts\start-realtime.ps1`
3. Portal: `cd apps\web; npm run dev`
4. Verify: `.\scripts\smoke-all.ps1`

## Still temporary (by design)
- Memory storage resets on API restart (Mongo = Phase 2)
- Portal still uses mock services (wiring = Phase 4)
