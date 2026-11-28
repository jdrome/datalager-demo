"""Remember the answers to expensive, read-only questions until the ticket data changes.

Ticket data only changes when a file is loaded (the Import page or the command-line loader), and every load
writes a row to `ingest_run`. So a chart worked out once stays correct until the newest `ingest_run` row
changes. Each lookup checks that with one tiny query; nothing is ever served from before the latest load.

As a safety net (someone editing the tables by hand, outside the loaders) an answer is also thrown away
after CACHE_SECONDS (default 5 minutes). CACHE_SECONDS=0 switches the cache off.

Only shared, read-only results belong here: chart data and Home headlines. Nothing personal (preferences,
notes, chat) and nothing the AI reads. The cache lives in this process's memory and is empty after a restart.
"""
import threading
import time

from . import db
from .config import settings

_guard = threading.Lock()
_locks: dict = {}
_store: dict = {}   # key -> (data version, time stored, value)


def data_version():
    """Changes whenever ticket data is loaded."""
    row = db.query_one("SELECT coalesce(max(id), 0) AS newest, count(*) AS runs FROM ingest_run")
    return (row["newest"], row["runs"])


def clear():
    with _guard:
        _store.clear()


def cached(key, build):
    """build() the value for `key`, or return the one already worked out for the current data."""
    ttl = settings.cache_seconds
    if ttl <= 0:
        return build()
    version = data_version()
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())
    with lock:  # two people opening the same page at once share one calculation
        hit = _store.get(key)
        if hit and hit[0] == version and time.monotonic() - hit[1] < ttl:
            return hit[2]
        value = build()
        with _guard:
            _store[key] = (version, time.monotonic(), value)
        return value


def warm_up():
    """Work out Home and the Dashboards charts in the background right after start-up, so the first visitor
    after a restart (or after the hosting service wakes the app up) does not wait for them."""
    if settings.cache_seconds <= 0:
        return

    def run():
        try:
            from . import charts
            from .routers import dashboards, summary

            cached("home_shared", summary._shared)
            for role in ("project_manager", "team_member"):  # the two versions of "recent activity"
                summary.recent_for({"role": role})
            for widget in charts.WIDGETS:
                dashboards._built(widget, charts.DEFAULT_GRANULARITY)
            # Loading the AI provider's library takes a second or more of processor time the first time
            # (much longer on a small hosted instance); do it now instead of when someone opens the AI page.
            from .ai.providers import get_provider

            if get_provider() is not None:
                db.ai_data_ready()
        except Exception:  # noqa: BLE001 - warming is a courtesy; the pages work without it
            import logging
            logging.getLogger("cache").debug("warm-up skipped", exc_info=True)

    threading.Thread(target=run, daemon=True, name="cache-warm-up").start()
