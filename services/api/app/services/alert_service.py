from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import UnitOfWork
from app.schemas import AlertOut


class AlertService:
    def __init__(
        self,
        uow: UnitOfWork,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._uow = uow
        self._publisher = publisher or get_realtime_publisher()

    def list_alerts(self) -> list[AlertOut]:
        return self._uow.alerts.list_alerts()

    def acknowledge(self, alert_id: str) -> AlertOut:
        alert = self._uow.alerts.get_alert(alert_id)
        if alert is None:
            raise AppError(
                "ALERT_NOT_FOUND",
                f'Alert "{alert_id}" was not found.',
                status_code=404,
            )
        updated = alert.model_copy(update={"acknowledged": True})
        saved = self._uow.alerts.save_alert(updated)
        self._publisher.publish(
            event="alert.acknowledged",
            device_id=saved.device_id,
            payload={"alert": saved.model_dump(by_alias=True, mode="json")},
        )
        return saved
