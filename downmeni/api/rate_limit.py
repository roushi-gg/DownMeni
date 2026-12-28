"""Async rate limiter to keep API calls polite and avoid -412 wind control."""

from __future__ import annotations

import asyncio
import time


class AsyncRateLimiter:
    """Enforces a minimum interval between consecutive API calls."""

    def __init__(self, min_interval: float = 0.35) -> None:
        self._min_interval = max(0.0, float(min_interval))
        self._lock = asyncio.Lock()
        self._last_ts = 0.0

    def set_interval(self, min_interval: float) -> None:
        self._min_interval = max(0.0, float(min_interval))

    async def acquire(self) -> None:
        if self._min_interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_ts)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_ts = time.monotonic()
