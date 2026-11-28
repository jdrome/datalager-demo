"""First-start setup for a hosted copy of the app. Safe to run on every start.

Run by the production container before the web server starts (see the Dockerfile at the project root):

    python -m app.bootstrap

  1. Waits for the database to answer.
  2. Creates the tables and views if the database is empty (db/01_schema.sql).
  3. AI_DEMO_SCHEMA set (e.g. ai_demo): creates that separate schema, with its own copy of the ticket tables,
     and loads the MADE-UP files in demo-data/ into it when it is empty. This is the only data the AI assistant
     can read (see db.py). The real tickets in the main tables are never touched by this step.
  4. SEED_DEMO_DATA=true: when there are no tickets yet in the MAIN tables, loads the made-up files there too.
     Leave this off when the site is meant to show the real data (it is off in render.yaml).
  5. PURGE_DEMO_TICKETS=true (one time): empties the main ticket tables, but only if every ticket in them is a
     made-up one (numbers in the 9xxxxxx range). Used to clear old demo tickets before the real files are imported.
  6. DEMO_USER_PASSWORD set: when there are no users yet, creates the four demo accounts with that password.

It never deletes or replaces real tickets, and it never prints record values or passwords.
Real ticket exports do not go in this way: load them with the admin Import page.
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import psycopg

from . import db  # noqa: F401  (importing it turns DATABASE_URL into the PG* settings)
from .config import settings
from .manage import DEMO_USERS, MIN_PASSWORD_LENGTH, create_user
# Made-up tickets use numbers in the 9xxxxxx range (see demo-data/README.md); real ones never do.
from .public_demo import DEMO_NUMBER, unsafe_reason

APP_DIR = Path(__file__).resolve().parents[1]
SCHEMA = Path(os.environ.get("SCHEMA_FILE", APP_DIR / "db" / "01_schema.sql"))
INGEST = Path(os.environ.get("INGEST_SRC", APP_DIR / "ingest_src")) / "ingest.py"
DEMO_DATA = Path(os.environ.get("DEMO_DATA_DIR", APP_DIR / "demo-data"))


def log(message):
    print(f"[bootstrap] {message}", flush=True)


def flag(name):
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def wait_for_database(seconds=90):
    if not (os.environ.get("DATABASE_URL") or os.environ.get("PGHOST")):
        raise SystemExit("No database address was provided. Set DATABASE_URL (the Neon connection string, typed "
                         "into Render's Environment page; see docs/DEPLOY.md).")
    deadline = time.time() + seconds
    while True:
        try:
            with psycopg.connect(connect_timeout=5) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.OperationalError as error:
            if time.time() > deadline:
                raise SystemExit(f"The database did not answer within {seconds} seconds: {error}")
            log("waiting for the database...")
            time.sleep(3)


def has_table(conn, name):
    return conn.execute("SELECT to_regclass(%s) IS NOT NULL", (f"public.{name}",)).fetchone()[0]


def create_schema_if_empty(conn):
    if has_table(conn, "app_user"):
        return False
    conn.execute(SCHEMA.read_text())
    return True


def tickets_exist(conn):
    return conn.execute("SELECT EXISTS (SELECT 1 FROM incident)").fetchone()[0]


def load_demo_data():
    env = {**os.environ, "DATA_DIR": str(DEMO_DATA), "INGEST_SAMPLE": "1"}
    result = subprocess.run([sys.executable, str(INGEST)], env=env, capture_output=True, text=True)
    # The loader prints only table names and counts, so its output is safe to show.
    print(result.stdout, flush=True)
    if result.returncode != 0:
        print(result.stderr, flush=True)
        raise SystemExit("Loading the demo data failed.")


TICKET_TABLES = ("incident", "change_request", "change_approval", "request_item", "request_task", "request_item_approval")


def ai_demo_schema_sql():
    """The ticket tables, indexes and views only: the app's own tables (users, audit log) are left out, so the
    AI's schema holds no people and no logs."""
    sql = SCHEMA.read_text()
    return re.sub(r"CREATE TABLE app_user \(.*?(?=CREATE TABLE ingest_run)", "", sql, flags=re.S)


