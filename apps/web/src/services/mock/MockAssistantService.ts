import {
  DeviceStatus,
  ok,
  type Alert,
  type AssistantChatReply,
  type AssistantDeviceRef,
  type Device,
  type ServiceResponse,
} from '@/domain/types'
import type { IAlertService, IAssistantService, IDeviceService } from '@/services/interfaces'
import { delay } from '@/services/mock/data'

const HELP =
  'I answer from live fleet data (no generative model yet). Try:\n' +
  '- Which devices are offline?\n' +
  '- Which devices are unhealthy / high CPU?\n' +
  '- List devices\n' +
  '- Show open alerts\n' +
  '- Status of <device name or hostname>'

function normalize(text: string): string {
  return text.trim().toLowerCase().replace(/\s+/g, ' ')
}

function deviceRef(device: Device): AssistantDeviceRef {
  return { id: device.id, name: device.name, path: `/devices/${device.id}` }
}

function formatDeviceLine(device: Device): string {
  return (
    `- **${device.name}** (\`${device.hostname}\`) — ${device.status}, ` +
    `CPU ${device.vitals.cpuPercent.toFixed(0)}%, memory ${device.vitals.memoryPercent.toFixed(0)}%`
  )
}

function matchDevice(devices: Device[], query: string): Device | null {
  const q = normalize(query)
  if (!q) return null
  const exact = devices.find(
    (d) =>
      normalize(d.id) === q ||
      normalize(d.name) === q ||
      normalize(d.hostname) === q ||
      normalize(d.name).includes(q) ||
      normalize(d.hostname).includes(q),
  )
  if (exact) return exact
  const tokens = q.split(/[^a-z0-9]+/).filter((t) => t.length >= 2)
  if (!tokens.length) return null
  let best: Device | null = null
  let bestScore = 0
  for (const device of devices) {
    const blob = `${device.id} ${device.name} ${device.hostname}`.toLowerCase()
    const score = tokens.reduce((n, t) => n + (blob.includes(t) ? 1 : 0), 0)
    if (score > bestScore) {
      bestScore = score
      best = device
    }
  }
  return bestScore > 0 ? best : null
}

function extractStatusQuery(message: string): string | null {
  const patterns = [
    /\bstatus of\s+(.+)$/i,
    /\bhow is\s+(.+)$/i,
    /\bhow's\s+(.+)$/i,
    /\btell me about\s+(.+)$/i,
    /\babout\s+(?:device\s+)?(.+)$/i,
    /\bdevice\s+(.+)$/i,
    /\bcheck\s+(.+)$/i,
  ]
  for (const pattern of patterns) {
    const match = message.trim().match(pattern)
    if (match?.[1]) return match[1].replace(/[?.!,]+$/, '').trim()
  }
  return null
}

/** Offline mock assistant — same intents as the API data-backed provider. */
export class MockAssistantService implements IAssistantService {
  private readonly devices: IDeviceService
  private readonly alerts: IAlertService
  private readonly cpuLimit: number
  private readonly memoryLimit: number

  constructor(
    devices: IDeviceService,
    alerts: IAlertService,
    cpuLimit = 90,
    memoryLimit = 90,
  ) {
    this.devices = devices
    this.alerts = alerts
    this.cpuLimit = cpuLimit
    this.memoryLimit = memoryLimit
  }

  async chat(message: string): Promise<ServiceResponse<AssistantChatReply>> {
    await delay()
    const text = message.trim()
    if (!text) {
      return ok({ reply: HELP, intent: 'help', devices: [], provider: 'data-backed-mock' })
    }

    const normalized = normalize(text)
    if (
      ['help', 'what can you', 'what do you', 'how do i', 'commands'].some((k) =>
        normalized.includes(k),
      )
    ) {
      return ok({ reply: HELP, intent: 'help', devices: [], provider: 'data-backed-mock' })
    }

    const devicesResult = await this.devices.listDevices()
    if (!devicesResult.ok) return devicesResult

    const devices = devicesResult.data
    const statusQ = extractStatusQuery(text)
    if (statusQ !== null) {
      return ok(this.answerStatus(devices, statusQ))
    }

    if (
      ['offline', 'not online', 'disconnected', 'unreachable'].some((k) =>
        normalized.includes(k),
      )
    ) {
      return ok(this.answerOffline(devices))
    }

    if (normalized.includes('alert')) {
      const alertsResult = await this.alerts.listAlerts()
      if (!alertsResult.ok) return alertsResult
      return ok(this.answerAlerts(alertsResult.data, devices))
    }

    if (
      [
        'unhealthy',
        'high cpu',
        'high memory',
        'degraded',
        'critical',
        'problem',
        'issues',
        'sick',
      ].some((k) => normalized.includes(k)) ||
      (normalized.includes('cpu') &&
        ['high', 'hot', 'above', 'over', 'spike'].some((w) => normalized.includes(w)))
    ) {
      return ok(this.answerUnhealthy(devices))
    }

    if (
      [
        'list device',
        'list devices',
        'show device',
        'show devices',
        'all device',
        'all devices',
        'fleet',
        'inventory',
        'how many device',
      ].some((k) => normalized.includes(k)) ||
      normalized === 'devices' ||
      normalized === 'device list'
    ) {
      return ok(this.answerList(devices))
    }

    return ok({
      reply: `I am not sure what you mean yet.\n\n${HELP}`,
      intent: 'unknown',
      devices: [],
      provider: 'data-backed-mock',
    })
  }

