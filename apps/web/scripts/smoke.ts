/**
 * Phase C + T4 smoke checks — domain helpers, mock services, nav mode reliability.
 * Run: npm run smoke
 */
import assert from 'node:assert/strict'
import {
  averageVital,
  countByStatus,
  formatPlatform,
  formatRelativeTime,
} from '../src/shared/lib/format.ts'
import {
  isOverlayNavMode,
  NAV_CLOSE_DELAY_MS,
  navCloseDelayMs,
  resolveNavMode,
} from '../src/shared/lib/navMode.ts'
import { createMockServices } from '../src/services/createServices.ts'
import {
  DevicePlatform,
  DeviceStatus,
  UserRole,
} from '../src/domain/types.ts'
import { MOCK_PASSWORD } from '../src/services/mock/data.ts'

async function main() {
  const sampleDevices = [
    {
      id: 'a',
      name: 'A',
      hostname: 'a',
      platform: DevicePlatform.Windows,
      status: DeviceStatus.Online,
      lastSeenAt: new Date().toISOString(),
      tags: [],
      vitals: {
        cpuPercent: 10,
        memoryPercent: 20,
        threadCount: 1,
        networkLatencyMs: 5,
        runningAppCount: 1,
      },
    },
    {
      id: 'b',
      name: 'B',
      hostname: 'b',
      platform: DevicePlatform.Linux,
      status: DeviceStatus.Offline,
      lastSeenAt: new Date(Date.now() - 3600_000).toISOString(),
      tags: [],
      vitals: {
        cpuPercent: 0,
        memoryPercent: 0,
        threadCount: 0,
        networkLatencyMs: 0,
        runningAppCount: 0,
      },
    },
  ]

  const counts = countByStatus(sampleDevices)
  assert.equal(counts.total, 2)
  assert.equal(counts.online, 1)
  assert.equal(counts.offline, 1)
  assert.equal(averageVital(sampleDevices, 'cpuPercent'), 10)
  assert.equal(formatPlatform(DevicePlatform.Windows), 'Windows')
  assert.equal(formatRelativeTime(new Date().toISOString()), 'just now')

  // Phase T4 — nav mode reliability contracts
  assert.equal(resolveNavMode(false, true), 'drawer')
  assert.equal(resolveNavMode(false, false), 'drawer')
  assert.equal(resolveNavMode(true, true), 'hover')
  assert.equal(resolveNavMode(true, false), 'pinned')
  assert.equal(isOverlayNavMode('drawer'), true)
  assert.equal(isOverlayNavMode('hover'), true)
  assert.equal(isOverlayNavMode('pinned'), false)
  assert.equal(navCloseDelayMs(false), NAV_CLOSE_DELAY_MS)
  assert.equal(navCloseDelayMs(true), 0)
  assert.ok(NAV_CLOSE_DELAY_MS >= 150 && NAV_CLOSE_DELAY_MS <= 250)

  const services = createMockServices()

  const badLogin = await services.auth.login({
    email: 'nobody@wiot.app',
    password: 'nope',
  })
  assert.equal(badLogin.ok, false)

  const adminLogin = await services.auth.login({
    email: 'admin@wiot.app',
    password: MOCK_PASSWORD,
  })
  assert.equal(adminLogin.ok, true)
  if (adminLogin.ok) {
    assert.equal(adminLogin.data.user.role, UserRole.Admin)
  }

  const devices = await services.devices.listDevices()
  assert.equal(devices.ok, true)
  if (devices.ok) {
    assert.ok(devices.data.length >= 4)
    const first = devices.data[0]
    const detail = await services.devices.getDevice(first.id)
    assert.equal(detail.ok, true)
    const history = await services.devices.getMetricHistory(first.id, 1)
    assert.equal(history.ok, true)
    if (history.ok) {
      assert.ok(history.data.length > 0)
    }
  }

  const missing = await services.devices.getDevice('does-not-exist')
  assert.equal(missing.ok, false)

  const alerts = await services.alerts.listAlerts()
  assert.equal(alerts.ok, true)
  if (alerts.ok) {
    const open = alerts.data.find((alert) => !alert.acknowledged)
    assert.ok(open)
    const acked = await services.alerts.acknowledgeAlert(open.id)
    assert.equal(acked.ok, true)
    if (acked.ok) {
      assert.equal(acked.data.acknowledged, true)
    }
  }

  const users = await services.users.listUsers()
  assert.equal(users.ok, true)
  if (users.ok) {
    assert.ok(users.data.some((user) => user.role === UserRole.Admin))
    assert.ok(users.data.some((user) => user.role === UserRole.Viewer))
  }

  // Phase P4 — data-backed assistant (mock provider)
  const help = await services.assistant.chat('help')
  assert.equal(help.ok, true)
  if (help.ok) {
    assert.equal(help.data.intent, 'help')
    assert.ok(help.data.provider.includes('data-backed'))
  }

  const offlineAsk = await services.assistant.chat('which devices are offline?')
  assert.equal(offlineAsk.ok, true)
  if (offlineAsk.ok) {
    assert.equal(offlineAsk.data.intent, 'offline_devices')
  }

  const listAsk = await services.assistant.chat('list devices')
  assert.equal(listAsk.ok, true)
  if (listAsk.ok) {
    assert.equal(listAsk.data.intent, 'list_devices')
    assert.ok(listAsk.data.devices.length >= 4)
  }

  const statusAsk = await services.assistant.chat('status of edge')
  assert.equal(statusAsk.ok, true)
  if (statusAsk.ok) {
    assert.equal(statusAsk.data.intent, 'device_status')
    assert.ok(statusAsk.data.devices.length >= 1)
  }

  const alertsAsk = await services.assistant.chat('show open alerts')
  assert.equal(alertsAsk.ok, true)
  if (alertsAsk.ok) {
    assert.equal(alertsAsk.data.intent, 'open_alerts')
  }

  console.log('Smoke checks passed (Phase C + T4 + P4 assistant).')
}

main().catch((error: unknown) => {
  console.error('Smoke checks failed.')
  console.error(error)
  process.exitCode = 1
})
