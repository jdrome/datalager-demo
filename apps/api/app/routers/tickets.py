"""Ticket lookup: search, filter, details, lifecycle timeline."""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import sql

from .. import cache, charts, collab, db, sla, ticket_audit, ticket_graph
from ..access import ticket_visibility
from ..definitions import open_ticket_sql
from ..deps import require_page

router = APIRouter()

TYPE_TABLE = {
    "incident": "incident",
    "change": "change_request",
    "request_item": "request_item",
    "request_task": "request_task",
}
TYPE_LABEL = {
    "incident": "Incident",
    "change": "Change",
    "request_item": "Request item",
    "request_task": "Request task",
}


# Tickets that hang under another ticket: a parent incident, a causing change, a request item, or a related incident.
HAS_PARENT_SQL = (
    "SELECT number FROM incident WHERE parent_incident_ref IS NOT NULL OR caused_by_change_ref IS NOT NULL "
    "UNION ALL SELECT number FROM request_task WHERE request_item_number IS NOT NULL "
    "UNION ALL SELECT number FROM change_request WHERE incident_ref IS NOT NULL"
)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/filters")
def filters(user=Depends(require_page("tickets"))):
    """Values for the filter drop-downs (only values the person is allowed to see)."""
    visible_sql, visible_params = ticket_visibility(user)
    states = [r["state"] for r in db.query_all(
        f"SELECT DISTINCT state FROM v_ticket WHERE state IS NOT NULL AND {visible_sql} ORDER BY state",
        visible_params)]
    priorities = [r["priority"] for r in db.query_all(
        f"SELECT DISTINCT priority FROM v_ticket WHERE priority IS NOT NULL AND {visible_sql} ORDER BY priority",
        visible_params)]
    return {
        "types": [{"id": k, "label": v} for k, v in TYPE_LABEL.items()],
        "states": states,           # ServiceNow statuses, read from the data
        "priorities": priorities,
        "collaboration_statuses": collab.options(),   # this app's own, never mixed with the ones above
    }


@router.get("")
def list_tickets(
    q: Optional[str] = Query(None, max_length=200, description="ticket number or words in the short description"),
    ticket_type: Optional[str] = Query(None, alias="type"),
    priority: Optional[str] = None,
    state: Optional[str] = None,
    collaboration: Optional[str] = Query(None, max_length=40, description="this app's collaboration status (not the ServiceNow status)"),
    child_ticket: Optional[str] = Query(None, pattern="^(yes|no)$", description="yes = has a parent ticket, no = has none"),
    open_only: Optional[str] = Query(None, alias="open", pattern="^yes$", description="yes = only tickets that are still open"),
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user=Depends(require_page("tickets")),
):
    if ticket_type is not None and ticket_type not in TYPE_TABLE:
        raise HTTPException(status_code=400, detail=f"type must be one of: {', '.join(TYPE_TABLE)}")

    visible_sql, visible_params = ticket_visibility(user)
    clauses = [visible_sql]
    params = list(visible_params)

    if q and q.strip():
        like = f"%{_escape_like(q.strip())}%"
        clauses.append("(ticket_number ILIKE %s OR short_description ILIKE %s)")
        params += [like, like]
    if ticket_type:
        clauses.append("ticket_type = %s")
        params.append(ticket_type)
    if priority:
        clauses.append("priority = %s")
        params.append(priority)
    if state:  # the ServiceNow status only; the collaboration status has its own filter below
        clauses.append("state = %s")
        params.append(state)
    if collaboration:
        if collaboration not in collab.STATUSES:
            raise HTTPException(status_code=400, detail=f"collaboration must be one of: {', '.join(collab.STATUSES)}")
        clauses.append(collab.filter_sql("t.ticket_number", collaboration))
        params.append(collaboration)
    if child_ticket:
        # "Has a parent" uses the same links as the family tree (see ticket_graph.py).
        clauses.append(f"ticket_number {'IN' if child_ticket == 'yes' else 'NOT IN'} ({HAS_PARENT_SQL})")
    if open_only:
        open_sql, open_params = open_ticket_sql()
        clauses.append(open_sql)
        params += open_params
    if date_from:
        clauses.append("opened_at >= %s")
        params.append(date_from)
    if date_to:
        clauses.append("opened_at < %s")
        params.append(date_to + timedelta(days=1))

    where = " AND ".join(clauses)
    total = db.query_one(f"SELECT count(*) AS n FROM v_ticket t WHERE {where}", params)["n"]
    items = db.query_all(
        "SELECT ticket_number, ticket_type, short_description, state, priority, "
        "assignment_group, assigned_to, opened_at, "
        f"{collab.status_sql('t.ticket_number')} AS collaboration_status "
        f"FROM v_ticket t WHERE {where} "
        "ORDER BY opened_at DESC NULLS LAST, ticket_number LIMIT %s OFFSET %s",
        params + [limit, offset],
    )
    return {"total": total, "limit": limit, "offset": offset, "items": items}


