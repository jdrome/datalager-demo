"""SLA figures for incidents. The targets (examples for this demo, plus an internal P4 target) are kept in app/sla.py."""
import random
from datetime import datetime, timedelta

import pytest

from app import sla

from .conftest import connect

OPENED = datetime(2026, 10, 1, 9, 0)


def incident(conn, number, priority, state, resolved_after=None, closed_after=None, opened=OPENED):
    conn.execute("DELETE FROM incident WHERE number = %s", (number,))
    conn.execute(
        "INSERT INTO incident (number, opened_at, short_description, state, priority, resolved_at, closed_at) "
        "VALUES (%s, %s, 'SLA test', %s, %s, %s, %s)",
        (number, opened, state, priority,
         opened + timedelta(hours=resolved_after) if resolved_after is not None and opened else None,
         opened + timedelta(hours=closed_after) if closed_after is not None and opened else None),
    )


def figures(number, now):
    with connect() as conn:
        from psycopg.rows import dict_row
        cur = conn.cursor(row_factory=dict_row)
        return sla.for_incident(lambda q, p: cur.execute(q, p).fetchone(), number, now)


def test_the_targets_are_the_documented_examples():
    assert sla.PROVISIONAL is False
    # P1 4 hours, P2 8 hours (clock hours); P3 3 working days; P4 has no client SLA, so 5 working days is internal.
    assert sla.TARGETS == {"P1": (4, "clock", True), "P2": (8, "clock", True),
                           "P3": (72, "working", True), "P4": (120, "working", False)}
    assert sla.TARGET_HOURS == {"P1": 4, "P2": 8, "P3": 72, "P4": 120}
    note = sla.describe()["note"]
    assert "not been confirmed" not in note and "P4 has no client SLA" in note


def test_resolved_late_is_breached_with_the_time_over():
    with connect() as conn:
        incident(conn, "INC1000101", "P2 - High", "Resolved", resolved_after=10)
    f = figures("INC1000101", OPENED + timedelta(days=30))
    assert f == {"sla_status": "Breached", "sla_target_hours": 8.0, "sla_hours_used": 10.0, "sla_hours_left": -2.0,
                 "target_basis": "clock", "client_sla": True}


def test_resolved_in_time_is_met():
    with connect() as conn:
        incident(conn, "INC1000102", "P3 - Average", "Closed", resolved_after=20, closed_after=92)
    f = figures("INC1000102", OPENED + timedelta(days=30))
    assert f["sla_status"] == "Met" and f["sla_hours_used"] == 20.0 and f["sla_hours_left"] == 52.0  # resolved, not closed, stops the clock


@pytest.mark.parametrize("hours_open, status, left", [(1, "On track", 7.0), (5, "On track", 3.0), (6, "At risk", 2.0), (8, "At risk", 0.0), (9, "Breached", -1.0)])
def test_open_incident_runs_to_the_newest_data(hours_open, status, left):
    with connect() as conn:
        incident(conn, "INC1000103", "P2 - High", "In Progress")
    f = figures("INC1000103", OPENED + timedelta(hours=hours_open))
    assert (f["sla_status"], f["sla_hours_left"]) == (status, left)


def test_closed_time_is_used_when_there_is_no_resolved_time():
    with connect() as conn:
        incident(conn, "INC1000104", "P1 - Critical", "Closed", closed_after=1.5)
    assert figures("INC1000104", OPENED + timedelta(days=9))["sla_status"] == "Met"


@pytest.mark.parametrize("priority, state, resolved_after, opened", [
    (None, "New", None, OPENED),                # no priority -> no target
    ("P5 - Planning", "New", None, OPENED),      # a priority without a target
    ("P2 - High", "Closed", None, OPENED),       # finished, but the export has no finish time
    ("P2 - High", "Resolved", -3, OPENED),       # resolved before it was opened: bad data, not a guess
    ("P2 - High", "New", None, None),            # no opened time
])
def test_missing_or_bad_data_is_not_available_never_invented(priority, state, resolved_after, opened):
    with connect() as conn:
        incident(conn, "INC1000105", priority, state, resolved_after=resolved_after, opened=opened)
    f = figures("INC1000105", OPENED + timedelta(days=1))
    assert f["sla_status"] == "Not available" and f["sla_hours_left"] is None


def test_report_offers_sla_columns_and_filter_for_incidents_only(as_user):
    sources = {s["id"]: s for s in as_user("amaya").get("/api/reports/sources").json()}
    names = [c["name"] for c in sources["incident"]["columns"]]
    assert all(c in names for c in sla.COLUMNS)
    assert sources["incident"]["sla"]["provisional"] is False
    assert sources["incident"]["sla"]["targets"] == [
        {"priority": "P1", "hours": 4, "basis": "clock", "client_sla": True},
        {"priority": "P2", "hours": 8, "basis": "clock", "client_sla": True},
        {"priority": "P3", "hours": 72, "basis": "working", "client_sla": True},
        {"priority": "P4", "hours": 120, "basis": "working", "client_sla": False}]
    assert "sla" in [f["name"] for f in sources["incident"]["filters"]]
    assert not any(c["name"].startswith("sla_") for c in sources["change"]["columns"]) and sources["change"]["sla"] is None
    assert as_user("amaya").get("/api/reports/preview", params={"source": "change", "sla": "Breached"}).status_code == 400


