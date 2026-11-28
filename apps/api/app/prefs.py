"""Small per-person preferences: card order on Dashboards and Home, colour theme, the email address for
scheduled reports, and whether the tour has been seen.

Only the keys below exist, and each has its own check, so this can never become a place to store arbitrary data.
The table is created at API start-up (CREATE TABLE IF NOT EXISTS), so no database reset is needed.
"""
from psycopg.types.json import Jsonb

from . import db
from .config import settings

DDL = """
CREATE TABLE IF NOT EXISTS user_pref (
    user_id     bigint NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    key         text   NOT NULL,
    value       jsonb  NOT NULL,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, key)
);
"""

THEMES = ("system", "light", "dark")
DEFAULTS = {"dashboard_order": [], "home_order": [], "theme": "system", "report_email": None, "tour_seen": False}


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def _id_list(value):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("Send a list of card names.")
    for item in value:
        if not isinstance(item, str) or not item or len(item) > 64 or not item.replace("_", "").isalnum():
            raise ValueError("Send a list of card names.")
    return list(dict.fromkeys(value))  # no repeats, order kept


def _theme(value):
    if value not in THEMES:
        raise ValueError("Theme must be system, light or dark.")
    return value


def email_allowed(email: str) -> bool:
    domains = settings.report_email_domains
    return not domains or email.rsplit("@", 1)[-1] in domains


def _email(value):
    from .sso_users import clean_email  # the same email check the sign-in list uses

    email = clean_email(value) if isinstance(value, str) else None
    if not email:
        raise ValueError("Enter a valid email address.")
    if not email_allowed(email):
        raise ValueError("Reports can only be sent to your organisation's email addresses.")
    return email


def _flag(value):
    if not isinstance(value, bool):
        raise ValueError("Send true or false.")
    return value


CHECKS = {"dashboard_order": _id_list, "home_order": _id_list, "theme": _theme, "report_email": _email, "tour_seen": _flag}


def get_all(user_id: int) -> dict:
    found = {r["key"]: r["value"] for r in db.query_all("SELECT key, value FROM user_pref WHERE user_id = %s", (user_id,))}
    return {key: found.get(key, default) for key, default in DEFAULTS.items()}


def get(user_id: int, key: str):
    row = db.query_one("SELECT value FROM user_pref WHERE user_id = %s AND key = %s", (user_id, key))
    return row["value"] if row else DEFAULTS[key]


def put(user_id: int, key: str, value):
    """Save one preference (None puts it back to its default). Raises KeyError / ValueError on bad input."""
    check = CHECKS[key]
    if value is None:
        db.execute("DELETE FROM user_pref WHERE user_id = %s AND key = %s", (user_id, key))
        return DEFAULTS[key]
    value = check(value)
    db.execute(
        "INSERT INTO user_pref (user_id, key, value) VALUES (%s, %s, %s) "
        "ON CONFLICT (user_id, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        (user_id, key, Jsonb(value)),
    )
    return value