def ensure_ai_demo_schema(conn):
    schema = settings.ai_demo_schema
    if not schema:
        return
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", schema) or schema in ("public", "pg_catalog", "information_schema"):
        raise SystemExit("AI_DEMO_SCHEMA must be a plain lowercase name such as ai_demo (not 'public').")
    conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
    if not conn.execute("SELECT to_regclass(%s) IS NOT NULL", (f'"{schema}".incident',)).fetchone()[0]:
        log(f"creating the made-up-data schema '{schema}'")
        conn.execute(f'SET search_path TO "{schema}", public')  # public too, only so the trigram index type is found
        conn.execute(ai_demo_schema_sql())
        conn.execute("SET search_path TO public")
    # The one pg_trgm function the AI's lookups use. Its connection cannot see the schema pg_trgm lives in,
    # so give it a wrapper here instead of letting it see anything else.
    home = conn.execute("SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
                        "WHERE e.extname = 'pg_trgm'").fetchone()
    if home:
        conn.execute(f'CREATE OR REPLACE FUNCTION "{schema}".similarity(text, text) RETURNS real '
                     f'LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$ SELECT "{home[0]}".similarity($1, $2) $$')
    if conn.execute(f'SELECT EXISTS (SELECT 1 FROM "{schema}".incident)').fetchone()[0]:
        log(f"'{schema}' already holds made-up tickets")
        return
    log("loading the made-up demo data into the AI's schema")
    # search_path is the AI schema ONLY, so a missing table there is an error, never the real table.
    env = {**os.environ, "DATA_DIR": str(DEMO_DATA), "INGEST_SAMPLE": "1", "PGOPTIONS": f"-c search_path={schema}"}
    result = subprocess.run([sys.executable, str(INGEST)], env=env, capture_output=True, text=True)
    print(result.stdout, flush=True)
    if result.returncode != 0:
        print(result.stderr, flush=True)
        raise SystemExit("Loading the demo data into the AI's schema failed.")


def purge_demo_tickets(conn):
    """Empty the main ticket tables, but only when everything in them is made up."""
    for table, pattern in DEMO_NUMBER.items():
        if conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table} WHERE number !~ %s)", (pattern,)).fetchone()[0]:
            log("PURGE_DEMO_TICKETS is on, but the ticket tables hold tickets that are not made-up ones. "
                "Nothing was deleted. Turn PURGE_DEMO_TICKETS off.")
            return
    counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TICKET_TABLES}
    if not any(counts.values()):
        log("PURGE_DEMO_TICKETS is on; the ticket tables are already empty (turn it off)")
        return
    conn.execute("TRUNCATE " + ", ".join(TICKET_TABLES))
    log(f"removed the made-up tickets from the main ticket tables ({sum(counts.values())} rows); "
        "import the real files on the Import page, then turn PURGE_DEMO_TICKETS off")


def create_demo_users_if_none(conn, password):
    if conn.execute("SELECT EXISTS (SELECT 1 FROM app_user)").fetchone()[0]:
        return 0
    return sum(create_user(conn, username, name, role, password) for username, name, role in DEMO_USERS)


def prepare_public_demo(conn):
    """PUBLIC_DEMO=true (docs/PUBLIC_DEMO.md): a database with made-up tickets only and no accounts. Stops, never
    cleans up, when the database is not that, so the real data or the team's accounts are never touched."""
    problem = unsafe_reason(lambda sql, params=(): conn.execute(sql, params).fetchone()[0])
    if problem:
        raise SystemExit(problem)
    if tickets_exist(conn):
        log("PUBLIC_DEMO is on: made-up tickets are already loaded")
    else:
        log("PUBLIC_DEMO is on: loading the made-up demo data into the ticket tables")
        load_demo_data()
    if os.environ.get("DEMO_USER_PASSWORD"):
        log("PUBLIC_DEMO is on: DEMO_USER_PASSWORD is ignored. No accounts with passwords are created.")


def main():
    wait_for_database()
    with psycopg.connect(autocommit=True) as conn:
        log("created the tables" if create_schema_if_empty(conn) else "tables already exist")
        if settings.public_demo:
            prepare_public_demo(conn)
            log("done")
            return
        ensure_ai_demo_schema(conn)
        if flag("PURGE_DEMO_TICKETS"):
            purge_demo_tickets(conn)
        if flag("SEED_DEMO_DATA") and flag("PURGE_DEMO_TICKETS"):
            log("SEED_DEMO_DATA and PURGE_DEMO_TICKETS are both on; they cancel out, so no made-up tickets are loaded "
                "into the main tables. Set SEED_DEMO_DATA to false.")
        elif flag("SEED_DEMO_DATA"):
            if tickets_exist(conn):
                log("tickets already loaded; demo data not loaded")
            else:
                log("SEED_DEMO_DATA is on: loading the made-up demo data into the MAIN ticket tables")
                load_demo_data()
        password = os.environ.get("DEMO_USER_PASSWORD", "")
        if password:
            if len(password) < MIN_PASSWORD_LENGTH:
                raise SystemExit(f"DEMO_USER_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.")
            made = create_demo_users_if_none(conn, password)
            log(f"created {made} demo accounts" if made else "users already exist; no accounts created")
    log("done")


if __name__ == "__main__":
    main()
