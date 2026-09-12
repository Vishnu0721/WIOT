from datetime import datetime, timedelta, timezone
from math import sin
import threading

from app.repositories.interfaces import (
    IAlertRepository,
    ICommandRepository,
    IDeviceRepository,
    ITelemetryRepository,
    IUserRepository,
    UnitOfWork,
    UserRecord,
)
from app.schemas import (
    AlertOut,
    AlertSeverity,
    CommandOut,
    DeviceOut,
    DevicePlatform,
    DeviceStatus,
    DeviceVitals,
    MetricKind,
    MetricSampleOut,
    RunningAppOut,
    UserOut,
    UserRole,
)
from app.security.passwords import hash_password

# Single-process memory store lock — protects concurrent FastAPI workers/threads.
_STORE_LOCK = threading.RLock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MemoryUserRepository(IUserRepository):
    def __init__(self) -> None:
        self._users: dict[str, UserRecord] = {}

    def seed(self, users: list[UserRecord]) -> None:
        for user in users:
            self._users[user.id] = user

    def list_users(self) -> list[UserOut]:
        with _STORE_LOCK:
            return [
                UserOut.model_validate(user.model_dump(by_alias=True))
                for user in sorted(self._users.values(), key=lambda u: u.email)
            ]

    def get_by_email(self, email: str) -> UserRecord | None:
        with _STORE_LOCK:
            needle = email.strip().lower()
            for user in self._users.values():
                if user.email.lower() == needle:
                    return user
            return None

    def get_by_id(self, user_id: str) -> UserOut | None:
        with _STORE_LOCK:
            user = self._users.get(user_id)
            if not user:
                return None
            return UserOut.model_validate(user.model_dump(by_alias=True))

    def get_record_by_id(self, user_id: str) -> UserRecord | None:
        with _STORE_LOCK:
            return self._users.get(user_id)

    def count_admins(self) -> int:
        with _STORE_LOCK:
            return sum(1 for user in self._users.values() if user.role == UserRole.ADMIN)

    def upsert(self, user: UserRecord) -> UserRecord:
        with _STORE_LOCK:
            self._users[user.id] = user
            return user

    def delete(self, user_id: str) -> bool:
        with _STORE_LOCK:
            return self._users.pop(user_id, None) is not None


class MemoryDeviceRepository(IDeviceRepository):
    def __init__(self) -> None:
        self._devices: dict[str, DeviceOut] = {}

    def seed(self, devices: list[DeviceOut]) -> None:
        for device in devices:
            self._devices[device.id] = device

    def list_devices(self) -> list[DeviceOut]:
        with _STORE_LOCK:
            return sorted(self._devices.values(), key=lambda d: d.name.lower())

    def get_device(self, device_id: str) -> DeviceOut | None:
        with _STORE_LOCK:
            return self._devices.get(device_id)

    def upsert_device(self, device: DeviceOut) -> DeviceOut:
        with _STORE_LOCK:
            self._devices[device.id] = device
            return device

    def delete_device(self, device_id: str) -> bool:
        with _STORE_LOCK:
            return self._devices.pop(device_id, None) is not None

    def rename_device(self, device_id: str, new_name: str) -> DeviceOut | None:
        label = new_name.strip()
        if not label:
            return None
        with _STORE_LOCK:
            device = self._devices.get(device_id)
            if device is None:
                return None
            updated = device.model_copy(update={"name": label})
            self._devices[device_id] = updated
            return updated


class MemoryTelemetryRepository(ITelemetryRepository):
    def __init__(self) -> None:
        self._samples: list[MetricSampleOut] = []
        self._apps: dict[str, list[RunningAppOut]] = {}
        self._batches: set[str] = set()

    def seed_history(self, samples: list[MetricSampleOut]) -> None:
        self._samples.extend(samples)

    def seed_apps(self, device_id: str, apps: list[RunningAppOut]) -> None:
        self._apps[device_id] = apps

    def add_samples(self, samples: list[MetricSampleOut]) -> int:
        with _STORE_LOCK:
            self._samples.extend(samples)
            return len(samples)

    def list_history(
        self,
        device_id: str,
        *,
        since: datetime,
    ) -> list[MetricSampleOut]:
        with _STORE_LOCK:
            return sorted(
                [
                    sample
                    for sample in self._samples
                    if sample.device_id == device_id and sample.recorded_at >= since
                ],
                key=lambda s: s.recorded_at,
            )

    def set_running_apps(self, device_id: str, apps: list[RunningAppOut]) -> None:
        with _STORE_LOCK:
            self._apps[device_id] = apps

    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        with _STORE_LOCK:
            return list(self._apps.get(device_id, []))

    def has_batch(self, batch_id: str) -> bool:
        with _STORE_LOCK:
            return batch_id in self._batches

    def mark_batch(self, batch_id: str) -> None:
        with _STORE_LOCK:
            self._batches.add(batch_id)

    def delete_for_device(self, device_id: str) -> None:
        with _STORE_LOCK:
            self._samples = [s for s in self._samples if s.device_id != device_id]
            self._apps.pop(device_id, None)


