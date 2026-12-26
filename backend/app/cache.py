from __future__ import annotations

import threading
import time
from typing import Any, Dict, Optional, Tuple


class TTLCache:
    """Thread-safe short-duration in-memory cache for read-only SQL results."""

    def __init__(self, ttl_seconds: int = 60, max_entries: int = 256) -> None:
        self._ttl = max(0, ttl_seconds)
        self._max_entries = max_entries
        self._lock = threading.Lock()
        self._store: Dict[str, Tuple[float, Any]] = {}
        self._hits = 0
        self._misses = 0

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    def get(self, key: str) -> Optional[Any]:
        if self._ttl == 0:
            return None
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                self._misses += 1
                return None
            self._hits += 1
            return value

    def set(self, key: str, value: Any) -> None:
        if self._ttl == 0:
            return
        expires_at = time.monotonic() + self._ttl
        with self._lock:
            if len(self._store) >= self._max_entries:
                # Evict earliest expiring entry
                oldest_key = min(self._store, key=lambda k: self._store[k][0])
                self._store.pop(oldest_key, None)
            self._store[key] = (expires_at, value)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._misses = 0

    def stats(self) -> Dict[str, int]:
        with self._lock:
            now = time.monotonic()
            expired = [k for k, (exp, _) in self._store.items() if now >= exp]
            for k in expired:
                self._store.pop(k, None)
            return {
                "entries": len(self._store),
                "hits": self._hits,
                "misses": self._misses,
                "ttl_seconds": self._ttl,
            }
