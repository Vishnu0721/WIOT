"""Pydantic request/response models.

Telemetry accepts only the known metric fields, all optional — a metric the
operator switched off is simply absent from the payload, and the stored
document must reflect that rather than carrying a null placeholder.
"""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEVICE_ID_RE = re.compile(r"^WIOT-[0-9a-fA-F-]{36}$")


def _validate_device_id(value: str) -> str:
    if not DEVICE_ID_RE.match(value):
        raise ValueError("device_id must look like WIOT-<uuid4>")
    return value


class DeviceRegistration(BaseModel):
    device_id: str
    hostname: str = ""
    platform: str = ""
    agent_version: str = ""
    webhook_url: str = ""

    _check_id = field_validator("device_id")(_validate_device_id)


class EnrollmentRequest(BaseModel):
    """First contact from a device that has no token yet.

    Only the device's self-generated identity and descriptive metadata: no
    shared secret, because there is nothing an agent could safely carry.
    """

    device_id: str
    hostname: str = ""
    platform: str = ""
    agent_version: str = ""
    webhook_url: str = ""

    _check_id = field_validator("device_id")(_validate_device_id)


class MemoryUsage(BaseModel):
    total: int | None = None
    used: int | None = None
    available: int | None = None
    percent: float | None = None


class ProcessInfo(BaseModel):
    """One process or application with its metrics. Extra keys are allowed so
    a newer agent can add attributes without a backend deploy."""

    model_config = ConfigDict(extra="allow")

    name: str = ""
    pid: int | None = None
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_rss_mb: float | None = None
    memory_vms_mb: float | None = None
    threads: int | None = None
    status: str | None = None


class TelemetryIn(BaseModel):
    # Reject unknown fields so a typo'd metric name fails loudly rather than
    # silently landing in the database as junk.
    model_config = ConfigDict(extra="forbid")

    device_id: str
    timestamp: str | None = None

    cpu_percent: float | None = None
    memory: MemoryUsage | None = None
    total_threads: int | None = None
    running_applications_count: int | None = None
    # Agents send one object per application (name, pid, CPU, memory,
    # threads). The bare-name form is still accepted so documents written by
    # older agents remain valid and a mixed fleet keeps working.
    running_applications: list[ProcessInfo] | list[str] | None = None
    network_latency_ms: float | None = None
    rdp_sessions: Any | None = None

    # --- process telemetry (optional: older agents omit these entirely) ---
    process_count: int | None = None
    top_processes: list[ProcessInfo] | None = None

    _check_id = field_validator("device_id")(_validate_device_id)

    @field_validator("top_processes")
    @classmethod
    def _cap_top_processes(cls, value):
        """Defensive bound: a misconfigured or hostile agent must not be able
        to push an unbounded process list into the database."""
        if value is not None and len(value) > 100:
            raise ValueError("top_processes may contain at most 100 entries")
        return value

    @field_validator("running_applications")
    @classmethod
    def _cap_applications(cls, value):
        # Matches MAX_APPLICATIONS_LIMIT on the agent, enforced again here
        # because the server cannot trust a client-side bound.
        if value is not None and len(value) > 500:
            raise ValueError("running_applications may contain at most 500 entries")
        return value


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    command: str = Field(min_length=1)


class QueuedCommandIn(BaseModel):
    """A command queued into wiot.device_commands.

    The field names are the platform's, not ours — deviceId, requestedBy,
    createdAt and note are camelCase because that is what the collection
    already contains, and renaming them would break every document written
    before today. `extra="allow"` lets action-specific fields (a pid, a
    process name, a priority) ride along untouched.
    """

    model_config = ConfigDict(extra="allow")

    deviceId: str
    type: str = Field(min_length=1)
    requestedBy: str = ""
    note: str = ""

    @field_validator("deviceId")
    @classmethod
    def _device_id(cls, value: str) -> str:
        return _validate_device_id(value)


class StatusResponse(BaseModel):
    status: Literal["ok", "success", "error"]
    message: str = ""