class MemoryAlertRepository(IAlertRepository):
    def __init__(self) -> None:
        self._alerts: dict[str, AlertOut] = {}

    def seed(self, alerts: list[AlertOut]) -> None:
        for alert in alerts:
            self._alerts[alert.id] = alert

    def list_alerts(self) -> list[AlertOut]:
        with _STORE_LOCK:
            return sorted(
                self._alerts.values(),
                key=lambda a: a.created_at,
                reverse=True,
            )

    def get_alert(self, alert_id: str) -> AlertOut | None:
        with _STORE_LOCK:
            return self._alerts.get(alert_id)

    def save_alert(self, alert: AlertOut) -> AlertOut:
        with _STORE_LOCK:
            self._alerts[alert.id] = alert
            return alert

    def delete_for_device(self, device_id: str) -> int:
        with _STORE_LOCK:
            remove_ids = [
                alert_id
                for alert_id, alert in self._alerts.items()
                if alert.device_id == device_id
            ]
            for alert_id in remove_ids:
                del self._alerts[alert_id]
            return len(remove_ids)


class MemoryCommandRepository(ICommandRepository):
    def __init__(self) -> None:
        self._commands: dict[str, CommandOut] = {}

    def create(self, command: CommandOut) -> CommandOut:
        with _STORE_LOCK:
            self._commands[command.id] = command
            return command

    def list_for_device(self, device_id: str) -> list[CommandOut]:
        with _STORE_LOCK:
            return sorted(
                [c for c in self._commands.values() if c.device_id == device_id],
                key=lambda c: c.created_at,
                reverse=True,
            )

    def get(self, command_id: str) -> CommandOut | None:
        with _STORE_LOCK:
            return self._commands.get(command_id)

    def save(self, command: CommandOut) -> CommandOut:
        with _STORE_LOCK:
            self._commands[command.id] = command
            return command

    def delete(self, command_id: str) -> bool:
        with _STORE_LOCK:
            return self._commands.pop(command_id, None) is not None


class MemoryUnitOfWork(UnitOfWork):
    def __init__(self) -> None:
        self.users = MemoryUserRepository()
        self.devices = MemoryDeviceRepository()
        self.telemetry = MemoryTelemetryRepository()
        self.alerts = MemoryAlertRepository()
        self.commands = MemoryCommandRepository()


def _build_history(device: DeviceOut, hours: int = 6) -> list[MetricSampleOut]:
    samples: list[MetricSampleOut] = []
    points = hours * 6
    now = utcnow()
    for i in range(points, -1, -1):
        recorded_at = now - timedelta(minutes=i * 10)
        wobble = sin(i / 3) * 8
        cpu = max(0.0, min(100.0, round(device.vitals.cpu_percent + wobble, 1)))
        mem = max(0.0, min(100.0, round(device.vitals.memory_percent + wobble / 2, 1)))
        latency = max(1.0, round(device.vitals.network_latency_ms + wobble, 1))
        samples.extend(
            [
                MetricSampleOut(
                    deviceId=device.id,
                    kind=MetricKind.CPU,
                    value=cpu,
                    unit="%",
                    recordedAt=recorded_at,
                ),
                MetricSampleOut(
                    deviceId=device.id,
                    kind=MetricKind.MEMORY,
                    value=mem,
                    unit="%",
                    recordedAt=recorded_at,
                ),
                MetricSampleOut(
                    deviceId=device.id,
                    kind=MetricKind.NETWORK_LATENCY,
                    value=latency,
                    unit="ms",
                    recordedAt=recorded_at,
                ),
            ]
        )
    return samples


