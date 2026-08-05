"""FastAPI-based webhook listener that lets the Unified Web Platform push
remote commands to this device. Runs on its own thread (its own asyncio
event loop + uvicorn server) so the Qt GUI thread is never blocked.

Every incoming command is validated by guardrails.validate() before any OS
action is taken; rejections are logged and never executed.
"""

import asyncio
import platform
import subprocess
import threading
from urllib.parse import urlparse

import psutil
import uvicorn
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse

import config
import guardrails
from logger import get_logger

logger = get_logger()


def parse_webhook_url(url: str) -> tuple[str, int]:
    """Extract (host, port) from a URL like http://localhost:5000."""
    candidate = url if "://" in url else f"http://{url}"
    parsed = urlparse(candidate)
    if not parsed.hostname:
        raise ValueError("URL must include a host, e.g. http://localhost:5000")
    return parsed.hostname, parsed.port or 80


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

        return False, f"Unhandled command '{command}'"
    except Exception as e:
        return False, str(e)


class WebhookServer:
    def __init__(self, on_event=None):
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: uvicorn.Server | None = None
        self.host = "localhost"
        self.port = 5000
        self.on_event = on_event  # callback(event_type: str, command: str)

    @property
    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, url: str) -> None:
        if self.is_running:
            self.stop()
        self.host, self.port = parse_webhook_url(url)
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
            return {"status": "ok"}

        @app.post("/command")
        async def receive_command(request: Request, x_auth_token: str | None = Header(default=None)):
            expected_token = config.WEBHOOK_AUTH_TOKEN
            if expected_token and x_auth_token != expected_token:
                logger.log("WARNING", "Command Rejected", "Missing or invalid auth token")
                return JSONResponse(status_code=401, content={"error": "unauthorized"})

            try:
                payload = await request.json()
            except Exception:
                logger.log("WARNING", "Command Rejected", "Request body was not valid JSON")
                return JSONResponse(status_code=400, content={"error": "invalid JSON body"})

            command_name = payload.get("command", "unknown") if isinstance(payload, dict) else "unknown"
            logger.log("INFO", "Command Received", command_name)
            if self.on_event:
                self.on_event("command_received", command_name)

            result = guardrails.validate(payload)
            if not result.allowed:
                logger.log("WARNING", "Command Rejected", result.reason)
                return JSONResponse(status_code=403, content={"error": result.reason})

            success, message = await asyncio.to_thread(_execute, result.normalized)
            if success:
                logger.log("INFO", "Command Executed", f"{command_name}: {message}")
            else:
                logger.log("ERROR", "Errors", f"Command '{command_name}' failed: {message}")
            return {"success": success, "message": message}

        return app

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        app = self._build_app()
        uv_config = uvicorn.Config(app, host=self.host, port=self.port, log_level="warning", loop="asyncio")
        self._server = uvicorn.Server(uv_config)
        try:
            if not config.WEBHOOK_AUTH_TOKEN:
                logger.log(
                    "WARNING",
                    "Webhook Started",
                    "No WEBHOOK_AUTH_TOKEN set in .env — endpoint is unauthenticated",
                )
            logger.log("INFO", "Webhook Started", f"Listening on http://{self.host}:{self.port}")
            self._loop.run_until_complete(self._server.serve())
        except Exception as e:
            logger.log("ERROR", "Errors", f"Webhook failed to start on {self.host}:{self.port}: {e}")
        finally:
            self._loop.close()
