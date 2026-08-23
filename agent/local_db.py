"""Persistent local storage for the agent (SQLite, standard library only).

SQLite is the local source of truth for telemetry that has not yet been
acknowledged by the backend. A sample is written here *before* any upload is
attempted and is only marked uploaded once the backend confirms ingestion, so
telemetry survives an application restart, a Windows restart, a network
outage, or a backend/MongoDB outage.

This database never contains credentials. The device token lives in the OS
keystore (see secure_store.py) and the device ID in its own file.

    %LOCALAPPDATA%\\wIoT\\wiot.db      telemetry + activity logs
    %LOCALAPPDATA%\\wIoT\\device_id    device identity
    %LOCALAPPDATA%\\wIoT\\device_token.bin  DPAPI-encrypted token
"""

import json
import sqlite3
import threading
from datetime import datetime, timezone

from device_identity import DATA_DIR

DB_PATH = DATA_DIR / "wiot.db"

# Retention bound so an agent that cannot reach its backend for a long time
# does not fill the disk. Uploaded rows are discarded first; unsent telemetry
# is only dropped when nothing else can be freed.
MAX_LOCAL_TELEMETRY = 10_000
MAX_ACTIVITY_LOGS = 5_000

_SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    cpu_percent REAL,
    memory_total INTEGER,
    memory_used INTEGER,
    memory_available INTEGER,
    memory_percent REAL,
    total_threads INTEGER,
    running_applications_count INTEGER,
    running_applications TEXT,
    network_latency_ms REAL,
    rdp_sessions TEXT,
    process_count INTEGER,
    top_processes TEXT,
    payload TEXT NOT NULL,
    uploaded INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_uploaded ON telemetry(uploaded);
CREATE INDEX IF NOT EXISTS idx_telemetry_timestamp ON telemetry(timestamp);
CREATE INDEX IF NOT EXISTS idx_telemetry_device ON telemetry(device_id);

CREATE TABLE IF NOT EXISTS activity_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_activity_timestamp ON activity_logs(timestamp);

