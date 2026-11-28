"""A tiny in-memory limiter for failed sign-in attempts.

Limits repeated guessing: after `max_failures` failures for the same key inside `window_seconds`, the key is
blocked until the oldest failure ages out. State lives in this process only, which is right for a single
web instance; with several instances, move it to the database or a cache.
"""
import threading
import time
from collections import defaultdict, deque


class FailureLimiter:
    def __init__(self, max_failures, window_seconds, clock=time.monotonic):
        self.max_failures = max_failures
        self.window = window_seconds
        self.clock = clock
        self._failures = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, key, now):
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key) -> bool:
        with self._lock:
            return len(self._trim(key, self.clock())) >= self.max_failures

    def record(self, key) -> None:
        with self._lock:
            now = self.clock()
            self._trim(key, now).append(now)

    def reset(self, key) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
