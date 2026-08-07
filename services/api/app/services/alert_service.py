from app.config import get_settings
from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import IAlertRepository, UnitOfWork
from app.repositories.mongo.alerts import MongoAlertRepository
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.schemas import AlertOut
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

    def _alerts(self) -> IAlertRepository:
        if is_mongo_configured(self._settings):
            return MongoAlertRepository(self._settings)
        return self._uow.alerts

    def list_alerts(self) -> list[AlertOut]:
        try:
            return self._alerts().list_alerts()
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not list alerts: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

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

        self._publisher.publish(
            event="alert.acknowledged",
            device_id=saved.device_id,
            payload={"alert": saved.model_dump(by_alias=True, mode="json")},
        )
        return saved
