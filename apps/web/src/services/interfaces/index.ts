import type {
  Alert,
  AssistantChatReply,
  AuthSession,
  CepRule,
  CepRuleCreateInput,
  CepRulePatchInput,
  Device,
  DeviceCommand,
  LoginCredentials,
  MetricSample,
  QueueCommandInput,
  RunningApp,
  ServiceResponse,
  User,
} from '@/domain/types'

/** Authentication contract — HTTP by default; mock when VITE_USE_API=false. */
export interface IAuthService {
  login(credentials: LoginCredentials): Promise<ServiceResponse<AuthSession>>
  logout(): Promise<ServiceResponse<void>>
  getSession(): Promise<ServiceResponse<AuthSession | null>>
}

/** Device telemetry and inventory contract. */
export interface IDeviceService {
  listDevices(): Promise<ServiceResponse<Device[]>>
  getDevice(deviceId: string): Promise<ServiceResponse<Device>>
  updateDevice(
    deviceId: string,
    name: string,
  ): Promise<ServiceResponse<Device>>
  deleteDevice(deviceId: string): Promise<ServiceResponse<{ deviceId: string }>>
  getMetricHistory(
    deviceId: string,
    hours?: number,
  ): Promise<ServiceResponse<MetricSample[]>>
  getRunningApps(deviceId: string): Promise<ServiceResponse<RunningApp[]>>
  listCommands(deviceId: string): Promise<ServiceResponse<DeviceCommand[]>>
  queueCommand(
    deviceId: string,
    input: QueueCommandInput,
  ): Promise<ServiceResponse<DeviceCommand>>
  deleteCommand(
    deviceId: string,
    commandId: string,
  ): Promise<ServiceResponse<{ commandId: string; deviceId: string }>>
}

/** Alert inbox contract. */
export interface IAlertService {
  listAlerts(): Promise<ServiceResponse<Alert[]>>
  acknowledgeAlert(alertId: string): Promise<ServiceResponse<Alert>>
}

/** Org user directory (list-only; invite/password UI not in scope yet). */
export interface IUserService {
  listUsers(): Promise<ServiceResponse<User[]>>
}

/** CEP threshold rules (admin). */
export interface ICepService {
  listRules(): Promise<ServiceResponse<CepRule[]>>
  createRule(input: CepRuleCreateInput): Promise<ServiceResponse<CepRule>>
  patchRule(
    ruleId: string,
    input: CepRulePatchInput,
  ): Promise<ServiceResponse<CepRule>>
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
  cep: ICepService
  assistant: IAssistantService
}
