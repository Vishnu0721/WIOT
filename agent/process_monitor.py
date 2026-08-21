"""Per-process CPU / memory sampling.

One scan of the process table serves every process-derived metric
(`running_threads`, `running_applications`, `top_processes`), so enabling all
three costs a single enumeration per collection cycle rather than three.

CPU accounting
--------------
`psutil.Process.cpu_percent()` is a *delta* measurement: the first call on a
handle returns 0.0 because there is no earlier sample to compare against. A
collector that creates fresh Process objects each cycle therefore reports 0%
for everything, forever. This module keeps the handles alive between cycles
so each call measures CPU used since the previous cycle.

Values are divided by the logical CPU count, so a process pegging two cores
on an 8-core box reads ~25% rather than psutil's raw ~200%. That matches what
Task Manager shows and makes process percentages comparable with the
system-wide `cpu_percent` metric.
"""

import os
import platform
import threading
import time
from dataclasses import dataclass, field

import psutil

IS_WINDOWS = platform.system() == "Windows"

# Reuse a snapshot taken within this window. Several collectors run
# concurrently inside one cycle; without this they would each rescan.
SNAPSHOT_TTL = 2.0

# Processes owned by the OS rather than the logged-in user. Counted in
# `process_count` but excluded from `running_applications_count`.
_SYSTEM_USERS = {
    "nt authority\\system", "nt authority\\local service",
    "nt authority\\network service", "system", "root",
}

_SYSTEM_PROCESS_NAMES = {
    "system", "system idle process", "registry", "memcompression",
    "smss.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe",
    "svchost.exe", "winlogon.exe", "fontdrvhost.exe", "dwm.exe",
    "kthreadd", "kworker", "ksoftirqd", "migration", "rcu_sched",
}


@dataclass
class ProcessSnapshot:
    taken_at: float = 0.0
    process_count: int = 0
    application_count: int = 0
    total_threads: int = 0
    application_names: list = field(default_factory=list)
    processes: list = field(default_factory=list)
    errors: int = 0


