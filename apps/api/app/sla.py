"""SLA targets for incidents, in ONE place.

The targets are example values for this demo, except P4, which has no SLA: the app uses an INTERNAL target for it and
says so wherever it is shown. To change a target, edit TARGETS below and the notes in LIMITS. Nothing else in the app
holds an SLA number.

How it is worked out (from the fields the ServiceNow export really has):
  * Only incidents have a priority, so only incidents have an SLA here.
  * The clock starts at `opened_at` and stops at `resolved_at` (or `closed_at` when there is no resolved time).
  * For an incident that is still open, the clock runs to the newest activity in the loaded data
    (charts.as_of), because the data is an export, not a live feed.
  * P1 and P2 are plain clock hours, around the clock, weekends included.
  * P3 and P4 are in WORKING days: Monday to Friday, 24 hours a day, no holidays. Saturday and Sunday are skipped,
    so a "3 working days" target is 72 weekday hours. A P3 opened Thursday 9:00 is due Tuesday 9:00.
  * "Hours used" and "hours left" are in the same unit as the target (clock hours for P1/P2, weekday hours for P3/P4).

"SLA status" is this app's calculation. It is not the ticket's ServiceNow status and never changes it.
"""
from psycopg import sql

from .definitions import OPEN_INCIDENT_STATES

# True brings back the "provisional" wording on the Reports page. The numbers below are examples for this demo.
PROVISIONAL = False

CLOCK, WORKING = "clock", "working"

# Priority (first two characters of the ServiceNow priority, e.g. "P2 - High") -> (hours allowed, how hours are counted, is it a client SLA).
#   clock   = every hour counts, including nights and weekends.
#   working = Saturdays and Sundays do not count; weekdays count 24 hours; holidays are not excluded.
# A "working day" is therefore 24 weekday hours: 3 working days = 72 hours, 5 working days = 120 hours.
TARGETS = {
    "P1": (4, CLOCK, True),       # cost-level impact: start at once, resolve within 4 hours
    "P2": (8, CLOCK, True),       # urgent, workaround available
    "P3": (72, WORKING, True),    # not urgent, bug present: 3 working days
    "P4": (120, WORKING, False),  # no client SLA; INTERNAL target of 5 working days so the app still shows a useful figure
}
TARGET_HOURS = {p: t[0] for p, t in TARGETS.items()}
WORKING_PRIORITIES = [p for p, t in TARGETS.items() if t[1] == WORKING]

# An open incident is "At risk" once it has used this share of its target.
AT_RISK_SHARE = 0.75

MET, BREACHED, ON_TRACK, AT_RISK, UNKNOWN = "Met", "Breached", "On track", "At risk", "Not available"
STATUSES = [BREACHED, AT_RISK, ON_TRACK, MET, UNKNOWN]

# What the data cannot tell us, and what we assumed. Shown on the Reports page and in docs/SLA.md.
LIMITS = [
    "P1 and P2 count every hour, including nights and weekends. P3 and P4 count weekdays only (Monday to Friday, 24 hours a day); holidays are not excluded.",
    "The time is time to resolve. The first response (which should be immediate) is not measured: the export has no first-response time.",
    "P4 has no SLA. Its 5 working days is this app's own internal target.",
    "Time on hold is not subtracted: the export has no record of when a ticket was paused.",
    "Open incidents are measured up to the newest activity in the loaded data, not up to this minute.",
    "Changes and requests have no priority in the export, so they have no SLA here.",
]

# The report columns, in the order they are offered. name -> label
COLUMNS = {
    "sla_status": "SLA Status",
    "sla_target_hours": "SLA Target (Hours)",
    "sla_hours_used": "SLA Time Used (Hours)",
    "sla_hours_left": "SLA Time Left (Hours)",
}


def describe() -> dict:
    """What the web app shows next to anything SLA-related."""
    return {
        "provisional": PROVISIONAL,
        "targets": [{"priority": p, "hours": h, "basis": basis, "client_sla": client}
                    for p, (h, basis, client) in TARGETS.items()],
        "at_risk_percent": round(AT_RISK_SHARE * 100),
        "statuses": STATUSES,
        "limits": LIMITS,
        "note": ("Provisional targets for this prototype. They have not been confirmed."
                 if PROVISIONAL else
                 "Example targets for this demo. P3 and P4 skip weekends. P4 has no client SLA, so its target is internal."),
    }


