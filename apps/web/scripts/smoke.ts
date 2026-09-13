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
  DEFAULT_DEVICE_ACTION_CATALOG,
  isCommandAllowedForDevice,
  isLegacyCapabilities,
  mergeDeviceActionCatalog,
  resolveDeviceActions,
  toDeviceActionOverrides,
} from '../src/domain/deviceActions.ts'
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

  await services.auth.logout()
  const otpReq = await services.auth.requestOtp('admin@wiot.app')
  assert.equal(otpReq.ok, true)
  if (otpReq.ok) {
    assert.equal(otpReq.data.sent, true)
  }
  const otpBad = await services.auth.verifyOtp('admin@wiot.app', '000000')
  assert.equal(otpBad.ok, false)
  const otpOk = await services.auth.verifyOtp('admin@wiot.app', '424242')
  assert.equal(otpOk.ok, true)
  if (otpOk.ok) {
    assert.equal(otpOk.data.user.email, 'admin@wiot.app')
  }
  console.log('OTP mock request/verify ok')

  const profilePhoto =
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
  const profileUpdated = await services.auth.updateProfile({
    displayName: 'Nagen Sir',
    avatarDataUrl: profilePhoto,
  })
  assert.equal(profileUpdated.ok, true)
  if (profileUpdated.ok) {
    assert.equal(profileUpdated.data.displayName, 'Nagen Sir')
    assert.equal(profileUpdated.data.avatarDataUrl, profilePhoto)
  }
  const profileRestored = await services.auth.updateProfile({
    displayName: 'Vishnu',
    avatarDataUrl: null,
  })
  assert.equal(profileRestored.ok, true)
  if (profileRestored.ok) {
    assert.equal(profileRestored.data.displayName, 'Vishnu')
    assert.equal(profileRestored.data.avatarDataUrl ?? null, null)
  }
  console.log('Phase D profile name/photo mock ok')

  await services.auth.logout()
  const secondAdmin = await services.auth.register({
    email: 'secondadmin@wiot.app',
    password: 'AdminNew@12',
    displayName: 'Second Admin',
    role: UserRole.Admin,
  })
  assert.equal(secondAdmin.ok, false)

  const newViewer = await services.auth.register({
    email: 'newviewer@wiot.app',
    password: 'ViewerNew@1',
    displayName: 'New Viewer',
    role: UserRole.Viewer,
  })
  assert.equal(newViewer.ok, true)
  const verifyReg = await services.auth.verifyRegister(
    'newviewer@wiot.app',
    '424242',
  )
  assert.equal(verifyReg.ok, true)
  await services.auth.logout()

  const forgot = await services.auth.forgotPassword('viewer@wiot.app')
  assert.equal(forgot.ok, true)
  const { peekMockTempPassword } = await import(
    '../src/services/mock/MockAuthService.ts'
  )
  const temp = peekMockTempPassword('viewer@wiot.app')
  assert.ok(temp)
  const tempLogin = await services.auth.login({
    email: 'viewer@wiot.app',
    password: temp!,
  })
  assert.equal(tempLogin.ok, true)
  if (tempLogin.ok) {
    assert.equal(tempLogin.data.user.mustChangePassword, true)
  }
  const changed = await services.auth.changePassword(temp!, 'Viewer@Changed1')
  assert.equal(changed.ok, true)
  if (changed.ok) {
    assert.equal(changed.data.mustChangePassword, false)
  }

  await services.auth.logout()
  const forgot2 = await services.auth.forgotPassword('newviewer@wiot.app')
  assert.equal(forgot2.ok, true)
  const otpAfterForgot = await services.auth.requestOtp('newviewer@wiot.app')
  assert.equal(otpAfterForgot.ok, true)
  const otpLogin = await services.auth.verifyOtp('newviewer@wiot.app', '424242')
  assert.equal(otpLogin.ok, true)
  if (otpLogin.ok) {
    assert.equal(otpLogin.data.user.mustChangePassword, true)
  }
  const changedBlank = await services.auth.changePassword('', 'Viewer@AfterOtp1')
  assert.equal(changedBlank.ok, true)
  if (changedBlank.ok) {
    assert.equal(changedBlank.data.mustChangePassword, false)
  }

  await services.auth.logout()
  const adminAgain = await services.auth.login({
    email: 'admin@wiot.app',
    password: MOCK_PASSWORDS['admin@wiot.app'],
  })
  assert.equal(adminAgain.ok, true)
  const branded = await services.auth.updateBranding({ portalName: 'wIoT Lab' })
  assert.equal(branded.ok, true)
  const listed = await services.users.listUsers()
  assert.equal(listed.ok, true)
  if (listed.ok) {
    assert.ok(listed.data.some((user) => user.email === 'newviewer@wiot.app'))
    const viewer = listed.data.find((user) => user.email === 'newviewer@wiot.app')
    assert.ok(viewer)
    const removed = await services.users.deleteUser(viewer!.id)
    assert.equal(removed.ok, true)
    const listedAfter = await services.users.listUsers()
    assert.equal(listedAfter.ok, true)
    if (listedAfter.ok) {
      assert.equal(
        listedAfter.data.some((user) => user.email === 'newviewer@wiot.app'),
        false,
      )
    }
    // Restore viewer for later password/OTP checks in this smoke.
    const reReg = await services.auth.register({
      email: 'newviewer@wiot.app',
      password: 'ViewerNew@1',
      displayName: 'New Viewer',
      role: UserRole.Viewer,
    })
    assert.equal(reReg.ok, true)
    const reVerify = await services.auth.verifyRegister(
      'newviewer@wiot.app',
      '424242',
    )
    assert.equal(reVerify.ok, true)
    await services.auth.logout()
    const adminBack = await services.auth.login({
      email: 'admin@wiot.app',
      password: MOCK_PASSWORDS['admin@wiot.app'],
    })
    assert.equal(adminBack.ok, true)
  }

  const emailReq = await services.auth.requestEmailChange('admin.new@wiot.app')
  assert.equal(emailReq.ok, true)
  const emailVerify = await services.auth.verifyEmailChange(
    'admin.new@wiot.app',
    '424242',
  )
  assert.equal(emailVerify.ok, true)
  if (emailVerify.ok) {
    assert.equal(emailVerify.data.loggedOut, true)
  }
  const sessionAfter = await services.auth.getSession()
  assert.equal(sessionAfter.ok, true)
  if (sessionAfter.ok) {
    assert.equal(sessionAfter.data, null)
  }
  const oldAdminLogin = await services.auth.login({
    email: 'admin@wiot.app',
    password: MOCK_PASSWORDS['admin@wiot.app'],
  })
  assert.equal(oldAdminLogin.ok, false)
  const newAdminLogin = await services.auth.login({
    email: 'admin.new@wiot.app',
    password: MOCK_PASSWORDS['admin@wiot.app'],
  })
  assert.equal(newAdminLogin.ok, true)

  console.log('Phase 5 register / forgot / branding / email-change mock ok')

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

  // Phase 0 — device action catalog resolver (no UI wiring yet)
  assert.ok(DEFAULT_DEVICE_ACTION_CATALOG.actions.length >= 6)
  assert.ok(
    !DEFAULT_DEVICE_ACTION_CATALOG.actions.some((a) => a.id === 'shutdown'),
  )
  const shutdownOverride = mergeDeviceActionCatalog(
    DEFAULT_DEVICE_ACTION_CATALOG,
    [
      {
        id: 'shutdown',
        label: 'Shutdown',
        enabled: true,
        commandType: CommandType.Shutdown,
        platforms: [DevicePlatform.Windows],
      },
    ],
  )
  assert.ok(!shutdownOverride.actions.some((a) => a.id === 'shutdown'))
  assert.equal(isLegacyCapabilities(undefined), true)
  assert.equal(isLegacyCapabilities(null), true)
  assert.equal(isLegacyCapabilities({}), false)

  const legacyWindows = {
    id: 'dev-win-legacy',
    platform: DevicePlatform.Windows,
    tags: ['office'],
  }
  const legacyLinux = {
    id: 'dev-lin-legacy',
    platform: DevicePlatform.Linux,
    tags: ['edge'],
  }

  const adminWinLegacy = resolveDeviceActions({
    device: legacyWindows,
    role: UserRole.Admin,
  })
  assert.deepEqual(
    adminWinLegacy.map((a) => a.commandType),
    [
      CommandType.Restart,
      CommandType.Ota,
      CommandType.RdpReset,
      CommandType.ExecuteShell,
      CommandType.StartProcess,
      CommandType.FreeCpu,
    ],
  )

  const adminLinLegacy = resolveDeviceActions({
    device: legacyLinux,
    role: UserRole.Admin,
  })
  assert.ok(!adminLinLegacy.some((a) => a.commandType === CommandType.RdpReset))
  assert.ok(adminLinLegacy.some((a) => a.commandType === CommandType.Restart))

  const viewerActions = resolveDeviceActions({
    device: legacyWindows,
    role: UserRole.Viewer,
  })
  assert.deepEqual(
    viewerActions.map((a) => a.commandType),
    [CommandType.RdpReset, CommandType.FreeCpu],
  )

  const noRestartDevice = {
    id: 'dev-lin-gated',
    platform: DevicePlatform.Linux,
    tags: ['edge'],
    capabilities: {
      restart: false,
      ota: true,
      shell: true,
      process: true,
      free_cpu: true,
    },
  }
  const gated = resolveDeviceActions({
    device: noRestartDevice,
    role: UserRole.Admin,
  })
  assert.ok(!gated.some((a) => a.commandType === CommandType.Restart))
  assert.ok(gated.some((a) => a.commandType === CommandType.Ota))
  assert.equal(
    isCommandAllowedForDevice(CommandType.Restart, {
      device: noRestartDevice,
      role: UserRole.Admin,
    }),
    false,
  )

  // Viewer-safe actions stay visible when capability keys are missing
  // (partial maps) — explicit false still denies.
  const partialCapsWindows = {
    id: 'dev-win-partial',
    platform: DevicePlatform.Windows,
    tags: ['office'],
    capabilities: {
      restart: true,
      ota: true,
    },
  }
  const viewerPartial = resolveDeviceActions({
    device: partialCapsWindows,
    role: UserRole.Viewer,
  })
  assert.deepEqual(
    viewerPartial.map((a) => a.commandType),
    [CommandType.RdpReset, CommandType.FreeCpu],
  )
  const viewerDenied = resolveDeviceActions({
    device: {
      ...partialCapsWindows,
      capabilities: { rdp: false, free_cpu: false },
    },
    role: UserRole.Viewer,
  })
  assert.equal(viewerDenied.length, 0)

  const excluded = resolveDeviceActions({
    device: {
      id: 'dev-win-01',
      platform: DevicePlatform.Windows,
      tags: ['office'],
    },
    role: UserRole.Admin,
    overrides: [
      {
        id: 'restart',
        excludeDeviceIds: ['dev-win-01'],
      },
    ],
  })
  assert.ok(!excluded.some((a) => a.id === 'restart'))

  const tagExcluded = resolveDeviceActions({
    device: {
      id: 'dev-x',
      platform: DevicePlatform.Linux,
      tags: ['no-shell'],
    },
    role: UserRole.Admin,
    overrides: [
      {
        id: 'execute_shell',
        excludeTags: ['no-shell'],
      },
    ],
  })
  assert.ok(!tagExcluded.some((a) => a.id === 'execute_shell'))

  const merged = mergeDeviceActionCatalog(DEFAULT_DEVICE_ACTION_CATALOG, [
    { id: 'restart', label: 'Reboot host', enabled: true },
  ])
  const renamed = merged.actions.find((a) => a.id === 'restart')
  assert.equal(renamed?.label, 'Reboot host')

  // Phase 3 — API DTO → merge patches
  const fromApi = toDeviceActionOverrides([
    { id: 'ota', label: 'Stage OTA', enabled: false },
    { id: 'restart', enabled: true },
  ])
  const withApi = mergeDeviceActionCatalog(
    DEFAULT_DEVICE_ACTION_CATALOG,
    fromApi,
  )
  assert.equal(
    withApi.actions.find((a) => a.id === 'ota')?.enabled,
    false,
  )
  assert.equal(
    withApi.actions.find((a) => a.id === 'ota')?.label,
    'Stage OTA',
  )

  const mockOverrides = await services.auth.updateDeviceActionOverrides([
    { id: 'free_cpu', label: 'Cool down CPU', enabled: true },
  ])
  assert.equal(mockOverrides.ok, true)
  if (mockOverrides.ok) {
    assert.equal(mockOverrides.data.overrides[0]?.label, 'Cool down CPU')
  }
  const cleared = await services.auth.updateDeviceActionOverrides([])
  assert.equal(cleared.ok, true)

  console.log(
    'Smoke checks passed (Phase D + Phase C + T4 + P4 + Phase 0–3 actions).',
  )
}

main().catch((error: unknown) => {
  console.error('Smoke checks failed.')
  console.error(error)
  process.exitCode = 1
})
