"""In-memory sliding-window rate limiter (no third-party dependency, no database).

State lives in the process: it resets on restart/redeploy and is not shared between processes.
Render's free plan runs a single uvicorn process (see Dockerfile), so that is enough here.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

# Hard cap on distinct keys so a flood of spoofed IPs cannot grow memory without bound.
MAX_KEYS = 50_000
_PRUNE_EVERY = 500


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        # key -> (window_seconds, hit timestamps). Each key remembers its own window,
        # because several scopes with different windows share one limiter.
        self._hits: dict[str, tuple[int, deque[float]]] = {}
        self._lock = threading.Lock()
        self._calls = 0

    def check(self, key: str, limit: int, window_seconds: int) -> int:
        """Record one attempt for `key`.

        Returns 0 when the attempt is allowed, otherwise the number of seconds
        to wait before another attempt would be allowed. Blocked attempts are
        not recorded, so waiting out the window always works.
        """
        now = self._clock()
        with self._lock:
            self._calls += 1
            if self._calls % _PRUNE_EVERY == 0:
                self._prune(now)

            entry = self._hits.get(key)
            if entry is None:
                # Make room first: evict the oldest-inserted key (O(1)), never scan the table.
                while len(self._hits) >= MAX_KEYS:
                    del self._hits[next(iter(self._hits))]
                entry = self._hits[key] = (window_seconds, deque())
            hits = entry[1]
            cutoff = now - window_seconds
            while hits and hits[0] <= cutoff:
                hits.popleft()

            if len(hits) >= limit:
                return max(1, math.ceil(hits[0] + window_seconds - now))

            hits.append(now)
            return 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def _prune(self, now: float) -> None:
        stale = [k for k, (window, hits) in self._hits.items() if not hits or hits[-1] <= now - window]
        for k in stale:
            del self._hits[k]


def pick_client_ip(forwarded_for: str | None, peer_host: str | None, from_right: int = 1) -> str:
    """Pick the client IP.

    Behind a proxy, each proxy appends the address it saw to the END of
    X-Forwarded-For, so entries counted from the right are trustworthy while
    anything further left may have been sent by the client itself.
    `from_right=1` is the last entry; use 2 if the last entry is a proxy/CDN
    address shared by all visitors.
    """
    if forwarded_for:
        parts = [p.strip() for p in forwarded_for.split(",") if p.strip()]
        if parts:
            return parts[-min(max(from_right, 1), len(parts))]
    return peer_host or "unknown"
