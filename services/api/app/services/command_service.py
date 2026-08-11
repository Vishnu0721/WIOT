from datetime import datetime, timezone
from uuid import uuid4

from app.config import get_settings
from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import UnitOfWork
from app.repositories.mongo.client import is_mongo_configured
from app.schemas import (
    CommandCreateIn,
    CommandOut,
    CommandStatus,
    CommandType,
    DeviceOut,
    DevicePlatform,
    UserOut,
)
from app.services.agent_webhook import deliver_command_to_agent
from app.services.device_service import DeviceService


class CommandService:
    """Queue admin commands and deliver allow-listed ones to the OS agent webhook."""

    def __init__(
        self,
        uow: UnitOfWork,
        publisher: RealtimePublisher | None = None,
    ) -> None:
        self._uow = uow
        self._publisher = publisher or get_realtime_publisher()
        self._settings = get_settings()

    def _require_device(self, device_id: str) -> DeviceOut:
        # Resolve via DeviceService so Atlas inventory devices work, not only
        # the in-memory demo seed.
        return DeviceService(self._uow).get_device(device_id).data

    def _publish(self, device_id: str, command: CommandOut) -> None:
        self._publisher.publish(
            event="command.updated",
            device_id=device_id,
            payload={"command": command.model_dump(by_alias=True, mode="json")},
        )

    def _assert_deliverable(self, payload: CommandCreateIn, device: DeviceOut) -> None:
        if (
            payload.type == CommandType.RDP_RESET
            and device.platform != DevicePlatform.WINDOWS
        ):
            raise AppError(
                "COMMAND_UNSUPPORTED",
                "RDP reset is only available for Windows devices.",
                status_code=400,
            )

        if payload.type == CommandType.OTA:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                (
                    "OTA cannot be delivered yet: the OS agent requires "
                    "version + HTTPS package URL + sha256, and an allow-listed "
                    "update host. The portal does not collect those fields yet."
                ),
                status_code=400,
            )

        if payload.type == CommandType.RDP_RESET:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                (
                    "RDP reset is not in the OS agent command allow-list "
                    "(restart/shutdown/execute_shell/start_process/stop_process/ota_update)."
                ),
                status_code=400,
            )

        if payload.type != CommandType.RESTART:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                f'Command type "{payload.type.value}" is not supported.',
                status_code=400,
            )

    def queue(
        self,
        device_id: str,
        payload: CommandCreateIn,
        requested_by: UserOut,
    ) -> CommandOut:
        device = self._require_device(device_id)
        self._assert_deliverable(payload, device)

        # Memory/demo mode has no OS-agent registry — queue only.
        if not is_mongo_configured(self._settings):
            command = CommandOut(
                id=f"cmd-{uuid4().hex[:12]}",
                deviceId=device_id,
                type=payload.type,
                status=CommandStatus.QUEUED,
                requestedBy=requested_by.id,
                createdAt=datetime.now(timezone.utc),
                note=payload.note
                or (
                    "Queued in memory mode. Configure MONGODB_URI and register "
                    "the OS agent webhook_url to deliver live."
                ),
            )
            saved = self._uow.commands.create(command)
            self._publish(device_id, saved)
            return saved

        command = CommandOut(
            id=f"cmd-{uuid4().hex[:12]}",
            deviceId=device_id,
            type=payload.type,
            status=CommandStatus.QUEUED,
            requestedBy=requested_by.id,
            createdAt=datetime.now(timezone.utc),
            note=payload.note or "Queued — delivering to agent webhook…",
        )
        saved = self._uow.commands.create(command)
        self._publish(device_id, saved)

        delivery = deliver_command_to_agent(
            portal_device_id=device_id,
            command_type=payload.type,
            settings=self._settings,
        )

        if not delivery.ok:
            updated = saved.model_copy(
                update={
                    "status": CommandStatus.FAILED,
                    "note": delivery.message,
                }
            )
            self._uow.commands.save(updated)
            self._publish(device_id, updated)
            raise AppError(
                "COMMAND_DELIVERY_FAILED",
                delivery.message,
                status_code=502,
            )

        updated = saved.model_copy(
            update={
                "status": CommandStatus.SENT,
                "note": delivery.message,
            }
        )
        saved = self._uow.commands.save(updated)
        self._publish(device_id, saved)
        return saved

    def list_for_device(self, device_id: str) -> list[CommandOut]:
        self._require_device(device_id)
        return self._uow.commands.list_for_device(device_id)
