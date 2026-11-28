"""Ticket family tree and "similar tickets".

Family tree
  Every link between tickets is turned into a parent -> child edge:
    incident  --(parent incident)-->        child incident
    request item --(request)-->             its tasks
    incident  --(change raised for it)-->   change
    change    --(caused the incident)-->    incident
  To draw a ticket's family we climb to the top of its ancestry (the "root"), then draw everything below the root,
  so brothers, sisters and cousins appear too. The ticket you are viewing is marked.

  Permissions (see access.py): a ticket the person may not see becomes a "restricted" node. It shows only that it
  exists, its type and its priority. No number, status or title, and it cannot be opened. We never expand
  a restricted node's other relatives; below a restricted ancestor only the path down to the viewed ticket is drawn.

Similar tickets
  Keyword match on the short description and description using PostgreSQL full-text search (built in, no extra
  software). Words are stemmed, and rare words count for more than common ones ("vpn" says more than "user").
  Similar tickets are never part of the tree, and tickets the person may not see are never listed.
"""
import math
import re
import time

from . import db
from .access import ticket_visibility

TYPE_TABLE = {"incident": "incident", "change": "change_request", "request_item": "request_item", "request_task": "request_task"}
TYPE_LABEL = {"incident": "Incident", "change": "Change", "request_item": "Request item", "request_task": "Request task"}
RELATION_LABEL = {
    "child_incident": "Child incident",
    "task": "Task of this request item",
    "change_for_incident": "Change for this incident",
    "caused_by_change": "Caused by this change",
}

MAX_DEPTH = 12
MAX_NODES = 120
MAX_CLIMB = 10


def _parents(number, ticket_type):
    """The tickets this one hangs under, best first: [(parent_number, relation)]."""
    row = db.query_one(f"SELECT * FROM {TYPE_TABLE[ticket_type]} WHERE number = %s", (number,)) or {}
    out = []
    if ticket_type == "incident":
        if row.get("parent_incident_ref"):
            out.append((row["parent_incident_ref"], "child_incident"))
        if row.get("caused_by_change_ref"):
            out.append((row["caused_by_change_ref"], "caused_by_change"))
    elif ticket_type == "request_task":
        if row.get("request_item_number"):
            out.append((row["request_item_number"], "task"))
    elif ticket_type == "change":
        if row.get("incident_ref"):
            out.append((row["incident_ref"], "change_for_incident"))
    return out


def _type_of(number):
    row = db.query_one("SELECT ticket_type FROM v_ticket WHERE ticket_number = %s", (number,))
    return row["ticket_type"] if row else None


def _children(numbers):
    """{parent_number: [(child_number, child_type, relation)]} for a batch of parents."""
    if not numbers:
        return {}
    rows = db.query_all(
        "SELECT parent, child, child_type, relation FROM ("
        " SELECT parent_incident_ref AS parent, number AS child, 'incident' AS child_type, 'child_incident' AS relation"
        "   FROM incident WHERE parent_incident_ref = ANY(%(n)s)"
        " UNION ALL SELECT request_item_number, number, 'request_task', 'task'"
        "   FROM request_task WHERE request_item_number = ANY(%(n)s)"
        " UNION ALL SELECT incident_ref, number, 'change', 'change_for_incident'"
        "   FROM change_request WHERE incident_ref = ANY(%(n)s)"
        " UNION ALL SELECT caused_by_change_ref, number, 'incident', 'caused_by_change'"
        "   FROM incident WHERE caused_by_change_ref = ANY(%(n)s)"
        ") e ORDER BY child",
        {"n": list(numbers)},
    )
    out = {}
    for r in rows:
        out.setdefault(r["parent"], []).append((r["child"], r["child_type"], r["relation"]))
    return out


def _lookup(numbers, user):
    """{number: row} for visible tickets, {number: row} for existing-but-restricted ones."""
    if not numbers:
        return {}, {}
    visible_sql, visible_params = ticket_visibility(user)
    nums = list(numbers)
    seen = db.query_all(
        "SELECT ticket_number, ticket_type, short_description, state, priority, "
        f"({visible_sql}) AS allowed FROM v_ticket WHERE ticket_number = ANY(%s)",
        list(visible_params) + [nums],
    )
    visible = {r["ticket_number"]: r for r in seen if r["allowed"]}
    restricted = {r["ticket_number"]: r for r in seen if not r["allowed"]}
    return visible, restricted