# Working time between two moments, by arithmetic: count the seconds since a fixed Monday 00:00 (2000-01-03) in
# which Monday to Friday has passed. Each full week adds 5 days; the part-week adds at most 5 days.
# working_seconds(end) - working_seconds(start) is the time between them with every Saturday and Sunday removed.
_MONDAY = sql.SQL("timestamp '2000-01-03'")


def _working_seconds(moment) -> sql.Composable:
    seconds = sql.SQL("extract(epoch FROM ({m}::timestamp - {monday}))").format(m=moment, monday=_MONDAY)
    return sql.SQL("(floor({s} / 604800) * 432000 + least(mod({s}, 604800), 432000))").format(s=seconds)


def _hours_between(start, end) -> sql.Composable:
    """Hours from `start` to `end`: weekdays only for the working priorities, every hour for the rest."""
    working = sql.SQL("left(priority, 2) = ANY({})").format(sql.Literal(WORKING_PRIORITIES))
    return sql.SQL(
        "(CASE WHEN {working} THEN ({w_end} - {w_start}) / 3600 "
        "ELSE extract(epoch FROM ({end}::timestamp - {start}::timestamp)) / 3600 END)"
    ).format(working=working, w_end=_working_seconds(end), w_start=_working_seconds(start), end=end, start=start)


def expressions(now) -> dict:
    """SQL for each SLA column of the `incident` table. `now` is charts.as_of() (may be None when no data is loaded)."""
    whens = sql.SQL(" ").join(
        sql.SQL("WHEN {} THEN {}").format(sql.Literal(p), sql.Literal(h)) for p, h in TARGET_HOURS.items())
    target = sql.SQL("(CASE left(priority, 2) {} END)").format(whens)
    finished = sql.SQL("coalesce(resolved_at, closed_at)")
    still_open = sql.SQL("state = ANY({})").format(sql.Literal(list(OPEN_INCIDENT_STATES)))
    now_ts = sql.SQL("{}::timestamp").format(sql.Literal(now))
    used = sql.SQL(
        "(CASE WHEN opened_at IS NULL THEN NULL "
        "WHEN {fin} IS NOT NULL THEN CASE WHEN {fin} >= opened_at THEN {since_fin} END "
        "WHEN {open} AND {now} >= opened_at THEN {since_now} "
        "END)"
    ).format(fin=finished, open=still_open, now=now_ts,
             since_fin=_hours_between(sql.SQL("opened_at"), finished),
             since_now=_hours_between(sql.SQL("opened_at"), now_ts))
    status = sql.SQL(
        "(CASE WHEN {target} IS NULL OR {used} IS NULL THEN {unknown} "
        "WHEN {fin} IS NOT NULL THEN CASE WHEN {used} <= {target} THEN {met} ELSE {breached} END "
        "WHEN {used} > {target} THEN {breached} "
        "WHEN {used} >= {target} * {share} THEN {at_risk} "
        "ELSE {on_track} END)"
    ).format(target=target, used=used, fin=finished, share=sql.Literal(AT_RISK_SHARE),
             unknown=sql.Literal(UNKNOWN), met=sql.Literal(MET), breached=sql.Literal(BREACHED),
             at_risk=sql.Literal(AT_RISK), on_track=sql.Literal(ON_TRACK))
    return {
        "sla_status": status,
        "sla_target_hours": target,
        "sla_hours_used": sql.SQL("round(({})::numeric, 1)").format(used),
        # positive = time still left (or finished early); negative = over the target
        "sla_hours_left": sql.SQL("round(({} - {})::numeric, 1)").format(target, used),
    }


def for_incident(conn_query_one, number: str, now) -> dict | None:
    """The SLA figures for one incident, worked out by the same SQL as the report columns."""
    cols = expressions(now)
    select = sql.SQL("SELECT {}, left(priority, 2) AS priority_code FROM incident WHERE number = %s").format(
        sql.SQL(", ").join(sql.SQL("{} AS {}").format(expr, sql.Identifier(name)) for name, expr in cols.items()))
    row = conn_query_one(select, (number,))
    if row is None:
        return None
    code = row.pop("priority_code")
    figures = {k: (float(v) if v is not None and k != "sla_status" else v) for k, v in row.items()}
    _, basis, client = TARGETS.get(code, (None, None, None))
    figures["target_basis"] = basis      # "clock", "working" or None when the priority has no target
    figures["client_sla"] = client       # False for P4: an internal target, not a client SLA
    return figures
