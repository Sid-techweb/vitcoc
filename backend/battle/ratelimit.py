"""Small in-process sliding-window rate limiter for the endpoints that spend model tokens.

Per client address, in memory (one process). BATTLE_RATE_LIMIT is requests per minute, default 30; 0 turns it off.
Behind a proxy the address is the proxy's unless the server is started with forwarded headers enabled.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

WINDOW_S = 60.0
MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    def __init__(self, limit_per_window: int, window_s: float = WINDOW_S, clock=time.monotonic):
        self.limit = limit_per_window
        self.window_s = window_s
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> float:
        """Record a hit. Returns 0 if allowed, otherwise the seconds until a slot frees up."""
        if self.limit <= 0:
            return 0.0
        now = self._clock()
        with self._lock:
            if len(self._hits) > MAX_TRACKED_CLIENTS:
                self._evict(now)
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(self.window_s - (now - hits[0]), 0.1)
            hits.append(now)
            return 0.0

    def _evict(self, now: float) -> None:
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= self.window_s]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def _env_limit() -> int:
    try:
        return int(os.environ.get("BATTLE_RATE_LIMIT", "30"))
    except ValueError:
        return 30


limiter = RateLimiter(_env_limit())


def rate_limited(request: Request) -> None:
    """FastAPI dependency: 429 with Retry-After when the caller is over the limit."""
    client = request.client.host if request.client else "unknown"
    wait = limiter.check(client)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail={"error": "rate_limited", "message": "Too many requests. Try again shortly."},
            headers={"Retry-After": str(int(wait) + 1)},
        )
