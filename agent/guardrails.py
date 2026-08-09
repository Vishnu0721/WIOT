"""Validation policy for remote commands received via the webhook.

This module is the single choke point every remote command must pass
through before anything touches the OS. It is intentionally allowlist-first:
a command, shell target, or executable that isn't explicitly listed here is
rejected, rather than trying to blocklist everything dangerous.

Edit the ALLOWED_* sets below to match what your fleet actually needs.
"""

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
    "ota_update",
}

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
    "ota_update": "OTA Update",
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
_WINDOWS_PROTECTED = {
    "system", "system idle process", "registry",
    "csrss.exe", "wininit.exe", "winlogon.exe", "smss.exe",
    "services.exe", "lsass.exe", "explorer.exe", "svchost.exe",
    "python.exe", "pythonw.exe",
}

_POSIX_PROTECTED = {
    "systemd", "init", "kthreadd", "kernel", "dbus-daemon", "dbus",
    "systemd-journald", "systemd-logind", "systemd-udevd", "udevd",
    "sshd", "getty", "login", "polkitd", "cron", "crond", "rsyslogd",
    "python", "python3",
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

    for arg in args:
        if spec["allowed_args"] and arg not in spec["allowed_args"]:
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


def _validate_stop_process(payload: dict) -> GuardrailResult:
    pid = payload.get("pid")
    name = payload.get("name")

    if pid is not None:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return GuardrailResult(False, "'pid' must be a positive integer")
        try:
            proc_name = (psutil.Process(pid).name() or "").lower()
        except psutil.NoSuchProcess:
            return GuardrailResult(False, f"No process with pid {pid}")
        except psutil.AccessDenied:
            return GuardrailResult(False, f"Access denied inspecting pid {pid}; refusing for safety")
        if proc_name in PROTECTED_PROCESS_NAMES:
            return GuardrailResult(False, f"Refusing to stop protected process '{proc_name}'")
        return GuardrailResult(True, normalized={"command": "stop_process", "pid": pid, "name": proc_name})

    if isinstance(name, str) and name:
        if name.lower() in PROTECTED_PROCESS_NAMES:
            return GuardrailResult(False, f"Refusing to stop protected process '{name}'")
        return GuardrailResult(True, normalized={"command": "stop_process", "name": name})

    return GuardrailResult(False, "Must supply 'pid' or 'name'")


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


_VALIDATORS = {
    "restart": lambda payload: _validate_restart_or_shutdown("restart", payload),
    "shutdown": lambda payload: _validate_restart_or_shutdown("shutdown", payload),
    "execute_shell": _validate_execute_shell,
    "start_process": _validate_start_process,
    "stop_process": _validate_stop_process,
    "ota_update": _validate_ota_update,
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
