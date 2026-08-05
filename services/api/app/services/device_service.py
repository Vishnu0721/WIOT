from datetime import datetime, timedelta, timezone

from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.schemas import DeviceOut, MetricSampleOut, RunningAppOut


class DeviceService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    def list_devices(self) -> list[DeviceOut]:
        return self._uow.devices.list_devices()

    def get_device(self, device_id: str) -> DeviceOut:
        device = self._uow.devices.get_device(device_id)
        if device is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        return device

    def get_metric_history(self, device_id: str, hours: int = 6) -> list[MetricSampleOut]:
        self.get_device(device_id)
        hours = max(1, min(hours, 168))
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        return self._uow.telemetry.list_history(device_id, since=since)

    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        self.get_device(device_id)
        return self._uow.telemetry.get_running_apps(device_id)
