"""Project collaboration around a ticket: this app's OWN status and work notes.

Two different things are called "status", and they are never mixed:

  * ServiceNow status  - the `state` column of the imported ticket tables. Read-only here. It comes from the
                         export and only a new import changes it.
  * Collaboration status - how far the project team's own work on the ticket is, stored in `ticket_collab`
                         below. People set it in this app. It says nothing about the ticket's ServiceNow lifecycle:
                         "Complete" means the team's work here is complete, not that the ticket is resolved.

Nothing in this file writes to a ServiceNow-derived table, and nothing is sent to ServiceNow.
The tables point at a ticket by its number only (no copy of the ticket, and deliberately no foreign key: a
full reload empties and refills the ticket tables, and the team's notes must survive that).
Tables are created at API start-up, so no database reset is needed.
"""
from . import db

# id -> (label, what it means). The first one is what a ticket has until somebody sets something else.
STATUSES = {
    "not_started": ("Not started", "The team has not begun its own work on this ticket."),
    "in_progress": ("In progress", "The team is actively working on it."),
    "blocked": ("Blocked", "The team's work is stuck and needs something from someone."),
    "complete": ("Complete", "The team's own work is finished. The ServiceNow ticket may still be open."),
}
DEFAULT = "not_started"
MAX_NOTE = 2000
MAX_NOTES_SHOWN = 200

DDL = """
CREATE TABLE IF NOT EXISTS ticket_collab (
    ticket_number  text PRIMARY KEY,
    status         text NOT NULL,
    updated_by     bigint REFERENCES app_user (id) ON DELETE SET NULL,
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ticket_collab_status_idx ON ticket_collab (status);
CREATE TABLE IF NOT EXISTS ticket_note (
    id             bigserial PRIMARY KEY,
    ticket_number  text NOT NULL,
    author_id      bigint REFERENCES app_user (id) ON DELETE SET NULL,
    author_name    text NOT NULL,          -- kept as written, so a note still has a name if the account is removed
    body           text NOT NULL DEFAULT '',
    status_to      text,                   -- set when this entry records a collaboration status change
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ticket_note_ticket_idx ON ticket_note (ticket_number, created_at);
-- Added later (the table may already exist, so these are separate statements):
ALTER TABLE ticket_note ADD COLUMN IF NOT EXISTS edited_at timestamptz;
ALTER TABLE ticket_note ADD COLUMN IF NOT EXISTS edited_by bigint REFERENCES app_user (id) ON DELETE SET NULL;
"""



def ensure_tables():
    db.execute(DDL)


def label(status: str) -> str:
    return STATUSES.get(status, STATUSES[DEFAULT])[0]


def options() -> list:
    return [{"id": k, "label": v[0], "meaning": v[1]} for k, v in STATUSES.items()]


def may_change(user: dict, author_id) -> bool:
    """Who may edit or delete a note: the person who wrote it, or an admin. Nobody else."""
    return user["role"] == "admin" or (author_id is not None and author_id == user["id"])


def get(ticket_number: str, user: dict) -> dict:
    """The collaboration status and notes of one ticket (newest note first), as `user` may see and change them."""
    row = db.query_one(
        "SELECT c.status, c.updated_at, u.display_name AS updated_by "
        "FROM ticket_collab c LEFT JOIN app_user u ON u.id = c.updated_by WHERE c.ticket_number = %s",
        (ticket_number,),
    )
    notes = db.query_all(
        "SELECT n.id, n.author_id, n.author_name, n.body, n.status_to, n.created_at, n.edited_at, e.display_name AS edited_by "
        "FROM ticket_note n LEFT JOIN app_user e ON e.id = n.edited_by "
        "WHERE n.ticket_number = %s ORDER BY n.created_at DESC, n.id DESC LIMIT %s",
        (ticket_number, MAX_NOTES_SHOWN),
    )
    for note in notes:
        note["status_to_label"] = label(note["status_to"]) if note["status_to"] else None
        # These flags only decide which buttons the page shows. The routes check the permission again themselves.
        # Any entry can be deleted by its author or an admin; only an entry with text has something to edit.
        allowed = may_change(user, note.pop("author_id"))
        note["can_delete"] = allowed
        note["can_edit"] = allowed and bool(note["body"])
        if note["edited_by"] == note["author_name"]:
            note["edited_by"] = None   # "edited" is enough when the author edited their own note
    status = row["status"] if row else DEFAULT
    return {
        "status": status,
        "status_label": label(status),
        "updated_by": row["updated_by"] if row else None,
        "updated_at": row["updated_at"] if row else None,
        "notes": notes,
        "options": options(),
        "max_note": MAX_NOTE,
    }