  private answerList(devices: Device[]): AssistantChatReply {
    if (!devices.length) {
      return {
        reply: 'No devices found in the fleet yet.',
        intent: 'list_devices',
        devices: [],
        provider: 'data-backed-mock',
      }
    }
    return {
      reply: [`Found **${devices.length}** device(s):`, '', ...devices.map(formatDeviceLine)].join(
        '\n',
      ),
      intent: 'list_devices',
      devices: devices.map(deviceRef),
      provider: 'data-backed-mock',
    }
  }

  private answerOffline(devices: Device[]): AssistantChatReply {
    const offline = devices.filter((d) => d.status === DeviceStatus.Offline)
    if (!offline.length) {
      return {
        reply: 'All devices currently report online (or degraded) — none are offline.',
        intent: 'offline_devices',
        devices: [],
        provider: 'data-backed-mock',
      }
    }
    return {
      reply: [
        `**${offline.length}** offline device(s):`,
        '',
        ...offline.map(formatDeviceLine),
      ].join('\n'),
      intent: 'offline_devices',
      devices: offline.map(deviceRef),
      provider: 'data-backed-mock',
    }
  }

  private answerUnhealthy(devices: Device[]): AssistantChatReply {
    const unhealthy = devices.filter(
      (d) =>
        d.status === DeviceStatus.Offline ||
        d.status === DeviceStatus.Degraded ||
        d.vitals.cpuPercent >= this.cpuLimit ||
        d.vitals.memoryPercent >= this.memoryLimit,
    )
    if (!unhealthy.length) {
      return {
        reply:
          `No unhealthy devices right now ` +
          `(thresholds: CPU >= ${this.cpuLimit}%, memory >= ${this.memoryLimit}%, ` +
          'or status offline/degraded).',
        intent: 'unhealthy_devices',
        devices: [],
        provider: 'data-backed-mock',
      }
    }
    return {
      reply: [
        `**${unhealthy.length}** unhealthy device(s) ` +
          `(offline/degraded or CPU >= ${this.cpuLimit}% / memory >= ${this.memoryLimit}%):`,
        '',
        ...unhealthy.map(formatDeviceLine),
      ].join('\n'),
      intent: 'unhealthy_devices',
      devices: unhealthy.map(deviceRef),
      provider: 'data-backed-mock',
    }
  }

  private answerAlerts(alerts: Alert[], devices: Device[]): AssistantChatReply {
    const openAlerts = alerts.filter((a) => !a.acknowledged)
    if (!openAlerts.length) {
      return {
        reply: 'There are no open alerts.',
        intent: 'open_alerts',
        devices: [],
        provider: 'data-backed-mock',
      }
    }
    const byId = new Map(devices.map((d) => [d.id, d]))
    const lines = [`**${openAlerts.length}** open alert(s):`, '']
    const refs: AssistantDeviceRef[] = []
    const seen = new Set<string>()
    for (const alert of [...openAlerts].sort(
      (a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
    ).slice(0, 20)) {
      lines.push(
        `- [${alert.severity}] **${alert.title}** — ${alert.deviceName}: ${alert.message}`,
      )
      if (!seen.has(alert.deviceId)) {
        const device = byId.get(alert.deviceId)
        refs.push(
          device
            ? deviceRef(device)
            : {
                id: alert.deviceId,
                name: alert.deviceName,
                path: `/devices/${alert.deviceId}`,
              },
        )
        seen.add(alert.deviceId)
      }
    }
    return {
      reply: lines.join('\n'),
      intent: 'open_alerts',
      devices: refs,
      provider: 'data-backed-mock',
    }
  }

  private answerStatus(devices: Device[], query: string): AssistantChatReply {
    const device = matchDevice(devices, query)
    if (!device) {
      return {
        reply: `I could not find a device matching "${query}".`,
        intent: 'device_status',
        devices: [],
        provider: 'data-backed-mock',
      }
    }
    return {
      reply: [
        `**${device.name}**`,
        `- Hostname: \`${device.hostname}\``,
        `- Platform: ${device.platform}`,
        `- Status: ${device.status}`,
        `- CPU: ${device.vitals.cpuPercent.toFixed(1)}%`,
        `- Memory: ${device.vitals.memoryPercent.toFixed(1)}%`,
        `- Threads: ${device.vitals.threadCount}`,
        `- Network latency: ${device.vitals.networkLatencyMs.toFixed(0)} ms`,
        `- Running apps: ${device.vitals.runningAppCount}`,
      ].join('\n'),
      intent: 'device_status',
      devices: [deviceRef(device)],
      provider: 'data-backed-mock',
    }
  }
}
