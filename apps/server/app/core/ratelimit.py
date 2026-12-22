"""In-memory login throttle.

Guards against password brute-forcing by locking a key (IP + username) after too many failed
attempts within a window. Sufficient for the single-worker desktop deployment; a shared store
would be needed only for a multi-worker/clustered setup.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class _Attempts:
    count: int = 0
    first_at: float = field(default_factory=time.monotonic)
    locked_until: float = 0.0


class LoginRateLimiter:
    def __init__(
        self, max_attempts: int = 5, window_seconds: int = 300, lockout_seconds: int = 900
    ) -> None:
        self._max = max_attempts
        self._window = window_seconds
        self._lockout = lockout_seconds
        self._entries: dict[str, _Attempts] = {}
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int:
        """Seconds until ``key`` may try again, or 0 if it is currently allowed."""
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry and entry.locked_until > now:
                return int(entry.locked_until - now)
            return 0

    def register_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or now - entry.first_at > self._window:
                entry = _Attempts()
                self._entries[key] = entry
            entry.count += 1
            if entry.count >= self._max:
                entry.locked_until = now + self._lockout

    def reset(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)


login_rate_limiter = LoginRateLimiter()

# Guards share-link password attempts (per IP + token) against brute forcing.
share_rate_limiter = LoginRateLimiter(max_attempts=8, window_seconds=300, lockout_seconds=600)
