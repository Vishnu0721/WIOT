"""Validation policy for every remote command the agent runs.

This module is the single choke point every remote command must pass
through before anything touches the OS. It is intentionally allowlist-first:
a command, shell target, or executable that isn't explicitly listed here is
rejected, rather than trying to blocklist everything dangerous.

Edit the ALLOWED_* sets below to match what your fleet actually needs.
"""

import os
import platform
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import psutil

ALLOWED_COMMANDS = {
    "restart",
    "shutdown",
    "execute_shell",
    "start_process",
    "stop_process",
    "suspend_process",
    "resume_process",
    "set_process_priority",
    "free_cpu",
    "ota_update",
    "rdp_reset",
}

# CPU-relief tuning. `free_cpu` picks its own targets, so it is bounded on
# every axis: it will never act on more than MAX_FREE_CPU_TARGETS processes,
# never on one below MIN_FREE_CPU_THRESHOLD percent, and its default action
# is the reversible one.
MAX_FREE_CPU_TARGETS = 5
MIN_FREE_CPU_THRESHOLD = 5.0
DEFAULT_FREE_CPU_THRESHOLD = 20.0
FREE_CPU_ACTIONS = ("deprioritize", "suspend", "terminate")

PRIORITY_LEVELS = ("idle", "low", "normal", "high")

# Hosts permitted to serve OTA update packages. Empty by default, which
# rejects every OTA request until an operator explicitly opts a host in —
# an unrestricted OTA source is a remote-code-execution path.
ALLOWED_OTA_HOSTS: set[str] = set()

_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")

# Display names for logs and the GUI.
COMMAND_LABELS = {
    "restart": "Restart Device",
    "shutdown": "Shutdown Device",
    "execute_shell": "Execute Shell Command",
    "start_process": "Start Process",
    "stop_process": "Stop Process",
    "suspend_process": "Suspend Process",
    "resume_process": "Resume Process",
    "set_process_priority": "Set Process Priority",
    "free_cpu": "Free CPU",
    "ota_update": "OTA Update",
    "rdp_reset": "Reset Remote Desktop Service",
}


def command_label(command: str) -> str:
    return COMMAND_LABELS.get(str(command).strip().lower(), str(command))

IS_WINDOWS = platform.system() == "Windows"

# Symbolic shell command name -> real argv + the argument tokens (if any)
# a caller may supply. Execution always uses argv lists (no shell=True),
# so shell metacharacters in an argument can never trigger a second command.
# The symbolic names are deliberately identical across platforms, so the
# Unified Web Platform can issue one command to a mixed fleet.
_WINDOWS_SHELL_COMMANDS = {
    "ipconfig": {"argv": ["ipconfig"], "allowed_args": set()},
    "systeminfo": {"argv": ["systeminfo"], "allowed_args": set()},
    "tasklist": {"argv": ["tasklist"], "allowed_args": set()},
    "disk_usage": {"argv": ["wmic", "logicaldisk", "get", "size,freespace,caption"], "allowed_args": set()},
}

_POSIX_SHELL_COMMANDS = {
    "ipconfig": {"argv": ["ip", "addr"], "allowed_args": set()},
    "systeminfo": {"argv": ["uname", "-a"], "allowed_args": set()},
    "tasklist": {"argv": ["ps", "-eo", "pid,comm,%cpu,%mem"], "allowed_args": set()},
    "disk_usage": {"argv": ["df", "-h"], "allowed_args": set()},
}

ALLOWED_SHELL_COMMANDS = _WINDOWS_SHELL_COMMANDS if IS_WINDOWS else _POSIX_SHELL_COMMANDS

# Executables (matched on basename, case-insensitive) that "start_process" is
# permitted to launch. Add fully-vetted apps here for your environment.
ALLOWED_PROCESS_EXECUTABLES = (
    {"notepad.exe", "calc.exe"} if IS_WINDOWS else {"gedit", "xterm", "gnome-calculator"}
)

