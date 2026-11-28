"""Security log: sign-ins, failed sign-ins, report exports. Never stores passwords or typed usernames."""
import logging

from psycopg.types.json import Jsonb

from . import db

log = logging.getLogger("audit")


def audit(user_id, action, detail=None):
    try:
        db.execute(
            "INSERT INTO app_audit_log (user_id, action, detail) VALUES (%s, %s, %s)",
            (user_id, action, Jsonb(detail) if detail is not None else None),
        )
    except Exception:  # noqa: BLE001 - logging must never break a request
        log.exception("could not write audit log entry %s", action)