def family(number, ticket_type, user):
    # 1. Climb to the root, remembering the path.
    path = [(number, None)]  # (ticket, relation to its child on the path... filled below)
    seen = {number}
    current, current_type = number, ticket_type
    for _ in range(MAX_CLIMB):
        parents = [(p, rel) for p, rel in _parents(current, current_type) if p not in seen]
        if not parents:
            break
        parent, _rel = parents[0]
        ptype = _type_of(parent)
        path.append((parent, None))
        seen.add(parent)
        if parent in _lookup({parent}, user)[1]:  # restricted: stop here, do not look at what it hangs under
            break
        if ptype is None:  # points at a ticket that is not in the export
            break
        current, current_type = parent, ptype
    path_numbers = [n for n, _ in path]
    root = path_numbers[-1]
    on_path = set(path_numbers)

    # 2. Walk down from the root, one level at a time.
    nodes = {}      # number -> node dict
    order = {}      # number -> [child numbers]
    visited = {root}
    frontier = [(root, None)]
    relations = {root: None}
    truncated = False
    all_numbers = {root}
    visible_cache, restricted_cache = _lookup({root}, user)

    def is_hidden(n):
        return n in restricted_cache

    for depth in range(MAX_DEPTH):
        expand = [n for n, _ in frontier if not is_hidden(n) or n in on_path]
        kids = _children(expand)
        next_frontier = []
        new_numbers = set()
        for parent in expand:
            picked = []
            for child, _ctype, relation in kids.get(parent, []):
                if child in visited:
                    continue
                if is_hidden(parent) and child not in on_path:
                    continue  # do not reveal the other relatives of a restricted ticket
                if len(visited) >= MAX_NODES and child not in on_path:
                    truncated = True
                    continue
                visited.add(child)
                relations[child] = relation
                picked.append(child)
                new_numbers.add(child)
                next_frontier.append((child, relation))
            order[parent] = picked
        v, r = _lookup(new_numbers, user)
        visible_cache.update(v)
        restricted_cache.update(r)
        all_numbers |= new_numbers
        frontier = next_frontier
        if not frontier:
            break
    else:
        if frontier:
            truncated = True

    # The viewed ticket must always appear, even if a limit cut the walk short.
    def build(n):
        rel = relations.get(n)
        base = {"relation": rel, "relation_label": RELATION_LABEL.get(rel) if rel else None}
        if n in visible_cache:
            v = visible_cache[n]
            node = {**base, "kind": "ticket", "number": n, "type": v["ticket_type"], "type_label": TYPE_LABEL[v["ticket_type"]],
                    "state": v["state"], "short_description": v["short_description"], "priority": v["priority"],
                    "focal": n == number}
        elif n in restricted_cache:
            v = restricted_cache[n]
            node = {**base, "kind": "restricted", "type": v["ticket_type"], "type_label": TYPE_LABEL[v["ticket_type"]],
                    "priority": v["priority"], "focal": False}
        else:
            node = {**base, "kind": "missing", "number": n, "focal": False}
        node["children"] = [build(c) for c in order.get(n, [])]
        return node

    # Ticket numbers outside the export have no row; make sure they are not mistaken for restricted ones.
    tree = build(root)
    count = len(visited)
    return {"tree": tree, "count": count, "truncated": truncated}


# ---------------------------------------------------------------------------
# Similar tickets
# ---------------------------------------------------------------------------

DOC_SQL = (
    "SELECT number AS ticket_number, 'incident' AS ticket_type, {vec} AS vec, close_notes AS resolution FROM incident "
    "UNION ALL SELECT number, 'change', {vec}, NULL FROM change_request "
    "UNION ALL SELECT number, 'request_item', {vec}, NULL FROM request_item "
    "UNION ALL SELECT number, 'request_task', {vec}, NULL FROM request_task"
).format(vec="to_tsvector('english', coalesce(short_description, '') || ' ' || coalesce(description, ''))")

