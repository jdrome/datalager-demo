"""Public portfolio demo: a copy of the app anyone can open from a link, with made-up tickets only.

Switched on with PUBLIC_DEMO=true (see docs/PUBLIC_DEMO.md). It is meant for a SEPARATE hosted copy with its own
fresh database, never for the site the team uses with the real data.

What it does:
  * Visitors are signed in automatically as one dedicated guest account: no username or password to type.
  * The guest is view-only, with no exceptions: not even display preferences are saved on the server, because every
    visitor shares this one account and strangers must not be able to change each other's screens. (The web app keeps
    theme and card order in the visitor's own browser instead.)
  * The AI Assistant, the MCP server, email, Microsoft sign-in and password sign-in are all switched off
    (see Settings in config.py). Nothing here calls an outside service.
  * It refuses to start if the database holds anything but made-up tickets (numbers in the 9xxxxxx range, see
    demo-data/README.md), or any account that has a password. That is the guard that keeps the real data and the
    team's accounts out of a public site: pointing this mode at the team's database stops the app instead of
    publishing it.
"""
from fastapi import HTTPException

from . import db
from .config import settings

GUEST_USERNAME = "guest"
GUEST_NAME = "Guest"
GUEST_ROLE = "process_excellence"  # Home, Dashboards, Reports, Tickets, Learn and Settings. Not the AI page or Import.
SESSION_HOURS = 8
SIGNED_OUT_MESSAGE = "Your demo session ended. Reload the page to start again."

# Made-up tickets use numbers in the 9xxxxxx range (demo-data/README.md); real ones never do.
DEMO_NUMBER = {"incident": r"^INC9\d{6}$", "change_request": r"^CHG9\d{6}$",
               "request_item": r"^RITM9\d{6}$", "request_task": r"^SCTASK9\d{6}$"}


def unsafe_reason(scalar):
    """Why this database must not be served publicly, or None. `scalar(sql, params)` returns the first value of the first row."""
    for table, pattern in DEMO_NUMBER.items():
        if scalar(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE number !~ %s)", (pattern,)):
            return ("PUBLIC_DEMO is on, but this database holds tickets that are not made-up ones. "
                    "A public demo needs its own fresh database. Nothing was started.")
    if scalar("SELECT EXISTS (SELECT 1 FROM app_user WHERE password_hash IS NOT NULL OR role = 'admin')"):
        return ("PUBLIC_DEMO is on, but this database has accounts with passwords. "
                "A public demo needs its own fresh database with no accounts. Nothing was started.")
    return None


def check_database():
    """Run when the app starts: stop (never serve) if the database is not a made-up-data-only one."""
    problem = unsafe_reason(lambda sql, params=(): next(iter(db.query_one(sql, params).values())))
    if problem:
        raise RuntimeError(problem)


def guest_user():
    """The dedicated guest account, created on first use. None if the name is taken by a different kind of account."""
    columns = "id, username, display_name, role, active, password_hash"
    user = db.query_one(f"SELECT {columns} FROM app_user WHERE lower(username) = %s", (GUEST_USERNAME,))
    if user is None:
        db.execute(
            "INSERT INTO app_user (username, display_name, role, password_hash) VALUES (%s, %s, %s, NULL) "
            "ON CONFLICT (username) DO NOTHING",
            (GUEST_USERNAME, GUEST_NAME, GUEST_ROLE),
        )
        user = db.query_one(f"SELECT {columns} FROM app_user WHERE lower(username) = %s", (GUEST_USERNAME,))
    if not user or not user["active"] or user["role"] != GUEST_ROLE or user["password_hash"]:
        return None  # deactivated, re-roled, or an account with a password: refuse rather than open it
    return user


def session_problem(user, claims, request):
    """For any request while PUBLIC_DEMO is on: (status, message) if it must be refused, else None.
    Only the guest's own guest-session tokens work. A normal sign-in token is refused, whoever it belongs to."""
    if not claims.get("pass") or user["username"].lower() != GUEST_USERNAME or user["role"] != GUEST_ROLE:
        return 401, SIGNED_OUT_MESSAGE
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        return 403, "This public demo is view-only."
    return None


def refuse_sign_in():
    raise HTTPException(status_code=403, detail="Sign-in is turned off on this public demo.")