# Processes "stop_process" must never be allowed to terminate, even if a
# caller supplies a matching pid/name, because doing so could crash the OS.
# Note: the Python interpreter is deliberately NOT listed. It used to be, as
# a blunt way of stopping the agent killing itself, but that also blocked
# managing any runaway Python job — one of the main reasons to have these
# commands. The agent is now protected precisely, by PID, in _agent_pids().
_WINDOWS_PROTECTED = {
    "system", "system idle process", "registry", "memcompression",
    "csrss.exe", "wininit.exe", "winlogon.exe", "smss.exe",
    "services.exe", "lsass.exe", "explorer.exe", "svchost.exe",
    "dwm.exe", "fontdrvhost.exe", "spoolsv.exe",
}

_POSIX_PROTECTED = {
    "systemd", "init", "kthreadd", "kernel", "dbus-daemon", "dbus",
    "systemd-journald", "systemd-logind", "systemd-udevd", "udevd",
    "sshd", "getty", "login", "polkitd", "cron", "crond", "rsyslogd",
}

PROTECTED_PROCESS_NAMES = _WINDOWS_PROTECTED if IS_WINDOWS else _POSIX_PROTECTED

# Defense-in-depth: even allowlisted arguments are scanned for shell
# metacharacters, path traversal, and known-destructive substrings.
_DANGEROUS_PATTERNS = [
    re.compile(r"[;&|`$]"),
    re.compile(r"\.\."),
    re.compile(r"[<>]"),
    re.compile(r"rm\s+-rf", re.IGNORECASE),
    re.compile(r"format\s+[a-z]:", re.IGNORECASE),
    re.compile(r"del\s+/[a-z]*[sf]", re.IGNORECASE),
    re.compile(r":\(\)\s*\{", re.IGNORECASE),  # shell fork bomb
]


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""
    normalized: dict = field(default_factory=dict)


def _dangerous_match(value: str) -> str | None:
    for pattern in _DANGEROUS_PATTERNS:
        if pattern.search(value):
            return pattern.pattern
    return None


def _validate_restart_or_shutdown(command: str, payload: dict) -> GuardrailResult:
    return GuardrailResult(True, normalized={"command": command})


def _validate_execute_shell(payload: dict) -> GuardrailResult:
    target = payload.get("target")
    if not isinstance(target, str) or target not in ALLOWED_SHELL_COMMANDS:
        return GuardrailResult(False, f"Shell target '{target}' is not allowlisted")

    spec = ALLOWED_SHELL_COMMANDS[target]
    args = payload.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return GuardrailResult(False, "'args' must be a list of strings")

    # An EMPTY allowed_args means this target takes no arguments at all. It
    # must not be read as "anything goes": guarding the membership test with
    # `if spec["allowed_args"]` skipped it entirely for every target defined
    # so far, which let a caller append arbitrary flags to each allowlisted
    # diagnostic — the opposite of what an allowlist is for.
    permitted = spec["allowed_args"]
    if args and not permitted:
        return GuardrailResult(False, f"'{target}' does not accept arguments")

    for arg in args:
        if arg not in permitted:
            return GuardrailResult(False, f"Argument '{arg}' is not permitted for '{target}'")
        danger = _dangerous_match(arg)
        if danger:
            return GuardrailResult(False, f"Argument '{arg}' matched a dangerous pattern")

    return GuardrailResult(True, normalized={"command": "execute_shell", "argv": [*spec["argv"], *args]})


def _validate_start_process(payload: dict) -> GuardrailResult:
    executable = payload.get("executable")
    if not isinstance(executable, str) or not executable:
        return GuardrailResult(False, "Missing 'executable'")

    basename = executable.replace("/", "\\").split("\\")[-1].lower()
    if basename not in ALLOWED_PROCESS_EXECUTABLES:
        return GuardrailResult(False, f"Executable '{basename}' is not allowlisted")
    if _dangerous_match(executable):
        return GuardrailResult(False, "Executable path contains disallowed characters")

    args = payload.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        return GuardrailResult(False, "'args' must be a list of strings")
    for arg in args:
        if _dangerous_match(arg):
            return GuardrailResult(False, f"Argument '{arg}' matched a dangerous pattern")

    return GuardrailResult(True, normalized={"command": "start_process", "executable": basename, "args": args})


