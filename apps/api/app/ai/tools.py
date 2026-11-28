"""The tools the AI may call. This file is the AI's entire view of the database.

Rules that make this safe:
  * The AI never writes SQL. It picks a tool and fills in typed arguments; every argument is
    validated here and passed to the database as a query parameter (or checked against a fixed list).
  * Every query runs in a READ ONLY transaction, so no tool can change data even by mistake.
  * Every query goes through access.ticket_visibility(user), the same rule the Tickets page uses.
  * Results are capped (rows and size) so one answer cannot pull the whole database.
  * Free text and people fields are left out unless AI_SEND_TICKET_TEXT is turned on.

To add a tool: write a handler, add a Tool(...) to TOOLS, and describe it in one or two sentences.
"""
import json
from dataclasses import dataclass
from datetime import date
from typing import Callable

from .. import db
from ..access import ticket_visibility
from ..config import settings
from ..definitions import (
    CLOSED_CHANGE_STATES,
    OPEN_INCIDENT_STATES,
    OPEN_MEANS,
    OPEN_REQUEST_STATES,
)

MAX_ROWS = 25
MAX_RESULT_CHARS = 9000
TYPES = ["incident", "change", "request_item", "request_task"]
TYPE_LABEL = {"incident": "Incident", "change": "Change", "request_item": "Request item", "request_task": "Request task"}


class ToolError(Exception):
    """A problem the model can read and correct (bad argument, ticket not found...)."""


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    handler: Callable


# ---------------------------------------------------------------- helpers
def _run(sql, params=None):
    """Run one SELECT inside a read-only transaction and return all rows."""
    with db.ai_pool().connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")  # must be the first statement of the transaction
        return conn.execute(sql, params).fetchall()


def _one(sql, params=None):
    rows = _run(sql, params)
    return rows[0] if rows else None


def _enum(args, key, allowed, default=None):
    value = args.get(key, default)
    if value in (None, ""):
        return default
    if value not in allowed:
        raise ToolError(f"'{key}' must be one of: {', '.join(allowed)} (got {str(value)[:40]!r}).")
    return value


def _text(args, key, limit=100):
    value = args.get(key)
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ToolError(f"'{key}' must be text.")
    return value.strip()[:limit]


def _bool(args, key, default=False):
    value = args.get(key, default)
    if isinstance(value, bool):
        return value
    raise ToolError(f"'{key}' must be true or false.")


def _date(args, key):
    value = args.get(key)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ToolError(f"'{key}' must be a date like 2026-03-31.")


def _int(args, key, default, low, high):
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ToolError(f"'{key}' must be a whole number.")
    return max(low, min(high, value))


def _like(text):
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


OPEN_CLAUSE = (
    "((ticket_type = 'incident' AND state = ANY(%s)) "
    "OR (ticket_type = 'change' AND coalesce(state, '') <> ALL(%s)) "
    "OR (ticket_type = 'request_item' AND state = ANY(%s)) "
    "OR (ticket_type = 'request_task' AND coalesce(state, '') NOT ILIKE 'closed%%'))"
)
OPEN_PARAMS = [OPEN_INCIDENT_STATES, CLOSED_CHANGE_STATES, OPEN_REQUEST_STATES]
OPEN_DEFINITION = (
    f"incidents: {OPEN_MEANS['incidents']}; changes: {OPEN_MEANS['changes']}; "
    f"request items: {OPEN_MEANS['requests']}; request tasks: not closed."
)


def _filters(user, args):
    """Turn validated tool arguments into a WHERE clause (positional parameters)."""
    visible_sql, visible_params = ticket_visibility(user)
    clauses, params = [visible_sql], list(visible_params)

    ticket_type = _enum(args, "ticket_type", TYPES)
    if ticket_type:
        clauses.append("ticket_type = %s")
        params.append(ticket_type)
    priority = _text(args, "priority")
    if priority:
        clauses.append("priority = %s")
        params.append(priority)
    state = _text(args, "state")
    if state:
        clauses.append("state = %s")
        params.append(state)
    group = _text(args, "assignment_group")
    if group:
        clauses.append("assignment_group = %s")
        params.append(group)
    if _bool(args, "open_only"):
        clauses.append(OPEN_CLAUSE)
        params += OPEN_PARAMS
    text = _text(args, "text", 80)
    if text:
        clauses.append("(ticket_number ILIKE %s OR short_description ILIKE %s)")
        params += [_like(text), _like(text)]
    opened_from, opened_to = _date(args, "opened_from"), _date(args, "opened_to")
    if opened_from:
        clauses.append("opened_at >= %s")
        params.append(opened_from)
    if opened_to:
        clauses.append("opened_at < (%s::date + 1)")
        params.append(opened_to)
    return " AND ".join(clauses), params


