"""Background scheduler: polls each source on its own interval and recomputes the risk picture."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from config import INTERVALS
from services import engine, fetchers
from services.store import store

log = logging.getLogger(__name__)

JOBS = {
    "earthquakes": fetchers.fetch_earthquakes,
    "tsunami": fetchers.fetch_tsunami_sources,
    "sachet": fetchers.fetch_sachet,
    "gdacs": fetchers.fetch_gdacs,
    "eonet": fetchers.fetch_eonet,
    "fires": fetchers.fetch_fires,
    "news": fetchers.fetch_news,
    "weather": fetchers.fetch_weather,
    "air": fetchers.fetch_air,
    "marine": fetchers.fetch_marine,
    "flood": fetchers.fetch_flood,
    "history": fetchers.fetch_history,
    "climatology": fetchers.fetch_climatology,
}

_next_run = {name: 0.0 for name in JOBS}
_running = set()
_lock = threading.Lock()
_recompute_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="fetch")


def _count(v):
    if v is None:
        return None
    if isinstance(v, (list, dict)):
        return len(v.get("totals", v)) if isinstance(v, dict) else len(v)
    return 1


def recompute():
    with _recompute_lock:
        try:
            store.set_analysis(engine.compute(store))
        except Exception:  # noqa: BLE001
            log.exception("risk engine failed")


def _run(name):
    t0 = time.time()
    try:
        data = JOBS[name]()
        if data is None:  # optional source disabled
            store.mark_source(name, True, count=0, duration=time.time() - t0)
            store.sources[name]["error"] = "disabled (set FIRMS_MAP_KEY to enable)"
        else:
            store.set_raw(name, data)
            store.mark_source(name, True, count=_count(data), duration=time.time() - t0)
            log.info("fetched %s (%s items) in %.1fs", name, _count(data), time.time() - t0)
    except Exception as e:  # noqa: BLE001
        store.mark_source(name, False, error=e, duration=time.time() - t0)
        log.warning("source %s failed: %s", name, e)
        with _lock:  # retry sooner after failure
            _next_run[name] = time.time() + min(300, INTERVALS[name])
    finally:
        with _lock:
            _running.discard(name)
        recompute()


def trigger(names=None):
    now = time.time()
    with _lock:
        for n in names or JOBS:
            if n in _next_run:
                _next_run[n] = now


def _loop():
    while True:
        now = time.time()
        due = []
        with _lock:
            for name, t in _next_run.items():
                if t <= now and name not in _running:
                    _running.add(name)
                    _next_run[name] = now + INTERVALS[name]
                    due.append(name)
        for name in due:
            _pool.submit(_run, name)
        time.sleep(2)


_started = False


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, name="scheduler", daemon=True).start()
