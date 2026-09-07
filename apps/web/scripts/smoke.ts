/**
 * Phase C + T4 smoke checks — domain helpers, mock services, nav mode reliability.
 * Run: npm run smoke
 */
import assert from 'node:assert/strict'
import {
  averageVital,
  countByStatus,
  fleetVitalAverage,
  formatPlatform,
  formatRelativeTime,
  newestTelemetryAt,
} from '../src/shared/lib/format.ts'
import {
  getDeviceLabel,
  humanizeAlertMessage,
  isTechnicalDeviceId,
  shortenTechnicalId,
} from '../src/shared/lib/deviceDisplay.ts'
import { dedupeAlertsByDeviceRule } from '../src/shared/lib/alertDedupe.ts'
import {
  isOverlayNavMode,
  NAV_CLOSE_DELAY_MS,
  navCloseDelayMs,
  resolveNavMode,
} from '../src/shared/lib/navMode.ts'
import { friendlyCommandNote } from '../src/shared/lib/commandNote.ts'
import { createMockServices } from '../src/services/createServices.ts'
import {
  AlertSeverity,
  CommandType,
  DevicePlatform,
  DeviceStatus,
  UserRole,
} from '../src/domain/types.ts'
import { MOCK_PASSWORDS } from '../src/services/mock/data.ts'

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
  assert.equal(fleetVitalAverage(sampleDevices, 'cpuPercent').mode, 'live')
  assert.equal(fleetVitalAverage(sampleDevices, 'cpuPercent').value, 10)
  const offlineOnly = sampleDevices.map((d) => ({
    ...d,
    status: DeviceStatus.Offline,
  }))
  const lastKnown = fleetVitalAverage(offlineOnly, 'cpuPercent')
  assert.equal(lastKnown.mode, 'last-known')
  assert.equal(lastKnown.value, 5)
  assert.ok(newestTelemetryAt(sampleDevices))
  assert.equal(formatPlatform(DevicePlatform.Windows), 'Windows')
  assert.equal(formatRelativeTime(new Date().toISOString()), 'just now')

  // A/B — readable device labels
  assert.equal(isTechnicalDeviceId('WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55'), true)
  assert.equal(isTechnicalDeviceId('B_Vishnu'), false)
  assert.equal(
    shortenTechnicalId('WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55'),
    'WIOT-db2c27a4…',
  )
  const named = getDeviceLabel({
    id: 'WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55',
    name: 'B_Vishnu',
  })
  assert.equal(named.displayName, 'B_Vishnu')
  assert.equal(named.isFallbackName, false)
  const unnamed = getDeviceLabel({
    id: 'WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55',
    name: 'WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55',
  })
  assert.equal(unnamed.displayName, 'Unnamed device')
  assert.equal(unnamed.isFallbackName, true)
  assert.equal(
    humanizeAlertMessage(
      'WIOT-db2c27a4-5a60-441c-8125-f40b76bc4b55 appears offline',
      unnamed,
    ),
    'Unnamed device appears offline',
  )

  const deduped = dedupeAlertsByDeviceRule([
    {
      id: 'a1',
      deviceId: 'dev-1',
      deviceName: 'A',
      severity: AlertSeverity.Warning,
      title: 'Device offline',
      message: 'first',
      createdAt: '2026-08-10T12:00:00.000Z',
      acknowledged: false,
      ruleId: 'rule-offline',
    },
    {
      id: 'a2',
      deviceId: 'dev-1',
      deviceName: 'A',
      severity: AlertSeverity.Warning,
      title: 'Device offline',
      message: 'second',
      createdAt: '2026-08-10T11:00:00.000Z',
      acknowledged: false,
      ruleId: 'rule-offline',
    },
  ])
  assert.equal(deduped.length, 1)
  assert.equal(deduped[0]?.id, 'a1')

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
    password: MOCK_PASSWORDS['admin@wiot.app'],
  })
  assert.equal(adminLogin.ok, true)
  if (adminLogin.ok) {
    assert.equal(adminLogin.data.user.role, UserRole.Admin)
    assert.equal(adminLogin.data.user.displayName, 'Vishnu')
  }

  const refused = friendlyCommandNote(
    'Could not reach agent webhook at http://localhost:5000/command: [WinError 10061] No connection could be made because the target machine actively refused it',
  )
  assert.ok(refused)
  assert.match(refused.summary, /Could not reach the agent/)
  assert.ok(refused.detail)

  const viewerLogin = await services.auth.login({
    email: 'viewer@wiot.app',
    password: MOCK_PASSWORDS['viewer@wiot.app'],
  })
  assert.equal(viewerLogin.ok, true)
  if (viewerLogin.ok) {
    assert.equal(viewerLogin.data.user.displayName, 'Ram')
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

  const queued = await services.devices.queueCommand('dev-win-01', {
    type: CommandType.Restart,
  })
  assert.equal(queued.ok, true)
  if (queued.ok) {
    const removed = await services.devices.deleteCommand(
      'dev-win-01',
      queued.data.id,
    )
    assert.equal(removed.ok, true)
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
