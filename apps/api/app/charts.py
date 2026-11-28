"""Chart data for the Home and Dashboards pages.

Every chart has the same shape, so the web app needs one generic chart component:

    {"id", "title", "group", "question", "chart", "unit", "labels": [...],
     "series": [{"name": ..., "values": [...]}],
     "granularity": "week" | "month",   # only on the time-based charts
     "note": "...",                      # optional: one plain sentence under the chart
     "points": [...], "x_label", "y_label", "fit": {...}}   # only on scatter charts

"chart" is one of: line, bar, pie, grouped_bar, stacked_bar, scatter.

Naming convention for titles: Title Case, "<Measure> by <Dimension>" for breakdowns and
"<Measure> Over Time" for trends, always naming the ticket type. "question" is the business
question the chart answers; the web app shows it under the title.

Ages and "latest period" are measured from the newest activity in the loaded data (as_of()), not from
today's date: the data is an export, so measuring from today would make every open ticket look older
than it was when the export was taken.
"""
import math

from . import db
from .definitions import CLOSED_CHANGE_STATES, OPEN_INCIDENT_STATES, OPEN_REQUEST_STATES

# What the time-based charts show when a page first opens. People switch per chart with the Weekly / Monthly buttons.
# This is the one place the default is set: the Dashboards routes, build() and the start-up warm-up all use it.
DEFAULT_GRANULARITY = "week"

INCIDENTS, CHANGES, REQUESTS, ALL = "Incidents", "Changes", "Requests", "All tickets"
GROUPS = [INCIDENTS, CHANGES, REQUESTS, ALL]
TOP_N = 12
RESOLVED_OK = "resolved_at IS NOT NULL AND opened_at IS NOT NULL AND resolved_at >= opened_at"
HOURS = "extract(epoch FROM (resolved_at - opened_at)) / 3600"


def _chart(chart_id, title, kind, unit, labels, series, granularity=None, **extra):
    chart = {"id": chart_id, "title": title, "chart": kind, "unit": unit, "labels": labels, "series": series}
    if granularity:
        # Tells the web app to show the Week / Month toggle and what it is showing.
        chart["granularity"] = granularity
    chart.update({k: v for k, v in extra.items() if v is not None})
    return chart


def _period(granularity: str):
    """(date_trunc unit, to_char format, step) for 'week' or 'month'.

    Weeks start on Monday and are labelled by that Monday (YYYY-MM-DD);
    months are labelled YYYY-MM. Anything else falls back to months.
    """
    if granularity == "week":
        return "week", "YYYY-MM-DD", "1 week"
    return "month", "YYYY-MM", "1 month"


def _num(value):
    return float(value) if value is not None else 0.0


def _bar(chart_id, title, unit, sql, params=(), series="Tickets", **extra):
    """A one-series bar chart from a query that returns (label, n) rows."""
    rows = db.query_all(sql, params)
    return _chart(chart_id, title, "bar", unit, [r["label"] for r in rows],
                  [{"name": series, "values": [_num(r["n"]) for r in rows]}], **extra)


def _stacked(chart_id, title, unit, sql, params=(), segment_order=None, **extra):
    """Stacked bars from a query that returns (label, segment, n) rows. Rows are ordered by their total."""
    rows = db.query_all(sql, params)
    totals, cells, segments = {}, {}, []
    for r in rows:
        totals[r["label"]] = totals.get(r["label"], 0) + r["n"]
        cells[(r["label"], r["segment"])] = r["n"]
        if r["segment"] not in segments:
            segments.append(r["segment"])
    if segment_order:
        segments = [s for s in segment_order if s in segments] + sorted(s for s in segments if s not in segment_order)
    else:
        segments.sort()
    labels = sorted(totals, key=lambda l: (-totals[l], l))[:TOP_N]
    series = [{"name": s, "values": [cells.get((l, s), 0) for l in labels]} for s in segments]
    return _chart(chart_id, title, "stacked_bar", unit, labels, series, **extra)


def as_of():
    """The newest activity in the loaded data. Ages and 'latest period' are measured from here."""
    row = db.query_one(
        "SELECT max(greatest(opened_at, coalesce(updated_at, opened_at), coalesce(closed_at, opened_at))) AS t FROM v_ticket"
    )
    return row["t"] if row else None


