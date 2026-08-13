"""Which metrics exist on this platform.

Single source of truth shared by config.py (defaults), metrics.py (what to
collect) and gui.py (what to show), so a platform-specific metric cannot be
offered in one place and missing in another.

Remote Desktop Connections is Windows-only: it is read from `query user`,
which has no meaningful equivalent on Linux. On non-Windows hosts the metric
is not offered in the UI, not collected, and never appears in the payload.
"""

import platform

IS_WINDOWS = platform.system() == "Windows"

# Metrics that only exist on Windows.
WINDOWS_ONLY = frozenset({"remote_desktop_connections"})

# Full catalogue in display order: key -> human label.
_ALL_METRICS = (
    ("cpu_utilization", "CPU Utilization"),
    ("memory_utilization", "Memory Utilization"),
    ("running_threads", "Running Threads"),
    ("running_applications", "Running Applications"),
    ("network_response_time", "Network Response Time"),
    ("remote_desktop_connections", "Remote Desktop Connections"),
    ("top_processes", "Top Processes"),
)

ALL_METRIC_KEYS = tuple(key for key, _ in _ALL_METRICS)


def is_supported(key: str) -> bool:
    return IS_WINDOWS or key not in WINDOWS_ONLY


# Platform-filtered view used everywhere else.
METRIC_LABELS = {key: label for key, label in _ALL_METRICS if is_supported(key)}
SUPPORTED_METRIC_KEYS = tuple(METRIC_LABELS)
