from datetime import datetime, timezone
import logging
from uuid import uuid4

from pymongo.errors import PyMongoError

from app.config import get_settings
from app.errors import AppError
from app.realtime.publisher import RealtimePublisher, get_realtime_publisher
from app.repositories.interfaces import ICommandRepository, UnitOfWork
from app.repositories.mongo.client import explain_mongo_error, is_mongo_configured
from app.repositories.mongo.commands import MongoCommandRepository
from app.schemas import (
    CommandCreateIn,
    CommandDeleteOut,
    CommandOut,
    CommandStatus,
    CommandType,
    DeviceOut,
    DevicePlatform,
    UserOut,
)
from app.services.agent_webhook import (
    FreeCpuCommand,
    OtaPackage,
    ProcessTarget,
    ShellCommand,
    StartProcessCommand,
    deliver_command_to_agent,
    validate_free_cpu_command,
    validate_ota_package,
    validate_process_priority_target,
    validate_process_target,
    validate_shell_command,
    validate_start_process_command,
)
from app.services.command_backend_proxy import (
    CommandBackendProxy,
    remote_backend_enabled,
)
from app.services.device_action_policy import assert_command_allowed
from app.services.device_service import DeviceService

logger = logging.getLogger("wiot.api.commands")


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

    def _use_mongo(self) -> bool:
        return is_mongo_configured(self._settings)

    def _commands(self) -> ICommandRepository:
        if self._use_mongo():
            return MongoCommandRepository(self._settings)
        return self._uow.commands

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

    def _persist(self, command: CommandOut) -> CommandOut:
        try:
            return self._commands().save(command)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not persist command: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def _resolve_ota(self, payload: CommandCreateIn) -> OtaPackage | None:
        if payload.type != CommandType.OTA:
            return None
        try:
            return validate_ota_package(
                version=payload.ota_version,
                url=payload.ota_url,
                sha256=payload.ota_sha256,
                settings=self._settings,
            )
        except ValueError as exc:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                str(exc),
                status_code=400,
            ) from exc

    def _resolve_process(self, payload: CommandCreateIn) -> ProcessTarget | None:
        if payload.type == CommandType.SET_PROCESS_PRIORITY:
            try:
                return validate_process_priority_target(
                    pid=payload.process_pid,
                    name=payload.process_name,
                    priority=(
                        payload.process_priority.value
                        if payload.process_priority is not None
                        else None
                    ),
                )
            except ValueError as exc:
                raise AppError(
                    "COMMAND_UNSUPPORTED",
                    str(exc),
                    status_code=400,
                ) from exc
        if payload.type not in {
            CommandType.STOP_PROCESS,
            CommandType.SUSPEND_PROCESS,
            CommandType.RESUME_PROCESS,
        }:
            return None
        try:
            return validate_process_target(
                pid=payload.process_pid,
                name=payload.process_name,
                force=payload.process_force,
            )
        except ValueError as exc:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                str(exc),
                status_code=400,
            ) from exc

    def _resolve_shell(self, payload: CommandCreateIn) -> ShellCommand | None:
        if payload.type != CommandType.EXECUTE_SHELL:
            return None
        try:
            return validate_shell_command(
                target=payload.shell_target,
                args=payload.shell_args,
            )
        except ValueError as exc:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                str(exc),
                status_code=400,
            ) from exc

    def _resolve_start_process(
        self,
        payload: CommandCreateIn,
    ) -> StartProcessCommand | None:
        if payload.type != CommandType.START_PROCESS:
            return None
        try:
            return validate_start_process_command(
                executable=payload.process_executable,
                args=payload.process_args,
            )
        except ValueError as exc:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                str(exc),
                status_code=400,
            ) from exc

    def _resolve_free_cpu(self, payload: CommandCreateIn) -> FreeCpuCommand | None:
        if payload.type != CommandType.FREE_CPU:
            return None
        try:
            return validate_free_cpu_command(
                threshold=payload.free_cpu_threshold,
                limit=payload.free_cpu_limit,
                action=payload.free_cpu_action,
            )
        except ValueError as exc:
            raise AppError(
                "COMMAND_UNSUPPORTED",
                str(exc),
                status_code=400,
            ) from exc

    def _assert_deliverable(
        self,
        payload: CommandCreateIn,
        device: DeviceOut,
        *,
        ota: OtaPackage | None,
        process: ProcessTarget | None,
    ) -> None:
        if payload.type == CommandType.RESTART:
            return

        if payload.type == CommandType.SHUTDOWN:
            return

        if payload.type == CommandType.OTA:
            if ota is None:
                raise AppError(
                    "COMMAND_UNSUPPORTED",
                    "OTA requires otaVersion, otaUrl (https), and otaSha256.",
                    status_code=400,
                )
            return

        if payload.type == CommandType.RDP_RESET:
            if device.platform != DevicePlatform.WINDOWS:
                raise AppError(
                    "COMMAND_UNSUPPORTED",
                    "RDP reset is only available for Windows devices.",
                    status_code=400,
                )
            return

        if payload.type in {
            CommandType.STOP_PROCESS,
            CommandType.SUSPEND_PROCESS,
            CommandType.RESUME_PROCESS,
            CommandType.SET_PROCESS_PRIORITY,
        }:
            if process is None:
                raise AppError(
                    "COMMAND_UNSUPPORTED",
                    "Process commands require processPid and/or processName.",
                    status_code=400,
                )
            return

        if payload.type == CommandType.EXECUTE_SHELL:
            return

        if payload.type == CommandType.START_PROCESS:
            return

        if payload.type == CommandType.FREE_CPU:
            return

        raise AppError(
            "COMMAND_UNSUPPORTED",
            f'Command type "{payload.type.value}" is not supported.',
            status_code=400,
        )

    def _default_note(
        self,
        payload: CommandCreateIn,
        *,
        ota: OtaPackage | None,
        process: ProcessTarget | None,
        memory_mode: bool,
    ) -> str:
        if payload.note:
            return payload.note
        if memory_mode:
            return (
                "Queued in memory mode. Configure MONGODB_URI so the agent "
                "can poll portal_commands (or enable webhook delivery)."
            )
        if self._settings.resolved_command_delivery_mode == "queue":
            if payload.type == CommandType.OTA and ota is not None:
                return f"Queued OTA {ota.version} — waiting for agent poll…"
            if process is not None and payload.type in {
                CommandType.STOP_PROCESS,
                CommandType.SUSPEND_PROCESS,
                CommandType.RESUME_PROCESS,
                CommandType.SET_PROCESS_PRIORITY,
            }:
                target = (
                    f"pid {process.pid}"
                    if process.pid is not None
                    else f"name {process.name}"
                )
                return f"Queued {payload.type.value} ({target}) — waiting for agent poll…"
            return "Queued — waiting for agent to poll portal_commands…"
        if payload.type == CommandType.OTA and ota is not None:
            return f"Queued OTA {ota.version} — delivering to agent webhook…"
        if payload.type == CommandType.RDP_RESET:
            return (
                "Queued RDP reset — delivering to agent webhook "
                "(requires agent allow-list entry 'rdp_reset')…"
            )
        if payload.type == CommandType.SHUTDOWN:
            return "Queued shutdown — delivering to agent webhook…"
        if process is not None and payload.type in {
            CommandType.STOP_PROCESS,
            CommandType.SUSPEND_PROCESS,
            CommandType.RESUME_PROCESS,
            CommandType.SET_PROCESS_PRIORITY,
        }:
            target = (
                f"pid {process.pid}"
                if process.pid is not None
                else f"name {process.name}"
            )
            if payload.type == CommandType.STOP_PROCESS and process.force:
                return f"Queued force stop ({target}) — delivering to agent webhook…"
            if payload.type == CommandType.SET_PROCESS_PRIORITY and process.priority:
                return (
                    f"Queued priority {process.priority} for ({target}) "
                    "— delivering to agent webhook…"
                )
            return f"Queued {payload.type.value} ({target}) — delivering to agent webhook…"
        return "Queued — delivering to agent webhook…"

    def queue(
        self,
        device_id: str,
        payload: CommandCreateIn,
        requested_by: UserOut,
    ) -> CommandOut:
        device = self._require_device(device_id)
        assert_command_allowed(
            device=device,
            command_type=payload.type,
            requested_by=requested_by,
        )
        ota = self._resolve_ota(payload)
        process = self._resolve_process(payload)
        shell = self._resolve_shell(payload)
        start_process = self._resolve_start_process(payload)
        free_cpu = self._resolve_free_cpu(payload)
        self._assert_deliverable(payload, device, ota=ota, process=process)

        # Teammate Render pull-model: portal API holds ADMIN_TOKEN, browser does not.
        if remote_backend_enabled(self._settings):
            saved = CommandBackendProxy(self._settings).send_command(
                device_id,
                payload,
                ota=ota,
                process=process,
                shell=shell,
                start_process=start_process,
                free_cpu=free_cpu,
            )
            if not saved.requested_by or saved.requested_by == "portal":
                saved = saved.model_copy(update={"requested_by": requested_by.id})
            try:
                self._publish(device_id, saved)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "Realtime publish failed after remote send for %s — command still queued",
                    saved.id,
                )
            return saved

        # Memory/demo mode has no OS-agent registry — queue only (in-memory).
        if not self._use_mongo():
            command = CommandOut(
                id=f"cmd-{uuid4().hex[:12]}",
                deviceId=device_id,
                type=payload.type,
                status=CommandStatus.QUEUED,
                requestedBy=requested_by.id,
                createdAt=datetime.now(timezone.utc),
                note=self._default_note(
                    payload, ota=ota, process=process, memory_mode=True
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
            note=self._default_note(
                payload, ota=ota, process=process, memory_mode=False
            ),
        )
        saved = self._persist(command)
        self._publish(device_id, saved)

        mode = self._settings.resolved_command_delivery_mode
        if mode == "queue":
            # Pull model: leave as queued for agent poll + ACK. Optional
            # best-effort webhook push upgrades to sent; never fail the POST.
            try:
                delivery = deliver_command_to_agent(
                    portal_device_id=device_id,
                    command_type=payload.type,
                    settings=self._settings,
                    ota=ota,
                    process=process,
                    shell=shell,
                    start_process=start_process,
                    free_cpu=free_cpu,
                    command_id=saved.id,
                )
            except PyMongoError as exc:
                logger.warning(
                    "Queue mode: webhook resolve skipped for %s: %s",
                    saved.id,
                    exc,
                )
                return saved

            if delivery.ok:
                updated = saved.model_copy(
                    update={
                        "status": CommandStatus.SENT,
                        "note": (
                            f"{delivery.message} "
                            "(also queued for agent poll if needed)."
                        ),
                    }
                )
                try:
                    saved = self._persist(updated)
                except AppError:
                    logger.exception(
                        "Queue mode: SENT persist failed for %s", saved.id
                    )
                    saved = updated
                self._publish(device_id, saved)
            else:
                logger.info(
                    "Queue mode: webhook unreachable for %s — left pending: %s",
                    saved.id,
                    delivery.message,
                )
            return saved

        try:
            delivery = deliver_command_to_agent(
                portal_device_id=device_id,
                command_type=payload.type,
                settings=self._settings,
                ota=ota,
                process=process,
                shell=shell,
                start_process=start_process,
                free_cpu=free_cpu,
                command_id=saved.id,
            )
        except PyMongoError as exc:
            note = (
                "Could not resolve agent webhook registry in MongoDB. "
                f"{explain_mongo_error(exc)}"
            )
            failed = saved.model_copy(
                update={"status": CommandStatus.FAILED, "note": note},
            )
            try:
                self._persist(failed)
                self._publish(device_id, failed)
            except PyMongoError:
                logger.exception(
                    "Could not persist FAILED after registry error for %s",
                    saved.id,
                )
            raise AppError("MONGO_UNAVAILABLE", note, status_code=503) from exc

        if not delivery.ok:
            updated = saved.model_copy(
                update={
                    "status": CommandStatus.FAILED,
                    "note": delivery.message,
                }
            )
            self._persist(updated)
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
        try:
            saved = self._persist(updated)
        except AppError as exc:
            logger.error(
                "Command %s delivered but SENT persist failed: %s",
                saved.id,
                exc,
            )
            saved = updated
        self._publish(device_id, saved)
        return saved

    def list_pending_for_device(self, device_id: str) -> list[CommandOut]:
        """Commands waiting for agent poll (status=queued)."""
        return [
            cmd
            for cmd in self.list_for_device(device_id)
            if cmd.status == CommandStatus.QUEUED
        ]

    def claim_for_agent(self, command_id: str, device_id: str) -> CommandOut:
        """Mark queued → sent when the agent picks up the command."""
        command = self._require_command(command_id, device_id)
        if command.status == CommandStatus.QUEUED:
            updated = command.model_copy(
                update={
                    "status": CommandStatus.SENT,
                    "note": "Dispatched — claimed by agent poll.",
                }
            )
            saved = self._persist(updated) if self._use_mongo() else self._uow.commands.save(updated)
            self._publish(device_id, saved)
            return saved
        return command

    def ack_from_agent(
        self,
        command_id: str,
        device_id: str,
        *,
        success: bool,
        message: str | None,
    ) -> CommandOut:
        """Agent finished work — mark acked or failed."""
        command = self._require_command(command_id, device_id)
        note = (message or "").strip() or (
            "Agent reported success." if success else "Agent reported failure."
        )
        updated = command.model_copy(
            update={
                "status": CommandStatus.ACKED if success else CommandStatus.FAILED,
                "note": note,
            }
        )
        if self._use_mongo():
            saved = self._persist(updated)
        else:
            saved = self._uow.commands.save(updated)
        self._publish(device_id, saved)
        return saved

    def _require_command(self, command_id: str, device_id: str) -> CommandOut:
        try:
            command = self._commands().get(command_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not load command: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc
        if command is None or command.device_id != device_id:
            raise AppError(
                "COMMAND_NOT_FOUND",
                "That command was not found for this device.",
                status_code=404,
            )
        return command

    def list_for_device(self, device_id: str) -> list[CommandOut]:
        self._require_device(device_id)
        if remote_backend_enabled(self._settings):
            return CommandBackendProxy(self._settings).list_commands(device_id)
        if not self._use_mongo():
            return self._uow.commands.list_for_device(device_id)
        try:
            return self._commands().list_for_device(device_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not list commands: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

    def delete_for_device(self, device_id: str, command_id: str) -> CommandDeleteOut:
        """Remove a portal history row only — does not undo the agent action."""
        self._require_device(device_id)
        if remote_backend_enabled(self._settings):
            raise AppError(
                "COMMAND_UNSUPPORTED",
                "Removing command history is not available on the command backend.",
                status_code=400,
            )
        repo = self._commands()
        try:
            command = repo.get(command_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not load command: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if command is None or command.device_id != device_id:
            raise AppError(
                "COMMAND_NOT_FOUND",
                "That command was not found for this device.",
                status_code=404,
            )

        try:
            deleted = repo.delete(command_id)
        except PyMongoError as exc:
            raise AppError(
                "MONGO_UNAVAILABLE",
                f"Could not delete command: {explain_mongo_error(exc)}",
                status_code=503,
            ) from exc

        if not deleted:
            raise AppError(
                "COMMAND_NOT_FOUND",
                "That command was not found for this device.",
                status_code=404,
            )

        self._publish(
            device_id,
            command.model_copy(update={"note": "Removed from portal history."}),
        )
        return CommandDeleteOut(commandId=command_id, deviceId=device_id)
