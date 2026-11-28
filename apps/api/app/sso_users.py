"""Who may sign in with Microsoft, and what they may do. Managed by administrators (Settings page).

Rules:
  * Nobody is created automatically. A Microsoft account that is not on this list is turned away, even though it
    belongs to the right organisation.
  * The role on this list is the person's role, every time they sign in.
  * The first sign-in pins the person's Microsoft object ID (`oid`). If that email is later handed to a different
    person, they will not match and are refused. (Emails can be reassigned; object IDs cannot.)
  * An approval can be linked to an existing password account (for example the demo user `amaya`). Signing in with
    Microsoft then lands in that same account, with the same chat history, saved prompts and tokens. Without a link,
    a separate Microsoft-only account is created on first sign-in.
  * Removing someone deactivates their account at once; their open sessions stop working.
The table is created at API start-up (CREATE TABLE IF NOT EXISTS), so no database reset is needed.
"""
import re

from . import db
from .roles import ROLES

DDL = """
CREATE TABLE IF NOT EXISTS sso_approved (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text   NOT NULL,
    display_name  text   NOT NULL,
    role          text   NOT NULL CHECK (role IN ('project_manager', 'team_member', 'process_excellence', 'admin')),
    oid           text,
    user_id       bigint REFERENCES app_user (id) ON DELETE SET NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    created_by    bigint REFERENCES app_user (id) ON DELETE SET NULL,
    last_sign_in  timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS sso_approved_email_idx ON sso_approved (lower(email));
ALTER TABLE sso_approved ADD COLUMN IF NOT EXISTS link_username text;
CREATE UNIQUE INDEX IF NOT EXISTS sso_approved_link_idx ON sso_approved (lower(link_username)) WHERE link_username IS NOT NULL;
"""

_EMAIL = re.compile(r"^[^@\s]{1,100}@[^@\s]{1,150}\.[^@\s]{2,}$")


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def clean_email(value: str) -> str | None:
    value = (value or "").strip().lower()
    return value if _EMAIL.match(value) and len(value) <= 254 else None


def list_all():
    return db.query_all(
        "SELECT id, email, display_name, role, user_id, link_username, oid IS NOT NULL AS signed_in, last_sign_in, created_at "
        "FROM sso_approved ORDER BY lower(email)"
    )


def linkable_accounts():
    """Existing password accounts that can be linked: active, and not already linked to an approval."""
    return db.query_all(
        "SELECT u.username, u.display_name, u.role FROM app_user u "
        "WHERE u.active AND u.password_hash IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM sso_approved a WHERE lower(a.link_username) = lower(u.username)) "
        "ORDER BY lower(u.username)"
    )


def add(email: str, display_name: str, role: str, created_by: int, link_username: str | None = None):
    """Approve an email. Returns the row, None if the email is already on the list, or "bad_link" /
    "link_taken" when the account to link is not available."""
    with db.pool.connection() as conn:
        exists = conn.execute("SELECT 1 FROM sso_approved WHERE lower(email) = lower(%s)", (email,)).fetchone()
        if exists:
            return None
        if link_username:
            acct = conn.execute(
                "SELECT username FROM app_user WHERE lower(username) = lower(%s) AND active AND password_hash IS NOT NULL",
                (link_username,),
            ).fetchone()
            if acct is None:
                return "bad_link"
            link_username = acct["username"]
            taken = conn.execute(
                "SELECT 1 FROM sso_approved WHERE lower(link_username) = lower(%s)", (link_username,)
            ).fetchone()
            if taken:
                return "link_taken"
        row = conn.execute(
            "INSERT INTO sso_approved (email, display_name, role, created_by, link_username) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (email, display_name, role, created_by, link_username),
        ).fetchone()
        # Approving again someone who was removed switches their old account back on.
        conn.execute(
            "UPDATE app_user SET active = true, role = %s WHERE lower(username) = lower(%s) AND password_hash IS NULL",
            (role, email),
        )
        return {"id": row["id"]}


def update(approval_id: int, role: str | None, display_name: str | None):
    with db.pool.connection() as conn:
        row = conn.execute(
            "UPDATE sso_approved SET role = COALESCE(%s, role), display_name = COALESCE(%s, display_name) "
            "WHERE id = %s RETURNING user_id, role, display_name",
            (role, display_name, approval_id),
        ).fetchone()
        if row is None:
            return False
        if row["user_id"]:
            conn.execute(
                "UPDATE app_user SET role = %s, display_name = %s WHERE id = %s",
                (row["role"], row["display_name"], row["user_id"]),
            )
        return True


def remove(approval_id: int):
    """Delete the approval and switch the person's (Microsoft-only) account off. Returns the removed email or None."""
    with db.pool.connection() as conn:
        row = conn.execute(
            "DELETE FROM sso_approved WHERE id = %s RETURNING email, user_id", (approval_id,)
        ).fetchone()
        if row is None:
            return None
        if row["user_id"]:
            conn.execute("UPDATE app_user SET active = false WHERE id = %s AND password_hash IS NULL", (row["user_id"],))
        return row["email"]


def own_approval_id(user_id: int):
    row = db.query_one("SELECT id FROM sso_approved WHERE user_id = %s", (user_id,))
    return row["id"] if row else None


def sign_in(email: str, oid: str, token_name: str):
    """Decide a Microsoft sign-in for a verified email. Returns (user, None) or (None, reason)."""
    with db.pool.connection() as conn:
        approved = conn.execute(
            "SELECT id, display_name, role, oid, link_username FROM sso_approved WHERE lower(email) = lower(%s) FOR UPDATE",
            (email,),
        ).fetchone()
        if approved is None:
            return None, "not_approved"
        approval_id, display_name, role, pinned, link = (
            approved[k] for k in ("id", "display_name", "role", "oid", "link_username")
        )
        if pinned and pinned != oid:
            return None, "identity_mismatch"
        if role not in ROLES:
            return None, "failed"

        user = conn.execute(
            "SELECT id, active, password_hash FROM app_user WHERE lower(username) = lower(%s)", (link or email,)
        ).fetchone()
        if user is None:
            name = display_name or token_name or email.split("@")[0]
            user_id = conn.execute(
                "INSERT INTO app_user (username, display_name, password_hash, role) VALUES (%s, %s, NULL, %s) RETURNING id",
                (email, name, role),
            ).fetchone()["id"]
        else:
            user_id = user["id"]
            if not user["active"]:
                return None, "disabled"
            conn.execute("UPDATE app_user SET role = %s, display_name = %s WHERE id = %s", (role, display_name, user_id))
        conn.execute(
            "UPDATE sso_approved SET oid = %s, user_id = %s, last_sign_in = now() WHERE id = %s",
            (oid, user_id, approval_id),
        )
    return db.query_one("SELECT id, username, display_name, role, active FROM app_user WHERE id = %s", (user_id,)), None
