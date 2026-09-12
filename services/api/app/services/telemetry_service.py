from datetime import datetime, timezone

from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    DeviceOut,
    DeviceStatus,
    MetricSampleOut,
    TelemetryBatchIn,
)


def _normalize_capabilities(
    raw: dict[str, bool] | None,
) -> dict[str, bool] | None:
    if raw is None:
        return None
    out: dict[str, bool] = {}
    for key, value in raw.items():
        if isinstance(key, str) and isinstance(value, bool):
            out[key] = value
    return out


class TelemetryService:
    def __init__(
        self,
        uow: UnitOfWork,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._uow = uow
        self._publisher = publisher or get_realtime_publisher()

    def ingest_batch(self, batch: TelemetryBatchIn) -> dict:
        if batch.batch_id and self._uow.telemetry.has_batch(batch.batch_id):
            return {
                "accepted": False,
                "duplicate": True,
                "deviceId": batch.device_id,
                "inserted": 0,
            }

        existing = self._uow.devices.get_device(batch.device_id)
        now = datetime.now(timezone.utc)

        if existing is None:
            if batch.hostname is None or batch.platform is None or batch.vitals is None:
                raise AppError(
                    "DEVICE_CREATE_INVALID",
                    "New devices require hostname, platform, and vitals.",
                    status_code=400,
                )
            device = DeviceOut(
                id=batch.device_id,
                name=batch.hostname,
                hostname=batch.hostname,
                platform=batch.platform,
                status=batch.status or DeviceStatus.ONLINE,
                lastSeenAt=now,
                tags=[],
                vitals=batch.vitals,
                capabilities=_normalize_capabilities(batch.capabilities),
            )
        else:
            vitals = batch.vitals or existing.vitals
            # Only update capabilities when the batch explicitly includes the field.
            if "capabilities" in batch.model_fields_set:
                capabilities = _normalize_capabilities(batch.capabilities)
            else:
                capabilities = existing.capabilities
            device = DeviceOut(
                id=existing.id,
                name=existing.name,
                hostname=batch.hostname or existing.hostname,
                platform=batch.platform or existing.platform,
                status=batch.status or existing.status,
                lastSeenAt=now,
                tags=existing.tags,
                vitals=vitals,
                capabilities=capabilities,
            )

        self._uow.devices.upsert_device(device)

        samples: list[MetricSampleOut] = []
        for reading in batch.readings:
            samples.append(
                MetricSampleOut(
                    deviceId=batch.device_id,
                    kind=reading.kind,
                    value=reading.value,
                    unit=reading.unit,
                    recordedAt=reading.recorded_at or now,
                )
            )
        inserted = self._uow.telemetry.add_samples(samples)

        if batch.running_apps:
            self._uow.telemetry.set_running_apps(batch.device_id, batch.running_apps)

        if batch.batch_id:
            self._uow.telemetry.mark_batch(batch.batch_id)

        device_payload = device.model_dump(by_alias=True, mode="json")
        self._publisher.publish_many(
            [
                {
                    "event": "device.updated",
                    "deviceId": device.id,
                    "payload": {"device": device_payload},
                },
                {
                    "event": "telemetry.batch",
                    "deviceId": device.id,
                    "payload": {
                        "deviceId": device.id,
                        "inserted": inserted,
                        "batchId": batch.batch_id,
                    },
                },
            ]
        )

        return {
            "accepted": True,
            "duplicate": False,
            "deviceId": batch.device_id,
            "inserted": inserted,
        }
