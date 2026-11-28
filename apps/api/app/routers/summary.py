"""Home page: "what do I need to know right now?" (the Dashboards page is for exploring).

Everything here is a headline: what needs attention, how the last 30 days compare with the 30 before,
how much is open, the short-term trend, who is carrying the load, and what just happened.
"Now" is the newest activity in the loaded data (charts.as_of), because the data is an export.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends

from .. import cache, charts, db, prefs
from ..access import ticket_visibility
from ..definitions import (
    CLOSED_CHANGE_STATES,
    OPEN_INCIDENT_STATES,
    OPEN_MEANS,
    OPEN_REQUEST_STATES,
)
from ..deps import require_page

router = APIRouter()

SECTIONS = ["attention", "kpis", "open", "trend", "workload", "recent"]
WINDOW_DAYS = 30
STALE_DAYS = 30


def _tiles():
    row = db.query_one(
        """
        SELECT
          (SELECT count(*) FROM incident)                                     AS inc_total,
          (SELECT count(*) FROM incident WHERE state = ANY(%s))               AS inc_open,
          (SELECT count(*) FROM change_request)                               AS chg_total,
          (SELECT count(*) FROM change_request
             WHERE coalesce(state, '') <> ALL(%s))                            AS chg_open,
          (SELECT count(*) FROM request_item)                                 AS req_total,
          (SELECT count(*) FROM request_item WHERE state = ANY(%s))           AS req_open
        """,
        (OPEN_INCIDENT_STATES, CLOSED_CHANGE_STATES, OPEN_REQUEST_STATES),
    )
    return [
        {"id": "incidents", "label": "Open Incidents", "open": row["inc_open"],
         "total": row["inc_total"], "open_means": OPEN_MEANS["incidents"]},
        {"id": "changes", "label": "Open Changes", "open": row["chg_open"],
         "total": row["chg_total"], "open_means": OPEN_MEANS["changes"]},
        {"id": "requests", "label": "Open Requests", "open": row["req_open"],
         "total": row["req_total"], "open_means": OPEN_MEANS["requests"]},
    ]


def _attention(now):
    """Short list of things someone should look at. `link` is a Tickets page search that shows exactly those tickets."""
    items = []
    for row in db.query_all(
        "SELECT priority, count(*) AS n FROM incident WHERE state = ANY(%s) AND left(priority, 2) IN ('P1', 'P2') "
        "GROUP BY priority ORDER BY priority", (OPEN_INCIDENT_STATES,)):
        items.append({"id": f"open_{row['priority'][:2].lower()}", "label": f"Open {row['priority']} incidents",
                      "count": row["n"], "level": "high" if row["priority"].startswith("P1") else "medium",
                      "hint": "The most urgent work that is still open.",
                      "link": {"type": "incident", "priority": row["priority"], "open": "yes"}})
    row = db.query_one(
        """
        SELECT count(*) FILTER (WHERE state = 'New')     AS fresh,
               count(*) FILTER (WHERE state = 'On Hold') AS hold,
               count(*) FILTER (WHERE opened_at < %s)    AS stale
        FROM incident WHERE state = ANY(%s)
        """,
        (now - timedelta(days=STALE_DAYS) if now else None, OPEN_INCIDENT_STATES),
    )
    waiting = db.query_one(
        "SELECT (SELECT count(*) FROM change_request WHERE approval = 'Requested' AND coalesce(state, '') <> ALL(%s)) AS changes, "
        "(SELECT count(*) FROM request_item WHERE approval = 'Requested' AND state = ANY(%s)) AS requests",
        (CLOSED_CHANGE_STATES, OPEN_REQUEST_STATES),
    )
    stale_link = {"type": "incident", "open": "yes"}
    if now:
        stale_link["date_to"] = str((now - timedelta(days=STALE_DAYS + 1)).date())
    items += [
        {"id": "stale", "label": f"Incidents open longer than {STALE_DAYS} days", "count": row["stale"], "level": "medium",
         "hint": "Old open incidents are usually stuck, not busy.", "link": stale_link},
        {"id": "new", "label": "New incidents not yet picked up", "count": row["fresh"], "level": "low",
         "hint": "Still in the New status: nobody has started work.", "link": {"type": "incident", "state": "New"}},
        {"id": "on_hold", "label": "Incidents on hold", "count": row["hold"], "level": "low",
         "hint": "Waiting on a caller, a vendor, parts or a change.", "link": {"type": "incident", "state": "On Hold"}},
        {"id": "change_approval", "label": "Open changes waiting for approval", "count": waiting["changes"], "level": "low",
         "hint": "Approval is still Requested.", "link": None},
        {"id": "request_approval", "label": "Open requests waiting for approval", "count": waiting["requests"], "level": "low",
         "hint": "Approval is still Requested.", "link": None},
    ]
    return items


def _kpis(now):
    """The last 30 days against the 30 before. `better` says which direction is good, so the page can colour the change."""
    if now is None:
        return []
    cut, start = now - timedelta(days=WINDOW_DAYS), now - timedelta(days=2 * WINDOW_DAYS)
    row = db.query_one(
        f"""
        SELECT
          (SELECT count(*) FROM incident WHERE opened_at > %(cut)s)                               AS opened_now,
          (SELECT count(*) FROM incident WHERE opened_at > %(start)s AND opened_at <= %(cut)s)     AS opened_before,
          (SELECT count(*) FROM incident WHERE resolved_at > %(cut)s)                             AS resolved_now,
          (SELECT count(*) FROM incident WHERE resolved_at > %(start)s AND resolved_at <= %(cut)s) AS resolved_before,
          (SELECT avg({charts.HOURS}) FROM incident WHERE {charts.RESOLVED_OK} AND resolved_at > %(cut)s) AS hours_now,
          (SELECT avg({charts.HOURS}) FROM incident WHERE {charts.RESOLVED_OK}
              AND resolved_at > %(start)s AND resolved_at <= %(cut)s)                             AS hours_before,
          (SELECT avg({charts.DAYS}) FROM request_item WHERE {charts.FULFIL_OK} AND fulfilled_at > %(cut)s) AS days_now,
          (SELECT avg({charts.DAYS}) FROM request_item WHERE {charts.FULFIL_OK}
              AND fulfilled_at > %(start)s AND fulfilled_at <= %(cut)s)                           AS days_before
        """,
        {"cut": cut, "start": start},
    )

    def kpi(kpi_id, label, unit, current, previous, better, digits=0):
        current = None if current is None else round(float(current), digits)
        previous = None if previous is None else round(float(previous), digits)
        change = None
        if current is not None and previous:
            change = round(100 * (current - previous) / previous, 1)
        return {"id": kpi_id, "label": label, "unit": unit, "value": current, "previous": previous,
                "change_pct": change, "better": better}

    return [
        kpi("incidents_opened", "Incidents opened", "incidents", row["opened_now"], row["opened_before"], "down"),
        kpi("incidents_resolved", "Incidents resolved", "incidents", row["resolved_now"], row["resolved_before"], "up"),
        kpi("resolution_time", "Average incident resolution time", "hours", row["hours_now"], row["hours_before"], "down", 1),
        kpi("fulfillment_time", "Average request fulfillment time", "days", row["days_now"], row["days_before"], "down", 1),
    ]


RECENT_ROWS = 8
# (table, ticket column, time column, event name, is the table one row per ticket?). The same events as the
# v_ticket_timeline view; test_api_analytics checks the two agree.
_EVENTS = [
    ("incident", "number", "opened_at", "Opened", True), ("incident", "number", "updated_at", "Updated", True),
    ("incident", "number", "resolved_at", "Resolved", True), ("incident", "number", "closed_at", "Closed", True),
    ("change_request", "number", "opened_at", "Opened", True),
    ("change_approval", "change_number", "created_at", "Approval", False),
    ("request_item", "number", "opened_at", "Opened", True), ("request_item", "number", "updated_at", "Updated", True),
    ("request_item", "number", "fulfilled_at", "Fulfilled", True), ("request_item", "number", "closed_at", "Closed", True),
    ("request_item_approval", "request_item_number", "created_at", "Approval", False),
    ("request_task", "number", "opened_at", "Opened", True), ("request_task", "number", "updated_at", "Updated", True),
]


def _recent(user):
    """The tickets with the newest activity.

    The newest few tickets overall must be among the newest few of each kind of event, so this asks each
    table for only its newest RECENT_ROWS and picks from those. (Sorting the whole history of every ticket
    to show eight rows is what used to make Home slow.)
    """
    visible_sql, visible_params = ticket_visibility(user)
    parts, params = [], []
    for table, number, at, event, one_per_ticket in _EVENTS:
        where = f"{number} IS NOT NULL AND {at} IS NOT NULL"
        if table == "incident":  # hidden tickets must not use up the few places
            where += f" AND {visible_sql}"
            params += visible_params
        if one_per_ticket:
            parts.append(f"(SELECT {number} AS ticket_number, {at} AS event_at, '{event}'::text AS event_type "
                         f"FROM {table} WHERE {where} ORDER BY {at} DESC LIMIT {RECENT_ROWS})")
        else:
            parts.append(f"(SELECT {number} AS ticket_number, max({at}) AS event_at, '{event}'::text AS event_type "
                         f"FROM {table} WHERE {where} GROUP BY {number} ORDER BY 2 DESC LIMIT {RECENT_ROWS})")
    return db.query_all(
        f"""
        SELECT * FROM (
          SELECT DISTINCT ON (c.ticket_number) c.ticket_number, t.ticket_type, c.event_at, c.event_type,
                 t.short_description, t.state, t.priority
          FROM ({" UNION ALL ".join(parts)}) c JOIN v_ticket t ON t.ticket_number = c.ticket_number
          WHERE {visible_sql}
          ORDER BY c.ticket_number, c.event_at DESC
        ) latest
        ORDER BY event_at DESC, ticket_number LIMIT {RECENT_ROWS}
        """,
        params + visible_params,
    )


def _shared():
    """Everything on Home that is the same for every person. Worked out once per data load (cache.py)."""
    now = charts.as_of()
    trend = charts.ticket_volume_over_time("week", periods=12)
    trend.update(id="home_ticket_trend", title="Ticket Volume, Last 12 Weeks")
    trend.pop("granularity", None)  # Home shows the short view only; the full chart with the toggle is on Dashboards
    workload = charts.open_tickets_by_group()
    workload.update(id="home_workload", title="Open Work by Assignment Group")
    return {
        "as_of": now,
        "window_days": WINDOW_DAYS,
        "sections": SECTIONS,
        "tiles": _tiles(),
        "attention": _attention(now),
        "kpis": _kpis(now),
        "trend": trend,
        "workload": workload,
    }


def recent_for(user):
    # The list depends only on whether this role may see the restricted incidents, so two versions are kept.
    return cache.cached(("home_recent", ticket_visibility(user)[0]), lambda: _recent(user))


@router.get("")
def summary(user=Depends(require_page("home"))):
    return {
        **cache.cached("home_shared", _shared),
        "order": prefs.get(user["id"], "home_order"),   # personal, never cached
        "recent": recent_for(user),
    }