_df_cache = {"at": 0.0, "n": 1, "df": {}}
_WORD = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,30}$")


def _document_frequencies():
    """How many tickets contain each word. Cached for five minutes (it only changes when data is loaded)."""
    if time.time() - _df_cache["at"] < 300 and _df_cache["df"]:
        return _df_cache["n"], _df_cache["df"]
    rows = db.query_all(f"SELECT word, ndoc FROM ts_stat($q$SELECT vec FROM ({DOC_SQL}) d$q$)")
    n = db.query_one(f"SELECT count(*) AS n FROM ({DOC_SQL}) d")["n"]
    _df_cache.update(at=time.time(), n=max(n, 1), df={r["word"]: r["ndoc"] for r in rows})
    return _df_cache["n"], _df_cache["df"]


def invalidate():
    _df_cache["at"] = 0.0


def similar(number, ticket_type, user, exclude=(), limit=8):
    me = db.query_one(
        "SELECT tsvector_to_array(to_tsvector('english', coalesce(short_description, '') || ' ' || coalesce(description, ''))) AS words, "
        "       coalesce(short_description, '') || ' ' || coalesce(description, '') AS text "
        f"FROM {TYPE_TABLE[ticket_type]} WHERE number = %s",
        (number,),
    )
    words = [w for w in (me["words"] if me else []) if _WORD.match(w)]
    n_docs, df = _document_frequencies()
    idf = {w: math.log((n_docs + 1) / (df.get(w, 0) + 1)) for w in words}
    # Words found in a quarter of all tickets say nothing about this one.
    words = [w for w in words if df.get(w, 0) <= max(3, n_docs * 0.25)]
    if len(words) < 1:
        return []
    query = " | ".join("'" + w.replace("\\", "\\\\").replace("'", "''") + "'" for w in words)

    visible_sql, visible_params = ticket_visibility(user)
    rows = db.query_all(
        "SELECT d.ticket_number, d.ticket_type, v.short_description, v.state, v.priority, d.resolution, "
        "       tsvector_to_array(d.vec) AS words "
        f"FROM ({DOC_SQL}) d JOIN v_ticket v ON v.ticket_number = d.ticket_number "
        "WHERE d.vec @@ to_tsquery('simple', %s) AND d.ticket_number <> %s AND " + visible_sql + " "
        "ORDER BY ts_rank(d.vec, to_tsquery('simple', %s)) DESC LIMIT 300",
        [query, number] + list(visible_params) + [query],
    )
    mine = set(words)
    # Show the words as written in this ticket ("configuring"), not their stems ("configur").
    written = {}
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.-]*", (me["text"] if me else "")):
        low = token.lower()
        for w in mine:
            if w not in written and low.startswith(w):
                written[w] = low
    my_weight = sum(idf[w] for w in words) or 1.0
    scored = []
    for r in rows:
        if r["ticket_number"] in exclude:
            continue
        theirs = r["words"]
        shared = [w for w in theirs if w in mine]
        if len(shared) < 2 and not any(idf[w] > 3.5 for w in shared):
            continue
        their_weight = sum(math.log((n_docs + 1) / (df.get(w, 0) + 1)) for w in theirs) or 1.0
        score = sum(idf[w] for w in shared) / math.sqrt(my_weight * their_weight)
        scored.append((score, shared, r))
    scored.sort(key=lambda t: -t[0])
    out = []
    for score, shared, r in scored[:limit]:
        shared.sort(key=lambda w: -idf[w])
        resolution = (r["resolution"] or "").strip()
        out.append({
            "ticket_number": r["ticket_number"],
            "ticket_type": r["ticket_type"],
            "type_label": TYPE_LABEL[r["ticket_type"]],
            "short_description": r["short_description"],
            "state": r["state"],
            "priority": r["priority"],
            "shared_words": [written.get(w, w) for w in shared[:6]],
            "resolution": (resolution[:240] + "…") if len(resolution) > 240 else (resolution or None),
            "score": round(score, 2),
        })
    return out
