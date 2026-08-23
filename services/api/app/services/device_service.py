from datetime import datetime, timedelta, timezone

from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.repositories.interfaces import UnitOfWork
from app.repositories.local_cache import LocalFleetCache
from app.repositories.mongo.alerts import MongoAlertRepository
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.repositories.mongo.reader import MongoTelemetryReader
from app.schemas import DeviceDeleteOut, DeviceOut, MetricSampleOut, RunningAppOut
from app.services.data_read import DataRead


class DeviceService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._settings = get_settings()
        self._mongo = MongoTelemetryReader(self._settings)
        self._cache = LocalFleetCache(self._settings)

    def _use_mongo(self) -> bool:
        return self._mongo.enabled and is_mongo_configured(self._settings)

    def _refresh_device_cache(self) -> None:
        """Drop stale snapshots after inventory mutations."""
        try:
            self._cache.clear_all()
        except Exception:  # noqa: BLE001
            pass

    def list_devices(self) -> DataRead[list[DeviceOut]]:
        if self._use_mongo():
            try:
                devices = self._mongo.list_devices()
            except PyMongoError as exc:
                cached = self._cache.read_models(self._cache.devices_key(), DeviceOut)
                if cached is not None:
                    items, cached_at = cached
                    return DataRead(
                        data=items,
                        source="cache",
                        cached_at=cached_at,
                        message=(
                            "Atlas unreachable — showing last live device snapshot. "
                            f"Detail: {explain_mongo_error(exc)}"
                        ),
                    )
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    (
                        "Could not read devices from MongoDB and no live snapshot is cached yet. "
                        f"{explain_mongo_error(exc)}"
                    ),
                    status_code=503,
                ) from exc

            # Only persist real Atlas payloads — never demo/memory seed.
            self._cache.write_models(self._cache.devices_key(), devices)
            for device in devices:
                self._cache.write_model(self._cache.device_key(device.id), device)
            return DataRead(data=devices, source="live")

        # Demo/memory mode: serve in-memory seed, do not poison the live cache.
        return DataRead(data=self._uow.devices.list_devices(), source="memory")

    def get_device(self, device_id: str) -> DataRead[DeviceOut]:
        if self._use_mongo():
            try:
                device = self._mongo.get_device(device_id)
            except PyMongoError as exc:
                cached = self._cache.read_model(
                    self._cache.device_key(device_id),
                    DeviceOut,
                )
                if cached is not None:
                    device_cached, cached_at = cached
                    return DataRead(
                        data=device_cached,
                        source="cache",
                        cached_at=cached_at,
                        message=(
                            "Atlas unreachable — showing last live device snapshot. "
                            f"Detail: {explain_mongo_error(exc)}"
                        ),
                    )
                listed = self._cache.read_models(self._cache.devices_key(), DeviceOut)
                if listed is not None:
                    items, cached_at = listed
                    match = next((d for d in items if d.id == device_id), None)
                    if match is not None:
                        return DataRead(
                            data=match,
                            source="cache",
                            cached_at=cached_at,
                            message=(
                                "Atlas unreachable — showing last live device snapshot. "
                                f"Detail: {explain_mongo_error(exc)}"
                            ),
                        )
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    (
                        "Could not read device from MongoDB and no live snapshot is cached yet. "
                        f"{explain_mongo_error(exc)}"
                    ),
                    status_code=503,
                ) from exc

            if device is None:
                raise AppError(
                    "DEVICE_NOT_FOUND",
                    f'Device "{device_id}" was not found.',
                    status_code=404,
                )
            self._cache.write_model(self._cache.device_key(device.id), device)
            return DataRead(data=device, source="live")

        device = self._uow.devices.get_device(device_id)
        if device is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        return DataRead(data=device, source="memory")

    def update_device(self, device_id: str, name: str) -> DeviceOut:
        label = name.strip()
        if not label:
            raise AppError(
                "VALIDATION_ERROR",
                "Device name cannot be empty.",
                status_code=400,
            )

        if self._use_mongo():
            try:
                existing = self._mongo.get_device(device_id)
                if existing is None:
                    raise AppError(
                        "DEVICE_NOT_FOUND",
                        f'Device "{device_id}" was not found.',
                        status_code=404,
                    )
                updated = self._mongo.rename_device(device_id, label)
            except PyMongoError as exc:
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    f"Could not rename device: {explain_mongo_error(exc)}",
                    status_code=503,
                ) from exc
            if updated is None:
                raise AppError(
                    "DEVICE_NOT_FOUND",
                    f'Device "{device_id}" was not found.',
                    status_code=404,
                )
            # Keep alert rows aligned with the new portal identity when the key changes.
            if updated.id != device_id:
                try:
                    from app.repositories.mongo.client import get_alerts_collection

                    get_alerts_collection(self._settings).update_many(
                        {"deviceId": device_id},
                        {"$set": {"deviceId": updated.id, "deviceName": label}},
                    )
                except PyMongoError:
                    pass
            else:
                try:
                    from app.repositories.mongo.client import get_alerts_collection

                    get_alerts_collection(self._settings).update_many(
                        {"deviceId": device_id},
                        {"$set": {"deviceName": label}},
                    )
                except PyMongoError:
                    pass
            self._refresh_device_cache()
            return updated

        devices_repo = self._uow.devices
        rename = getattr(devices_repo, "rename_device", None)
        if not callable(rename):
            raise AppError(
                "NOT_SUPPORTED",
                "Device rename is not available in this mode.",
                status_code=501,
            )
        updated = rename(device_id, label)
        if updated is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        return updated

    def delete_device(self, device_id: str) -> DeviceDeleteOut:
        if self._use_mongo():
            try:
                existing = self._mongo.get_device(device_id)
                if existing is None:
                    raise AppError(
                        "DEVICE_NOT_FOUND",
                        f'Device "{device_id}" was not found.',
                        status_code=404,
                    )
                deleted_telemetry = self._mongo.delete_device(device_id)
                deleted_alerts = MongoAlertRepository(self._settings).delete_for_device(
                    device_id
                )
            except PyMongoError as exc:
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    f"Could not delete device: {explain_mongo_error(exc)}",
                    status_code=503,
                ) from exc
            self._refresh_device_cache()
            return DeviceDeleteOut(
                deviceId=device_id,
                deletedTelemetry=deleted_telemetry,
                deletedAlerts=deleted_alerts,
            )

        devices_repo = self._uow.devices
        delete_fn = getattr(devices_repo, "delete_device", None)
        if not callable(delete_fn) or not delete_fn(device_id):
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        telemetry = self._uow.telemetry
        delete_tel = getattr(telemetry, "delete_for_device", None)
        if callable(delete_tel):
            delete_tel(device_id)
        deleted_alerts = self._uow.alerts.delete_for_device(device_id)
        return DeviceDeleteOut(
            deviceId=device_id,
            deletedTelemetry=1,
            deletedAlerts=deleted_alerts,
        )

    def get_metric_history(
        self,
        device_id: str,
        hours: int = 6,
    ) -> DataRead[list[MetricSampleOut]]:
        hours = max(1, min(hours, 168))
        self.get_device(device_id)
        since = datetime.now(timezone.utc) - timedelta(hours=hours)
        cache_key = self._cache.metrics_key(device_id, hours)

        if self._use_mongo():
            try:
                samples = self._mongo.list_history(device_id, since=since)
            except PyMongoError as exc:
                cached = self._cache.read_models(cache_key, MetricSampleOut)
                if cached is not None:
                    items, cached_at = cached
                    return DataRead(
                        data=items,
                        source="cache",
                        cached_at=cached_at,
                        message=(
                            "Atlas unreachable — showing last live metric snapshot. "
                            f"Detail: {explain_mongo_error(exc)}"
                        ),
                    )
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    (
                        "Could not read metrics from MongoDB and no live snapshot is cached yet. "
                        f"{explain_mongo_error(exc)}"
                    ),
                    status_code=503,
                ) from exc

            self._cache.write_models(cache_key, samples)
            return DataRead(data=samples, source="live")

        return DataRead(
            data=self._uow.telemetry.list_history(device_id, since=since),
            source="memory",
        )

    def get_running_apps(self, device_id: str) -> DataRead[list[RunningAppOut]]:
        self.get_device(device_id)
        cache_key = self._cache.apps_key(device_id)
        if self._use_mongo():
            try:
                apps = self._mongo.get_running_apps(device_id)
            except PyMongoError as exc:
                cached = self._cache.read_models(cache_key, RunningAppOut)
                if cached is not None:
                    items, cached_at = cached
                    return DataRead(
                        data=items,
                        source="cache",
                        cached_at=cached_at,
                        message=(
                            "Atlas unreachable — showing last live apps snapshot. "
                            f"Detail: {explain_mongo_error(exc)}"
                        ),
                    )
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    (
                        "Could not read running apps from MongoDB and no live "
                        f"snapshot is cached yet. {explain_mongo_error(exc)}"
                    ),
                    status_code=503,
                ) from exc

            self._cache.write_models(cache_key, apps)
            return DataRead(data=apps, source="live")
        return DataRead(
            data=self._uow.telemetry.get_running_apps(device_id),
            source="memory",
        )
