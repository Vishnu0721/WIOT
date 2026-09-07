from datetime import datetime
from enum import Enum
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRole(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"


class DevicePlatform(str, Enum):
    WINDOWS = "windows"
    LINUX = "linux"


class DeviceStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    DEGRADED = "degraded"


class MetricKind(str, Enum):
    CPU = "cpu"
    MEMORY = "memory"
    THREADS = "threads"
    NETWORK_LATENCY = "network_latency"
    USER_APPS = "user_apps"
    RDP_SESSIONS = "rdp_sessions"


class AlertSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class CepMetric(str, Enum):
    CPU_PERCENT = "cpu_percent"
    MEMORY_PERCENT = "memory_percent"
    OFFLINE_SECONDS = "offline_seconds"


class CepOperator(str, Enum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"


class ProcessPriority(str, Enum):
    IDLE = "idle"
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class CommandType(str, Enum):
    RESTART = "restart"
    SHUTDOWN = "shutdown"
    OTA = "ota"
    RDP_RESET = "rdp_reset"
    EXECUTE_SHELL = "execute_shell"
    START_PROCESS = "start_process"
    STOP_PROCESS = "stop_process"
    SUSPEND_PROCESS = "suspend_process"
    RESUME_PROCESS = "resume_process"
    SET_PROCESS_PRIORITY = "set_process_priority"
    FREE_CPU = "free_cpu"


class CommandStatus(str, Enum):
    QUEUED = "queued"
    SENT = "sent"
    ACKED = "acked"
    FAILED = "failed"


class ApiModel(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        serialize_by_alias=True,
        from_attributes=True,
    )


class DeviceVitals(ApiModel):
    cpu_percent: float = Field(alias="cpuPercent")
    memory_percent: float = Field(alias="memoryPercent")
    thread_count: int = Field(alias="threadCount")
    network_latency_ms: float = Field(alias="networkLatencyMs")
    running_app_count: int = Field(alias="runningAppCount")
    rdp_session_count: int | None = Field(default=None, alias="rdpSessionCount")


class UserOut(ApiModel):
    id: str
    email: EmailStr
    display_name: str = Field(alias="displayName")
    role: UserRole
    created_at: datetime = Field(alias="createdAt")


class DeviceOut(ApiModel):
    id: str
    name: str
    hostname: str
    platform: DevicePlatform
    status: DeviceStatus
    last_seen_at: datetime = Field(alias="lastSeenAt")
    vitals: DeviceVitals
    tags: list[str]


class DeviceUpdateIn(BaseModel):
    """Admin rename — portal display name only; agent inventory id is unchanged."""

    name: str = Field(min_length=1, max_length=120)

    model_config = ConfigDict(populate_by_name=True)


class DeviceDeleteOut(ApiModel):
    device_id: str = Field(alias="deviceId")
    deleted_telemetry: int = Field(alias="deletedTelemetry")
    deleted_alerts: int = Field(alias="deletedAlerts")


class MetricSampleOut(ApiModel):
    device_id: str = Field(alias="deviceId")
    kind: MetricKind
    value: float
    unit: str
    recorded_at: datetime = Field(alias="recordedAt")


class RunningAppOut(ApiModel):
    name: str
    pid: int
    cpu_percent: float = Field(alias="cpuPercent")
    memory_mb: float = Field(alias="memoryMb")


class AlertOut(ApiModel):
    id: str
    device_id: str = Field(alias="deviceId")
    device_name: str = Field(alias="deviceName")
    severity: AlertSeverity
    title: str
    message: str
    created_at: datetime = Field(alias="createdAt")
    acknowledged: bool
    rule_id: str | None = Field(default=None, alias="ruleId")


class CepRuleOut(ApiModel):
    id: str
    name: str
    metric: CepMetric
    operator: CepOperator
    threshold: float
    severity: AlertSeverity
    enabled: bool = True
    consecutive_evals: int = Field(default=1, alias="consecutiveEvals", ge=1, le=20)
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class CepRuleCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    metric: CepMetric
    operator: CepOperator = CepOperator.GTE
    threshold: float
    severity: AlertSeverity = AlertSeverity.WARNING
    enabled: bool = True
    consecutive_evals: int = Field(default=1, alias="consecutiveEvals", ge=1, le=20)

    model_config = ConfigDict(populate_by_name=True)


class CepRulePatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    metric: CepMetric | None = None
    operator: CepOperator | None = None
    threshold: float | None = None
    severity: AlertSeverity | None = None
    enabled: bool | None = None
    consecutive_evals: int | None = Field(
        default=None,
        alias="consecutiveEvals",
        ge=1,
        le=20,
    )

    model_config = ConfigDict(populate_by_name=True)


class CommandAckIn(BaseModel):
    """Agent ACK after executing a polled command."""

    success: bool = True
    message: str | None = Field(default=None, max_length=2000)

    model_config = ConfigDict(populate_by_name=True)


class CommandOut(ApiModel):
    id: str
    device_id: str = Field(alias="deviceId")
    type: CommandType
    status: CommandStatus
    requested_by: str = Field(alias="requestedBy")
    created_at: datetime = Field(alias="createdAt")
    note: str | None = None
    ack_success: bool | None = Field(default=None, alias="ackSuccess")
    ack_message: str | None = Field(default=None, alias="ackMessage")


class CommandDeleteOut(ApiModel):
    command_id: str = Field(alias="commandId")
    device_id: str = Field(alias="deviceId")


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class AuthSessionOut(ApiModel):
    user: UserOut
    token: str
    expires_at: datetime = Field(alias="expiresAt")


class TelemetryReadingIn(ApiModel):
    kind: MetricKind
    value: float
    unit: str
    recorded_at: datetime | None = Field(default=None, alias="recordedAt")


class TelemetryBatchIn(ApiModel):
    device_id: str = Field(alias="deviceId")
    hostname: str | None = None
    platform: DevicePlatform | None = None
    status: DeviceStatus | None = None
    vitals: DeviceVitals | None = None
    readings: list[TelemetryReadingIn] = Field(default_factory=list)
    running_apps: list[RunningAppOut] = Field(
        default_factory=list,
        alias="runningApps",
    )
    batch_id: str | None = Field(default=None, alias="batchId")


class CommandCreateIn(BaseModel):
    type: CommandType
    note: str | None = None
    # Required when type=ota — maps to agent ota_update fields.
    ota_version: str | None = Field(default=None, alias="otaVersion", max_length=32)
    ota_url: str | None = Field(default=None, alias="otaUrl", max_length=2048)
    ota_sha256: str | None = Field(default=None, alias="otaSha256", max_length=64)
    # Process commands — agent accepts pid and/or name.
    process_pid: int | None = Field(default=None, alias="processPid", ge=1)
    process_name: str | None = Field(default=None, alias="processName", max_length=260)
    process_force: bool | None = Field(default=None, alias="processForce")
    process_priority: ProcessPriority | None = Field(
        default=None,
        alias="processPriority",
    )
    # execute_shell — agent allow-list defines valid targets.
    shell_target: str | None = Field(default=None, alias="shellTarget", max_length=260)
    shell_args: str | None = Field(default=None, alias="shellArgs", max_length=2048)
    # start_process — agent allow-list defines valid executables.
    process_executable: str | None = Field(
        default=None,
        alias="processExecutable",
        max_length=512,
    )
    process_args: str | None = Field(default=None, alias="processArgs", max_length=2048)
    # free_cpu — act on busiest processes above threshold.
    free_cpu_threshold: float | None = Field(
        default=None,
        alias="freeCpuThreshold",
        ge=1.0,
        le=100.0,
    )
    free_cpu_limit: int | None = Field(default=None, alias="freeCpuLimit", ge=1, le=50)
    free_cpu_action: str | None = Field(
        default=None,
        alias="freeCpuAction",
        max_length=32,
    )

    model_config = ConfigDict(populate_by_name=True)


class AssistantChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class AssistantDeviceRef(ApiModel):
    id: str
    name: str
    path: str


class AssistantChatOut(ApiModel):
    reply: str
    intent: str
    devices: list[AssistantDeviceRef] = Field(default_factory=list)
    provider: str = "data-backed"


class FleetDeviceDiagOut(ApiModel):
    device_name: str = Field(alias="deviceName")
    doc_count: int = Field(alias="docCount")
    last_seen_at: datetime = Field(alias="lastSeenAt")
    age_seconds: int = Field(alias="ageSeconds")
    status: DeviceStatus


class FleetDiagnosticsOut(ApiModel):
    """Read-only Mongo inventory stats for admin verification."""

    mongo_configured: bool = Field(alias="mongoConfigured")
    mongo_reachable: bool = Field(alias="mongoReachable")
    database: str | None = None
    collection: str | None = None
    document_count: int = Field(default=0, alias="documentCount")
    distinct_device_name_count: int = Field(default=0, alias="distinctDeviceNameCount")
    portal_device_count: int = Field(default=0, alias="portalDeviceCount")
    missing_or_invalid_device_name_count: int = Field(
        default=0, alias="missingOrInvalidDeviceNameCount"
    )
    portal_style_doc_count: int = Field(default=0, alias="portalStyleDocCount")
    osagent_style_doc_count: int = Field(default=0, alias="osagentStyleDocCount")
    newest_telemetry_at: datetime | None = Field(default=None, alias="newestTelemetryAt")
    devices: list[FleetDeviceDiagOut] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    error: str | None = None


T = TypeVar("T")


class ResponseMeta(ApiModel):
    """Provenance for read responses (live Atlas vs local disk cache)."""

    source: Literal["live", "cache", "memory"] = "live"
    stale: bool = False
    cached_at: datetime | None = Field(default=None, alias="cachedAt")
    message: str | None = None


class SuccessEnvelope(BaseModel, Generic[T]):
    ok: Literal[True] = True
    data: T
    meta: ResponseMeta | None = None


class HealthOut(ApiModel):
    status: str
    service: str
    env: str
    storage: str