-- Lifecycle state that must survive a reboot or a power cut. Deliberately a
-- key/value table: it holds operational facts only, never credentials.
CREATE TABLE IF NOT EXISTS agent_state (
    key TEXT PRIMARY KEY,
    value TEXT,
    updated_at TEXT NOT NULL
);
"""

# Keys used in agent_state. `should_auto_resume` is the record of intent: it
# becomes true when the agent is started and false ONLY when a person stops
# it. Windows shutting the machine down, a crash, or a power cut all leave it
# untouched, which is exactly what makes "was it running before?" answerable
# after the fact.
STATE_AUTO_RESUME = "should_auto_resume"
STATE_LAST_STARTED = "agent_last_started_at"
STATE_LAST_STOPPED = "agent_last_stopped_at"


class LocalStoreError(RuntimeError):
    """Raised when the local database cannot be used at all."""


class LocalStore:
    """Thread-safe SQLite access.

    Every thread gets its own connection: sqlite3 connections must not be
    shared across threads, and the agent touches this store from the Qt GUI
    thread, the collector thread and the logger's callers.
    """

    def __init__(self, path=DB_PATH):
        self.path = path
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self._ready = False
        self.last_error = ""

    # -- connection handling --

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        # WAL lets the collector write while another thread reads.
        conn.execute("PRAGMA journal_mode=WAL")
        # FULL keeps durability across power loss; at one sample per
        # collection interval the cost is irrelevant, and losing acknowledged
        # telemetry would defeat the point of storing it locally.
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    @property
    def conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._connect()
            self._local.conn = conn
        return conn

    def initialize(self) -> bool:
        """Create the directory, database and schema. Safe to call repeatedly."""
        with self._init_lock:
            if self._ready:
                return True
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.conn.executescript(_SCHEMA)
                self._ready = True
                self.last_error = ""
                return True
            except (sqlite3.Error, OSError) as e:
                self.last_error = f"{type(e).__name__}: {e}"
                self._ready = False
                return False

    @property
    def is_ready(self) -> bool:
        return self._ready

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # -- telemetry --

    def save_telemetry(self, payload: dict) -> int | None:
        """Persist one sample as not-yet-uploaded. Returns its row id.

        The full payload is stored verbatim as JSON so what is uploaded later
        is exactly what was collected; the individual columns exist so the
        local database is queryable without parsing JSON.
        """
        if not self._ready and not self.initialize():
            return None

        memory = payload.get("memory") or {}
        row = (
            payload.get("device_id", ""),
            payload.get("timestamp", ""),
            payload.get("cpu_percent"),
            memory.get("total"),
            memory.get("used"),
            memory.get("available"),
            memory.get("percent"),
            payload.get("total_threads"),
            payload.get("running_applications_count"),
            _as_json(payload.get("running_applications")),
            payload.get("network_latency_ms"),
            _as_json(payload.get("rdp_sessions")),
            payload.get("process_count"),
            _as_json(payload.get("top_processes")),
            json.dumps(payload, default=str),
            _utc_now(),
        )
        try:
            cursor = self.conn.execute(
                """
                INSERT INTO telemetry (
                    device_id, timestamp, cpu_percent,
                    memory_total, memory_used, memory_available, memory_percent,
                    total_threads, running_applications_count, running_applications,
                    network_latency_ms, rdp_sessions, process_count, top_processes,
                    payload, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                row,
            )
            return cursor.lastrowid
        except sqlite3.Error as e:
            self.last_error = str(e)
            return None

    def pending(self, limit: int = 50) -> list[tuple[int, dict]]:
        """Oldest-first unsent samples, as (row id, payload)."""
        if not self._ready and not self.initialize():
            return []
        try:
            rows = self.conn.execute(
                "SELECT id, payload FROM telemetry WHERE uploaded = 0 ORDER BY id ASC LIMIT ?",
                (limit,),
            ).fetchall()
        except sqlite3.Error as e:
            self.last_error = str(e)
            return []

        out = []
        for row in rows:
            try:
                out.append((row["id"], json.loads(row["payload"])))
            except (json.JSONDecodeError, TypeError):
                # Unreadable row: mark it uploaded so it cannot block the
                # queue forever, rather than retrying it every cycle.
                self.mark_uploaded([row["id"]])
        return out

    def mark_uploaded(self, ids: list[int]) -> None:
        """Only ever called after the backend acknowledged ingestion."""
        if not ids:
            return
        try:
            self.conn.executemany(
                "UPDATE telemetry SET uploaded = 1 WHERE id = ?", [(i,) for i in ids]
            )
        except sqlite3.Error as e:
            self.last_error = str(e)

    def mark_attempted(self, ids: list[int]) -> None:
        if not ids:
            return
        try:
            self.conn.executemany(
                "UPDATE telemetry SET attempts = attempts + 1 WHERE id = ?", [(i,) for i in ids]
            )
        except sqlite3.Error as e:
            self.last_error = str(e)

    def counts(self) -> dict:
        if not self._ready and not self.initialize():
            return {"pending": 0, "uploaded": 0, "total": 0}
        try:
            row = self.conn.execute(
                "SELECT COUNT(*) AS total,"
                " SUM(CASE WHEN uploaded = 0 THEN 1 ELSE 0 END) AS pending,"
                " SUM(CASE WHEN uploaded = 1 THEN 1 ELSE 0 END) AS uploaded"
                " FROM telemetry"
            ).fetchone()
            return {
                "total": row["total"] or 0,
                "pending": row["pending"] or 0,
                "uploaded": row["uploaded"] or 0,
            }
        except sqlite3.Error as e:
            self.last_error = str(e)
            return {"pending": 0, "uploaded": 0, "total": 0}

    def prune(self, max_rows: int = MAX_LOCAL_TELEMETRY) -> tuple[int, int]:
        """Enforce the retention bound.

        Uploaded rows go first. Unsent telemetry is only discarded when the
        table is still over the limit with nothing uploaded left to free —
        losing the oldest unsent samples then is preferable to unbounded
        growth, and it is reported so the operator can see it happened.

        Returns (uploaded_removed, unsent_removed).
        """
        if not self._ready and not self.initialize():
            return (0, 0)
        try:
            total = self.conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]
            if total <= max_rows:
                return (0, 0)

            excess = total - max_rows
            cursor = self.conn.execute(
                "DELETE FROM telemetry WHERE id IN ("
                " SELECT id FROM telemetry WHERE uploaded = 1 ORDER BY id ASC LIMIT ?)",
                (excess,),
            )
            removed_uploaded = cursor.rowcount or 0

            still_over = excess - removed_uploaded
            removed_unsent = 0
            if still_over > 0:
                cursor = self.conn.execute(
                    "DELETE FROM telemetry WHERE id IN ("
                    " SELECT id FROM telemetry WHERE uploaded = 0 ORDER BY id ASC LIMIT ?)",
                    (still_over,),
                )
                removed_unsent = cursor.rowcount or 0
            return (removed_uploaded, removed_unsent)
        except sqlite3.Error as e:
            self.last_error = str(e)
            return (0, 0)

    # -- activity log --

    def log_activity(self, timestamp: str, level: str, message: str) -> None:
        if not self._ready:
            return
        try:
            self.conn.execute(
                "INSERT INTO activity_logs (timestamp, level, message) VALUES (?,?,?)",
                (timestamp, level, message),
            )
        except sqlite3.Error:
            # Logging must never take the agent down.
            pass

    def recent_activity(self, limit: int = 100) -> list[dict]:
        if not self._ready and not self.initialize():
            return []
        try:
            rows = self.conn.execute(
                "SELECT timestamp, level, message FROM activity_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
        except sqlite3.Error:
            return []

    def prune_activity(self, max_rows: int = MAX_ACTIVITY_LOGS) -> int:
        if not self._ready:
            return 0
        try:
            cursor = self.conn.execute(
                "DELETE FROM activity_logs WHERE id NOT IN ("
                " SELECT id FROM activity_logs ORDER BY id DESC LIMIT ?)",
                (max_rows,),
            )
            return cursor.rowcount or 0
        except sqlite3.Error:
            return 0

    # -- agent lifecycle state --

    def get_state(self, key: str, default=None):
        """Read one lifecycle value. Returns `default` if unset or unreadable."""
        if not self._ready and not self.initialize():
            return default
        try:
            row = self.conn.execute(
                "SELECT value FROM agent_state WHERE key = ?", (key,)
            ).fetchone()
        except sqlite3.Error as e:
            self.last_error = str(e)
            return default
        return default if row is None else row["value"]

    def set_state(self, key: str, value) -> bool:
        """Write one lifecycle value.

        The connection is in autocommit mode with synchronous=FULL, so this
        has reached the disk by the time it returns — a power cut immediately
        afterwards cannot lose the intent that was just recorded.
        """
        if not self._ready and not self.initialize():
            return False
        try:
            self.conn.execute(
                "INSERT INTO agent_state (key, value, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
                "updated_at = excluded.updated_at",
                (key, None if value is None else str(value), _utc_now()),
            )
            return True
        except sqlite3.Error as e:
            self.last_error = str(e)
            return False

    def get_flag(self, key: str, default: bool = False) -> bool:
        raw = self.get_state(key)
        if raw is None:
            return default
        return str(raw).strip().lower() in ("1", "true", "yes", "on")

    def set_flag(self, key: str, value: bool) -> bool:
        return self.set_state(key, "1" if value else "0")

    def all_state(self) -> dict:
        """Every lifecycle key — used by diagnostics and the tests."""
        if not self._ready and not self.initialize():
            return {}
        try:
            rows = self.conn.execute(
                "SELECT key, value, updated_at FROM agent_state ORDER BY key"
            ).fetchall()
            return {r["key"]: {"value": r["value"], "updated_at": r["updated_at"]} for r in rows}
        except sqlite3.Error:
            return {}


def _as_json(value):
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Process-wide store.
_store = LocalStore()


def get_store() -> LocalStore:
    return _store


def initialize() -> bool:
    return _store.initialize()


# -- auto-resume intent -------------------------------------------------
#
# These three functions are the whole contract for "should the agent come
# back after a reboot?". Nothing else writes STATE_AUTO_RESUME, so there is
# exactly one place to look when the answer is surprising.


def mark_started() -> None:
    """Record that the agent is running and should resume after a reboot."""
    _store.set_flag(STATE_AUTO_RESUME, True)
    _store.set_state(STATE_LAST_STARTED, _utc_now())


def mark_stopped() -> None:
    """Record a deliberate stop. This is the ONLY thing that clears the
    auto-resume intent — not closing the window, not Windows shutting down."""
    _store.set_flag(STATE_AUTO_RESUME, False)
    _store.set_state(STATE_LAST_STOPPED, _utc_now())


def should_auto_resume() -> bool:
    """True when the agent was running the last time anybody said so.

    Defaults to False, so a fresh install does not start collecting before
    the user has ever pressed Start.
    """
    return _store.get_flag(STATE_AUTO_RESUME, default=False)
