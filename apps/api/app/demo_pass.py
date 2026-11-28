"""Temporary presentation access, for a QR code shown to a room. See docs/DEMO_PASS.md.

How it works:
  * The link in the QR code carries a random "pass". The pass is in the part of the address after `#`, which the
    browser never sends to a server, so it does not appear in web-server logs. The sign-in page sends it once, in a
    POST, so link previews and crawlers cannot use it up by merely fetching the link.
  * Only the pass's SHA-256 fingerprint is kept in settings (DEMO_PASS_SHA256), with a hard end time
    (DEMO_PASS_EXPIRES_AT). Nothing here is a password, and the pass opens exactly one account.
  * That account is a dedicated Process Excellence user (no AI Assistant) with no password. It cannot be used to sign in any
    other way. Sessions it creates end when the pass ends, are view-only, and stop at once if the pass is switched
    off or the account is deactivated.
  * Assume the QR code is public: anyone who photographs it can use it until it expires. It is a convenience for a
    room, not a secret. Its safety comes from what the account can do, and for how long.
"""
import datetime as dt
import hashlib
import hmac
import secrets

from . import db
from .config import settings

AUDIENCE_ROLE = "process_excellence"  # Home, Dashboards, Reports, Tickets, Learn, Settings. Not the AI page (that costs money)
SESSION_MAX_HOURS = 4  # no session lasts longer than this, even if the pass is valid for longer
SIGNED_OUT_MESSAGE = "This presentation access has ended."
# The only changes a presentation session may make: its own display preferences (theme, tour).
ALLOWED_WRITE_PREFIX = "/api/prefs/"


def new_pass() -> str:
    return secrets.token_urlsafe(16)  # 128 bits; short on purpose, so the QR code stays easy to scan


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def configured() -> bool:
    return bool(settings.demo_pass_sha256) and settings.demo_pass_expires_at is not None


def expired(now: dt.datetime | None = None) -> bool:
    return settings.demo_pass_expires_at is None or (now or dt.datetime.now(dt.timezone.utc)) >= settings.demo_pass_expires_at


def is_open() -> bool:
    """True while the pass is switched on and has not reached its end time."""
    return configured() and not expired()


def matches(candidate: str) -> bool:
    return configured() and hmac.compare_digest(fingerprint(candidate), settings.demo_pass_sha256)


def audience_user():
    """The dedicated account, created on first use. None if the name is taken by a different kind of account."""
    name = settings.demo_pass_username
    db.execute(
        "INSERT INTO app_user (username, display_name, role, password_hash) "
        "VALUES (%s, 'Presentation guest', %s, NULL) ON CONFLICT (username) DO NOTHING",
        (name, AUDIENCE_ROLE),
    )
    user = db.query_one(
        "SELECT id, username, display_name, role, active, password_hash FROM app_user WHERE lower(username) = lower(%s)",
        (name,),
    )
    if not user or not user["active"] or user["role"] != AUDIENCE_ROLE or user["password_hash"]:
        return None  # deactivated, re-roled, or a real account with a password: refuse rather than open it
    return user


def session_problem(user, request):
    """For a request made with a presentation token: (status, message) if it must be refused, else None."""
    if not is_open() or user["username"].lower() != settings.demo_pass_username or user["role"] != AUDIENCE_ROLE:
        return 401, SIGNED_OUT_MESSAGE
    if request.method not in ("GET", "HEAD", "OPTIONS") and not request.url.path.startswith(ALLOWED_WRITE_PREFIX):
        return 403, "Presentation access is view-only."
    return None
