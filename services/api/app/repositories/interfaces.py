from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import Field

from app.schemas import (
    AlertOut,
    AlertSeverity,
    CommandOut,
    CommandStatus,
    CommandType,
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


class UserRecord(UserOut):
    password_hash: str = Field(alias="passwordHash")


class IUserRepository(ABC):
    @abstractmethod
    def list_users(self) -> list[UserOut]:
        raise NotImplementedError

    @abstractmethod
    def get_by_email(self, email: str) -> UserRecord | None:
        raise NotImplementedError

    @abstractmethod
    def get_by_id(self, user_id: str) -> UserOut | None:
        raise NotImplementedError

    @abstractmethod
    def get_record_by_id(self, user_id: str) -> UserRecord | None:
        raise NotImplementedError

    @abstractmethod
    def upsert(self, user: UserRecord) -> UserRecord:
        raise NotImplementedError

    @abstractmethod
    def delete(self, user_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def count_admins(self) -> int:
        raise NotImplementedError


class IDeviceRepository(ABC):
    @abstractmethod
    def list_devices(self) -> list[DeviceOut]:
        raise NotImplementedError

    @abstractmethod
    def get_device(self, device_id: str) -> DeviceOut | None:
        raise NotImplementedError

    @abstractmethod
    def upsert_device(self, device: DeviceOut) -> DeviceOut:
        raise NotImplementedError


class ITelemetryRepository(ABC):
    @abstractmethod
    def add_samples(self, samples: list[MetricSampleOut]) -> int:
        raise NotImplementedError

    @abstractmethod
    def list_history(
        self,
        device_id: str,
        *,
        since: datetime,
    ) -> list[MetricSampleOut]:
        raise NotImplementedError

    @abstractmethod
    def set_running_apps(self, device_id: str, apps: list[RunningAppOut]) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        raise NotImplementedError

    @abstractmethod
    def has_batch(self, batch_id: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def mark_batch(self, batch_id: str) -> None:
        raise NotImplementedError


class IAlertRepository(ABC):
    @abstractmethod
    def list_alerts(self) -> list[AlertOut]:
        raise NotImplementedError

    @abstractmethod
    def get_alert(self, alert_id: str) -> AlertOut | None:
        raise NotImplementedError

    @abstractmethod
    def save_alert(self, alert: AlertOut) -> AlertOut:
        raise NotImplementedError

    @abstractmethod
    def delete_for_device(self, device_id: str) -> int:
        raise NotImplementedError


class ICommandRepository(ABC):
    @abstractmethod
    def create(self, command: CommandOut) -> CommandOut:
        raise NotImplementedError

    @abstractmethod
    def list_for_device(self, device_id: str) -> list[CommandOut]:
        raise NotImplementedError

    @abstractmethod
    def get(self, command_id: str) -> CommandOut | None:
        raise NotImplementedError

    @abstractmethod
    def save(self, command: CommandOut) -> CommandOut:
        raise NotImplementedError

    @abstractmethod
    def delete(self, command_id: str) -> bool:
        raise NotImplementedError


class UnitOfWork(ABC):
    """Composition root for repositories — swap memory → Mongo in Phase 2."""

    users: IUserRepository
    devices: IDeviceRepository
    telemetry: ITelemetryRepository
    alerts: IAlertRepository
    commands: ICommandRepository
