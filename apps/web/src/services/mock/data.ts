import {
  AlertSeverity,
  DevicePlatform,
  DeviceStatus,
  MetricKind,
  UserRole,
  type Alert,
  type Device,
  type MetricSample,
  type RunningApp,
  type User,
} from '@/domain/types'

export const MOCK_PASSWORDS: Record<string, string> = {
  'admin@wiot.app': 'Admin@1233',
  'viewer@wiot.app': 'Viewer@123',
}

export const mockUsers: User[] = [
  {
    id: 'user-admin',
    email: 'admin@wiot.app',
    displayName: 'Vishnu',
    role: UserRole.Admin,
    createdAt: '2026-01-10T09:00:00.000Z',
  },
  {
    id: 'user-viewer',
    email: 'viewer@wiot.app',
    displayName: 'Ram',
    role: UserRole.Viewer,
    createdAt: '2026-02-14T11:30:00.000Z',
  },
]

export const mockDevices: Device[] = [
  {
    id: 'dev-win-01',
    name: 'Ops Workstation',
    hostname: 'WIN-OPS-01',
    platform: DevicePlatform.Windows,
    status: DeviceStatus.Online,
    lastSeenAt: new Date().toISOString(),
    tags: ['office', 'windows'],
    vitals: {
      cpuPercent: 42,
      memoryPercent: 61,
      threadCount: 1842,
      networkLatencyMs: 28,
      runningAppCount: 24,
      rdpSessionCount: 1,
    },
  },
  {
    id: 'dev-lin-01',
    name: 'Edge Gateway',
    hostname: 'rpi-gateway-01',
    platform: DevicePlatform.Linux,
    status: DeviceStatus.Online,
    lastSeenAt: new Date().toISOString(),
    tags: ['edge', 'linux', 'pi'],
    vitals: {
      cpuPercent: 18,
      memoryPercent: 47,
      threadCount: 312,
      networkLatencyMs: 41,
      runningAppCount: 11,
    },
  },
  {
    id: 'dev-lin-02',
    name: 'Build Server',
    hostname: 'linux-ci-02',
    platform: DevicePlatform.Linux,
    status: DeviceStatus.Degraded,
    lastSeenAt: new Date(Date.now() - 4 * 60_000).toISOString(),
    tags: ['ci', 'linux'],
    vitals: {
      cpuPercent: 88,
      memoryPercent: 79,
      threadCount: 4201,
      networkLatencyMs: 95,
      runningAppCount: 36,
    },
  },
  {
    id: 'dev-win-02',
    name: 'Lab Desktop',
    hostname: 'WIN-LAB-02',
    platform: DevicePlatform.Windows,
    status: DeviceStatus.Offline,
    lastSeenAt: new Date(Date.now() - 2 * 60 * 60_000).toISOString(),
    tags: ['lab', 'windows'],
    vitals: {
      cpuPercent: 0,
      memoryPercent: 0,
      threadCount: 0,
      networkLatencyMs: 0,
      runningAppCount: 0,
      rdpSessionCount: 0,
    },
  },
]

export const mockAlerts: Alert[] = [
  {
    id: 'alert-01',
    deviceId: 'dev-lin-02',
    deviceName: 'Build Server',
    severity: AlertSeverity.Critical,
    title: 'CPU above threshold',
    message: 'CPU utilization stayed above 85% for 10 minutes.',
    createdAt: new Date(Date.now() - 12 * 60_000).toISOString(),
    acknowledged: false,
  },
  {
    id: 'alert-02',
    deviceId: 'dev-win-02',
    deviceName: 'Lab Desktop',
    severity: AlertSeverity.Warning,
    title: 'Device offline',
    message: 'No heartbeat received for more than 30 minutes.',
    createdAt: new Date(Date.now() - 45 * 60_000).toISOString(),
    acknowledged: false,
  },
  {
    id: 'alert-03',
    deviceId: 'dev-win-01',
    deviceName: 'Ops Workstation',
    severity: AlertSeverity.Info,
    title: 'RDP session started',
    message: 'A remote desktop session was detected on this host.',
    createdAt: new Date(Date.now() - 3 * 60 * 60_000).toISOString(),
    acknowledged: true,
  },
]

const appsByDevice: Record<string, RunningApp[]> = {
  'dev-win-01': [
    { name: 'chrome.exe', pid: 4212, cpuPercent: 12.4, memoryMb: 820 },
    { name: 'Code.exe', pid: 5100, cpuPercent: 8.1, memoryMb: 640 },
    { name: 'explorer.exe', pid: 1204, cpuPercent: 1.2, memoryMb: 110 },
  ],
  'dev-lin-01': [
    { name: 'node', pid: 882, cpuPercent: 3.2, memoryMb: 96 },
    { name: 'mosquitto', pid: 501, cpuPercent: 0.4, memoryMb: 18 },
    { name: 'sshd', pid: 640, cpuPercent: 0.1, memoryMb: 8 },
  ],
  'dev-lin-02': [
    { name: 'dockerd', pid: 990, cpuPercent: 22.0, memoryMb: 410 },
    { name: 'java', pid: 2044, cpuPercent: 41.5, memoryMb: 1200 },
    { name: 'nginx', pid: 711, cpuPercent: 1.1, memoryMb: 42 },
  ],
  'dev-win-02': [],
}

export function getMockRunningApps(deviceId: string): RunningApp[] {
  return appsByDevice[deviceId] ?? []
}

/** Generate a short synthetic history for dashboard charts (Phase B). */
export function buildMockMetricHistory(
  device: Device,
  hours = 6,
): MetricSample[] {
  const samples: MetricSample[] = []
  const points = hours * 6
  const now = Date.now()

  for (let i = points; i >= 0; i -= 1) {
    const recordedAt = new Date(now - i * 10 * 60_000).toISOString()
    const wobble = Math.sin(i / 3) * 8

    samples.push(
      {
        deviceId: device.id,
        kind: MetricKind.Cpu,
        value: clamp(device.vitals.cpuPercent + wobble, 0, 100),
        unit: '%',
        recordedAt,
      },
      {
        deviceId: device.id,
        kind: MetricKind.Memory,
        value: clamp(device.vitals.memoryPercent + wobble / 2, 0, 100),
        unit: '%',
        recordedAt,
      },
      {
        deviceId: device.id,
        kind: MetricKind.NetworkLatency,
        value: Math.max(1, device.vitals.networkLatencyMs + wobble),
        unit: 'ms',
        recordedAt,
      },
    )
  }

  return samples
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.round(value * 10) / 10))
}

/** Simulated network latency for reliability of loading states. */
export function delay(ms = 280): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms)
  })
}
