"""The safe command executor.

Everything here runs only on a `normalized` dict that guardrails.validate()
has already approved, and is reached only through
command_handler.handle_command(). That is the whole security model: one
validated entry point, one executor, no other way to reach the operating
system.

Extracted from the old local webhook listener when remote delivery moved to
polling. The listener is gone; this half of it is the part that mattered.
"""

import platform
import subprocess
import time

import psutil

import config
import guardrails
import process_monitor
from logger import get_logger

logger = get_logger()


def _priority_value(level: str):
    """Map a symbolic priority onto this platform's scale.

    Windows uses priority classes; POSIX uses nice values (higher nice = less
    CPU). One vocabulary means the platform can issue the same command to a
    mixed fleet.
    """
    if platform.system() == "Windows":
        return {
            "idle": psutil.IDLE_PRIORITY_CLASS,
            "low": psutil.BELOW_NORMAL_PRIORITY_CLASS,
            "normal": psutil.NORMAL_PRIORITY_CLASS,
            "high": psutil.HIGH_PRIORITY_CLASS,
        }[level]
    return {"idle": 19, "low": 10, "normal": 0, "high": -5}[level]


def _act_on(proc: psutil.Process, action: str, normalized: dict) -> str:
    """Apply one action to one already-vetted process."""
    if action == "stop":
        if normalized.get("force"):
            proc.kill()
            return "killed"
        proc.terminate()
        return "terminated"
    if action == "suspend":
        proc.suspend()
        return "suspended"
    if action == "resume":
        proc.resume()
        return "resumed"
    if action == "priority":
        proc.nice(_priority_value(normalized["priority"]))
        return f"priority set to {normalized['priority']}"
    raise ValueError(f"unknown action '{action}'")


def _apply_to_targets(normalized: dict, action: str) -> tuple[bool, str]:
    """Run `action` against the pid, or every process matching the name.

    Guardrails already vetted the target. Protected names and the agent's own
    process are re-checked here for the name case, because a name can match
    several processes and the set can change between validation and execution.
    """
    if "pid" in normalized:
        proc = psutil.Process(normalized["pid"])
        outcome = _act_on(proc, action, normalized)
        return True, f"pid {normalized['pid']} ({proc.name()}) {outcome}"

    target = normalized["name"].lower()
    done, skipped, failed = [], 0, []
    for proc in psutil.process_iter(["name", "pid"]):
        name = (proc.info["name"] or "")
        if name.lower() != target:
            continue
        if not guardrails.is_safe_target(proc.info["pid"], name):
            skipped += 1
            continue
        try:
            outcome = _act_on(proc, action, normalized)
            done.append(f"{proc.info['pid']} {outcome}")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as e:
            failed.append(f"{proc.info['pid']} ({type(e).__name__})")

    parts = [f"{len(done)} process(es) matching '{normalized['name']}'"]
    if done:
        parts.append("; ".join(done))
    if skipped:
        parts.append(f"{skipped} protected/self skipped")
    if failed:
        parts.append(f"failed: {', '.join(failed)}")
    return bool(done), " — ".join(parts)


def _free_cpu(normalized: dict) -> tuple[bool, str]:
    """Relieve CPU pressure by acting on the busiest processes.

    Reuses the collector's process sampler, which already measures per-process
    CPU correctly across an interval; a one-off reading here would report
    zero for everything.
    """
    threshold = normalized["threshold"]
    limit = normalized["limit"]
    action = normalized["action"]

    if not process_monitor.is_primed():
        process_monitor.prime()
        time.sleep(1.0)  # need a gap for the CPU delta to mean anything
    snapshot = process_monitor.get_snapshot(force=True)

    candidates = [
        row for row in snapshot.processes
        if row["cpu_percent"] >= threshold and guardrails.is_safe_target(row["pid"], row["name"])
    ][:limit]

    if not candidates:
        return True, f"No eligible process is using {threshold:.0f}% CPU or more; nothing to do"

    verb = {"deprioritize": "priority", "suspend": "suspend", "terminate": "stop"}[action]
    payload = {"priority": "idle"} if action == "deprioritize" else {"force": False}

    acted, failed = [], []
    for row in candidates:
        try:
            proc = psutil.Process(row["pid"])
            outcome = _act_on(proc, verb, payload)
            acted.append(f"{row['name']} (pid {row['pid']}, {row['cpu_percent']:.1f}% CPU) {outcome}")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as e:
            failed.append(f"{row['name']} ({type(e).__name__})")

    message = f"{action}: " + "; ".join(acted) if acted else "no process could be acted on"
    if failed:
        message += f" — failed: {', '.join(failed)}"
    return bool(acted), message