class ProcessSampler:
    """Keeps psutil handles alive so CPU deltas are meaningful."""

    def __init__(self) -> None:
        self._handles: dict[int, psutil.Process] = {}
        self._lock = threading.Lock()
        self._snapshot = ProcessSnapshot()
        self._cpu_count = psutil.cpu_count(logical=True) or 1
        self._own_pid = os.getpid()
        self._primed = False

    # -- helpers --

    def _handle(self, pid: int) -> psutil.Process | None:
        """Return a cached handle, refreshing it if the PID was recycled."""
        proc = self._handles.get(pid)
        if proc is not None:
            return proc
        try:
            proc = psutil.Process(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None
        self._handles[pid] = proc
        return proc

    @staticmethod
    def _is_application(name: str, username: str | None) -> bool:
        """User-facing application vs OS infrastructure.

        `running_applications_count` has always meant "things the user is
        running", while `process_count` is every process on the box.
        """
        lowered = (name or "").lower()
        if lowered in _SYSTEM_PROCESS_NAMES:
            return False
        if any(lowered.startswith(prefix) for prefix in ("kworker", "ksoftirqd", "migration")):
            return False
        if username and username.lower() in _SYSTEM_USERS:
            return False
        return bool(lowered)

    def prime(self) -> None:
        """Establish the CPU baseline so the first real sample is non-zero.

        The priming scan itself must be discarded, not cached: every
        cpu_percent in it is 0.0 by definition (no earlier sample to diff
        against). Keeping it would let the first collection tick serve that
        all-zero scan from cache, which is exactly the bug priming exists to
        avoid. The handles — which carry the baseline — are kept.
        """
        self.sample(force=True)
        with self._lock:
            self._snapshot = ProcessSnapshot()
        self._primed = True

    # -- main entry point --

    def sample(self, force: bool = False, top_n: int = 10) -> ProcessSnapshot:
        """Scan the process table. Blocking — call from a worker thread."""
        with self._lock:
            fresh = time.monotonic() - self._snapshot.taken_at
            if not force and fresh < SNAPSHOT_TTL and self._snapshot.taken_at:
                return self._snapshot

            snapshot = self._scan(top_n)
            self._snapshot = snapshot
            return snapshot

    @staticmethod
    def _is_idle_process(pid: int, name: str) -> bool:
        """Windows' System Idle Process accounts for unused CPU time. It
        would otherwise dominate every "top processes" list with a number
        that means the exact opposite of busy."""
        return pid == 0 or (name or "").lower() == "system idle process"

    def _scan(self, top_n: int) -> ProcessSnapshot:
        seen: set[int] = set()
        rows: list[dict] = []
        app_names: set[str] = set()
        total_threads = 0
        process_count = 0
        app_count = 0
        errors = 0

        total_memory = psutil.virtual_memory().total or 1

        # Only attributes cheap enough to read for every process. On Windows
        # `status`, `username` and `create_time` each require opening the
        # process — roughly a second per attribute across ~300 processes — so
        # they are fetched later, for the handful of rows actually reported.
        attrs = ["pid", "name", "num_threads", "memory_info"]

        for proc in psutil.process_iter(attrs=attrs, ad_value=None):
            info = proc.info
            pid = info.get("pid")
            if pid is None:
                continue
            seen.add(pid)
            process_count += 1

            name = info.get("name") or ""
            threads = info.get("num_threads") or 0
            total_threads += threads

            is_app = self._is_application(name, None)
            if is_app:
                app_count += 1
                app_names.add(name)

            if self._is_idle_process(pid, name):
                continue

            handle = self._handle(pid)
            if handle is None:
                errors += 1
                continue

            try:
                # interval=None -> delta since this handle's previous call.
                raw_cpu = handle.cpu_percent(None)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                errors += 1
                self._handles.pop(pid, None)
                continue
            except OSError:
                errors += 1
                continue

            mem = info.get("memory_info")
            rss = getattr(mem, "rss", None) or 0
            vms = getattr(mem, "vms", None)

            rows.append({
                "name": name,
                "pid": pid,
                "cpu_percent": round(raw_cpu / self._cpu_count, 2),
                "memory_percent": round(rss * 100.0 / total_memory, 2),
                "memory_rss_mb": round(rss / (1024 * 1024), 1),
                "memory_vms_mb": round(vms / (1024 * 1024), 1) if vms else None,
                "threads": threads,
                "status": "running",
                "username": None,
                "create_time": None,
                "is_application": is_app,
            })

        # Drop handles for processes that have exited, so the cache cannot
        # grow without bound on a long-running agent.
        for pid in list(self._handles):
            if pid not in seen:
                del self._handles[pid]

        rows.sort(key=lambda r: (r["cpu_percent"], r["memory_percent"]), reverse=True)
        self._enrich(rows[: max(top_n, 20)])

        return ProcessSnapshot(
            taken_at=time.monotonic(),
            process_count=process_count,
            application_count=app_count,
            total_threads=total_threads,
            application_names=sorted(app_names),
            processes=rows,
            errors=errors,
        )

    def _enrich(self, rows: list[dict]) -> None:
        """Add the expensive per-process attributes to the reported rows only.

        Access is frequently denied for processes owned by other users; that
        is normal and simply leaves the field unset.
        """
        for row in rows:
            handle = self._handles.get(row["pid"])
            if handle is None:
                continue
            try:
                with handle.oneshot():
                    row["status"] = handle.status()
                    row["create_time"] = handle.create_time()
                    try:
                        row["username"] = handle.username()
                    except (psutil.AccessDenied, OSError):
                        row["username"] = None
                    try:
                        row["exe"] = handle.exe()
                    except (psutil.AccessDenied, OSError):
                        row["exe"] = None
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                continue

    @staticmethod
    def _uploadable(row: dict) -> dict:
        """The subset of a process row worth sending to the backend.

        Deliberately excludes the executable path and username: they are
        personally identifying and add nothing to capacity monitoring.
        """
        return {
            "name": row["name"],
            "pid": row["pid"],
            "cpu_percent": row["cpu_percent"],
            "memory_percent": row["memory_percent"],
            "memory_rss_mb": row["memory_rss_mb"],
            "memory_vms_mb": row["memory_vms_mb"],
            "threads": row["threads"],
            "status": row["status"],
        }

    def top_processes(self, snapshot: ProcessSnapshot, limit: int) -> list[dict]:
        """Highest-CPU processes, trimmed to the fields worth uploading."""
        return [self._uploadable(row) for row in snapshot.processes[:limit]]

    def applications(self, snapshot: ProcessSnapshot, limit: int) -> list[dict]:
        """Every user-facing application with its own metrics.

        `snapshot.processes` is already sorted by CPU, so truncating at
        `limit` keeps the busiest applications rather than an arbitrary set.
        OS infrastructure is excluded — it is still counted in
        `process_count`, but it is not an "application".
        """
        rows = [row for row in snapshot.processes if row["is_application"]]
        return [self._uploadable(row) for row in rows[:limit]]


# Process-wide sampler: the CPU baseline must persist across collection
# cycles, so this deliberately outlives any single collection.
_sampler = ProcessSampler()


def get_snapshot(force: bool = False) -> ProcessSnapshot:
    return _sampler.sample(force=force)


def get_top_processes(snapshot: ProcessSnapshot, limit: int = 10) -> list[dict]:
    return _sampler.top_processes(snapshot, limit)


def get_applications(snapshot: ProcessSnapshot, limit: int = 200) -> list[dict]:
    return _sampler.applications(snapshot, limit)


def prime() -> None:
    """Warm the CPU baseline. Called once when the agent starts so the first
    uploaded sample carries real percentages instead of zeros."""
    _sampler.prime()


def is_primed() -> bool:
    return _sampler._primed


def cpu_count() -> int:
    return _sampler._cpu_count
