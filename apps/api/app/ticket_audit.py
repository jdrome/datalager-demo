"""Ticket audit log: a record of how each ticket changed from one data load to the next.

How it works
  * A database trigger on the four ticket tables compares every row that is inserted or updated with the
    last version it saved for that ticket. A new ticket gets a "first_seen" entry holding the whole row.
    A ticket that differs gets a "changed" entry listing each field as [old, new], plus the whole row
    as it is after the change. Identical rows are ignored.
  * Because it is a trigger, it works the same for the admin Import page and for the command-line loader.
  * The Import page tells the trigger who loaded the data and which file (via transaction settings).

What it cannot know: the exports are snapshots, so the time recorded is when the data was LOADED, not when
the change happened in ServiceNow, and the export does not say who changed it. ServiceNow's own
"updated" date is kept in the saved row so the screen can show it next to each entry. See docs/AUDIT_LOG.md.

The table and trigger are created at API start-up (like the AI and avatar tables), so no database reset is needed.
"""
import logging

from . import db

log = logging.getLogger("ticket_audit")

# ticket table -> ticket type used by the rest of the app
TABLE_TYPE = {
    "incident": "incident",
    "change_request": "change",
    "request_item": "request_item",
    "request_task": "request_task",
}

DDL = """
CREATE TABLE IF NOT EXISTS ticket_audit (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticket_number text        NOT NULL,
    ticket_type   text        NOT NULL,
    kind          text        NOT NULL CHECK (kind IN ('first_seen', 'changed')),
    recorded_at   timestamptz NOT NULL DEFAULT now(),
    source        text        NOT NULL DEFAULT 'load',
    user_id       bigint REFERENCES app_user (id) ON DELETE SET NULL,
    file_name     text,
    changes       jsonb,      -- {"column": [old, new], ...}; null for first_seen
    snapshot      jsonb       NOT NULL   -- the whole row as it is after this entry
);
CREATE INDEX IF NOT EXISTS ticket_audit_ticket_idx ON ticket_audit (ticket_number, id);

CREATE OR REPLACE FUNCTION ticket_audit_capture() RETURNS trigger AS $fn$
DECLARE
    fresh   jsonb := to_jsonb(NEW);
    prev    jsonb;
    diff    jsonb;
    ctx_user text := nullif(current_setting('app.audit_user', true), '');
BEGIN
    SELECT snapshot INTO prev FROM ticket_audit
     WHERE ticket_number = NEW.number ORDER BY id DESC LIMIT 1;

    IF prev IS NULL THEN
        INSERT INTO ticket_audit (ticket_number, ticket_type, kind, source, user_id, file_name, snapshot)
        VALUES (NEW.number, TG_ARGV[0], 'first_seen',
                coalesce(nullif(current_setting('app.audit_source', true), ''), 'load'),
                ctx_user::bigint, nullif(current_setting('app.audit_file', true), ''), fresh);
        RETURN NULL;
    END IF;

    SELECT jsonb_object_agg(k, jsonb_build_array(coalesce(prev -> k, 'null'::jsonb), coalesce(fresh -> k, 'null'::jsonb)))
      INTO diff
      FROM (SELECT key AS k FROM jsonb_each(fresh) UNION SELECT key FROM jsonb_each(prev)) AS keys
     WHERE coalesce(prev -> k, 'null'::jsonb) IS DISTINCT FROM coalesce(fresh -> k, 'null'::jsonb);

    IF diff IS NOT NULL THEN
        INSERT INTO ticket_audit (ticket_number, ticket_type, kind, source, user_id, file_name, changes, snapshot)
        VALUES (NEW.number, TG_ARGV[0], 'changed',
                coalesce(nullif(current_setting('app.audit_source', true), ''), 'load'),
                ctx_user::bigint, nullif(current_setting('app.audit_file', true), ''), diff, fresh);
    END IF;
    RETURN NULL;
END
$fn$ LANGUAGE plpgsql;
"""


def ensure_tables():
    """Create the table and triggers, then give tickets that already exist a starting entry."""
    with db.pool.connection() as conn:
        conn.execute(DDL)
        for table, ticket_type in TABLE_TYPE.items():
            conn.execute(f"DROP TRIGGER IF EXISTS ticket_audit_trg ON {table}")
            conn.execute(
                f"CREATE TRIGGER ticket_audit_trg AFTER INSERT OR UPDATE ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION ticket_audit_capture('{ticket_type}')"
            )
            # Tickets loaded before the audit log existed: record how they look today, once.
            conn.execute(
                "INSERT INTO ticket_audit (ticket_number, ticket_type, kind, source, snapshot) "
                f"SELECT t.number, %s, 'first_seen', 'baseline', to_jsonb(t) FROM {table} t "
                "WHERE NOT EXISTS (SELECT 1 FROM ticket_audit a WHERE a.ticket_number = t.number)",
                (ticket_type,),
            )


def set_context(conn, source, user_id=None, file_name=None):
    """Tell the trigger who is loading data, for the rest of this transaction."""
    conn.execute("SELECT set_config('app.audit_source', %s, true)", (source,))
    conn.execute("SELECT set_config('app.audit_user', %s, true)", (str(user_id) if user_id else "",))
    conn.execute("SELECT set_config('app.audit_file', %s, true)", (file_name or "",))


# Fields shown as "the ticket at this point", per ticket type (in this order).
KEY_FIELDS = {
    "incident": ["state", "priority", "assignment_group", "assigned_to", "short_description", "description"],
    "change": ["state", "approval", "risk", "owner_group", "change_owner", "short_description", "description"],
    "request_item": ["state", "stage", "approval", "requested_for", "opened_by", "short_description", "description"],
    "request_task": ["state", "assignment_group", "assigned_to", "short_description", "description"],
}
# Changes to these are described by name in the entry's headline.
HEADLINE_FIELDS = [
    ("assigned_to", "Reassigned"), ("assignment_group", "Reassigned"), ("change_owner", "Owner changed"),
    ("owner_group", "Owner group changed"), ("state", "State changed"), ("stage", "Stage changed"),
    ("priority", "Priority changed"), ("approval", "Approval changed"), ("risk", "Risk changed"),
]
# Housekeeping columns: not listed as changes (ServiceNow's updated date is shown separately).
QUIET_FIELDS = {"updated_at"}
