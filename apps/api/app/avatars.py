"""Profile pictures: one small image per person, kept in the database.

* The web page shrinks every picture to a 256 x 256 square before uploading it; the checks here
  are the real gate (size limit, and the file must really be a JPEG, PNG or WebP, not just named one).
* "Remove" keeps a row with no image, so a removed default picture is not put back at the next start.
* `seed_avatars/<username>.jpg` gives a starting picture to the matching demo user, only when that
  person has never had a row here. Nothing is overwritten.

The table is created at API start-up (CREATE TABLE IF NOT EXISTS), so no database reset is needed.
"""
import logging
from pathlib import Path

from . import db

log = logging.getLogger("avatars")

MAX_BYTES = 1_000_000
SEED_DIR = Path(__file__).parent / "seed_avatars"

DDL = """
CREATE TABLE IF NOT EXISTS app_user_avatar (
    user_id      bigint PRIMARY KEY REFERENCES app_user (id) ON DELETE CASCADE,
    content_type text,
    data         bytea,
    updated_at   timestamptz NOT NULL DEFAULT now()
);
"""


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def sniff(data: bytes):
    """The image type from the file's first bytes, or None if it is not a supported picture."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def get(user_id):
    """(content_type, bytes) or None."""
    row = db.query_one(
        "SELECT content_type, data FROM app_user_avatar WHERE user_id = %s AND data IS NOT NULL",
        (user_id,),
    )
    return (row["content_type"], bytes(row["data"])) if row else None


def version(user_id):
    """A number that changes whenever the picture does (used to refresh the browser's copy), or None."""
    row = db.query_one(
        "SELECT (extract(epoch FROM updated_at) * 1000)::bigint AS v FROM app_user_avatar "
        "WHERE user_id = %s AND data IS NOT NULL",
        (user_id,),
    )
    return row["v"] if row else None


def save(user_id, content_type, data):
    db.execute(
        "INSERT INTO app_user_avatar (user_id, content_type, data, updated_at) VALUES (%s, %s, %s, now()) "
        "ON CONFLICT (user_id) DO UPDATE SET content_type = EXCLUDED.content_type, "
        "data = EXCLUDED.data, updated_at = now()",
        (user_id, content_type, data),
    )


def remove(user_id):
    db.execute(
        "INSERT INTO app_user_avatar (user_id, content_type, data, updated_at) VALUES (%s, NULL, NULL, now()) "
        "ON CONFLICT (user_id) DO UPDATE SET content_type = NULL, data = NULL, updated_at = now()",
        (user_id,),
    )


def seed_defaults():
    """Give the demo users their starting pictures (only to people who have never had a row)."""
    if not SEED_DIR.is_dir():
        return
    for path in sorted(SEED_DIR.glob("*.jpg")):
        try:
            data = path.read_bytes()
            if sniff(data) is None or len(data) > MAX_BYTES:
                continue
            db.execute(
                "INSERT INTO app_user_avatar (user_id, content_type, data) "
                "SELECT id, 'image/jpeg', %s FROM app_user WHERE lower(username) = %s "
                "ON CONFLICT (user_id) DO NOTHING",
                (data, path.stem.lower()),
            )
        except Exception:  # noqa: BLE001 - a missing demo picture must never stop the API starting
            log.exception("could not seed profile picture %s", path.name)
