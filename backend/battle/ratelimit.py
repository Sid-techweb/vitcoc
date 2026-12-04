"""Small in-process sliding-window rate limiter for the endpoints that spend model tokens.

Per client address, in memory (one process). BATTLE_RATE_LIMIT is requests per minute, default 30; 0 turns it off.
Behind a proxy the address is the proxy's unless the server is started with forwarded headers enabled.
"""
from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict, deque

from fastapi import HTTPException, Request

WINDOW_S = 60.0
MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    def __init__(self, limit_per_window: int, window_s: float = WINDOW_S, clock=time.monotonic):
        self.limit = limit_per_window
        self.window_s = window_s
        self._clock = clock
        # Oldest last accepted hit first, so finding an expired client takes constant time.
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def check(self, key: str) -> float:
        """Record a hit. Returns 0 if allowed, otherwise the seconds until a slot frees up."""
        if self.limit <= 0:
            return 0.0
        with self._lock:
            now = self._clock()
            hits = self._hits.get(key)
            if hits is None:
                if len(self._hits) >= MAX_TRACKED_CLIENTS:
                    oldest = next(iter(self._hits.values()))
                    wait = self.window_s - (now - oldest[-1])
                    if wait > 0:
                        return wait
                    self._hits.popitem(last=False)
                hits = self._hits[key] = deque()
            while hits and now - hits[0] >= self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(self.window_s - (now - hits[0]), 0.1)
            hits.append(now)
            self._hits.move_to_end(key)
            return 0.0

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
