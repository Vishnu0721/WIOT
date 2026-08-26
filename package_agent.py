"""Build a distributable agent bundle — and only the agent.

Hand-copying the project folder to another machine ships `backend/.env` with
it, which holds the MongoDB URI and the ADMIN_TOKEN. A device never needs
either: it talks to the backend over HTTP and is issued its own token on
first run. This script produces a folder containing the executable and a
`.env` naming the backend, then *verifies* nothing secret came along.

    python package_agent.py --server-url https://wiot.example.com
    python package_agent.py --server-url http://203.0.113.10:8000 --zip

The server URL is required and must be reachable from the machine the agent
will run on. `localhost` is refused unless --allow-localhost is passed,
because a bundle built with localhost only works on a machine that is itself
running the backend — the single most common reason a remote install fails
enrollment with a 404.
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist" / "wIoT Agent"
APP_NAME = "wIoT Agent"

# Anything matching these must never appear in a bundle handed to someone else.
SECRET_PATTERNS = (
    (re.compile(rb"mongodb(\+srv)?://", re.I), "a MongoDB connection string"),
    (re.compile(rb"ADMIN_TOKEN", re.I), "the admin token setting"),
    (re.compile(rb"MONGODB_URI", re.I), "the database URI setting"),
)

LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "::1")

ENV_TEMPLATE = """\
# wIoT Agent — the only setting a device needs.
#
# This must be a URL the AGENT'S machine can reach. A device is issued its own
# token automatically on first run; there is no database URI, no admin token
# and no enrollment code here, and there must never be.
WIOT_SERVER_URL={server_url}

# Optional shared secret for the agent's local webhook listener.
WEBHOOK_AUTH_TOKEN=

# Host pinged for the "Network Response Time" metric.
PING_TARGET_HOST=8.8.8.8
"""


def build() -> None:
    print("Building the executable…")
    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--clean",
         "--name", APP_NAME, "--paths", "agent",
         "--collect-submodules", "uvicorn",
         "--hidden-import", "PySide6.QtNetwork", "agent/main.py"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if result.returncode != 0:
        sys.exit(f"PyInstaller failed:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}")


def audit(folder: Path) -> list[str]:
    """Read every shipped byte and report anything that looks like a secret.

    Deliberately a scan of the finished artefact rather than a check of what
    we intended to copy: the point is to catch a leak nobody predicted.
    """
    findings = []
    for path in folder.rglob("*"):
        if not path.is_file():
            continue
        try:
            blob = path.read_bytes()
        except OSError as e:
            findings.append(f"{path.relative_to(folder)}: could not be read ({e})")
            continue
        for pattern, what in SECRET_PATTERNS:
            if pattern.search(blob):
                findings.append(f"{path.relative_to(folder)} contains {what}")
    return findings


def main() -> None:
    parser = argparse.ArgumentParser(description="Package the wIoT agent for distribution.")
    parser.add_argument("--server-url", required=True,
                        help="Backend URL the agent should talk to, e.g. https://wiot.example.com")
    parser.add_argument("--allow-localhost", action="store_true",
                        help="Permit a localhost URL (only useful on the backend's own machine)")
    parser.add_argument("--zip", action="store_true", help="Also produce a .zip beside the folder")
    parser.add_argument("--skip-build", action="store_true",
                        help="Reuse the existing dist folder instead of rebuilding")
    args = parser.parse_args()

    url = args.server_url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        sys.exit(f"--server-url must start with http:// or https:// (got '{url}')")
    if any(host in url for host in LOCAL_HOSTS) and not args.allow_localhost:
        sys.exit(
            f"'{url}' points at the local machine, so the agent would look for the backend on\n"
            f"whatever PC it is installed on — which is why a remote install fails enrollment\n"
            f"with HTTP 404. Use the address the agent's machine can actually reach, or pass\n"
            f"--allow-localhost if this bundle really is for the backend's own machine."
        )

    if not args.skip_build:
        build()
    if not DIST.is_dir():
        sys.exit(f"No build found at {DIST}. Run without --skip-build first.")

    (DIST / ".env").write_text(ENV_TEMPLATE.format(server_url=url), encoding="utf-8")

    # A build folder can carry over a previous run's log and settings; neither
    # belongs in a bundle, and config.json would pin the recipient to whatever
    # server URL this machine last used.
    for leftover in ("agent.log", "config.json"):
        try:
            (DIST / leftover).unlink(missing_ok=True)
        except OSError:
            # Almost always an agent running out of this very folder. Say so
            # rather than dying on a traceback — and do not ship the file.
            sys.exit(
                f"Cannot remove '{leftover}' — an agent is still running from {DIST}.\n"
                f"Close it (tray icon -> Exit, or Stop-Process -Name '{APP_NAME}') and retry."
            )

    print(f"\nAuditing {DIST}…")
    findings = audit(DIST)
    if findings:
        print("\nREFUSING to package — the bundle contains credentials:")
        for line in findings:
            print(f"  ! {line}")
        sys.exit(1)

    size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"  clean — no database URI, no admin token ({size / 1e6:.1f} MB)")

    if args.zip:
        archive = shutil.make_archive(str(ROOT / "dist" / "wIoT-Agent"), "zip",
                                      root_dir=DIST.parent, base_dir=DIST.name)
        print(f"  archive: {archive}")

    print(f"\nSend this folder and nothing else:\n  {DIST}")
    print(f"The agent will enroll itself against {url} on first run.")


if __name__ == "__main__":
    main()