def _shorten(value, limit=160):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "..."
    return value


# ---------------------------------------------------------------- handlers
def get_overview(user, args):
    row = _one(
        """
        SELECT
          (SELECT count(*) FROM incident)                                AS inc_total,
          (SELECT count(*) FROM incident WHERE state = ANY(%s))          AS inc_open,
          (SELECT count(*) FROM change_request)                          AS chg_total,
          (SELECT count(*) FROM change_request WHERE coalesce(state, '') <> ALL(%s)) AS chg_open,
          (SELECT count(*) FROM request_item)                            AS req_total,
          (SELECT count(*) FROM request_item WHERE state = ANY(%s))      AS req_open,
          (SELECT count(*) FROM request_task)                            AS task_total,
          (SELECT max(opened_at) FROM incident)                          AS inc_latest,
          (SELECT max(opened_at) FROM change_request)                    AS chg_latest,
          (SELECT max(opened_at) FROM request_item)                      AS req_latest
        """,
        OPEN_PARAMS,
    )
    return {
        "incidents": {"total": row["inc_total"], "open": row["inc_open"], "latest_opened": str(row["inc_latest"])},
        "changes": {"total": row["chg_total"], "open": row["chg_open"], "latest_opened": str(row["chg_latest"])},
        "request_items": {"total": row["req_total"], "open": row["req_open"], "latest_opened": str(row["req_latest"])},
        "request_tasks": {"total": row["task_total"]},
        "open_definition": OPEN_DEFINITION,
    }


GROUPS = {
    "priority": "priority",
    "state": "state",
    "assignment_group": "assignment_group",
    "ticket_type": "ticket_type",
    "opened_month": "to_char(opened_at, 'YYYY-MM')",
}


def count_tickets(user, args):
    group_by = _enum(args, "group_by", list(GROUPS) + ["none"], "none")
    where, params = _filters(user, args)
    if group_by == "none":
        row = _one(f"SELECT count(*) AS n FROM v_ticket WHERE {where}", params)
        return {"count": row["n"], "open_definition": OPEN_DEFINITION}
    expr = GROUPS[group_by]
    order = "1" if group_by == "opened_month" else "n DESC, 1"
    if group_by == "opened_month":
        where += " AND opened_at IS NOT NULL"  # tickets with no opened date cannot be placed in a month
    rows = _run(
        f"SELECT {expr} AS grp, count(*) AS n FROM v_ticket WHERE {where} GROUP BY 1 ORDER BY {order} LIMIT 40",
        params,
    )
    return {
        "group_by": group_by,
        "rows": [{"group": r["grp"] if r["grp"] is not None else "(none)", "count": r["n"]} for r in rows],
        "total": sum(r["n"] for r in rows),
        "note": "Priority exists only for incidents." if group_by == "priority" else None,
        "open_definition": OPEN_DEFINITION,
    }


SORTS = {
    "priority": "priority NULLS LAST, opened_at ASC NULLS LAST, ticket_number",
    "newest": "opened_at DESC NULLS LAST, ticket_number",
    "oldest": "opened_at ASC NULLS LAST, ticket_number",
    "recently_updated": "updated_at DESC NULLS LAST, ticket_number",
}


def search_tickets(user, args):
    where, params = _filters(user, args)
    sort = _enum(args, "sort", list(SORTS), "newest")
    limit = _int(args, "limit", 10, 1, MAX_ROWS)
    total = _one(f"SELECT count(*) AS n FROM v_ticket WHERE {where}", params)["n"]
    cols = "ticket_number, ticket_type, state, priority, assignment_group, opened_at, updated_at"
    if settings.ai_send_ticket_text:
        cols += ", short_description, assigned_to"
    rows = _run(f"SELECT {cols} FROM v_ticket WHERE {where} ORDER BY {SORTS[sort]} LIMIT %s", params + [limit])
    for r in rows:
        for k, v in list(r.items()):
            r[k] = _shorten(v) if isinstance(v, str) else (str(v) if v is not None and not isinstance(v, (int, float)) else v)
    return {
        "total_matching": total,
        "returned": len(rows),
        "rows": rows,
        "open_definition": OPEN_DEFINITION,
        "note": None if settings.ai_send_ticket_text else "Descriptions and assignee names are withheld by configuration.",
    }