def test_report_columns_filter_and_csv(as_user):
    with connect() as conn:
        incident(conn, "INC1000106", "P2 - High", "Resolved", resolved_after=10)
        incident(conn, "INC1000107", "P2 - High", "Resolved", resolved_after=1)
    amaya = as_user("amaya")
    params = {"source": "incident", "columns": "number,state,priority,sla_status,sla_target_hours,sla_hours_used,sla_hours_left"}
    preview = amaya.get("/api/reports/preview", params=params).json()
    assert [c["label"] for c in preview["columns"]][-4:] == ["SLA Status", "SLA Target (Hours)", "SLA Time Used (Hours)", "SLA Time Left (Hours)"]
    rows = {r["number"]: r for r in preview["rows"]}
    assert rows["INC1000106"]["sla_status"] == "Breached" and float(rows["INC1000106"]["sla_hours_left"]) == -2.0
    assert rows["INC1000106"]["state"] == "Resolved"       # the ServiceNow status is its own column, untouched

    breached = amaya.get("/api/reports/preview", params={**params, "sla": "Breached"}).json()
    found = {r["number"] for r in breached["rows"]}
    assert "INC1000106" in found and "INC1000107" not in found and breached["total"] == len(breached["rows"])
    assert amaya.get("/api/reports/preview", params={**params, "sla": "Late"}).status_code == 400

    csv_text = amaya.get("/api/reports/export", params={**params, "sla": "Breached"}).text
    assert "SLA Status" in csv_text.splitlines()[0] and "INC1000106" in csv_text and "INC1000107" not in csv_text


def test_ticket_page_shows_sla_for_incidents_only(as_user):
    amaya = as_user("amaya")
    inc = amaya.get("/api/tickets/INC1000004").json()["sla"]
    assert inc["sla_target_hours"] == 8.0 and inc["provisional"] is False and inc["sla_status"] in sla.STATUSES
    assert inc["target_basis"] == "clock" and inc["client_sla"] is True
    assert amaya.get("/api/tickets/CHG1000001").json()["sla"] is None


def test_saved_report_keeps_sla_settings(as_user):
    amaya = as_user("amaya")
    made = amaya.post("/api/reports/saved", json={"name": "Breached P2", "config": {
        "source": "incident", "columns": ["number", "sla_status"], "sla": "Breached", "priority": "P2 - High"}})
    assert made.status_code in (200, 201), made.text
    assert made.json()["config"]["sla"] == "Breached"
    amaya.delete(f"/api/reports/saved/{made.json()['id']}")


# ---------------------------------------------------------------- working days (P3 and P4)
# 2026-10-02 is a Friday, 2026-10-03 a Saturday, 2026-10-04 a Sunday, 2026-10-05 a Monday.
FRI_3PM = datetime(2026, 10, 2, 15, 0)


def resolved_at(number, priority, opened, resolved, state="Resolved"):
    with connect() as conn:
        conn.execute("DELETE FROM incident WHERE number = %s", (number,))
        conn.execute(
            "INSERT INTO incident (number, opened_at, short_description, state, priority, resolved_at) "
            "VALUES (%s, %s, 'SLA test', %s, %s, %s)", (number, opened, state, priority, resolved))


def test_p3_does_not_count_the_weekend():
    # Friday 15:00 to Monday 15:00 is 72 clock hours, but only 24 working hours (9 on Friday + 15 on Monday).
    resolved_at("INC1000201", "P3 - Average", FRI_3PM, datetime(2026, 10, 5, 15, 0))
    f = figures("INC1000201", FRI_3PM + timedelta(days=30))
    assert (f["sla_status"], f["sla_hours_used"], f["sla_hours_left"], f["sla_target_hours"]) == ("Met", 24.0, 48.0, 72.0)
    assert f["target_basis"] == "working" and f["client_sla"] is True


def test_p3_is_due_three_working_days_later_and_not_a_minute_after():
    # Friday 15:00 + 3 working days = Wednesday 15:00 (Mon, Tue, Wed after skipping the weekend).
    resolved_at("INC1000202", "P3 - Average", FRI_3PM, datetime(2026, 10, 7, 15, 0))
    resolved_at("INC1000203", "P3 - Average", FRI_3PM, datetime(2026, 10, 7, 16, 0))
    on_time, late = figures("INC1000202", FRI_3PM + timedelta(days=30)), figures("INC1000203", FRI_3PM + timedelta(days=30))
    assert (on_time["sla_status"], on_time["sla_hours_used"], on_time["sla_hours_left"]) == ("Met", 72.0, 0.0)
    assert (late["sla_status"], late["sla_hours_used"], late["sla_hours_left"]) == ("Breached", 73.0, -1.0)


