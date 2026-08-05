/**
 * Phase C smoke checks — domain helpers + mock service contracts.
 * Run: npm run smoke
 */
import assert from 'node:assert/strict'
import {
  averageVital,
  countByStatus,
  formatPlatform,
  formatRelativeTime,
} from '../src/shared/lib/format.ts'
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

  console.log('Smoke checks passed.')
}

main().catch((error: unknown) => {
  console.error('Smoke checks failed.')
  console.error(error)
  process.exitCode = 1
})