def _find(number: str, user):
    visible_sql, visible_params = ticket_visibility(user)
    number = number.strip()
    row = db.query_one(
        f"SELECT ticket_number, ticket_type FROM v_ticket WHERE ticket_number = %s AND {visible_sql}",
        [number] + list(visible_params),
    )
    if row is None:  # be forgiving about lower-case input such as "inc0012345"
        row = db.query_one(
            "SELECT ticket_number, ticket_type FROM v_ticket "
            f"WHERE upper(ticket_number) = upper(%s) AND {visible_sql} LIMIT 1",
            [number] + list(visible_params),
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return row


# Columns that hold another ticket's number.
REFERENCE_FIELDS = (
    "parent_incident_ref", "caused_by_change_ref", "incident_ref",
    "problem_ref", "parent_ref", "request_ref",
)


def _hidden(number, user) -> bool:
    """True when `number` is a ticket this person may not see."""
    visible_sql, visible_params = ticket_visibility(user)
    row = db.query_one(
        f"SELECT 1 AS hidden FROM v_ticket WHERE ticket_number = %s AND NOT ({visible_sql})",
        [number] + list(visible_params),
    )
    return row is not None


@router.get("/{number}")
def ticket_detail(number: str, user=Depends(require_page("tickets"))):
    found = _find(number, user)
    ticket_number, ticket_type = found["ticket_number"], found["ticket_type"]

    fields = db.query_one(
        sql.SQL("SELECT * FROM {} WHERE number = %s").format(sql.Identifier(TYPE_TABLE[ticket_type])),
        (ticket_number,),
    )

    approvals = []
    if ticket_type == "change":
        approvals = db.query_all(
            "SELECT created_at, approval, state, assignment_group, short_description "
            "FROM change_approval WHERE change_number = %s ORDER BY created_at",
            (ticket_number,),
        )
    elif ticket_type == "request_item":
        approvals = db.query_all(
            "SELECT created_at, approval, state, assignment_group, short_description "
            "FROM request_item_approval WHERE request_item_number = %s ORDER BY created_at",
            (ticket_number,),
        )

    tasks = []
    if ticket_type == "request_item":
        tasks = db.query_all(
            "SELECT number, state, assignment_group, assigned_to, opened_at "
            "FROM request_task WHERE request_item_number = %s ORDER BY opened_at",
            (ticket_number,),
        )

    # A ticket this person can see may point at one they cannot (an incident caused by a P1, say).
    # Leave those pointers out, so the hidden ticket's number is not revealed.
    for column in REFERENCE_FIELDS:
        value = fields.get(column) if fields else None
        if value and _hidden(value, user):
            fields[column] = None

    links_out = db.query_all(
        "SELECT to_number AS ticket_number, link_type, target_found "
        "FROM v_ticket_link WHERE from_number = %s",
        (ticket_number,),
    )
    links_in = db.query_all(
        "SELECT from_number AS ticket_number, from_type AS ticket_type, link_type "
        "FROM v_ticket_link WHERE to_number = %s",
        (ticket_number,),
    )

    links_out = [link for link in links_out if not _hidden(link["ticket_number"], user)]
    links_in = [link for link in links_in if not _hidden(link["ticket_number"], user)]

    sla_figures = None
    if ticket_type == "incident":
        sla_figures = sla.for_incident(db.query_one, ticket_number, cache.cached("as_of", charts.as_of))
        if sla_figures:
            sla_figures.update(provisional=sla.PROVISIONAL, note=sla.describe()["note"])

    return {
        "ticket_number": ticket_number,
        "ticket_type": ticket_type,
        "type_label": TYPE_LABEL[ticket_type],
        "fields": fields,
        "sla": sla_figures,
        "approvals": approvals,
        "tasks": tasks,
        "links_to": links_out,
        "linked_from": links_in,
    }


@router.get("/{number}/timeline")
def ticket_timeline(number: str, user=Depends(require_page("tickets"))):
    found = _find(number, user)
    events = db.query_all(
        "SELECT event_at, event_type, detail FROM v_ticket_timeline "
        "WHERE ticket_number = %s ORDER BY event_at, event_type",
        (found["ticket_number"],),
    )
    return {"ticket_number": found["ticket_number"], "events": events}


MAX_TEXT = 4000  # cap on one saved value sent to the browser (descriptions and work notes can be long)


@router.get("/{number}/audit")
def ticket_audit_log(number: str, user=Depends(require_page("tickets"))):
    """How this ticket changed between data loads, oldest first. Same visibility rules as the ticket itself."""
    found = _find(number, user)
    ticket_number, ticket_type = found["ticket_number"], found["ticket_type"]

    rows = db.query_all(
        "SELECT a.id, a.kind, a.recorded_at, a.source, a.file_name, a.changes, a.snapshot, u.display_name AS loaded_by "
        "FROM ticket_audit a LEFT JOIN app_user u ON u.id = a.user_id "
        "WHERE a.ticket_number = %s ORDER BY a.id LIMIT 500",
        (ticket_number,),
    )

    hidden_cache: dict = {}

    def clean(column, value):
        """Hide the number of a ticket this person may not see; trim very long text."""
        if value is None or value == "":
            return None
        if column in REFERENCE_FIELDS and isinstance(value, str):
            if value not in hidden_cache:
                hidden_cache[value] = _hidden(value, user)
            if hidden_cache[value]:
                return None
        if isinstance(value, str) and len(value) > MAX_TEXT:
            return value[:MAX_TEXT] + "…"
        return value

    key_fields = ticket_audit.KEY_FIELDS[ticket_type]
    entries = []
    for row in rows:
        snap = row["snapshot"] or {}
        changes = []
        for column, pair in (row["changes"] or {}).items():
            if column in ticket_audit.QUIET_FIELDS:
                continue
            old, new = clean(column, pair[0]), clean(column, pair[1])
            if old != new:
                changes.append({"field": column, "old": old, "new": new})
        order = {name: i for i, name in enumerate(key_fields)}
        changes.sort(key=lambda c: (order.get(c["field"], 99), c["field"]))

        if row["kind"] == "first_seen":
            headline = "First loaded"
        else:
            names = [label for field, label in ticket_audit.HEADLINE_FIELDS if any(c["field"] == field for c in changes)]
            names = list(dict.fromkeys(names))
            if names:
                headline = " and ".join(names) if len(names) <= 2 else f"{names[0]} and {len(names) - 1} more"
            elif changes:
                headline = f"{len(changes)} field{'s' if len(changes) != 1 else ''} changed"
            else:
                headline = "Updated"
        entries.append({
            "id": row["id"],
            "kind": row["kind"],
            "headline": headline,
            "recorded_at": row["recorded_at"],
            "source": row["source"],
            "loaded_by": row["loaded_by"],
            "file_name": row["file_name"],
            "servicenow_updated_at": snap.get("updated_at"),
            "changes": changes,
            "state": [{"field": f, "value": clean(f, snap.get(f))} for f in key_fields],
        })
    return {"ticket_number": ticket_number, "entries": entries}


@router.get("/{number}/family")
def ticket_family(number: str, user=Depends(require_page("tickets"))):
    """The ticket's family tree (parents, children, brothers and sisters) with restricted tickets masked."""
    found = _find(number, user)
    result = ticket_graph.family(found["ticket_number"], found["ticket_type"], user)
    return {"ticket_number": found["ticket_number"], **result}


@router.get("/{number}/similar")
def ticket_similar(number: str, user=Depends(require_page("tickets"))):
    """Tickets with similar wording, outside the family tree, to help work out how to resolve this one."""
    found = _find(number, user)
    tree = ticket_graph.family(found["ticket_number"], found["ticket_type"], user)

    def numbers(node):
        out = [node["number"]] if node.get("number") else []
        for child in node["children"]:
            out += numbers(child)
        return out

    items = ticket_graph.similar(found["ticket_number"], found["ticket_type"], user, exclude=set(numbers(tree["tree"])))
    return {"ticket_number": found["ticket_number"], "items": items}