def _find(user, number):
    number = (number or "").strip()
    if not number:
        raise ToolError("'number' is required, for example INC0012345.")
    visible_sql, visible_params = ticket_visibility(user)
    row = _one(
        "SELECT ticket_number, ticket_type, state, priority, assignment_group, opened_at, updated_at, closed_at, "
        "short_description, assigned_to FROM v_ticket "
        f"WHERE upper(ticket_number) = upper(%s) AND {visible_sql} LIMIT 1",
        [number[:30]] + list(visible_params),
    )
    if not row:
        raise ToolError(f"No ticket {number[:30]!r} was found.")
    return row


def get_ticket(user, args):
    row = _find(user, args.get("number"))
    out = {k: (str(v) if v is not None and not isinstance(v, (int, float)) else v) for k, v in row.items()}
    if settings.ai_send_ticket_text:
        out["short_description"] = _shorten(out.get("short_description"))
    else:
        out.pop("short_description", None)
        out.pop("assigned_to", None)
        out["note"] = "Description and assignee are withheld by configuration."
    out["type_label"] = TYPE_LABEL[row["ticket_type"]]
    n = row["ticket_number"]
    if row["ticket_type"] == "change":
        out["approvals_by_state"] = {
            r["state"] or "(none)": r["n"]
            for r in _run("SELECT state, count(*) AS n FROM change_approval WHERE change_number = %s GROUP BY state", [n])
        }
    elif row["ticket_type"] == "request_item":
        out["approvals_by_state"] = {
            r["state"] or "(none)": r["n"]
            for r in _run("SELECT state, count(*) AS n FROM request_item_approval WHERE request_item_number = %s GROUP BY state", [n])
        }
        out["tasks"] = _one("SELECT count(*) AS n FROM request_task WHERE request_item_number = %s", [n])["n"]
    return out


def get_ticket_history(user, args):
    row = _find(user, args.get("number"))
    events = _run(
        "SELECT event_at, event_type, detail FROM v_ticket_timeline WHERE ticket_number = %s "
        "ORDER BY event_at, event_type LIMIT 60",
        [row["ticket_number"]],
    )
    return {
        "ticket_number": row["ticket_number"],
        "rows": [{"at": str(e["event_at"]), "event": e["event_type"], "detail": _shorten(e["detail"], 120)} for e in events],
        "note": "History is built from the opened, updated, resolved and closed dates and approval records. "
                "Field-by-field changes (for example reassignments) are not available yet.",
    }


def list_values(user, args):
    field = _enum(args, "field", ["priority", "state", "assignment_group"])
    if not field:
        raise ToolError("'field' is required.")
    ticket_type = _enum(args, "ticket_type", TYPES)
    where = "TRUE" if not ticket_type else "ticket_type = %s"
    params = [] if not ticket_type else [ticket_type]
    rows = _run(
        f"SELECT {field} AS v, count(*) AS n FROM v_ticket WHERE {where} AND {field} IS NOT NULL "
        "GROUP BY 1 ORDER BY n DESC, 1 LIMIT 50",
        params,
    )
    return {"field": field, "values": [{"value": r["v"], "count": r["n"]} for r in rows]}

SIMILAR_MIN_SCORE = 0.15   # title similarity (0 to 1) below which a past incident is not called similar


