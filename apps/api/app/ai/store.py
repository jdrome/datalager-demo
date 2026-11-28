"""Per-user storage for the AI page: saved prompts and a short chat history.

Both belong to one signed-in user and are only ever read with that user's id, so nobody sees
anyone else's. Chat history is deleted automatically after AI_HISTORY_DAYS (default 14), and a
person can delete theirs at any time. The tables live in the main (real) database, next to the
audit log, whichever data source the AI reads.

The tables are created at API start-up (CREATE TABLE IF NOT EXISTS), so adding this feature does
not require resetting the database.
"""
from psycopg.types.json import Jsonb

from .. import db
from ..config import settings

MAX_PROMPTS = 25
MAX_HISTORY = 100          # messages returned to the page
PROMPT_LIMIT_CHARS = 1000

DDL = """
CREATE TABLE IF NOT EXISTS ai_chat_message (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    data_source  text   NOT NULL,
    role         text   NOT NULL CHECK (role IN ('user', 'assistant')),
    text         text   NOT NULL,
    steps        jsonb,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ai_chat_message_user_idx ON ai_chat_message (user_id, id);
CREATE INDEX IF NOT EXISTS ai_chat_message_created_idx ON ai_chat_message (created_at);

CREATE TABLE IF NOT EXISTS ai_saved_prompt (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    text         text   NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, text)
);
"""


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def history_enabled() -> bool:
    return settings.ai_history_days > 0


def purge_old():
    if history_enabled():
        db.execute(
            "DELETE FROM ai_chat_message WHERE created_at < now() - make_interval(days => %s)",
            (settings.ai_history_days,),
        )


def load_history(user_id):
    """Oldest first. Only messages from the data source in use now (sample and real chats are kept apart)."""
    if not history_enabled():
        return []
    purge_old()
    rows = db.query_all(
        "SELECT role, text, steps FROM ("
        "  SELECT id, role, text, steps FROM ai_chat_message "
        "  WHERE user_id = %s AND data_source = %s ORDER BY id DESC LIMIT %s"
        ") recent ORDER BY id",
        (user_id, settings.ai_data_source, MAX_HISTORY),
    )
    return [{"role": r["role"], "text": r["text"], "steps": r["steps"] or []} for r in rows]


def add_exchange(user_id, question, answer, steps):
    if not history_enabled():
        return
    with db.pool.connection() as conn:
        conn.execute(
            "INSERT INTO ai_chat_message (user_id, data_source, role, text) VALUES (%s, %s, 'user', %s)",
            (user_id, settings.ai_data_source, question),
        )
        conn.execute(
            "INSERT INTO ai_chat_message (user_id, data_source, role, text, steps) VALUES (%s, %s, 'assistant', %s, %s)",
            (user_id, settings.ai_data_source, answer, Jsonb(steps)),
        )


def clear_history(user_id) -> int:
    with db.pool.connection() as conn:
        return conn.execute("DELETE FROM ai_chat_message WHERE user_id = %s", (user_id,)).rowcount


def list_prompts(user_id):
    return db.query_all(
        "SELECT id, text FROM ai_saved_prompt WHERE user_id = %s ORDER BY id", (user_id,)
    )


def add_prompt(user_id, text):
    """Returns the saved prompt, or None when the person already has MAX_PROMPTS."""
    with db.pool.connection() as conn:
        count = conn.execute("SELECT count(*) AS n FROM ai_saved_prompt WHERE user_id = %s", (user_id,)).fetchone()["n"]
        existing = conn.execute(
            "SELECT id, text FROM ai_saved_prompt WHERE user_id = %s AND text = %s", (user_id, text)
        ).fetchone()
        if existing:
            return existing
        if count >= MAX_PROMPTS:
            return None
        return conn.execute(
            "INSERT INTO ai_saved_prompt (user_id, text) VALUES (%s, %s) RETURNING id, text", (user_id, text)
        ).fetchone()


def delete_prompt(user_id, prompt_id) -> bool:
    with db.pool.connection() as conn:
        return conn.execute(
            "DELETE FROM ai_saved_prompt WHERE id = %s AND user_id = %s", (prompt_id, user_id)
        ).rowcount > 0