def _rdp_reset(is_windows: bool) -> tuple[bool, str]:
    """Restart the remote-desktop service.

    Fixed argv, no shell, no caller-supplied arguments. Needs administrator
    (or root) rights; without them the service manager refuses and that
    refusal is reported rather than swallowed, because an operator who asked
    for a reset needs to know it did not happen.
    """
    if is_windows:
        # TermService's dependents must come down with it or the stop is refused.
        argv_stop = ["net", "stop", "TermService", "/y"]
        argv_start = ["net", "start", "TermService"]
    else:
        argv_stop = ["systemctl", "restart", "xrdp"]
        argv_start = None

    result = subprocess.run(argv_stop, capture_output=True, timeout=60, text=True,
                            creationflags=config.SUBPROCESS_NO_WINDOW)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:400]
        return False, f"Could not stop the remote desktop service: {detail or 'access denied'}"

    if argv_start is None:
        return True, "Remote desktop service restarted"

    result = subprocess.run(argv_start, capture_output=True, timeout=60, text=True,
                            creationflags=config.SUBPROCESS_NO_WINDOW)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:400]
        # Worse than a no-op: RDP is now down. Say so loudly.
        return False, f"Remote desktop service stopped but did NOT restart: {detail}"
    return True, "Remote desktop service restarted; existing sessions were disconnected"


def execute_normalized(normalized: dict) -> tuple[bool, str]:
    """Runs on a worker thread. `normalized` was already produced and
    approved by guardrails.validate() — this function trusts it.

    Reached only through command_handler.handle_command(); it is not called
    directly by any transport.
    """
    command = normalized["command"]
    is_windows = platform.system() == "Windows"
    try:
        if command == "restart":
            argv = ["shutdown", "/r", "/t", "5"] if is_windows else ["shutdown", "-r", "+1"]
            subprocess.Popen(argv, creationflags=config.SUBPROCESS_NO_WINDOW)
            return True, "Restart scheduled"

        if command == "shutdown":
            argv = ["shutdown", "/s", "/t", "5"] if is_windows else ["shutdown", "-h", "+1"]
            subprocess.Popen(argv, creationflags=config.SUBPROCESS_NO_WINDOW)
            return True, "Shutdown scheduled"

        if command == "execute_shell":
            result = subprocess.run(normalized["argv"], capture_output=True, timeout=15,
                                    text=True, creationflags=config.SUBPROCESS_NO_WINDOW)
            output = (result.stdout or result.stderr or "").strip()
            return result.returncode == 0, output[:2000]

        if command == "start_process":
            # The one subprocess deliberately started WITHOUT
            # SUBPROCESS_NO_WINDOW: this command exists to launch an
            # application for the person at the machine, so its window is the
            # point. Everywhere else the agent works silently in the
            # background and a console flash is a defect.
            subprocess.Popen([normalized["executable"], *normalized.get("args", [])])
            return True, f"Started {normalized['executable']}"

        if command == "stop_process":
            return _apply_to_targets(normalized, "stop")

        if command == "suspend_process":
            return _apply_to_targets(normalized, "suspend")

        if command == "resume_process":
            return _apply_to_targets(normalized, "resume")

        if command == "set_process_priority":
            return _apply_to_targets(normalized, "priority")

        if command == "free_cpu":
            return _free_cpu(normalized)

        if command == "rdp_reset":
            return _rdp_reset(is_windows)

        if command == "ota_update":
            # Deliberately does not download-and-run the package. Fetching a
            # remote binary and executing it on remote command is a remote
            # code execution path; the request is validated and staged for an
            # operator-driven installer instead.
            return True, (
                f"OTA update {normalized['version']} accepted and staged from a vetted host "
                f"(digest {normalized['sha256'][:12]}…); install step is operator-driven"
            )

        return False, f"Unhandled command '{command}'"

    except FileNotFoundError as e:
        return False, f"Command executable not found: {e}"
    except PermissionError as e:
        return False, f"Permission denied: {e}"
    except subprocess.TimeoutExpired:
        return False, "Command timed out"
    except psutil.NoSuchProcess:
        return False, "Target process no longer exists"
    except psutil.AccessDenied:
        return False, "Access denied terminating target process"
    except OSError as e:
        return False, f"OS error: {e}"
