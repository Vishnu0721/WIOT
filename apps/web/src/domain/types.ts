/** Domain models for the wIoT portal. Pure data — no UI or I/O. */

export const UserRole = {
  Admin: 'admin',
  Viewer: 'viewer',
} as const

export type UserRole = (typeof UserRole)[keyof typeof UserRole]

export const DevicePlatform = {
  Windows: 'windows',
  Linux: 'linux',
} as const

export type DevicePlatform = (typeof DevicePlatform)[keyof typeof DevicePlatform]

export const DeviceStatus = {
  Online: 'online',
  Offline: 'offline',
  Degraded: 'degraded',
} as const

export type DeviceStatus = (typeof DeviceStatus)[keyof typeof DeviceStatus]

export const MetricKind = {
  Cpu: 'cpu',
  Memory: 'memory',
  Threads: 'threads',
  NetworkLatency: 'network_latency',
  UserApps: 'user_apps',
  RdpSessions: 'rdp_sessions',
} as const

export type MetricKind = (typeof MetricKind)[keyof typeof MetricKind]

export const AlertSeverity = {
  Info: 'info',
  Warning: 'warning',
  Critical: 'critical',
} as const

export type AlertSeverity = (typeof AlertSeverity)[keyof typeof AlertSeverity]

export const CepMetric = {
  CpuPercent: 'cpu_percent',
  MemoryPercent: 'memory_percent',
  OfflineSeconds: 'offline_seconds',
} as const

export type CepMetric = (typeof CepMetric)[keyof typeof CepMetric]

export const CepOperator = {
  Gt: 'gt',
  Gte: 'gte',
  Lt: 'lt',
  Lte: 'lte',
  Eq: 'eq',
} as const

export type CepOperator = (typeof CepOperator)[keyof typeof CepOperator]

export interface CepRule {
  id: string
  name: string
  metric: CepMetric
  operator: CepOperator
  threshold: number
  severity: AlertSeverity
  enabled: boolean
  consecutiveEvals: number
  createdAt: string
  updatedAt: string
}

export interface CepRuleCreateInput {
  name: string
  metric: CepMetric
  operator?: CepOperator
  threshold: number
  severity?: AlertSeverity
  enabled?: boolean
  consecutiveEvals?: number
}

export interface CepRulePatchInput {
  name?: string
  metric?: CepMetric
  operator?: CepOperator
  threshold?: number
  severity?: AlertSeverity
  enabled?: boolean
  consecutiveEvals?: number
}

export interface User {
  id: string
  email: string
  displayName: string
  role: UserRole
  createdAt: string
  mustChangePassword?: boolean
  /** Optional profile photo as a data:image/... URL. */
  avatarDataUrl?: string | null
}

export interface UpdateProfileInput {
  displayName: string
  /** Pass a data URL to set, `null` to clear, omit to leave unchanged. */
  avatarDataUrl?: string | null
}

export interface AuthSession {
  user: User
  token: string
  expiresAt: string
}

export interface RegisterInput {
  email: string
  password: string
  displayName: string
  role: UserRole
}

export interface RegisterPendingResult {
  sent: boolean
  message: string
  email: string
  dryRun?: boolean
  expiresInSeconds: number
}

export interface ChangeEmailPendingResult {
  sent: boolean
  message: string
  newEmail: string
  dryRun?: boolean
  expiresInSeconds: number
}

export interface ChangeEmailVerifyResult {
  email: string
  loggedOut: boolean
  message: string
}

export interface PortalBranding {
  portalName: string
  logoDataUrl: string | null
}

/** Admin override row from GET/PUT /portal/device-actions (Phase 3). */
export interface DeviceActionOverrideDto {
  id: string
  label?: string | null
  enabled?: boolean | null
  platforms?: DevicePlatform[] | null
  requiresCapabilities?: string[] | null
  excludeDeviceIds?: string[] | null
  excludeTags?: string[] | null
  adminOnly?: boolean | null
  sortOrder?: number | null
  icon?: string | null
}

export interface DeviceActionOverridesPayload {
  overrides: DeviceActionOverrideDto[]
  updatedAt?: string | null
}

