from datetime import datetime, timezone
from uuid import uuid4

from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import UnitOfWork
from app.schemas import (
    CommandCreateIn,
    CommandOut,
    CommandStatus,
    CommandType,
    DevicePlatform,
    UserOut,
)


class CommandService:
    """Phase 1 stub: queue commands only. Agent webhook delivery is later."""

    def __init__(
        self,
        uow: UnitOfWork,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._uow = uow
        self._publisher = publisher or get_realtime_publisher()

    def queue(
        self,
        device_id: str,
        payload: CommandCreateIn,
        requested_by: UserOut,
    ) -> CommandOut:
        device = self._uow.devices.get_device(device_id)
        if device is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )

        if (
            payload.type == CommandType.RDP_RESET
            and device.platform != DevicePlatform.WINDOWS
        ):
            raise AppError(
                "COMMAND_UNSUPPORTED",
                "RDP reset is only available for Windows devices.",
                status_code=400,
            )

        command = CommandOut(
            id=f"cmd-{uuid4().hex[:12]}",
            deviceId=device_id,
            type=payload.type,
            status=CommandStatus.QUEUED,
            requestedBy=requested_by.id,
            createdAt=datetime.now(timezone.utc),
            note=payload.note
            or "Queued stub — signed webhook delivery arrives with the agent.",
        )
        saved = self._uow.commands.create(command)
        self._publisher.publish(
            event="command.updated",
            device_id=device_id,
            payload={"command": saved.model_dump(by_alias=True, mode="json")},
        )
        return saved

    def list_for_device(self, device_id: str) -> list[CommandOut]:
        if self._uow.devices.get_device(device_id) is None:
            raise AppError(
                "DEVICE_NOT_FOUND",
                f'Device "{device_id}" was not found.',
                status_code=404,
            )
        return self._uow.commands.list_for_device(device_id)
