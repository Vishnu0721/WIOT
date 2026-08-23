"""Disk snapshot cache for fleet reads when Atlas is unreachable.

Only snapshots with origin=live (successful Mongo reads) are written or served.
Memory/demo seed data must never enter this cache.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, TypeAdapter

from app.config import Settings, get_settings

logger = logging.getLogger("wiot.api.local_cache")

T = TypeVar("T", bound=BaseModel)

CacheOrigin = Literal["live"]

_lock = threading.Lock()
_SAFE = re.compile(r"[^a-zA-Z0-9._-]+")
_last_write_warn = 0.0
_WRITE_WARN_EVERY = 60.0


def _warn_write(relative: str, exc: OSError) -> None:
    global _last_write_warn
    now = time.monotonic()
    if now - _last_write_warn < _WRITE_WARN_EVERY:
        return
    _last_write_warn = now
    logger.warning("Local cache write failed (%s): %s", relative, exc)


def _commit_cache_file(tmp: Path, dest: Path) -> None:
    """Replace dest with tmp. OneDrive often denies os.replace on the dest file."""
    try:
        tmp.replace(dest)
        return
    except OSError as exc:
        winerr = getattr(exc, "winerror", None)
        if winerr not in (5, 32):
            raise
        dest.write_bytes(tmp.read_bytes())
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_cached_at(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


class LocalFleetCache:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def enabled(self) -> bool:
        return bool(self._settings.local_cache_enabled)

    @property
    def root(self) -> Path:
        configured = (self._settings.local_cache_dir or "").strip()
        if configured:
            return Path(configured).expanduser().resolve()
        return (Path(__file__).resolve().parents[2] / ".cache" / "fleet").resolve()

    def _path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    def _safe_part(self, value: str) -> str:
        cleaned = _SAFE.sub("_", value.strip())
        return cleaned[:120] or "unknown"

    def clear_all(self) -> None:
        """Remove fleet snapshots. Prefer per-file deletes — OneDrive often locks rmtree."""
        if not self.root.exists():
            return
        removed = 0
        failed = 0
        with _lock:
            # Deepest paths first so files go before parents.
            paths = sorted(self.root.rglob("*"), key=lambda p: len(p.parts), reverse=True)
            for path in paths:
                try:
                    if path.is_file():
                        path.unlink(missing_ok=True)
                        removed += 1
                    elif path.is_dir():
                        path.rmdir()
                except OSError:
                    failed += 1
            try:
                if self.root.exists():
                    shutil.rmtree(self.root, ignore_errors=True)
            except OSError:
                failed += 1
        if failed:
            logger.warning(
                "Fleet cache clear partial (%s removed, %s locked) at %s",
                removed,
                failed,
                self.root,
            )
        else:
            logger.info("Cleared local fleet cache at %s", self.root)

    def write_json(
        self,
        relative: str,
        payload: Any,
        *,
        origin: CacheOrigin = "live",
    ) -> None:
        if not self.enabled:
            return
        if origin != "live":
            logger.warning("Refusing non-live cache write (%s origin=%s)", relative, origin)
            return
        path = self._path(relative)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            envelope = {
                "cachedAt": _now_iso(),
                "origin": "live",
                "payload": payload,
            }
            tmp = path.with_suffix(path.suffix + ".tmp")
            text = json.dumps(envelope, default=str, separators=(",", ":"))
            with _lock:
                tmp.write_text(text, encoding="utf-8")
                _commit_cache_file(tmp, path)
        except OSError as exc:
            _warn_write(relative, exc)

    def read_json(self, relative: str) -> tuple[Any, datetime | None] | None:
        """Return payload only if this file is a live Atlas snapshot."""
        if not self.enabled:
            return None
        path = self._path(relative)
        try:
            if not path.is_file():
                return None
            with _lock:
                raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or "payload" not in raw:
                return None
            # Reject legacy / demo-poisoned files that lack origin=live.
            if raw.get("origin") != "live":
                logger.info(
                    "Ignoring non-live cache file %s (origin=%r)",
                    relative,
                    raw.get("origin"),
                )
                return None
            return raw["payload"], _parse_cached_at(raw.get("cachedAt"))
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            logger.warning("Local cache read failed (%s): %s", relative, exc)
            return None

    def write_models(self, relative: str, models: list[BaseModel]) -> None:
        self.write_json(
            relative,
            [m.model_dump(by_alias=True, mode="json") for m in models],
            origin="live",
        )

    def write_model(self, relative: str, model: BaseModel) -> None:
        self.write_json(
            relative,
            model.model_dump(by_alias=True, mode="json"),
            origin="live",
        )

    def read_models(
        self,
        relative: str,
        model_type: type[T],
    ) -> tuple[list[T], datetime | None] | None:
        loaded = self.read_json(relative)
        if loaded is None:
            return None
        payload, cached_at = loaded
        if not isinstance(payload, list):
            return None
        try:
            adapter = TypeAdapter(list[model_type])  # type: ignore[valid-type]
            return adapter.validate_python(payload), cached_at
        except Exception as exc:  # noqa: BLE001 — corrupt cache is non-fatal
            logger.warning("Local cache decode failed (%s): %s", relative, exc)
            return None

    def read_model(
        self,
        relative: str,
        model_type: type[T],
    ) -> tuple[T, datetime | None] | None:
        loaded = self.read_json(relative)
        if loaded is None:
            return None
        payload, cached_at = loaded
        if not isinstance(payload, dict):
            return None
        try:
            return model_type.model_validate(payload), cached_at
        except Exception as exc:  # noqa: BLE001
            logger.warning("Local cache decode failed (%s): %s", relative, exc)
            return None

    def devices_key(self) -> str:
        return "devices.json"

    def device_key(self, device_id: str) -> str:
        return f"devices/{self._safe_part(device_id)}.json"

    def alerts_key(self) -> str:
        return "alerts.json"

    def metrics_key(self, device_id: str, hours: int) -> str:
        return f"metrics/{self._safe_part(device_id)}__{int(hours)}h.json"

    def apps_key(self, device_id: str) -> str:
        return f"apps/{self._safe_part(device_id)}.json"
