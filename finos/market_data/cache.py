"""Thread-safe in-memory TTL cache and single-flight request deduplication."""

import copy
import threading
import time


class TTLCache:
    """Bounded cache. Only in-memory because several providers restrict persistent storage."""

    def __init__(self, max_entries=512, clock=time.monotonic):
        self.max_entries = max_entries
        self.clock = clock
        self._values = {}
        self._lock = threading.RLock()
        self.hits = 0
        self.misses = 0
        self.sets = 0

    def get(self, key):
        with self._lock:
            entry = self._values.get(key)
            if entry is None:
                self.misses += 1
                return None
            expires_at, value = entry
            if expires_at <= self.clock():
                self._values.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return copy.deepcopy(value)

    def set(self, key, value, ttl):
        if ttl is None or ttl <= 0:
            return
        with self._lock:
            if key not in self._values and len(self._values) >= self.max_entries:
                oldest = min(self._values, key=lambda item: self._values[item][0])
                self._values.pop(oldest, None)
            self._values[key] = (self.clock() + ttl, copy.deepcopy(value))
            self.sets += 1

    def clear(self):
        with self._lock:
            self._values.clear()

    def stats(self):
        with self._lock:
            return {
                "entries": len(self._values), "hits": self.hits,
                "misses": self.misses, "sets": self.sets,
                "max_entries": self.max_entries,
            }


class SingleFlight:
    """Prevent identical concurrent outbound requests from running more than once."""

    def __init__(self):
        self._lock = threading.Lock()
        self._calls = {}

    def run(self, key, function):
        with self._lock:
            call = self._calls.get(key)
            owner = call is None
            if owner:
                call = {"event": threading.Event(), "value": None, "error": None}
                self._calls[key] = call
        if not owner:
            call["event"].wait()
            if call["error"] is not None:
                raise call["error"]
            return copy.deepcopy(call["value"])
        try:
            value = function()
            call["value"] = value
            return value
        except Exception as error:  # noqa: BLE001 - propagate the same failure to waiters
            call["error"] = error
            raise
        finally:
            with self._lock:
                self._calls.pop(key, None)
            call["event"].set()
