"""Access tokens for AI tools that connect through the MCP server (see docs/MCP.md).

A token is a long random secret that stands in for ONE person. It lets an AI tool ask the read-only questions
the AI page can ask, with exactly that person's permissions, and nothing else: it cannot sign in to the web
app, create tokens, or change data.

Safety rules kept here:
  * Only a SHA-256 fingerprint of the token is stored. The token itself is shown once, when it is created.
  * Tokens expire (30 days by default, 90 at most) and can be revoked at any time.
  * Every use re-reads the person from the database: if they are deactivated, or their role loses the AI page,
    the token stops working immediately.
  * A person may hold at most MAX_ACTIVE tokens.

The table is created at API start-up (CREATE TABLE IF NOT EXISTS), so no database reset is needed.
"""
import hashlib
import secrets

from . import db
from .roles import pages_for

PREFIX = "dlg_"
MAX_ACTIVE = 5

DDL = """
CREATE TABLE IF NOT EXISTS api_token (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       bigint NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    name          text   NOT NULL,
    token_hash    text   NOT NULL UNIQUE,
    hint          text   NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL,
    last_used_at  timestamptz,
    revoked_at    timestamptz
);
CREATE INDEX IF NOT EXISTS api_token_user_idx ON api_token (user_id);
"""


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(user_id: int, name: str, days: int):
    """Make a token. Returns (secret, row) or (None, None) when the person already has too many."""
    active = db.query_one(
        "SELECT count(*) AS n FROM api_token WHERE user_id = %s AND revoked_at IS NULL AND expires_at > now()",
        (user_id,),
    )["n"]
    if active >= MAX_ACTIVE:
        return None, None
    secret = PREFIX + secrets.token_urlsafe(32)
    row = db.query_one(
        "INSERT INTO api_token (user_id, name, token_hash, hint, expires_at) "
        "VALUES (%s, %s, %s, %s, now() + make_interval(days => %s)) "
        "RETURNING id, name, hint, created_at, expires_at, last_used_at, revoked_at",
        (user_id, name, fingerprint(secret), secret[:len(PREFIX) + 4] + "…", days),
    )
    return secret, row


def list_for(user_id: int):
    return db.query_all(
        "SELECT id, name, hint, created_at, expires_at, last_used_at, revoked_at, "
        "(revoked_at IS NULL AND expires_at > now()) AS active "
        "FROM api_token WHERE user_id = %s ORDER BY id DESC LIMIT 50",
        (user_id,),
    )


def revoke(user_id: int, token_id: int) -> bool:
    row = db.query_one(
        "UPDATE api_token SET revoked_at = now() WHERE id = %s AND user_id = %s AND revoked_at IS NULL RETURNING id",
        (token_id, user_id),
    )
    return row is not None


def authenticate(token: str):
    """Return (user, token_id) for a valid token, or None. Never says WHY a token was refused."""
    if not token or not token.startswith(PREFIX) or len(token) > 200:
        return None
    row = db.query_one(
        "SELECT t.id AS token_id, u.id, u.username, u.display_name, u.role, u.active "
        "FROM api_token t JOIN app_user u ON u.id = t.user_id "
        "WHERE t.token_hash = %s AND t.revoked_at IS NULL AND t.expires_at > now()",
        (fingerprint(token),),
    )
    if not row or not row["active"] or "ai" not in pages_for(row["role"]):
        return None
    db.execute(
        "UPDATE api_token SET last_used_at = now() WHERE id = %s "
        "AND (last_used_at IS NULL OR last_used_at < now() - interval '1 minute')",
        (row["token_id"],),
    )
    token_id = row.pop("token_id")
    return row, token_id
