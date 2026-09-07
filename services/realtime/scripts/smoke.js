import { io } from 'socket.io-client'

const API = process.env.WIOT_API_URL ?? 'http://127.0.0.1:8000'
const REALTIME = process.env.WIOT_REALTIME_URL ?? 'http://127.0.0.1:8010'
const NOTIFY_KEY =
  process.env.WIOT_REALTIME_NOTIFY_KEY ?? 'wiot-realtime-notify-dev-key'

async function jsonFetch(url, options = {}) {
  const response = await fetch(url, options)
  const body = await response.json()
  return { status: response.status, body }
}

function waitForEvent(socket, eventName, timeoutMs = 5000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(new Error(`Timed out waiting for ${eventName}`))
    }, timeoutMs)

    socket.once(eventName, (payload) => {
      clearTimeout(timer)
      resolve(payload)
    })
  })
}

async function main() {
  const health = await jsonFetch(`${REALTIME}/health`)
  if (!health.body?.ok) {
    throw new Error(`Realtime health failed: ${JSON.stringify(health.body)}`)
  }
  console.log('realtime health ok')

  const login = await jsonFetch(`${API}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      email: 'admin@wiot.app',
      password: 'Admin@1233',
    }),
  })
  if (!login.body?.ok) {
    throw new Error(`API login failed: ${JSON.stringify(login.body)}`)
  }
  const token = login.body.data.token
  console.log('api login ok')

  const socket = io(REALTIME, {
    auth: { token },
    transports: ['websocket'],
  })

  await waitForEvent(socket, 'realtime.ready')
  console.log('socket authenticated ok')

  const deviceEventPromise = waitForEvent(socket, 'device.updated')

  const notify = await jsonFetch(`${REALTIME}/internal/notify`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Realtime-Key': NOTIFY_KEY,
    },
    body: JSON.stringify({
      event: 'device.updated',
      deviceId: 'dev-win-01',
      payload: { source: 'smoke' },
    }),
  })
  if (!notify.body?.ok) {
    throw new Error(`Notify failed: ${JSON.stringify(notify.body)}`)
  }

  const event = await deviceEventPromise
  if (event?.deviceId !== 'dev-win-01') {
    throw new Error(`Unexpected event payload: ${JSON.stringify(event)}`)
  }
  console.log('device.updated broadcast ok')

  const telemetryPromise = waitForEvent(socket, 'telemetry.batch')
  const ingest = await jsonFetch(`${API}/api/v1/telemetry/batch`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': 'wiot-agent-dev-key',
    },
    body: JSON.stringify({
      deviceId: 'dev-win-01',
      status: 'online',
      vitals: {
        cpuPercent: 33,
        memoryPercent: 44,
        threadCount: 900,
        networkLatencyMs: 20,
        runningAppCount: 8,
        rdpSessionCount: 0,
      },
      readings: [{ kind: 'cpu', value: 33, unit: '%' }],
      batchId: `realtime-smoke-${Date.now()}`,
    }),
  })
  if (!ingest.body?.ok || !ingest.body.data?.accepted) {
    throw new Error(`Telemetry ingest failed: ${JSON.stringify(ingest.body)}`)
  }

  await telemetryPromise
  console.log('api→realtime telemetry.batch ok')

  socket.close()
  console.log('ALL PHASE 3 SMOKE CHECKS PASSED')
}

main().catch((error) => {
  console.error('Phase 3 smoke failed.')
  console.error(error)
  process.exitCode = 1
})