def _agent_pids() -> set[int]:
    """This process and its ancestors.

    A remote command must never be able to suspend or kill the agent that is
    serving it — that would sever the only channel left for fixing whatever
    went wrong.
    """
    pids = {os.getpid()}
    try:
        parent = psutil.Process(os.getpid()).parent()
        while parent is not None and len(pids) < 8:
            pids.add(parent.pid)
            parent = parent.parent()
    except (psutil.Error, OSError):
        pass
    return pids


def _resolve_target(payload: dict, verb: str) -> GuardrailResult:
    """Shared 'pid or name' resolution for every process-control command.

    Returns a normalized dict carrying whichever identifier was supplied,
    after proving the target is neither OS-critical nor the agent itself.
    """
    pid = payload.get("pid")
    name = payload.get("name")

    if pid is not None:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return GuardrailResult(False, "'pid' must be a positive integer")
        if pid in _agent_pids():
            return GuardrailResult(False, f"Refusing to {verb} the wIoT agent itself (pid {pid})")
        try:
            proc_name = (psutil.Process(pid).name() or "").lower()
        except psutil.NoSuchProcess:
            return GuardrailResult(False, f"No process with pid {pid}")
        except psutil.AccessDenied:
            return GuardrailResult(False, f"Access denied inspecting pid {pid}; refusing for safety")
        if proc_name in PROTECTED_PROCESS_NAMES:
            return GuardrailResult(False, f"Refusing to {verb} protected process '{proc_name}'")
        return GuardrailResult(True, normalized={"pid": pid, "name": proc_name})

    if isinstance(name, str) and name.strip():
        cleaned = name.strip()
        if cleaned.lower() in PROTECTED_PROCESS_NAMES:
            return GuardrailResult(False, f"Refusing to {verb} protected process '{cleaned}'")
        return GuardrailResult(True, normalized={"name": cleaned})

    return GuardrailResult(False, "Must supply 'pid' or 'name'")


def _validate_stop_process(payload: dict) -> GuardrailResult:
    result = _resolve_target(payload, "stop")
    if not result.allowed:
        return result

    force = payload.get("force", False)
    if not isinstance(force, bool):
        return GuardrailResult(False, "'force' must be true or false")

    return GuardrailResult(
        True, normalized={"command": "stop_process", "force": force, **result.normalized}
    )


def _validate_suspend_process(payload: dict) -> GuardrailResult:
    result = _resolve_target(payload, "suspend")
    if not result.allowed:
        return result
    return GuardrailResult(True, normalized={"command": "suspend_process", **result.normalized})


def _validate_resume_process(payload: dict) -> GuardrailResult:
    # Resuming is not destructive, but it is still restricted to the same
    # target set so it cannot be used to probe for protected processes.
    result = _resolve_target(payload, "resume")
    if not result.allowed:
        return result
    return GuardrailResult(True, normalized={"command": "resume_process", **result.normalized})


def _validate_set_priority(payload: dict) -> GuardrailResult:
    result = _resolve_target(payload, "reprioritize")
    if not result.allowed:
        return result

    level = payload.get("priority")
    if not isinstance(level, str) or level.strip().lower() not in PRIORITY_LEVELS:
        return GuardrailResult(
            False, f"'priority' must be one of: {', '.join(PRIORITY_LEVELS)}"
        )

    return GuardrailResult(
        True,
        normalized={
            "command": "set_process_priority",
            "priority": level.strip().lower(),
            **result.normalized,
        },
    )


