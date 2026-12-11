"""Thread-safe in-memory store for raw feeds, computed analysis and source health."""
import threading
import time
from datetime import datetime, timezone


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self):
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self.raw = {}
        self.analysis = {}
        self.sources = {}
        self.version = 0
        self.updated_at = None
        self.rivers_full = {}

    # ---- raw feed data -------------------------------------------------
    def set_raw(self, key, value):
        with self._lock:
            self.raw[key] = value

    def get_raw(self, key, default=None):
        with self._lock:
            return self.raw.get(key, default)

    # ---- source health -------------------------------------------------
    def mark_source(self, name, ok, count=None, error=None, duration=None):
        with self._lock:
            s = self.sources.setdefault(name, {"name": name, "ok": None, "last_success": None,
                                               "last_attempt": None, "error": None, "count": None,
                                               "duration_ms": None})
            s["last_attempt"] = utc_now_iso()
            s["ok"] = ok
            s["duration_ms"] = int(duration * 1000) if duration is not None else None
            if ok:
                s["last_success"] = s["last_attempt"]
                s["error"] = None
                s["count"] = count
            else:
                s["error"] = str(error)[:300] if error else "unknown error"

    def get_sources(self):
        with self._lock:
            return [dict(v) for v in self.sources.values()]

    # ---- analysis snapshot -------------------------------------------
    def set_analysis(self, analysis):
        with self._cond:
            self.analysis = analysis
            self.version += 1
            self.updated_at = utc_now_iso()
            self._cond.notify_all()

    def get_analysis(self):
        with self._lock:
            return self.analysis

    def wait_for_version(self, known_version, timeout=25):
        """Block until version changes (used for Server-Sent Events)."""
        end = time.time() + timeout
        with self._cond:
            while self.version == known_version:
                remaining = end - time.time()
                if remaining <= 0:
                    break
                self._cond.wait(remaining)
            return self.version


store = Store()
