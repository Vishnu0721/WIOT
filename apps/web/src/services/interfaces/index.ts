import type {
  Alert,
  AssistantChatReply,
  AuthSession,
  Device,
  LoginCredentials,
  MetricSample,
  RunningApp,
  ServiceResponse,
  User,
} from '@/domain/types'

/** Authentication contract — mock today, real API later. */
export interface IAuthService {
  login(credentials: LoginCredentials): Promise<ServiceResponse<AuthSession>>
  logout(): Promise<ServiceResponse<void>>
  getSession(): Promise<ServiceResponse<AuthSession | null>>
}

/** Device telemetry and inventory contract. */
export interface IDeviceService {
  listDevices(): Promise<ServiceResponse<Device[]>>
  getDevice(deviceId: string): Promise<ServiceResponse<Device>>
  getMetricHistory(
    deviceId: string,
    hours?: number,
  ): Promise<ServiceResponse<MetricSample[]>>
  getRunningApps(deviceId: string): Promise<ServiceResponse<RunningApp[]>>
}

/** Alert inbox contract. */
export interface IAlertService {
  listAlerts(): Promise<ServiceResponse<Alert[]>>
  acknowledgeAlert(alertId: string): Promise<ServiceResponse<Alert>>
}

/** Org user management contract (single-org Phase 1). */
export interface IUserService {
  listUsers(): Promise<ServiceResponse<User[]>>
}

/**
 * Fleet assistant contract.
 * HTTP talks to data-backed API; swap server provider later without UI changes.
 */
export interface IAssistantService {
  chat(message: string): Promise<ServiceResponse<AssistantChatReply>>
}

/** Composition root shape — features depend on this, not concrete classes. */
export interface AppServices {
  auth: IAuthService
  devices: IDeviceService
  alerts: IAlertService
  users: IUserService
  assistant: IAssistantService
}