# ------------------------------------------------------------------ incidents
def incidents_open_by_priority():
    priorities = [r["priority"] for r in db.query_all(
        "SELECT DISTINCT priority FROM incident WHERE priority IS NOT NULL ORDER BY priority")]
    counts = {r["priority"]: r["n"] for r in db.query_all(
        "SELECT priority, count(*) AS n FROM incident WHERE state = ANY(%s) AND priority IS NOT NULL GROUP BY priority",
        (OPEN_INCIDENT_STATES,))}
    return _chart(
        "incidents_open_by_priority", "Open Incidents by Priority", "bar", "open incidents",
        priorities, [{"name": "Open incidents", "values": [counts.get(p, 0) for p in priorities]}],
        group=INCIDENTS, question="How urgent is the work that is still open?",
    )


def incidents_open_by_state():
    counts = {r["state"]: r["n"] for r in db.query_all(
        "SELECT state, count(*) AS n FROM incident WHERE state = ANY(%s) GROUP BY state", (OPEN_INCIDENT_STATES,))}
    return _chart(
        "incidents_open_by_state", "Open Incidents by Status", "bar", "open incidents",
        list(OPEN_INCIDENT_STATES),
        [{"name": "Open incidents", "values": [counts.get(s, 0) for s in OPEN_INCIDENT_STATES]}],
        group=INCIDENTS, question="Where are open incidents sitting: not started, being worked, or waiting?",
    )


def incidents_over_time(granularity: str = "month"):
    unit, fmt, step = _period(granularity)
    rows = db.query_all(
        f"""
        SELECT to_char(m, '{fmt}') AS label, count(i.number) AS n
        FROM generate_series(
               (SELECT date_trunc('{unit}', min(opened_at)) FROM incident),
               (SELECT date_trunc('{unit}', max(opened_at)) FROM incident),
               interval '{step}') AS m
        LEFT JOIN incident i ON date_trunc('{unit}', i.opened_at) = m
        GROUP BY m ORDER BY m
        """
    )
    return _chart(
        "incidents_over_time", "Incident Volume Over Time", "line", f"incidents opened per {unit}",
        [r["label"] for r in rows], [{"name": "Incidents opened", "values": [r["n"] for r in rows]}],
        granularity=unit, group=INCIDENTS, question="Is the number of incidents going up or down?",
    )


def incidents_opened_vs_resolved(granularity: str = "month"):
    unit, fmt, step = _period(granularity)
    rows = db.query_all(
        f"""
        WITH spine AS (
          SELECT generate_series(
                   (SELECT date_trunc('{unit}', min(opened_at)) FROM incident),
                   (SELECT date_trunc('{unit}', max(opened_at)) FROM incident),
                   interval '{step}') AS m),
        o AS (SELECT date_trunc('{unit}', opened_at) AS m, count(*) AS n FROM incident GROUP BY 1),
        r AS (SELECT date_trunc('{unit}', resolved_at) AS m, count(*) AS n FROM incident
              WHERE resolved_at IS NOT NULL GROUP BY 1)
        SELECT to_char(s.m, '{fmt}') AS label, coalesce(o.n, 0) AS opened, coalesce(r.n, 0) AS resolved
        FROM spine s LEFT JOIN o USING (m) LEFT JOIN r USING (m) ORDER BY s.m
        """
    )
    return _chart(
        "incidents_opened_vs_resolved", "Incidents Opened vs. Resolved", "line", f"incidents per {unit}",
        [r["label"] for r in rows],
        [{"name": "Opened", "values": [r["opened"] for r in rows]},
         {"name": "Resolved", "values": [r["resolved"] for r in rows]}],
        granularity=unit, group=INCIDENTS,
        question="Are we resolving incidents as fast as they arrive? When Opened stays above Resolved, the backlog grows.",
    )


def incident_backlog_over_time(granularity: str = "month"):
    unit, fmt, step = _period(granularity)
    # Unresolved at the end of a period = opened by then, minus finished by then. Counting both once per period
    # and adding them up as we go reads the incident table twice, instead of once for every period on the chart.
    rows = db.query_all(
        f"""
        WITH periods AS (
          SELECT generate_series(
                   (SELECT date_trunc('{unit}', min(opened_at)) FROM incident),
                   (SELECT date_trunc('{unit}', max(opened_at)) FROM incident),
                   interval '{step}') AS m
        ), opened AS (
          SELECT date_trunc('{unit}', opened_at) AS m, count(*) AS n
          FROM incident WHERE opened_at IS NOT NULL GROUP BY 1
        ), finished AS (
          -- an incident stops counting in the period it was resolved (or closed); never before it was opened
          SELECT date_trunc('{unit}', greatest(opened_at, coalesce(resolved_at, closed_at))) AS m, count(*) AS n
          FROM incident WHERE opened_at IS NOT NULL AND coalesce(resolved_at, closed_at) IS NOT NULL GROUP BY 1
        )
        SELECT to_char(p.m, '{fmt}') AS label,
               (sum(coalesce(o.n, 0)) OVER w - sum(coalesce(f.n, 0)) OVER w)::bigint AS n
        FROM periods p LEFT JOIN opened o ON o.m = p.m LEFT JOIN finished f ON f.m = p.m
        WINDOW w AS (ORDER BY p.m)
        ORDER BY p.m
        """
    )
    return _chart(
        "incident_backlog_over_time", "Unresolved Incident Backlog Over Time", "line",
        f"incidents not yet resolved at the end of each {unit}",
        [r["label"] for r in rows], [{"name": "Unresolved incidents", "values": [r["n"] for r in rows]}],
        granularity=unit, group=INCIDENTS, question="Is the pile of unresolved incidents growing or shrinking?",
    )


