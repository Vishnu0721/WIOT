from app.config import get_settings
from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import IAlertRepository, UnitOfWork
from app.repositories.local_cache import LocalFleetCache
from app.repositories.mongo.alerts import MongoAlertRepository
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.schemas import AlertOut
from app.services.data_read import DataRead
from pymongo.errors import PyMongoError


class AlertService:
    def __init__(
        self,
        uow: UnitOfWork,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._uow = uow
        self._settings = get_settings()
        self._publisher = publisher or get_realtime_publisher()
        self._cache = LocalFleetCache(self._settings)

    def _use_mongo(self) -> bool:
        return is_mongo_configured(self._settings)

    def _alerts(self) -> IAlertRepository:
        if self._use_mongo():
            return MongoAlertRepository(self._settings)
        return self._uow.alerts

    def list_alerts(self) -> DataRead[list[AlertOut]]:
        if self._use_mongo():
            try:
                alerts = MongoAlertRepository(self._settings).list_alerts()
            except PyMongoError as exc:
                cached = self._cache.read_models(self._cache.alerts_key(), AlertOut)
                if cached is not None:
                    items, cached_at = cached
                    return DataRead(
                        data=items,
                        source="cache",
                        cached_at=cached_at,
                        message=(
                            "Atlas unreachable — showing last live alerts snapshot. "
                            f"Detail: {explain_mongo_error(exc)}"
                        ),
                    )
                raise AppError(
                    "MONGO_UNAVAILABLE",
                    (
                        "Could not list alerts and no live snapshot is cached yet. "
                        f"{explain_mongo_error(exc)}"
                    ),
                    status_code=503,
                ) from exc

            self._cache.write_models(self._cache.alerts_key(), alerts)
            return DataRead(data=alerts, source="live")

        return DataRead(data=self._uow.alerts.list_alerts(), source="memory")

    def acknowledge(self, alert_id: str) -> AlertOut:
        try:
            repo = self._alerts()
            alert = repo.get_alert(alert_id)
            if alert is None:
                raise AppError(
                    "ALERT_NOT_FOUND",
                    f'Alert "{alert_id}" was not found.',
                    status_code=404,
                )
            updated = alert.model_copy(update={"acknowledged": True})
            saved = repo.save_alert(updated)
        except AppError:
            raise
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not acknowledge alert: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        # Refresh live snapshot only when Mongo is the source of truth.
        if self._use_mongo():
            try:
                self._cache.write_models(
                    self._cache.alerts_key(),
                    MongoAlertRepository(self._settings).list_alerts(),
                )
            except PyMongoError:
                pass

        self._publisher.publish(
            event="alert.acknowledged",
            device_id=saved.device_id,
            payload={"alert": saved.model_dump(by_alias=True, mode="json")},
        )
        return saved
