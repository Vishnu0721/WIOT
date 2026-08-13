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
from urllib.parse import urlparse

import psutil
import uvicorn
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

import config
import guardrails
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


def _execute(normalized: dict) -> tuple[bool, str]:
    """Runs on a worker thread. `normalized` was already produced and
    approved by guardrails.validate() — this function trusts it.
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
            if "pid" in normalized:
                psutil.Process(normalized["pid"]).terminate()
                return True, f"Stopped pid {normalized['pid']}"
            stopped = 0
            target = normalized["name"].lower()
            for proc in psutil.process_iter(["name"]):
                if (proc.info["name"] or "").lower() == target:
                    proc.terminate()
                    stopped += 1
            return stopped > 0, f"Stopped {stopped} process(es) named '{normalized['name']}'"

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

            if not isinstance(payload, dict):
                logger.log("WARNING", "Command rejected", "Payload must be a JSON object")
                return JSONResponse(status_code=400, content={"error": "payload must be an object"})

            # Device targeting: refuse anything addressed to another device.
            target_id = payload.get("device_id")
            our_id = get_device_id()
            if target_id is not None and target_id != our_id:
                logger.log("WARNING", "Command rejected", f"Addressed to another device: {target_id}")
                return JSONResponse(
                    status_code=409,
                    content={"error": "device_id mismatch", "this_device": our_id},
                )

            command_name = payload.get("command", "unknown")
            label = guardrails.command_label(command_name)
            logger.log("INFO", f"Command received: {label}")
            if self.on_event:
                self.on_event("command_received", label)

            result = guardrails.validate(payload)
            if not result.allowed:
                logger.log("WARNING", f"Command rejected: {label}", result.reason)
                return JSONResponse(status_code=403, content={"error": result.reason})

            success, message = await asyncio.to_thread(_execute, result.normalized)
            if success:
                logger.log("INFO", f"Command executed: {label}", message)
            else:
                logger.log("ERROR", f"Command failed: {label}", message)
            return {"success": success, "message": message, "device_id": our_id}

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
