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
  OtpRequestResult,
  PortalBranding,
  DeviceActionOverridesPayload,
  DeviceActionOverrideDto,
  QueueCommandInput,
  RegisterInput,
  RegisterPendingResult,
  ChangeEmailPendingResult,
  ChangeEmailVerifyResult,
  RunningApp,
  ServiceResponse,
  UpdateProfileInput,
  User,
} from '@/domain/types'

/** Authentication contract — HTTP by default; mock when VITE_USE_API=false. */
export interface IAuthService {
  login(credentials: LoginCredentials): Promise<ServiceResponse<AuthSession>>
  register(input: RegisterInput): Promise<ServiceResponse<RegisterPendingResult>>
  verifyRegister(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>>
  resendRegisterOtp(email: string): Promise<ServiceResponse<RegisterPendingResult>>
  forgotPassword(email: string): Promise<ServiceResponse<{ sent: boolean; message: string }>>
  requestOtp(email: string): Promise<ServiceResponse<OtpRequestResult>>
  verifyOtp(
    email: string,
    code: string,
  ): Promise<ServiceResponse<AuthSession>>
  updateProfile(input: UpdateProfileInput): Promise<ServiceResponse<User>>
  changePassword(
    currentPassword: string,
    newPassword: string,
  ): Promise<ServiceResponse<User>>
  requestEmailChange(
    newEmail: string,
  ): Promise<ServiceResponse<ChangeEmailPendingResult>>
  verifyEmailChange(
    newEmail: string,
    code: string,
  ): Promise<ServiceResponse<ChangeEmailVerifyResult>>
  getBranding(): Promise<ServiceResponse<PortalBranding>>
  updateBranding(input: {
    portalName?: string
    logoDataUrl?: string | null
  }): Promise<ServiceResponse<PortalBranding>>
  getDeviceActionOverrides(): Promise<
    ServiceResponse<DeviceActionOverridesPayload>
  >
  updateDeviceActionOverrides(
    overrides: DeviceActionOverrideDto[],
  ): Promise<ServiceResponse<DeviceActionOverridesPayload>>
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

/** Org user directory (admin list + remove viewers). */
export interface IUserService {
  listUsers(): Promise<ServiceResponse<User[]>>
  deleteUser(
    userId: string,
  ): Promise<ServiceResponse<{ id: string; email: string; deleted: boolean }>>
}

/** CEP threshold rules (admin). */
export interface ICepService {
  listRules(): Promise<ServiceResponse<CepRule[]>>
  createRule(input: CepRuleCreateInput): Promise<ServiceResponse<CepRule>>
  patchRule(
    ruleId: string,
    input: CepRulePatchInput,
  ): Promise<ServiceResponse<CepRule>>
  deleteRule(
    ruleId: string,
  ): Promise<ServiceResponse<{ id: string; deleted: boolean }>>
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
