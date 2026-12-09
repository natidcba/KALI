"""Rate limiting and log/audit redaction."""
from __future__ import annotations

import time
from collections import deque


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_s: float, clock=time.time):
        self.limit, self.window, self.clock = limit, window_s, clock
        self._hits: dict[str, deque] = {}

    def _prune(self, key: str) -> deque:
        q = self._hits.setdefault(key, deque())
        cutoff = self.clock() - self.window
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            self._hits.pop(key, None)
            return deque()
        return q

    def allowed(self, key: str) -> bool:
        return len(self._prune(key)) < self.limit

    def record(self, key: str) -> None:
        self._hits.setdefault(key, deque()).append(self.clock())

from kali_protocol.redact import redact  # noqa: E402,F401  (re-exported)
