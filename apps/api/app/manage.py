"""Command-line user management. Run inside the API container, for example:

    docker compose run --rm api python -m app.manage create-demo-users
    docker compose run --rm api python -m app.manage create-user --username jane --name "Jane" --role team_member
    docker compose run --rm api python -m app.manage set-password --username jane
    docker compose run --rm api python -m app.manage list-users
    python -m app.manage new-demo-pass --hours 3 --url https://your-app.example.com   (needs no database)
"""
import argparse
import getpass
import sys

import psycopg

from .roles import ROLES
from .security import hash_password

MIN_PASSWORD_LENGTH = 10

DEMO_USERS = [
    ("amaya", "Amaya", "project_manager"),
    ("carlos", "Carlos", "team_member"),
    ("whitney", "Whitney", "process_excellence"),
    ("admin", "Admin", "admin"),
]


def create_user(conn, username, display_name, role, password):
    """Insert a user. Returns False (and changes nothing) if the username already exists."""
    if role not in ROLES:
        raise ValueError(f"role must be one of: {', '.join(ROLES)}")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    exists = conn.execute(
        "SELECT 1 FROM app_user WHERE lower(username) = lower(%s)", (username,)
    ).fetchone()
    if exists:
        return False
    conn.execute(
        "INSERT INTO app_user (username, display_name, password_hash, role) VALUES (%s, %s, %s, %s)",
        (username, display_name, hash_password(password), role),
    )
    return True


def read_new_password():
    first = getpass.getpass("Password: ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        sys.exit("The two passwords do not match.")
    if len(first) < MIN_PASSWORD_LENGTH:
        sys.exit(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    return first


def new_demo_pass(args):
    """Print a pass and the settings that switch it on. Only the pass's fingerprint is ever put in settings."""
    import datetime as dt

    from . import demo_pass
    from .config import DEMO_PASS_MAX_DAYS, parse_expiry

    if bool(args.hours) == bool(args.until):
        sys.exit("Give exactly one of --hours or --until.")
    now = dt.datetime.now(dt.timezone.utc)
    end = now + dt.timedelta(hours=args.hours) if args.hours else parse_expiry(args.until)
    if end is None:
        sys.exit("--until needs a date, time and zone, for example 2026-11-20T19:30:00-06:00.")
    if end <= now:
        sys.exit("The end time is already in the past.")
    if end > now + dt.timedelta(days=DEMO_PASS_MAX_DAYS):
        sys.exit(f"A presentation pass can last at most {DEMO_PASS_MAX_DAYS} days.")
    pass_value = demo_pass.new_pass()
    print("Add these two settings to the app's environment (on Render: Environment tab), then redeploy:\n")
    print(f"  DEMO_PASS_SHA256={demo_pass.fingerprint(pass_value)}")
    print(f"  DEMO_PASS_EXPIRES_AT={end.astimezone().isoformat(timespec='seconds')}\n")
    print("Put this link in the QR code. Anyone who photographs the QR code can use it until it expires:\n")
    print(f"  {args.url.rstrip('/')}/demo#{pass_value}\n")
    print("The pass is shown only now. Keep it out of git and chat; the settings above are safe to store.")


def main():
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    sub = parser.add_subparsers(dest="command", required=True)

    one = sub.add_parser("create-user", help="create one user (asks for a password)")
    one.add_argument("--username", required=True)
    one.add_argument("--name", required=True, help="display name")
    one.add_argument("--role", required=True, choices=ROLES)

    sub.add_parser(
        "create-demo-users",
        help="create amaya (project manager), carlos (team member), whitney (process excellence) "
        "and admin, all with one shared password (asks once)",
    )

    pw = sub.add_parser("set-password", help="change a user's password")
    pw.add_argument("--username", required=True)

    sub.add_parser("list-users", help="show usernames, roles and whether they are active")

    dp = sub.add_parser(
        "new-demo-pass",
        help="make a temporary presentation pass for a QR code (prints the link and the two settings to add; needs no database)",
    )
    dp.add_argument("--hours", type=float, help="how long the pass lasts from now (at most 336, i.e. 14 days)")
    dp.add_argument("--until", help="or the end time with its time zone, e.g. 2026-11-20T19:30:00-06:00")
    dp.add_argument("--url", required=True, help="the app's public address, e.g. https://datalager.onrender.com")

    args = parser.parse_args()

    if args.command == "new-demo-pass":
        return new_demo_pass(args)

    with psycopg.connect() as conn:
        if args.command == "create-user":
            password = read_new_password()
            made = create_user(conn, args.username, args.name, args.role, password)
            print("Created." if made else "That username already exists; nothing changed.")

        elif args.command == "create-demo-users":
            print("These accounts are for local demos. Choose a password and share it only with your team.")
            password = read_new_password()
            for username, name, role in DEMO_USERS:
                made = create_user(conn, username, name, role, password)
                print(f"  {username:<8} {role:<20} {'created' if made else 'already exists, skipped'}")

        elif args.command == "set-password":
            password = read_new_password()
            cur = conn.execute(
                "UPDATE app_user SET password_hash = %s WHERE lower(username) = lower(%s)",
                (hash_password(password), args.username),
            )
            print("Password changed." if cur.rowcount else "No such user.")

        elif args.command == "list-users":
            rows = conn.execute(
                "SELECT username, role, active FROM app_user ORDER BY username"
            ).fetchall()
            for username, role, active in rows:
                print(f"  {username:<12} {role:<20} {'active' if active else 'disabled'}")
            if not rows:
                print("  (no users yet)")


if __name__ == "__main__":
    main()