def test_an_open_p3_does_not_use_up_time_over_the_weekend():
    with connect() as conn:
        incident(conn, "INC1000204", "P3 - Average", "In Progress", opened=FRI_3PM)
    friday_night = figures("INC1000204", datetime(2026, 10, 2, 23, 0))
    sunday_noon = figures("INC1000204", datetime(2026, 10, 4, 12, 0))
    assert friday_night["sla_hours_used"] == 8.0
    assert sunday_noon["sla_hours_used"] == 9.0 and sunday_noon["sla_hours_left"] == 63.0 and sunday_noon["sla_status"] == "On track"


def test_a_p3_opened_at_the_weekend_starts_counting_on_monday():
    resolved_at("INC1000205", "P3 - Average", datetime(2026, 10, 3, 10, 0), datetime(2026, 10, 5, 10, 0))
    assert figures("INC1000205", datetime(2026, 11, 1))["sla_hours_used"] == 10.0


def test_p1_and_p2_count_every_hour_including_the_weekend():
    resolved_at("INC1000206", "P1 - Critical", FRI_3PM, datetime(2026, 10, 3, 20, 0))   # Friday 15:00 to Saturday 20:00
    f = figures("INC1000206", datetime(2026, 11, 1))
    assert (f["sla_status"], f["sla_hours_used"], f["sla_hours_left"], f["target_basis"]) == ("Breached", 29.0, -25.0, "clock")
    resolved_at("INC1000207", "P2 - High", FRI_3PM, datetime(2026, 10, 3, 20, 0))       # 29 h against a target of 8 h
    assert figures("INC1000207", datetime(2026, 11, 1))["sla_status"] == "Breached"
    resolved_at("INC1000208", "P1 - Critical", datetime(2026, 10, 3, 9, 0), datetime(2026, 10, 3, 12, 0))
    assert figures("INC1000208", datetime(2026, 11, 1))["sla_status"] == "Met"           # a Saturday P1 is still measured


def test_p4_uses_an_internal_target_of_five_working_days_and_says_it_is_not_a_client_sla():
    resolved_at("INC1000209", "P4 - Low", FRI_3PM, datetime(2026, 10, 9, 15, 0))        # Friday to the next Friday: 5 working days
    f = figures("INC1000209", datetime(2026, 11, 1))
    assert (f["sla_status"], f["sla_target_hours"], f["sla_hours_used"], f["sla_hours_left"]) == ("Met", 120.0, 120.0, 0.0)
    assert f["target_basis"] == "working" and f["client_sla"] is False


def test_no_target_means_no_basis():
    resolved_at("INC1000210", "P5 - Planning", FRI_3PM, datetime(2026, 10, 5, 15, 0))
    f = figures("INC1000210", datetime(2026, 11, 1))
    assert f["sla_status"] == "Not available" and f["target_basis"] is None and f["client_sla"] is None


def weekday_hours(start, end):
    """The slow, obvious way: step through the span a minute at a time and count the weekday minutes."""
    minutes, moment = 0, start
    while moment < end:
        minutes += moment.weekday() < 5
        moment += timedelta(minutes=1)
    return minutes / 60


def test_the_working_hours_arithmetic_matches_counting_minute_by_minute():
    rng = random.Random(2026)
    cases = []
    for k in range(60):
        start = datetime(2026, 9, 1) + timedelta(minutes=rng.randrange(0, 60 * 24 * 40))
        end = start + timedelta(minutes=rng.randrange(0, 60 * 24 * 12))
        cases.append((f"INC11{k:05d}", start, end))
    # the awkward edges: exactly midnight, exactly the weekend boundaries, a zero-length span
    cases += [("INC1199990", datetime(2026, 10, 2, 0, 0), datetime(2026, 10, 5, 0, 0)),
              ("INC1199991", datetime(2026, 10, 3, 0, 0), datetime(2026, 10, 4, 0, 0)),
              ("INC1199992", datetime(2026, 10, 5, 0, 0), datetime(2026, 10, 5, 0, 0)),
              ("INC1199993", datetime(2026, 10, 1, 0, 0), datetime(2026, 10, 29, 0, 0))]
    for number, start, end in cases:
        resolved_at(number, "P3 - Average", start, end)
        got = figures(number, datetime(2026, 12, 1))["sla_hours_used"]
        assert abs(got - weekday_hours(start, end)) <= 0.0501, (number, start, end, got)  # the report rounds to 0.1 hour