def save(ticket_number: str, user: dict, status: str | None, note: str) -> dict:
    """Set the collaboration status and/or add a work note, in one step. Returns what changed."""
    changed = False
    with db.pool.connection() as conn:
        current = conn.execute("SELECT status FROM ticket_collab WHERE ticket_number = %s", (ticket_number,)).fetchone()
        before = current["status"] if current else DEFAULT
        if status is not None and status != before:
            conn.execute(
                "INSERT INTO ticket_collab (ticket_number, status, updated_by) VALUES (%s, %s, %s) "
                "ON CONFLICT (ticket_number) DO UPDATE SET status = EXCLUDED.status, "
                "updated_by = EXCLUDED.updated_by, updated_at = now()",
                (ticket_number, status, user["id"]),
            )
            changed = True
        if changed or note:
            conn.execute(
                "INSERT INTO ticket_note (ticket_number, author_id, author_name, body, status_to) VALUES (%s, %s, %s, %s, %s)",
                (ticket_number, user["id"], user["display_name"], note, status if changed else None),
            )
    return {"status_changed": changed, "note_added": bool(note)}


def find_note(ticket_number: str, note_id: int):
    """The note, only if it belongs to this ticket (so a note id from another ticket finds nothing)."""
    return db.query_one(
        "SELECT id, author_id, body, status_to FROM ticket_note WHERE id = %s AND ticket_number = %s",
        (note_id, ticket_number),
    )


def edit_note(ticket_number: str, note_id: int, user: dict, text: str) -> bool:
    """Replace a note's text. The author, the ticket and the original time stay as they were; the edit is stamped.
    The permission is part of the statement itself: it changes nothing unless this user wrote the note or is an admin."""
    with db.pool.connection() as conn:
        return conn.execute(
            "UPDATE ticket_note SET body = %s, edited_at = now(), edited_by = %s "
            "WHERE id = %s AND ticket_number = %s AND body <> '' AND (author_id = %s OR %s)",
            (text, user["id"], note_id, ticket_number, user["id"], user["role"] == "admin"),
        ).rowcount == 1


def delete_note(ticket_number: str, note_id: int, user: dict) -> bool:
    """Remove an entry from the thread for good: a note, a note that came with a status change, or a bare
    "status changed" line. Only the entry goes. The ticket's collaboration status (ticket_collab) is not touched,
    and neither is anything from ServiceNow. Same built-in permission as edit_note."""
    with db.pool.connection() as conn:
        return conn.execute(
            "DELETE FROM ticket_note WHERE id = %s AND ticket_number = %s AND (author_id = %s OR %s)",
            (note_id, ticket_number, user["id"], user["role"] == "admin"),
        ).rowcount == 1


# SQL pieces for lists and reports. `number_column` is the outer query's ticket-number column and MUST carry its
# table name or alias ("t.ticket_number"): a bare "ticket_number" would be read as this table's own column.
def status_sql(number_column: str) -> str:
    """The collaboration status label of the outer row's ticket (the default when nobody has set one)."""
    cases = " ".join(f"WHEN '{k}' THEN '{v[0]}'" for k, v in STATUSES.items())
    return (f"(SELECT CASE coalesce(max(c.status), '{DEFAULT}') {cases} END "
            f"FROM ticket_collab c WHERE c.ticket_number = {number_column})")


def filter_sql(number_column: str, status: str) -> str:
    """True when the outer row's ticket has this collaboration status. Takes one parameter: the status id.
    Written as a list lookup, so the small collaboration table is read once, not once per ticket."""
    if status == DEFAULT:  # no row at all also means "not started"
        return f"{number_column} NOT IN (SELECT c.ticket_number FROM ticket_collab c WHERE c.status <> %s)"
    return f"{number_column} IN (SELECT c.ticket_number FROM ticket_collab c WHERE c.status = %s)"