def _validate_free_cpu(payload: dict) -> GuardrailResult:
    """Validate an operator-initiated CPU-relief sweep.

    The agent chooses the targets here rather than the caller naming them, so
    every knob is bounded and the destructive action must be asked for
    explicitly.
    """
    threshold = payload.get("threshold", DEFAULT_FREE_CPU_THRESHOLD)
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        return GuardrailResult(False, "'threshold' must be a number (CPU percent)")
    threshold = float(threshold)
    if threshold < MIN_FREE_CPU_THRESHOLD:
        return GuardrailResult(
            False,
            f"'threshold' must be at least {MIN_FREE_CPU_THRESHOLD}% so the sweep "
            "cannot target every process on the machine",
        )

    limit = payload.get("limit", 3)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return GuardrailResult(False, "'limit' must be a positive integer")
    limit = min(limit, MAX_FREE_CPU_TARGETS)

    action = payload.get("action", "deprioritize")
    if not isinstance(action, str) or action.strip().lower() not in FREE_CPU_ACTIONS:
        return GuardrailResult(False, f"'action' must be one of: {', '.join(FREE_CPU_ACTIONS)}")

    return GuardrailResult(
        True,
        normalized={
            "command": "free_cpu",
            "threshold": threshold,
            "limit": limit,
            "action": action.strip().lower(),
        },
    )


def is_safe_target(pid: int, name: str) -> bool:
    """Whether `free_cpu` may act on this process. Applied at execution time,
    because the sweep picks its own targets."""
    return (name or "").lower() not in PROTECTED_PROCESS_NAMES and pid not in _agent_pids()


def _validate_ota_update(payload: dict) -> GuardrailResult:
    version = payload.get("version")
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        return GuardrailResult(False, "OTA 'version' must look like 1.2.3")

    url = payload.get("url")
    if not isinstance(url, str) or not url:
        return GuardrailResult(False, "Missing OTA 'url'")

    parsed = urlparse(url)
    if parsed.scheme != "https":
        return GuardrailResult(False, "OTA packages must be served over HTTPS")
    if not parsed.hostname:
        return GuardrailResult(False, "OTA 'url' has no host")
    if parsed.hostname.lower() not in ALLOWED_OTA_HOSTS:
        return GuardrailResult(
            False, f"OTA host '{parsed.hostname}' is not in the allowed update-source list"
        )

    checksum = payload.get("sha256")
    if not isinstance(checksum, str) or not _SHA256_RE.match(checksum):
        return GuardrailResult(False, "OTA 'sha256' must be a 64-character hex digest")

    return GuardrailResult(
        True, normalized={"command": "ota_update", "version": version, "url": url, "sha256": checksum}
    )


def _validate_rdp_reset(payload: dict) -> GuardrailResult:
    """Restart the remote-desktop service so a wedged session can be re-established.

    Takes no caller-supplied arguments at all: the service name is fixed per
    platform, so there is nothing here for a command author to steer. It is
    disruptive by nature — any live RDP session is dropped — which is the
    point of the command, but it means it is never a silent operation.
    """
    return GuardrailResult(True, normalized={"command": "rdp_reset"})


_VALIDATORS = {
    "restart": lambda payload: _validate_restart_or_shutdown("restart", payload),
    "shutdown": lambda payload: _validate_restart_or_shutdown("shutdown", payload),
    "execute_shell": _validate_execute_shell,
    "start_process": _validate_start_process,
    "stop_process": _validate_stop_process,
    "suspend_process": _validate_suspend_process,
    "resume_process": _validate_resume_process,
    "set_process_priority": _validate_set_priority,
    "free_cpu": _validate_free_cpu,
    "ota_update": _validate_ota_update,
    "rdp_reset": _validate_rdp_reset,
}


def validate(payload: dict) -> GuardrailResult:
    if not isinstance(payload, dict):
        return GuardrailResult(False, "Payload must be a JSON object")

    command = payload.get("command")
    if not isinstance(command, str) or not command.strip():
        return GuardrailResult(False, "Missing 'command' field")
    command = command.strip().lower()

    if command not in ALLOWED_COMMANDS:
        return GuardrailResult(False, f"Command '{command}' is not in the allowed command list")

    return _VALIDATORS[command](payload)
