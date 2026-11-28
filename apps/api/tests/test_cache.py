"""Chart and Home results are reused only while the ticket data has not changed."""
import pytest

from app import cache, charts
from app.config import settings
from app.routers import summary

from .conftest import connect


@pytest.fixture
def cache_on(monkeypatch):
    monkeypatch.setattr(settings, "cache_seconds", 300)
    cache.clear()
    yield
    cache.clear()


def test_a_value_is_worked_out_once_until_new_data_is_loaded(client, cache_on):
    calls = []
    build = lambda: calls.append(1) or len(calls)
    assert cache.cached("k", build) == 1 and cache.cached("k", build) == 1
    with connect() as conn:  # what every load does: a new row in ingest_run
        conn.execute("INSERT INTO ingest_run (table_name, started_at, status) VALUES ('incident', now(), 'ok')")
    assert cache.cached("k", build) == 2
    with connect() as conn:
        conn.execute("DELETE FROM ingest_run WHERE id = (SELECT max(id) FROM ingest_run)")
    assert cache.cached("k", build) == 3     # a removed row is a change too


def test_cache_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "cache_seconds", 0)
    calls = []
    cache.cached("k", lambda: calls.append(1))
    cache.cached("k", lambda: calls.append(1))
    assert len(calls) == 2


def test_old_values_expire(client, cache_on, monkeypatch):
    calls = []
    cache.cached("k", lambda: calls.append(1))
    monkeypatch.setattr(settings, "cache_seconds", 0.000001)
    cache.cached("k", lambda: calls.append(1))
    assert len(calls) == 2


def test_home_keeps_personal_and_restricted_things_out_of_the_shared_copy(as_user, cache_on):
    amaya = as_user("amaya").get("/api/summary").json()
    seen_by_amaya = {r["ticket_number"] for r in amaya["recent"]}
    assert seen_by_amaya & {"INC1000001", "INC1000004"}          # the P1 and P2 are recent for her
    # Carlos has no Home page, but the "recent" list is still worked out per visibility, never shared across it.
    carlos = {r["ticket_number"] for r in summary.recent_for({"role": "team_member"})}
    assert carlos and not carlos & {"INC1000001", "INC1000004"}
    assert {r["ticket_number"] for r in summary.recent_for({"role": "project_manager"})} == seen_by_amaya


OLD_RECENT = """
SELECT * FROM (
  SELECT DISTINCT ON (tl.ticket_number) tl.ticket_number, tl.event_at
  FROM v_ticket_timeline tl JOIN v_ticket t ON t.ticket_number = tl.ticket_number
  ORDER BY tl.ticket_number, tl.event_at DESC
) latest ORDER BY event_at DESC, ticket_number LIMIT 8
"""


def test_fast_recent_activity_matches_the_full_timeline(client):
    from app import db
    old = [(r["ticket_number"], r["event_at"]) for r in db.query_all(OLD_RECENT)]
    new = [(r["ticket_number"], r["event_at"]) for r in summary._recent({"role": "admin"})]
    assert new == old and len(new) == 8


def test_every_timeline_event_kind_is_covered_by_the_fast_query(client):
    from app import db
    in_view = db.query_one("SELECT pg_get_viewdef('v_ticket_timeline'::regclass) AS d")["d"]
    assert in_view.count("UNION ALL") + 1 == len(summary._EVENTS)


def test_backlog_chart_matches_counting_each_period_separately(client):
    from app import db
    slow = db.query_all("""
        SELECT to_char(m, 'YYYY-MM-DD') AS label, (SELECT count(*) FROM incident i WHERE i.opened_at < m + interval '1 week'
          AND coalesce(i.resolved_at, i.closed_at, 'infinity') >= m + interval '1 week') AS n
        FROM generate_series((SELECT date_trunc('week', min(opened_at)) FROM incident),
                             (SELECT date_trunc('week', max(opened_at)) FROM incident), interval '1 week') AS m ORDER BY m""")
    chart = charts.incident_backlog_over_time("week")
    assert list(zip(chart["labels"], chart["series"][0]["values"])) == [(r["label"], r["n"]) for r in slow]