def find_similar_tickets(user, args):
    """Past resolved incidents that look like a given incident or description, and how they were closed.

    "Similar" here means the same category and similar words in the short description (PostgreSQL pg_trgm).
    It does not understand meaning, so two differently worded tickets about one problem can be missed.
    """
    number = _text(args, "number", 30)
    text = _text(args, "text", 120)
    if bool(number) == bool(text):
        raise ToolError("Give exactly one of 'number' (an incident, e.g. INC0012345) or 'text' (a description).")
    limit = _int(args, "limit", 5, 1, 10)
    same_category = _bool(args, "same_category", True)
    visible_sql, visible_params = ticket_visibility(user)

    source = None
    if number:
        source = _one(
            "SELECT number, short_description, category, subcategory, state FROM incident "
            f"WHERE upper(number) = upper(%s) AND number IN (SELECT ticket_number FROM v_ticket WHERE {visible_sql})",
            [number] + list(visible_params),
        )
        if not source:
            raise ToolError(f"No incident {number!r} was found. Only incidents have close notes to learn from.")
        query_text, category, subcategory = source["short_description"] or "", source["category"], source["subcategory"]
    else:
        query_text, category, subcategory = text, _text(args, "category"), None

    clauses = [
        "i.resolved_at IS NOT NULL",
        f"i.number IN (SELECT ticket_number FROM v_ticket WHERE {visible_sql})",
    ]
    params = list(visible_params)
    if source:
        clauses.append("i.number <> %s")
        params.append(source["number"])
    if category and (same_category or not source):
        clauses.append("i.category = %s")
        params.append(category)
    where = " AND ".join(clauses)

    rows = _run(
        f"""
        SELECT * FROM (
          SELECT i.number, i.short_description, i.category, i.subcategory, i.priority, i.assignment_group,
                 i.close_code, i.cause_code, i.close_notes, i.opened_at, i.resolved_at,
                 similarity(coalesce(i.short_description, ''), %s) AS score
          FROM incident i WHERE {where}
        ) m
        WHERE score >= %s
        ORDER BY (subcategory IS NOT DISTINCT FROM %s) DESC, score DESC, resolved_at DESC
        LIMIT 40
        """,
        [query_text] + params + [SIMILAR_MIN_SCORE, subcategory],
    )

    counts = {}
    for r in rows:
        counts[r["close_code"] or "(none)"] = counts.get(r["close_code"] or "(none)", 0) + 1
    out_rows = []
    for r in rows[:limit]:
        hours = None
        if r["opened_at"] and r["resolved_at"]:
            hours = round((r["resolved_at"] - r["opened_at"]).total_seconds() / 3600, 1)
        item = {
            "ticket_number": r["number"], "category": r["category"], "subcategory": r["subcategory"],
            "priority": r["priority"], "assignment_group": r["assignment_group"],
            "close_code": r["close_code"], "cause_code": r["cause_code"],
            "hours_to_resolve": hours, "similarity": round(float(r["score"]), 2),
        }
        if settings.ai_send_ticket_text:
            item["short_description"] = _shorten(r["short_description"])
            item["close_notes"] = _shorten(r["close_notes"], 300)
        out_rows.append(item)

    result = {
        "compared_with": ({"number": source["number"], "category": category, "subcategory": subcategory}
                          if source else {"text": query_text, "category": category}),
        "matches_found": len(rows),
        "returned": len(out_rows),
        "close_codes_among_matches": counts,
        "rows": out_rows,
        "how_matched": "Resolved incidents in the same category, ranked by wording similarity of the short "
                       "description. This is keyword-style matching, not an understanding of meaning.",
    }
    if not settings.ai_send_ticket_text:
        result["note"] = "Descriptions and close notes are withheld by configuration; only close codes, cause codes and timings are available."
    if not rows:
        result["note"] = (result.get("note", "") + " No similar resolved incidents were found.").strip()
    return result


# ---------------------------------------------------------------- tool list (what the AI sees)
_FILTER_PROPS = {
    "ticket_type": {"type": "string", "enum": TYPES, "description": "Limit to one ticket type."},
    "priority": {"type": "string", "description": "Exact priority label, e.g. 'P1 - Critical'. Incidents only."},
    "state": {"type": "string", "description": "Exact status label."},
    "assignment_group": {"type": "string", "description": "Exact team name."},
    "open_only": {"type": "boolean", "description": "Only tickets that are still open."},
    "opened_from": {"type": "string", "description": "Earliest opened date, YYYY-MM-DD."},
    "opened_to": {"type": "string", "description": "Latest opened date, YYYY-MM-DD."},
}