def incident_time_to_resolve(granularity: str = "month"):
    unit, fmt, _ = _period(granularity)
    rows = db.query_all(
        f"""
        SELECT to_char(date_trunc('{unit}', resolved_at), '{fmt}') AS label,
               round((avg({HOURS}))::numeric, 1) AS hours
        FROM incident WHERE {RESOLVED_OK}
        GROUP BY 1 ORDER BY 1
        """
    )
    return _chart(
        "incident_time_to_resolve", "Average Incident Resolution Time", "line",
        f"hours, by {unit} resolved",
        [r["label"] for r in rows],
        [{"name": "Average hours to resolve", "values": [float(r["hours"]) for r in rows]}],
        granularity=unit, group=INCIDENTS, question="Are incidents being resolved faster or slower than before?",
    )


def incident_resolution_by_priority():
    return _bar(
        "incident_resolution_by_priority", "Average Incident Resolution Time by Priority", "hours",
        f"SELECT priority AS label, round(avg({HOURS})::numeric, 1) AS n FROM incident "
        f"WHERE {RESOLVED_OK} AND priority IS NOT NULL GROUP BY 1 ORDER BY 1",
        series="Average hours to resolve", group=INCIDENTS,
        question="Do the most urgent incidents really get resolved fastest?",
    )


def incident_resolution_by_group():
    return _bar(
        "incident_resolution_by_group", "Average Incident Resolution Time by Assignment Group", "hours",
        f"SELECT assignment_group AS label, round(avg({HOURS})::numeric, 1) AS n FROM incident "
        f"WHERE {RESOLVED_OK} AND assignment_group IS NOT NULL GROUP BY 1 HAVING count(*) >= 5 "
        f"ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Average hours to resolve", group=INCIDENTS,
        question="Which teams take longest to resolve incidents? (Teams with fewer than 5 resolved incidents are left out.)",
    )


def incidents_by_category():
    return _stacked(
        "incidents_by_category", "Incidents by Category and Priority", "incidents",
        "SELECT coalesce(category, 'No category') AS label, coalesce(priority, 'No priority') AS segment, count(*) AS n "
        "FROM incident GROUP BY 1, 2",
        group=INCIDENTS, question="What kinds of problems come in most, and how serious are they?",
    )


def incidents_by_subcategory():
    return _bar(
        "incidents_by_subcategory", "Incidents by Subcategory", "incidents",
        "SELECT concat_ws(' / ', category, subcategory) AS label, count(*) AS n FROM incident "
        f"WHERE subcategory IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Incidents", group=INCIDENTS,
        question=f"Which specific problems are most common? (Top {TOP_N}.)",
    )


def incidents_by_cause():
    return _bar(
        "incidents_by_cause", "Resolved Incidents by Cause", "incidents",
        "SELECT cause_code AS label, count(*) AS n FROM incident WHERE cause_code IS NOT NULL "
        f"GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Incidents", group=INCIDENTS,
        question="What is actually causing incidents? This is where prevention work pays off.",
    )


def incidents_by_contact_type():
    return _bar(
        "incidents_by_contact_type", "Incidents by Contact Channel", "incidents",
        "SELECT contact_type AS label, count(*) AS n FROM incident WHERE contact_type IS NOT NULL GROUP BY 1 ORDER BY 2 DESC",
        series="Incidents", group=INCIDENTS,
        question="How do people report incidents: self-service, phone, email?",
    )


def open_incidents_by_group():
    return _stacked(
        "open_incidents_by_group", "Open Incidents by Assignment Group", "open incidents",
        "SELECT coalesce(assignment_group, 'Unassigned') AS label, state AS segment, count(*) AS n "
        "FROM incident WHERE state = ANY(%s) GROUP BY 1, 2",
        (OPEN_INCIDENT_STATES,), segment_order=OPEN_INCIDENT_STATES,
        group=INCIDENTS, question="Which teams are carrying the most open incidents right now?",
    )