export interface DeviceVitals {
  cpuPercent: number
  memoryPercent: number
  threadCount: number
  networkLatencyMs: number
  runningAppCount: number
  /** Present only for Windows devices when collected. */
  rdpSessionCount?: number
}

/**
 * Optional agent-reported command capabilities.
 * When omitted/null, action resolver uses legacy mode (platform rules only).
 */
export type DeviceCapabilities = Record<string, boolean>

export interface Device {
  id: string
  name: string
  hostname: string
  platform: DevicePlatform
  status: DeviceStatus
  lastSeenAt: string
  vitals: DeviceVitals
  tags: string[]
  /** Present only when the agent (or admin) has reported capabilities. */
  capabilities?: DeviceCapabilities | null
}

export interface MetricSample {
  deviceId: string
  kind: MetricKind
  value: number
  unit: string
  recordedAt: string
}

export interface RunningApp {
  name: string
  pid: number
  cpuPercent: number
  memoryMb: number
}

export const ProcessPriority = {
  Idle: 'idle',
  Low: 'low',
  Normal: 'normal',
  High: 'high',
} as const

export type ProcessPriority =
  (typeof ProcessPriority)[keyof typeof ProcessPriority]

export const CommandType = {
  Restart: 'restart',
  Shutdown: 'shutdown',
  Ota: 'ota',
  RdpReset: 'rdp_reset',
  ExecuteShell: 'execute_shell',
  StartProcess: 'start_process',
  StopProcess: 'stop_process',
  SuspendProcess: 'suspend_process',
  ResumeProcess: 'resume_process',
  SetProcessPriority: 'set_process_priority',
  FreeCpu: 'free_cpu',
} as const

export type CommandType = (typeof CommandType)[keyof typeof CommandType]

export const CommandStatus = {
  Queued: 'queued',
  Sent: 'sent',
  Acked: 'acked',
  Failed: 'failed',
} as const

export type CommandStatus = (typeof CommandStatus)[keyof typeof CommandStatus]

export interface DeviceCommand {
  id: string
  deviceId: string
  type: CommandType
  status: CommandStatus
  requestedBy: string
  createdAt: string
  note?: string | null
  /** From teammate backend ack payload when present. */
  ackSuccess?: boolean | null
  ackMessage?: string | null
}

export interface QueueCommandInput {
  type: CommandType
  note?: string
  otaVersion?: string
  otaUrl?: string
  otaSha256?: string
  processPid?: number
  processName?: string
  processForce?: boolean
  processPriority?: ProcessPriority
  shellTarget?: string
  shellArgs?: string
  processExecutable?: string
  processArgs?: string
  freeCpuThreshold?: number
  freeCpuLimit?: number
  freeCpuAction?: 'suspend' | 'stop' | 'kill'
}

export interface Alert {
  id: string
  deviceId: string
  deviceName: string
  severity: AlertSeverity
  title: string
  message: string
  createdAt: string
  acknowledged: boolean
  ruleId?: string | null
}

export interface AssistantDeviceRef {
  id: string
  name: string
  path: string
}

export interface AssistantChatReply {
  reply: string
  intent: string
  devices: AssistantDeviceRef[]
  provider: string
}

export interface LoginCredentials {
  email: string
  password: string
}

export interface OtpRequestResult {
  sent: boolean
  message: string
  dryRun: boolean
  expiresInSeconds: number
}

/** Provenance for fleet reads (API live/cache or browser fallback). */
export interface DataMeta {
  source: 'live' | 'cache' | 'memory' | 'browser-cache'
  stale: boolean
  cachedAt?: string | null
  message?: string | null
}

export interface ServiceResult<T> {
  ok: true
  data: T
  meta?: DataMeta
}

export interface ServiceError {
  ok: false
  error: {
    code: string
    message: string
  }
}

export type ServiceResponse<T> = ServiceResult<T> | ServiceError

export function ok<T>(data: T, meta?: DataMeta): ServiceResult<T> {
  return meta ? { ok: true, data, meta } : { ok: true, data }
}

export function fail(code: string, message: string): ServiceError {
  return { ok: false, error: { code, message } }
}
