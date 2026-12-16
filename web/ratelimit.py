"""In-memory token-bucket rate limiter keyed by hashed client IP.

Single-process only (matches the single-uvicorn deployment in the PRD).
IPs are never stored raw: keys are sha256(ip + daily salt) prefixes.
"""
from __future__ import annotations

import hashlib
import threading
import time
from datetime import date


class RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}  # key -> (tokens, last_ts)

    def allow(self, key: str, capacity: int, window_seconds: int) -> bool:
        """Token bucket: `capacity` actions per `window_seconds`, refilled continuously."""
        now = time.monotonic()
        rate = capacity / window_seconds
        with self._lock:
            tokens, last = self._buckets.get(key, (float(capacity), now))
            tokens = min(float(capacity), tokens + (now - last) * rate)
            ok = tokens >= 1.0
            if ok:
                tokens -= 1.0
            self._buckets[key] = (tokens, now)
            if len(self._buckets) > 50000:  # bounded memory
                self._buckets.clear()
        return ok


def hash_ip(ip: str, secret: str, on_day: date | None = None) -> str:
    """sha256(ip + daily salt); salt derives from the app secret + date so raw IPs
    are never persisted and hashes rotate daily."""
    d = (on_day or date.today()).isoformat()
    salt = hashlib.sha256(f"{secret}:{d}".encode()).hexdigest()
    return hashlib.sha256(f"{ip}{salt}".encode()).hexdigest()[:40]