AGE_BUCKETS = ["0-2 days", "3-7 days", "8-14 days", "15-30 days", "Over 30 days"]


def open_incident_aging():
    row = db.query_one(
        """
        WITH ref AS (SELECT max(greatest(opened_at, coalesce(updated_at, opened_at))) AS t FROM incident),
        aged AS (SELECT extract(epoch FROM ((SELECT t FROM ref) - opened_at)) / 86400 AS d
                 FROM incident WHERE state = ANY(%s) AND opened_at IS NOT NULL)
        SELECT count(*) FILTER (WHERE d < 3)              AS b0,
               count(*) FILTER (WHERE d >= 3 AND d < 8)   AS b1,
               count(*) FILTER (WHERE d >= 8 AND d < 15)  AS b2,
               count(*) FILTER (WHERE d >= 15 AND d <= 30) AS b3,
               count(*) FILTER (WHERE d > 30)             AS b4,
               (SELECT to_char(t, 'Mon FMDD, YYYY') FROM ref) AS ref_day
        FROM aged
        """,
        (OPEN_INCIDENT_STATES,),
    )
    return _chart(
        "open_incident_aging", "Open Incident Aging", "bar", "open incidents, by days since opened",
        AGE_BUCKETS, [{"name": "Open incidents", "values": [row[f"b{i}"] for i in range(5)]}],
        group=INCIDENTS, question="How long have open incidents been waiting?",
        note=f"Age is counted up to the newest activity in the loaded data ({row['ref_day']})." if row["ref_day"] else None,
    )


def incident_reopen_rate_by_group():
    return _bar(
        "incident_reopen_rate_by_group", "Incident Reopen Rate by Assignment Group", "% of incidents reopened at least once",
        "SELECT assignment_group AS label, "
        "round(100.0 * count(*) FILTER (WHERE reopen_count > 0) / count(*), 1) AS n "
        "FROM incident WHERE assignment_group IS NOT NULL AND reopen_count IS NOT NULL "
        f"GROUP BY 1 HAVING count(*) >= 20 ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Reopen rate (%)", group=INCIDENTS,
        question="Where do fixes not stick? A high reopen rate suggests incidents are closed too early. "
                 "(Teams with fewer than 20 incidents are left out.)",
    )


def _strength(r: float) -> str:
    size = abs(r)
    return "no real" if size < 0.1 else "a weak" if size < 0.3 else "a moderate" if size < 0.6 else "a strong"


def incident_resolution_by_reassignments():
    rows = db.query_all(
        f"SELECT reassignment_count AS k, round(avg({HOURS})::numeric, 1) AS n, count(*) AS c FROM incident "
        f"WHERE {RESOLVED_OK} AND reassignment_count IS NOT NULL GROUP BY 1 HAVING count(*) >= 5 ORDER BY 1"
    )
    stat = db.query_one(
        f"SELECT corr(reassignment_count, {HOURS}) AS r, count(*) AS n FROM incident "
        f"WHERE {RESOLVED_OK} AND reassignment_count IS NOT NULL"
    )
    note = None
    if stat and stat["r"] is not None and stat["n"] >= 30:
        r = float(stat["r"])
        direction = "" if abs(r) < 0.1 else " (more hand-offs go with longer resolution)" if r > 0 else " (more hand-offs go with shorter resolution)"
        note = (f"Across {stat['n']:,} resolved incidents there is {_strength(r)} link between hand-offs and "
                f"resolution time{direction}: correlation r = {r:.2f}.")
    return _chart(
        "incident_resolution_by_reassignments", "Average Incident Resolution Time by Number of Reassignments", "bar", "hours",
        [("No reassignment" if r["k"] == 0 else f"{r['k']} reassignment{'s' if r['k'] != 1 else ''}") for r in rows],
        [{"name": "Average hours to resolve", "values": [_num(r["n"]) for r in rows]}],
        group=INCIDENTS, question="Does passing an incident between teams slow it down?", note=note,
    )


