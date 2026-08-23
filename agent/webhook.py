"""FastAPI-based webhook listener that lets the backend push remote commands
to this device. Runs on its own thread (its own asyncio event loop + uvicorn
server) so the Qt GUI thread is never blocked.

Two independent checks gate every command:
  1. Device targeting — a payload carrying a device_id that isn't ours is
     refused, so a command meant for Device A cannot run on Device B.
  2. Guardrails — the command, its arguments, and its target must all be
     explicitly allowlisted before anything touches the OS.

Rejections are logged and never executed.
"""

import asyncio
import platform
import re
import subprocess
import threading
import time
from urllib.parse import urlparse

import psutil
import uvicorn
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

import command_handler
import config
import guardrails
import process_monitor
from device_identity import get_device_id
from logger import get_logger

logger = get_logger()


# A bare hostname, IPv4 literal, or bracketed IPv6 literal. urlparse happily
# returns a "hostname" containing spaces, which then reaches the server and
# fails at bind time with an opaque getaddrinfo error — so validate here.
_HOST_RE = re.compile(r"^(?:[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?)(?:\.[A-Za-z0-9\-]+)*$")


def parse_webhook_url(url: str) -> tuple[str, int]:
    """Extract (host, port) from a URL like http://localhost:5000.

    Raises ValueError with a human-readable reason for anything the server
    could not actually bind to.
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("URL cannot be empty")
    if any(ch.isspace() for ch in raw):
        raise ValueError("URL must not contain spaces")

    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(candidate)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"scheme must be http or https, got '{parsed.scheme}'")

    try:
        port = parsed.port
    except ValueError as e:
        raise ValueError(str(e)) from e

    host = parsed.hostname
    if not host:
        raise ValueError("URL must include a host, e.g. http://localhost:5000")

    # IPv6 literals arrive from urlparse already stripped of their brackets.
    if ":" not in host and not _HOST_RE.match(host):
        raise ValueError(f"'{host}' is not a valid host name")

    return host, port or (443 if parsed.scheme == "https" else 80)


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

    result = subprocess.run(argv_stop, capture_output=True, timeout=60, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:400]
        return False, f"Could not stop the remote desktop service: {detail or 'access denied'}"

    if argv_start is None:
        return True, "Remote desktop service restarted"

    result = subprocess.run(argv_start, capture_output=True, timeout=60, text=True)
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
            subprocess.Popen(argv)
            return True, "Restart scheduled"

        if command == "shutdown":
            argv = ["shutdown", "/s", "/t", "5"] if is_windows else ["shutdown", "-h", "+1"]
            subprocess.Popen(argv)
            return True, "Shutdown scheduled"

        if command == "execute_shell":
            result = subprocess.run(normalized["argv"], capture_output=True, timeout=15, text=True)
            output = (result.stdout or result.stderr or "").strip()
            return result.returncode == 0, output[:2000]

        if command == "start_process":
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
            # remote binary and executing it on webhook command is a remote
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


class WebhookServer:
    def __init__(self, on_event=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: uvicorn.Server | None = None
        self.host = "localhost"
        self.port = 5000
        self.last_error = ""
        self.on_event = on_event  # callback(event_type: str, command: str)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, url: str) -> None:
        if self.is_running:
            self.stop()
        self.host, self.port = parse_webhook_url(url)
        self.last_error = ""
        self._thread = threading.Thread(target=self._run, name="wiot-webhook", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread:
            self._thread.join(timeout=5)
        self._thread = None

    # -- internals --

    def _build_app(self) -> FastAPI:
        app = FastAPI(title="wIoT OS-Level Agent Webhook")

        @app.get("/health")
        async def health():
            return {"status": "ok", "device_id": get_device_id()}

        @app.post("/command")
        async def receive_command(request: Request, x_auth_token: str | None = Header(default=None)):
            expected_token = config.WEBHOOK_AUTH_TOKEN
            if expected_token and x_auth_token != expected_token:
                logger.log("WARNING", "Command rejected", "Missing or invalid auth token")
                return JSONResponse(status_code=401, content={"error": "unauthorized"})

            try:
                payload = await request.json()
            except ValueError:
                logger.log("WARNING", "Command rejected", "Request body was not valid JSON")
                return JSONResponse(status_code=400, content={"error": "invalid JSON body"})

            # Everything past this point is the shared command path, which
            # the WebSocket channel uses too. Targeting, guardrails and
            # execution live there and only there.
            outcome = await command_handler.handle_command(payload, self.on_event)
            if outcome.status_code != 200:
                body = {"error": outcome.message}
                body.update(outcome.extra)
                return JSONResponse(status_code=outcome.status_code, content=body)
            return outcome.as_dict()

        return app

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            # Building the app and the uvicorn config must be inside the
            # try: in a frozen build a missing dependency raises here, and
            # anything raised outside it kills this thread with no trace.
            app = self._build_app()
            uv_config = uvicorn.Config(
                app,
                host=self.host,
                port=self.port,
                log_level="warning",
                loop="asyncio",
                # uvicorn's default logging config names its formatter by
                # dotted path, which dictConfig cannot resolve inside a
                # PyInstaller bundle ("Unable to configure formatter
                # 'default'"). The agent logs through its own logger, so
                # opting out is both a fix and less noise.
                log_config=None,
            )
            self._server = uvicorn.Server(uv_config)

            if not config.WEBHOOK_AUTH_TOKEN:
                logger.log(
                    "WARNING",
                    "Webhook started",
                    "No WEBHOOK_AUTH_TOKEN set in .env — endpoint is unauthenticated",
                )
            logger.log("INFO", f"Webhook listener started on http://{self.host}:{self.port}")
            self._loop.run_until_complete(self._server.serve())
        except OSError as e:
            self.last_error = str(e)
            logger.log("ERROR", "Webhook failed to start", f"{self.host}:{self.port}: {e}")
        except BaseException as e:  # noqa: BLE001
            # This runs on a worker thread with no console in a packaged
            # build, so an unhandled error here would vanish without trace
            # (a missing dependency in a frozen build looks exactly like the
            # listener silently never starting). Record it instead.
            self.last_error = f"{type(e).__name__}: {e}"
            logger.log("ERROR", "Webhook listener crashed", self.last_error)
        finally:
            self._loop.close()
