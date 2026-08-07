from datetime import datetime, timedelta, timezone

from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.repositories.mongo.reader import MongoTelemetryReader
from app.schemas import DeviceOut, MetricSampleOut, RunningAppOut


class DeviceService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._settings = get_settings()
        self._mongo = MongoTelemetryReader(self._settings)

    def _use_mongo(self) -> bool:
        return self._mongo.enabled and is_mongo_configured(self._settings)

    def _mongo_or_raise(self, action: str, runner):
        try:
            return runner()
        except PyMongoError as exc:
            # Leave the shared MongoClient open; closing on errors races with /health
            # and surfaces "Cannot use MongoClient after close".
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not read devices from MongoDB ({action}): {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def list_devices(self) -> list[DeviceOut]:
        if self._use_mongo():
            return self._mongo_or_raise("list", self._mongo.list_devices)
        return self._uow.devices.list_devices()

    def get_device(self, device_id: str) -> DeviceOut:
        if self._use_mongo():
            device = self._mongo_or_raise("get", lambda: self._mongo.get_device(device_id))
        else:
            device = self._uow.devices.get_device(device_id)
        if device is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        return device

    def _assert_device_exists(self, device_id: str) -> None:
        if self._use_mongo():
            exists = self._mongo_or_raise(
                "exists",
                lambda: self._mongo.device_exists(device_id),
            )
        else:
            exists = self._uow.devices.get_device(device_id) is not None
        if not exists:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )

    def get_metric_history(self, device_id: str, hours: int = 6) -> list[MetricSampleOut]:
        self._assert_device_exists(device_id)
        hours = max(1, min(hours, 168))
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        if self._use_mongo():
            return self._mongo_or_raise(
                "history",
                lambda: self._mongo.list_history(device_id, since=since),
            )
        return self._uow.telemetry.list_history(device_id, since=since)

    def get_running_apps(self, device_id: str) -> list[RunningAppOut]:
        self._assert_device_exists(device_id)
        if self._use_mongo():
            return self._mongo_or_raise(
                "apps",
                lambda: self._mongo.get_running_apps(device_id),
            )
        return self._uow.telemetry.get_running_apps(device_id)