def _fit(points):
    """Least-squares line through (x, y) points, with the correlation and whether it is statistically meaningful.

    'significant' uses the usual t-test on the correlation at the 95% level (critical value approximated as
    1.96 + 2.7 / (n - 2), which is within 0.02 of the exact value for 8 or more points)."""
    n = len(points)
    if n < 8:
        return None
    xs, ys = [p["x"] for p in points], [p["y"] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0 or syy == 0:
        return None
    r = sxy / math.sqrt(sxx * syy)
    slope = sxy / sxx
    t = abs(r) * math.sqrt((n - 2) / max(1e-12, 1 - r * r))
    return {"slope": slope, "intercept": my - slope * mx, "r": round(r, 3), "n": n,
            "significant": t > 1.96 + 2.7 / (n - 2)}


def incident_volume_vs_resolution():
    rows = db.query_all(
        f"""
        SELECT to_char(date_trunc('week', opened_at), 'YYYY-MM-DD') AS label, count(*) AS x,
               round(avg({HOURS})::numeric, 1) AS y
        FROM incident WHERE {RESOLVED_OK}
        GROUP BY 1 HAVING count(*) >= 3 ORDER BY 1
        """
    )
    points = [{"label": r["label"], "x": float(r["x"]), "y": float(r["y"])} for r in rows]
    fit = _fit(points)
    if fit is None:
        note = "There are not enough weeks of data yet to test for a relationship."
    elif fit["significant"]:
        way = "longer" if fit["r"] > 0 else "shorter"
        note = (f"Busier weeks go with {way} resolution times: {_strength(fit['r'])} relationship "
                f"(r = {fit['r']:.2f}, {fit['n']} weeks). The line is the best-fit trend.")
    else:
        note = (f"No statistically meaningful relationship (r = {fit['r']:.2f}, {fit['n']} weeks): "
                "busier weeks were not resolved noticeably slower. No trend line is drawn.")
    return _chart(
        "incident_volume_vs_resolution", "Weekly Incident Volume vs. Resolution Time", "scatter", "one dot per week",
        [], [], group=INCIDENTS, points=points, fit=fit,
        x_label="Incidents opened in the week", y_label="Average hours to resolve",
        question="When more incidents come in, do they take longer to resolve?", note=note,
    )


# ------------------------------------------------------------------ changes
def change_volume_over_time(granularity: str = "month"):
    unit, fmt, step = _period(granularity)
    rows = db.query_all(
        f"""
        SELECT to_char(m, '{fmt}') AS label,
               count(c.number) FILTER (WHERE c.type = 'Normal')    AS normal,
               count(c.number) FILTER (WHERE c.type = 'Standard')  AS standard,
               count(c.number) FILTER (WHERE c.type = 'Emergency') AS emergency,
               count(c.number) AS total
        FROM generate_series(
               (SELECT date_trunc('{unit}', min(opened_at)) FROM change_request),
               (SELECT date_trunc('{unit}', max(opened_at)) FROM change_request),
               interval '{step}') AS m
        LEFT JOIN change_request c ON date_trunc('{unit}', c.opened_at) = m
        GROUP BY m ORDER BY m
        """
    )
    typed = any(r["normal"] or r["standard"] or r["emergency"] for r in rows)
    series = ([{"name": n, "values": [r[k] for r in rows]} for n, k in
               (("Normal", "normal"), ("Standard", "standard"), ("Emergency", "emergency"))]
              if typed else [{"name": "Changes opened", "values": [r["total"] for r in rows]}])
    return _chart(
        "change_volume_over_time", "Change Volume Over Time by Type", "line", f"changes opened per {unit}",
        [r["label"] for r in rows], series, granularity=unit, group=CHANGES,
        question="How much change is going into the environment, and how much of it is unplanned (Emergency)?",
    )


def changes_by_type_and_risk():
    return _stacked(
        "changes_by_type_and_risk", "Changes by Type and Risk", "changes",
        "SELECT coalesce(type, 'No type') AS label, coalesce(risk, 'No risk set') AS segment, count(*) AS n "
        "FROM change_request GROUP BY 1, 2",
        segment_order=["Low", "Moderate", "High"], group=CHANGES,
        question="How risky is each kind of change?",
    )


def change_outcomes_by_type():
    return _stacked(
        "change_outcomes_by_type", "Change Outcomes by Type", "closed changes",
        "SELECT coalesce(type, 'No type') AS label, close_code AS segment, count(*) AS n "
        "FROM change_request WHERE close_code IS NOT NULL GROUP BY 1, 2",
        segment_order=["Successful", "Successful with issues", "Unsuccessful"], group=CHANGES,
        question="How often do changes succeed, and which kind fails most?",
    )


def change_outcomes_by_risk():
    return _stacked(
        "change_outcomes_by_risk", "Change Outcomes by Risk", "closed changes",
        "SELECT coalesce(risk, 'No risk set') AS label, close_code AS segment, count(*) AS n "
        "FROM change_request WHERE close_code IS NOT NULL GROUP BY 1, 2",
        segment_order=["Successful", "Successful with issues", "Unsuccessful"], group=CHANGES,
        question="Does the risk rating predict the outcome? If High-risk changes fail no more often than Low, the rating is not telling us much.",
    )


def changes_by_owner_group():
    return _stacked(
        "changes_by_owner_group", "Changes by Owner Group", "changes",
        "SELECT coalesce(owner_group, 'No owner group') AS label, "
        "CASE WHEN coalesce(state, '') = ANY(%s) THEN 'Closed or canceled' ELSE 'Open' END AS segment, count(*) AS n "
        "FROM change_request GROUP BY 1, 2",
        (CLOSED_CHANGE_STATES,), segment_order=["Open", "Closed or canceled"], group=CHANGES,
        question="Which teams make the most changes, and who has changes still in flight?",
    )


def changes_by_approval():
    return _bar(
        "changes_by_approval", "Changes by Approval Status", "changes",
        "SELECT approval AS label, count(*) AS n FROM change_request WHERE approval IS NOT NULL GROUP BY 1 ORDER BY 2 DESC",
        series="Changes", group=CHANGES, question="How many changes are approved, rejected or still waiting for a decision?",
    )


def changes_with_outage_by_type():
    return _bar(
        "changes_with_outage_by_type", "Share of Changes with an Outage by Type", "% of changes flagged as an outage",
        "SELECT type AS label, round(100.0 * count(*) FILTER (WHERE outage) / count(*), 1) AS n "
        "FROM change_request WHERE type IS NOT NULL AND outage IS NOT NULL GROUP BY 1 ORDER BY 2 DESC",
        series="Changes with an outage (%)", group=CHANGES,
        question="Which kind of change most often takes a service down?",
    )


# ------------------------------------------------------------------ requests
def request_volume_over_time(granularity: str = "month"):
    unit, fmt, step = _period(granularity)
    rows = db.query_all(
        f"""
        SELECT to_char(m, '{fmt}') AS label, count(r.number) AS n
        FROM generate_series(
               (SELECT date_trunc('{unit}', min(opened_at)) FROM request_item),
               (SELECT date_trunc('{unit}', max(opened_at)) FROM request_item),
               interval '{step}') AS m
        LEFT JOIN request_item r ON date_trunc('{unit}', r.opened_at) = m
        GROUP BY m ORDER BY m
        """
    )
    return _chart(
        "request_volume_over_time", "Request Volume Over Time", "line", f"request items opened per {unit}",
        [r["label"] for r in rows], [{"name": "Requests opened", "values": [r["n"] for r in rows]}],
        granularity=unit, group=REQUESTS, question="Is demand for service requests going up or down?",
    )


def requests_by_item():
    return _bar(
        "requests_by_item", "Requests by Catalog Item", "request items",
        f"SELECT item AS label, count(*) AS n FROM request_item WHERE item IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Requests", group=REQUESTS,
        question=f"What do people ask for most? (Top {TOP_N}. Requests have no category field, so the catalog item is used.)",
    )


FULFIL_OK = "fulfilled_at IS NOT NULL AND opened_at IS NOT NULL AND fulfilled_at >= opened_at"
DAYS = "extract(epoch FROM (fulfilled_at - opened_at)) / 86400"


def request_fulfillment_time(granularity: str = "month"):
    unit, fmt, _ = _period(granularity)
    rows = db.query_all(
        f"SELECT to_char(date_trunc('{unit}', fulfilled_at), '{fmt}') AS label, round(avg({DAYS})::numeric, 1) AS days "
        f"FROM request_item WHERE {FULFIL_OK} GROUP BY 1 ORDER BY 1"
    )
    return _chart(
        "request_fulfillment_time", "Average Request Fulfillment Time", "line", f"days, by {unit} fulfilled",
        [r["label"] for r in rows], [{"name": "Average days to fulfil", "values": [float(r["days"]) for r in rows]}],
        granularity=unit, group=REQUESTS, question="Are requests being fulfilled faster or slower than before?",
    )


def request_fulfillment_by_item():
    return _bar(
        "request_fulfillment_by_item", "Average Request Fulfillment Time by Catalog Item", "days",
        f"SELECT item AS label, round(avg({DAYS})::numeric, 1) AS n FROM request_item "
        f"WHERE {FULFIL_OK} AND item IS NOT NULL GROUP BY 1 HAVING count(*) >= 5 ORDER BY 2 DESC LIMIT {TOP_N}",
        series="Average days to fulfil", group=REQUESTS,
        question="Which requests take longest to deliver? (Items with fewer than 5 fulfilled requests are left out.)",
    )


def requests_by_stage():
    return _bar(
        "requests_by_stage", "Requests by Stage", "request items",
        "SELECT stage_group AS label, count(*) AS n FROM request_item WHERE stage_group IS NOT NULL GROUP BY 1 ORDER BY 2 DESC",
        series="Requests", group=REQUESTS, question="Where are requests in their life cycle: waiting for approval, being fulfilled, done?",
    )


def request_tasks_by_group():
    return _stacked(
        "request_tasks_by_group", "Request Tasks by Assignment Group", "request tasks",
        "SELECT coalesce(assignment_group, 'Unassigned') AS label, "
        "CASE WHEN active THEN 'Open' ELSE 'Closed' END AS segment, count(*) AS n "
        "FROM request_task WHERE active IS NOT NULL GROUP BY 1, 2",
        segment_order=["Open", "Closed"], group=REQUESTS,
        question="Which teams do the work behind requests, and who has tasks still open?",
    )


# ------------------------------------------------------------------ all tickets
def tickets_by_type():
    row = db.query_one(
        "SELECT (SELECT count(*) FROM incident) AS incidents, "
        "(SELECT count(*) FROM change_request) AS changes, "
        "(SELECT count(*) FROM request_item) AS requests"
    )
    return _chart(
        "tickets_by_type", "Tickets by Type", "pie", "tickets",
        ["Incidents", "Changes", "Requests"],
        [{"name": "Tickets", "values": [row["incidents"], row["changes"], row["requests"]]}],
        group=ALL, question="What is the mix of work: things breaking, planned change, or requests?",
    )


def ticket_volume_over_time(granularity: str = "month", periods: int | None = None):
    unit, fmt, step = _period(granularity)
    rows = db.query_all(
        f"""
        SELECT to_char(m, '{fmt}') AS label,
               count(*) FILTER (WHERE t.ticket_type = 'incident')     AS incidents,
               count(*) FILTER (WHERE t.ticket_type = 'change')       AS changes,
               count(*) FILTER (WHERE t.ticket_type = 'request_item') AS requests
        FROM generate_series(
               (SELECT date_trunc('{unit}', min(opened_at)) FROM v_ticket WHERE ticket_type <> 'request_task'),
               (SELECT date_trunc('{unit}', max(opened_at)) FROM v_ticket WHERE ticket_type <> 'request_task'),
               interval '{step}') AS m
        LEFT JOIN v_ticket t ON date_trunc('{unit}', t.opened_at) = m AND t.ticket_type <> 'request_task'
        GROUP BY m ORDER BY m
        """
    )
    if periods:
        rows = rows[-periods:]
    return _chart(
        "ticket_volume_over_time", "Ticket Volume Over Time by Type", "line", f"tickets opened per {unit}",
        [r["label"] for r in rows],
        [{"name": n, "values": [r[k] for r in rows]} for n, k in
         (("Incidents", "incidents"), ("Changes", "changes"), ("Requests", "requests"))],
        granularity=unit, group=ALL, question="How is the overall workload trending, and which type is driving it?",
    )


def tickets_month_over_month(granularity: str = "month"):
    """Latest period against the one before it, by ticket type.

    The newest period can be partial (data stops mid-week or mid-month), so it
    will often look smaller than the one before it.
    """
    unit, fmt, step = _period(granularity)
    title = f"Ticket Volume by Type: Latest {unit.title()} vs. Previous"
    extra = {"group": ALL, "question": f"Did we get more or fewer tickets than the {unit} before?",
             "note": f"The latest {unit} may be incomplete if the data stops part-way through it."}
    labels = ["Incidents", "Changes", "Requests"]
    row = db.query_one(
        f"SELECT to_char(date_trunc('{unit}', max(opened_at)), '{fmt}') AS p, "
        f"to_char(date_trunc('{unit}', max(opened_at)) - interval '{step}', '{fmt}') AS prev "
        "FROM v_ticket WHERE ticket_type <> 'request_task'"
    )
    latest = row["p"] if row else None
    if not latest:
        return _chart("tickets_month_over_month", title, "grouped_bar",
                      f"tickets opened per {unit}", labels, [], granularity=unit, **extra)
    previous = row["prev"]
    rows = db.query_all(
        f"SELECT ticket_type, to_char(date_trunc('{unit}', opened_at), '{fmt}') AS p, count(*) AS n "
        "FROM v_ticket WHERE ticket_type <> 'request_task' "
        f"AND to_char(date_trunc('{unit}', opened_at), '{fmt}') = ANY(%s) "
        "GROUP BY 1, 2",
        ([previous, latest],),
    )
    counts = {(r["ticket_type"], r["p"]): r["n"] for r in rows}
    types = ["incident", "change", "request_item"]
    series = [
        {"name": period, "values": [counts.get((t, period), 0) for t in types]}
        for period in (previous, latest)
    ]
    return _chart(
        "tickets_month_over_month", title, "grouped_bar", f"tickets opened per {unit}",
        labels, series, granularity=unit, **extra,
    )


def open_vs_closed_by_type():
    row = db.query_one(
        """
        SELECT (SELECT count(*) FROM incident WHERE state = ANY(%s))                     AS inc_open,
               (SELECT count(*) FROM incident)                                           AS inc_total,
               (SELECT count(*) FROM change_request WHERE coalesce(state, '') <> ALL(%s)) AS chg_open,
               (SELECT count(*) FROM change_request)                                     AS chg_total,
               (SELECT count(*) FROM request_item WHERE state = ANY(%s))                 AS req_open,
               (SELECT count(*) FROM request_item)                                       AS req_total
        """,
        (OPEN_INCIDENT_STATES, CLOSED_CHANGE_STATES, OPEN_REQUEST_STATES),
    )
    opened = [row["inc_open"], row["chg_open"], row["req_open"]]
    totals = [row["inc_total"], row["chg_total"], row["req_total"]]
    return _chart(
        "open_vs_closed_by_type", "Open vs. Closed Tickets by Type", "stacked_bar", "tickets",
        ["Incidents", "Changes", "Requests"],
        [{"name": "Open", "values": opened}, {"name": "Closed", "values": [t - o for t, o in zip(totals, opened)]}],
        group=ALL, question="How much of everything ever raised is still open?",
    )


def open_tickets_by_group():
    return _stacked(
        "open_tickets_by_group", "Open Tickets by Assignment Group", "open tickets",
        """
        SELECT coalesce(assignment_group, 'Unassigned') AS label, 'Incidents' AS segment, count(*) AS n
          FROM incident WHERE state = ANY(%s) GROUP BY 1
        UNION ALL
        SELECT coalesce(owner_group, 'Unassigned'), 'Changes', count(*)
          FROM change_request WHERE coalesce(state, '') <> ALL(%s) GROUP BY 1
        UNION ALL
        SELECT coalesce(assignment_group, 'Unassigned'), 'Request tasks', count(*)
          FROM request_task WHERE active GROUP BY 1
        """,
        (OPEN_INCIDENT_STATES, CLOSED_CHANGE_STATES),
        segment_order=["Incidents", "Changes", "Request tasks"], group=ALL,
        question="Which teams have the most open work across every ticket type?",
    )


# The charts the Dashboards page shows, in the default order. Each person can reorder them (see prefs.py).
def _w(fn, granular=False):
    return {"id": fn.__name__, "fn": fn, "granular": granular}


WIDGETS = [
    _w(ticket_volume_over_time, True), _w(tickets_by_type), _w(tickets_month_over_month, True),
    _w(open_vs_closed_by_type), _w(open_tickets_by_group),
    _w(incidents_over_time, True), _w(incidents_opened_vs_resolved, True), _w(incident_backlog_over_time, True),
    _w(incident_time_to_resolve, True), _w(incidents_open_by_priority), _w(incidents_open_by_state),
    _w(open_incident_aging), _w(open_incidents_by_group), _w(incidents_by_category), _w(incidents_by_subcategory),
    _w(incidents_by_cause), _w(incidents_by_contact_type), _w(incident_resolution_by_priority),
    _w(incident_resolution_by_group), _w(incident_reopen_rate_by_group), _w(incident_resolution_by_reassignments),
    _w(incident_volume_vs_resolution),
    _w(change_volume_over_time, True), _w(changes_by_type_and_risk), _w(change_outcomes_by_type),
    _w(change_outcomes_by_risk), _w(changes_with_outage_by_type), _w(changes_by_owner_group), _w(changes_by_approval),
    _w(request_volume_over_time, True), _w(requests_by_item), _w(request_fulfillment_time, True),
    _w(request_fulfillment_by_item), _w(requests_by_stage), _w(request_tasks_by_group),
]
WIDGET_IDS = [w["id"] for w in WIDGETS]


def build(widget: dict, granularity: str = DEFAULT_GRANULARITY):
    """Draw one widget; only the time-based ones care about week vs month."""
    if widget.get("granular"):
        return widget["fn"](granularity)
    return widget["fn"]()