TOOLS = [
    Tool(
        "get_overview",
        "Totals and open counts for incidents, changes, request items and request tasks, the date of the newest "
        "ticket of each kind, and what 'open' means.",
        {"type": "object", "properties": {}},
        get_overview,
    ),
    Tool(
        "count_tickets",
        "Count tickets, optionally grouped (by priority, state, assignment_group, ticket_type or opened_month). "
        "Use for 'how many' questions and breakdowns.",
        {"type": "object", "properties": {
            **_FILTER_PROPS,
            "group_by": {"type": "string", "enum": list(GROUPS) + ["none"], "description": "How to split the count."},
        }},
        count_tickets,
    ),
    Tool(
        "search_tickets",
        "List tickets that match filters. Use sort='priority' with open_only=true and ticket_type='incident' "
        "for the highest-priority open tickets (P1 first, oldest first). Max 25 rows.",
        {"type": "object", "properties": {
            **_FILTER_PROPS,
            "text": {"type": "string", "description": "Words to look for in the ticket number or short description."},
            "sort": {"type": "string", "enum": list(SORTS), "description": "Default newest."},
            "limit": {"type": "integer", "description": "Rows to return, 1 to 25. Default 10."},
        }},
        search_tickets,
    ),
    Tool(
        "get_ticket",
        "Details of one ticket by number (for example INC0012345): type, status, priority, group, dates, "
        "approval and task counts.",
        {"type": "object", "properties": {"number": {"type": "string"}}, "required": ["number"]},
        get_ticket,
    ),
    Tool(
        "get_ticket_history",
        "The timeline of one ticket: opened, updated, resolved, closed and approval events with dates.",
        {"type": "object", "properties": {"number": {"type": "string"}}, "required": ["number"]},
        get_ticket_history,
    ),
    Tool(
        "list_values",
        "The exact priority, state or assignment_group values that exist (with counts). Use before filtering on a "
        "value you are unsure how to spell.",
        {"type": "object", "properties": {
            "field": {"type": "string", "enum": ["priority", "state", "assignment_group"]},
            "ticket_type": {"type": "string", "enum": TYPES},
        }, "required": ["field"]},
        list_values,
    ),
    Tool(
        "find_similar_tickets",
        "Find past resolved incidents similar to one incident (number) or to a described problem (text), "
        "in the same category with similar wording, and how they were closed (close code, cause, hours to "
        "resolve; close notes when available). Use for 'how were tickets like INC... solved before?'. "
        "Wording-based matching only.",
        {"type": "object", "properties": {
            "number": {"type": "string", "description": "An incident number, e.g. INC0012345."},
            "text": {"type": "string", "description": "A problem description, e.g. 'VPN will not connect'. Use instead of number."},
            "category": {"type": "string", "description": "Exact category to search in when using text."},
            "same_category": {"type": "boolean", "description": "With number: only same category (default true)."},
            "limit": {"type": "integer", "description": "Matches to return, 1 to 10. Default 5."},
        }},
        find_similar_tickets,
    ),
]
BY_NAME = {t.name: t for t in TOOLS}


def run_tool(user, name, arguments) -> tuple[str, bool, str]:
    """Execute a tool call. Returns (json_text, is_error, short_summary_for_the_UI)."""
    tool = BY_NAME.get(name)
    if tool is None:
        return json.dumps({"error": f"Unknown tool {name!r}."}), True, "unknown tool"
    if not isinstance(arguments, dict):
        return json.dumps({"error": "Arguments must be an object."}), True, "bad arguments"
    try:
        result = tool.handler(user, arguments)
    except ToolError as exc:
        return json.dumps({"error": str(exc)}), True, f"rejected: {exc}"
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger("ai.tools").exception("tool %s failed", name)
        return json.dumps({"error": "The lookup failed. Try a simpler question."}), True, "lookup failed"

    text = json.dumps(result, default=str)
    # Keep one result from flooding the model: drop rows until it fits.
    while len(text) > MAX_RESULT_CHARS and isinstance(result.get("rows"), list) and len(result["rows"]) > 1:
        result["rows"] = result["rows"][: max(1, len(result["rows"]) // 2)]
        result["truncated"] = True
        text = json.dumps(result, default=str)
    if "rows" in result:
        summary = f"{len(result['rows'])} rows" + (f" of {result['total_matching']}" if "total_matching" in result else "")
    elif "count" in result:
        summary = f"count {result['count']}"
    else:
        summary = "ok"
    return text, False, summary
