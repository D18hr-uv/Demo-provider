"""In-process sliding-window limiter for public endpoints (local prototype: one API process)."""

import threading
import time
from collections import defaultdict, deque

from app.core.errors import AppError

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def hit(key: str, limit: int, window_seconds: float) -> None:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and q[0] <= now - window_seconds:
            q.popleft()
        if len(q) >= limit:
            raise AppError("RATE_LIMITED", "Too many requests. Please wait a moment.", 429)
        q.append(now)


def reset() -> None:
    with _lock:
        _hits.clear()
