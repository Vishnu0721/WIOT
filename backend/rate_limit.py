"""Small in-process rate limiter.

Enrollment is self-service, so the endpoint is reachable by anyone who can
see the server. Nothing there is worth stealing — a caller only ever gets a
token for a device ID they made up — but without a limit it could be used to
inflate the device collection. This caps how fast one source can enroll.

In-process by design: it needs no Redis and suits the single-instance
deployment this project targets. Behind several workers each has its own
counter, so put a proxy-level limit in front of a load-balanced deployment.
"""

import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: float):
        self.max_events = max_events
        self.window = window_seconds
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """Record an attempt. Returns (allowed, seconds_to_wait)."""
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and now - bucket[0] > self.window:
                bucket.popleft()

            if len(bucket) >= self.max_events:
                return False, max(1, int(self.window - (now - bucket[0])) + 1)

            bucket.append(now)

            # Opportunistic cleanup so idle keys cannot accumulate forever.
            if len(self._hits) > 1024:
                for stale in [k for k, v in self._hits.items() if not v or now - v[-1] > self.window]:
                    del self._hits[stale]
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


# Two limits, because one cannot do both jobs.
#
# Per source IP: an office behind NAT presents dozens of machines as a single
# address, and a rollout enrolls them all at once — so this has to be roomy
# enough for that while still stopping a script minting devices in a loop.
#
# Per device_id: a machine enrolls once and keeps its token. Repeated
# enrollment of the *same* ID means a lost token or someone probing, and
# either way a few attempts per hour is plenty.
ip_limiter = RateLimiter(max_events=120, window_seconds=3600)
device_limiter = RateLimiter(max_events=5, window_seconds=3600)


def reset_all() -> None:
    ip_limiter.reset()
    device_limiter.reset()
