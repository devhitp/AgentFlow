"""Bounded fixed-window rate limiter for authentication endpoints.

Per-process in-memory counters keyed by (scope, identifier). Memory is bounded
by a maximum key count; expired entries are pruned on each access, and the
oldest entries are evicted when capacity is reached so attacker-controlled
identifiers (email/IP) cannot cause unbounded memory growth.

This is a single-instance limiter suitable for the single-process uvicorn
topology documented in docker-compose.yml. It makes no distributed-protection
claim; multi-replica deployments require a shared store (e.g. Redis).
"""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Final

_MAX_KEYS: Final[int] = 10_000
_WINDOW_TOLERANCE_SECONDS: Final[float] = 60.0


class RateLimitExceeded(Exception):
    """Raised when an identifier exceeds its allowed attempts in a window."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(f"rate limit exceeded; retry after {retry_after_seconds}s")


class FixedWindowRateLimiter:
    """Fixed-window counter with bounded memory and TTL pruning."""

    def __init__(
        self,
        *,
        max_attempts: int,
        window_seconds: float,
        max_keys: int = _MAX_KEYS,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be > 0")
        self._max_attempts = max_attempts
        self._window_seconds = float(window_seconds)
        self._max_keys = max_keys
        # (scope, identifier) -> sorted list of attempt timestamps (monotonic).
        self._windows: OrderedDict[tuple[str, str], list[float]] = OrderedDict()

    def _now(self) -> float:
        return time.monotonic()

    def _prune_expired(self, window_end: float) -> None:
        """Remove timestamps older than the current window and evict empty keys."""
        cutoff = window_end - self._window_seconds
        stale_keys: list[tuple[str, str]] = []
        for key, stamps in self._windows.items():
            # Stamps are sorted ascending; drop everything before the cutoff.
            i = 0
            while i < len(stamps) and stamps[i] <= cutoff:
                i += 1
            if i == 0:
                continue
            del stamps[:i]
            if not stamps:
                stale_keys.append(key)
        for key in stale_keys:
            del self._windows[key]

    def _evict_oldest(self, count: int) -> None:
        """Evict the oldest whole windows to make room for new keys."""
        for _ in range(min(count, len(self._windows))):
            self._windows.popitem(last=False)

    def record_attempt(self, *, scope: str, identifier: str) -> int:
        """Record one attempt and return the current window count.

        Raises RateLimitExceeded when the identifier has exceeded
        max_attempts within the window. The attempt is counted even when the
        limit is exceeded (so a subsequent successful attempt still advances
        the window on expiry).
        """
        now = self._now()
        key = (scope, identifier)

        # Prune expired entries first to bound growth.
        self._prune_expired(now)

        if key in self._windows:
            self._windows.move_to_end(key)
            stamps = self._windows[key]
        else:
            # Enforce a maximum key count before admitting a new identifier.
            if len(self._windows) >= self._max_keys:
                self._evict_oldest(1)
            stamps: list[float] = []
            self._windows[key] = stamps

        stamps.append(now)
        count = len(stamps)

        # Window start for retry-after calculation.
        window_start = now - self._window_seconds
        while stamps and stamps[0] <= window_start:
            stamps.pop(0)
            count -= 1

        if count > self._max_attempts:
            # Earliest attempt still in window determines when the window clears.
            retry_after = int(self._window_seconds - (now - stamps[0])) + 1
            if retry_after < 1:
                retry_after = 1
            raise RateLimitExceeded(max(1, retry_after))

        return count

    def peek(self, *, scope: str, identifier: str) -> int:
        """Return the current window count without recording an attempt."""
        now = self._now()
        self._prune_expired(now)
        stamps = self._windows.get((scope, identifier), [])
        window_start = now - self._window_seconds
        return sum(1 for s in stamps if s > window_start)

    def __len__(self) -> int:
        return len(self._windows)
