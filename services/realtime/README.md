# wIoT Realtime (Part 2 — Phase 3)

Node.js + Socket.IO gateway. FastAPI notifies this service after writes; browsers subscribe with the same JWT.

Portal UI wiring is Phase 4 / P2 — browsers connect with JWT via `RealtimeProvider`.

## Run

```powershell
cd C:\Users\bv793\OneDrive\Documents\GitHub\WIOT\services\realtime
npm install
npm run dev
```

- Health: http://127.0.0.1:8010/health  
- Must use the **same** `WIOT_SECRET_KEY` as the API

## Architecture

```
Browser (JWT) --Socket.IO--> Realtime (8010)
                                  ^
FastAPI write --POST /internal/notify--+
                 (X-Realtime-Key)
```

## Events

| Event | When |
|-------|------|
| `device.updated` | Telemetry ingest updates a device |
| `telemetry.batch` | Telemetry batch accepted |
| `alert.acknowledged` | Admin acknowledges an alert |
| `command.updated` | Admin queues a command |

Also emits envelope on `realtime.event` for generic listeners.

## Socket auth

```js
import { io } from 'socket.io-client'
const socket = io('http://127.0.0.1:8010', {
  auth: { token: '<jwt from /api/v1/auth/login>' }
})
socket.on('realtime.ready', console.log)
socket.on('device.updated', console.log)
socket.emit('subscribe.device', 'dev-win-01', console.log)
```

## Internal notify (API → realtime)

```http
POST /internal/notify
X-Realtime-Key: wiot-realtime-notify-dev-key
Content-Type: application/json

{ "event": "device.updated", "deviceId": "dev-win-01", "payload": {} }
```

## Smoke

With API on `:8000` and realtime on `:8010`:

```powershell
npm run smoke
```