def seed_memory_uow(
    uow: MemoryUnitOfWork,
    *,
    include_demo_fleet: bool = False,
) -> None:
    """Seed demo users always; seed fake devices/alerts only when opted in."""
    now = utcnow()

    uow.users.seed(
        [
            UserRecord(
                id="user-admin",
                email="admin@wiot.app",
                displayName="Vishnu",
                role=UserRole.ADMIN,
                createdAt=datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc),
                password_hash=hash_password("Admin@1233"),
            ),
            UserRecord(
                id="user-viewer",
                email="viewer@wiot.app",
                displayName="Ram",
                role=UserRole.VIEWER,
                createdAt=datetime(2026, 2, 14, 11, 30, tzinfo=timezone.utc),
                password_hash=hash_password("Viewer@123"),
            ),
        ]
    )

    if not include_demo_fleet:
        return

    devices = [
        DeviceOut(
            id="dev-win-01",
            name="Ops Workstation",
            hostname="WIN-OPS-01",
            platform=DevicePlatform.WINDOWS,
            status=DeviceStatus.ONLINE,
            lastSeenAt=now,
            tags=["office", "windows"],
            vitals=DeviceVitals(
                cpuPercent=42,
                memoryPercent=61,
                threadCount=1842,
                networkLatencyMs=28,
                runningAppCount=24,
                rdpSessionCount=1,
            ),
        ),
        DeviceOut(
            id="dev-lin-01",
            name="Edge Gateway",
            hostname="rpi-gateway-01",
            platform=DevicePlatform.LINUX,
            status=DeviceStatus.ONLINE,
            lastSeenAt=now,
            tags=["edge", "linux", "pi"],
            vitals=DeviceVitals(
                cpuPercent=18,
                memoryPercent=47,
                threadCount=312,
                networkLatencyMs=41,
                runningAppCount=11,
            ),
        ),
        DeviceOut(
            id="dev-lin-02",
            name="Build Server",
            hostname="linux-ci-02",
            platform=DevicePlatform.LINUX,
            status=DeviceStatus.DEGRADED,
            lastSeenAt=now - timedelta(minutes=4),
            tags=["ci", "linux"],
            vitals=DeviceVitals(
                cpuPercent=88,
                memoryPercent=79,
                threadCount=4201,
                networkLatencyMs=95,
                runningAppCount=36,
            ),
        ),
        DeviceOut(
            id="dev-win-02",
            name="Lab Desktop",
            hostname="WIN-LAB-02",
            platform=DevicePlatform.WINDOWS,
            status=DeviceStatus.OFFLINE,
            lastSeenAt=now - timedelta(hours=2),
            tags=["lab", "windows"],
            vitals=DeviceVitals(
                cpuPercent=0,
                memoryPercent=0,
                threadCount=0,
                networkLatencyMs=0,
                runningAppCount=0,
                rdpSessionCount=0,
            ),
        ),
    ]
    uow.devices.seed(devices)

    for device in devices:
        uow.telemetry.seed_history(_build_history(device))

    uow.telemetry.seed_apps(
        "dev-win-01",
        [
            RunningAppOut(name="chrome.exe", pid=4212, cpuPercent=12.4, memoryMb=820),
            RunningAppOut(name="Code.exe", pid=5100, cpuPercent=8.1, memoryMb=640),
            RunningAppOut(name="explorer.exe", pid=1204, cpuPercent=1.2, memoryMb=110),
        ],
    )
    uow.telemetry.seed_apps(
        "dev-lin-01",
        [
            RunningAppOut(name="node", pid=882, cpuPercent=3.2, memoryMb=96),
            RunningAppOut(name="mosquitto", pid=501, cpuPercent=0.4, memoryMb=18),
            RunningAppOut(name="sshd", pid=640, cpuPercent=0.1, memoryMb=8),
        ],
    )
    uow.telemetry.seed_apps(
        "dev-lin-02",
        [
            RunningAppOut(name="dockerd", pid=990, cpuPercent=22.0, memoryMb=410),
            RunningAppOut(name="java", pid=2044, cpuPercent=41.5, memoryMb=1200),
            RunningAppOut(name="nginx", pid=711, cpuPercent=1.1, memoryMb=42),
        ],
    )
    uow.telemetry.seed_apps("dev-win-02", [])

    uow.alerts.seed(
        [
            AlertOut(
                id="alert-01",
                deviceId="dev-lin-02",
                deviceName="Build Server",
                severity=AlertSeverity.CRITICAL,
                title="CPU above threshold",
                message="CPU utilization stayed above 85% for 10 minutes.",
                createdAt=now - timedelta(minutes=12),
                acknowledged=False,
            ),
            AlertOut(
                id="alert-02",
                deviceId="dev-win-02",
                deviceName="Lab Desktop",
                severity=AlertSeverity.WARNING,
                title="Device offline",
                message="No heartbeat received for more than 30 minutes.",
                createdAt=now - timedelta(minutes=45),
                acknowledged=False,
            ),
            AlertOut(
                id="alert-03",
                deviceId="dev-win-01",
                deviceName="Ops Workstation",
                severity=AlertSeverity.INFO,
                title="RDP session started",
                message="A remote desktop session was detected on this host.",
                createdAt=now - timedelta(hours=3),
                acknowledged=True,
            ),
        ]
    )
