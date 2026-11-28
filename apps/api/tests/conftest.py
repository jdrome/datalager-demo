"""Test setup.

The tests use a throw-away database called `datalager_test`, created fresh for each run on the PostgreSQL server
named by the usual PG* environment variables (PGHOST, PGPORT, PGUSER, PGPASSWORD). The user must be allowed to
create databases. The app is pointed at that test database, never at your real one, and every ticket in it is
made up for the tests. No real data is used anywhere.

Run locally (with `docker compose up -d db` running):
    PGHOST=localhost PGPORT=5432 PGUSER=<POSTGRES_USER> PGPASSWORD=<POSTGRES_PASSWORD> pytest
"""
import os
import pathlib

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = pathlib.Path(__file__).resolve().parents[3]
TEST_DB = "datalager_test"
PASSWORD = "test-password-123"

# Must be set before the app is imported: settings are read once at import time.
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-0123456789abcdef")
os.environ["AI_ENABLED"] = "false"
os.environ["CACHE_SECONDS"] = "0"  # tests change tickets directly; test_cache.py switches the cache on itself
os.environ.pop("AI_DATA_SOURCE", None)
os.environ.pop("AI_DEMO_SCHEMA", None)  # the separation tests (test_ai_data_separation.py) switch it on themselves
os.environ["MCP_ENABLED"] = "true"
os.environ["COOKIE_SECURE"] = "false"
os.environ["REPORT_SCHEDULER_ENABLED"] = "false"  # tests run the due-report check directly
for _name in ("SMTP_HOST", "SMTP_FROM", "REPORT_EMAIL_DOMAINS"):
    os.environ.pop(_name, None)
os.environ["PGDATABASE"] = TEST_DB  # the app (and these tests) only ever talk to the test database
# First-start setup (app/bootstrap.py) finds these inside the container; in tests they are in the repository.
os.environ.setdefault("SCHEMA_FILE", str(ROOT / "db" / "init" / "01_schema.sql"))
os.environ.setdefault("INGEST_SRC", str(ROOT / "apps" / "ingest"))
os.environ.setdefault("DEMO_DATA_DIR", str(ROOT / "demo-data"))

USERS = [
    ("amaya", "Amaya Test", "project_manager"),
    ("whitney", "Whitney Test", "process_excellence"),
    ("carlos", "Carlos Test", "team_member"),
    ("admin", "Admin Test", "admin"),
]


def connect(dbname=None):
    return psycopg.connect(dbname=dbname or TEST_DB, autocommit=True)


@pytest.fixture(scope="session")
def database():
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {TEST_DB}")
    with connect() as conn:
        conn.execute((ROOT / "db" / "init" / "01_schema.sql").read_text())
    yield TEST_DB


@pytest.fixture(scope="session")
def client(database):
    from app.main import app
    from app.security import hash_password

    with connect() as conn:
        for username, display, role in USERS:
            conn.execute(
                "INSERT INTO app_user (username, display_name, role, password_hash) VALUES (%s, %s, %s, %s)",
                (username, display, role, hash_password(PASSWORD)),
            )
        conn.execute(
            "INSERT INTO app_user (username, display_name, role, password_hash, active) VALUES ('retired', 'Retired User', 'admin', %s, false)",
            (hash_password(PASSWORD),),
        )
    with TestClient(app) as c:  # starts the app: creates the audit-log table and triggers
        yield c


_logged_in = {}


@pytest.fixture(scope="session")
def as_user(client):
    """as_user("carlos") -> a test client signed in as that person (signed in once, then reused)."""
    from app.main import app

    def make(username):
        if username not in _logged_in:
            c = TestClient(app)
            response = c.post("/api/auth/login", json={"username": username, "password": PASSWORD})
            assert response.status_code == 200, response.text
            _logged_in[username] = c
        return _logged_in[username]

    return make


# ---------------------------------------------------------------------------
# A small family of made-up tickets, rebuilt before every test.
#
#   INC1000001  P1  network outage          (restricted for team members)
#     INC1000002  P3  printer offline         child of 1
#       INC1000003  P3  label printer jam       child of 2
#   INC1000004  P2  VPN drops (remote)      (restricted)
#   INC1000005  P3  VPN drops (sales)       similar to 4 and 6
#   INC1000006  P4  VPN drops (roaming)     closed, has close notes
#   INC1000007  P3  badge reader broken
#     CHG1000001      replace badge reader    change for incident 7
#       INC1000008  P3  door stays locked       caused by change 1
#   RITM1000001 request item -> SCTASK1000001, SCTASK1000002
# ---------------------------------------------------------------------------
INCIDENTS = [
    ("INC1000001", "P1 - Critical", "New", "Plant 4 network outage", "Total network outage at plant four.", None, None, "Network", "Ana Test", None),
    ("INC1000002", "P3 - Average", "In Progress", "Printer offline at plant 4", "Label printer is offline and cannot print shipping labels.", "INC1000001", None, "Desktop", "Ben Test", None),
    ("INC1000003", "P3 - Average", "New", "Label printer jam", "Paper jam in the label printer tray.", "INC1000002", None, "Desktop", "Ben Test", None),
    ("INC1000004", "P2 - High", "In Progress", "VPN drops for remote staff", "VPN connection drops every hour for remote staff.", None, None, "Network", "Ana Test", None),
    ("INC1000005", "P3 - Average", "New", "VPN drops for sales staff", "VPN connection drops for sales staff during calls.", None, None, "Network", "Cy Test", None),
    ("INC1000006", "P4 - Low", "Closed", "VPN drops when roaming", "VPN connection drops when roaming between offices.", None, None, "Network", "Cy Test", "Updated the VPN client."),
    ("INC1000007", "P3 - Average", "On Hold", "Badge reader broken", "Badge reader at the front door is broken.", None, None, "Facilities", "Di Test", None),
    ("INC1000008", "P3 - Average", "New", "Door stays locked", "Front door stays locked after the badge reader swap.", None, "CHG1000001", "Facilities", "Di Test", None),
]


def seed(conn):
    for number, priority, state, short, desc, parent, caused_by, group, person, notes in INCIDENTS:
        conn.execute(
            "INSERT INTO incident (number, opened_at, short_description, description, assignment_group, assigned_to, "
            "state, priority, parent_incident_ref, caused_by_change_ref, close_notes, updated_at) "
            "VALUES (%s, '2026-10-01 09:00', %s, %s, %s, %s, %s, %s, %s, %s, %s, '2026-10-02 10:00')",
            (number, short, desc, group, person, state, priority, parent, caused_by, notes),
        )
    conn.execute(
        "INSERT INTO change_request (number, opened_at, short_description, description, state, owner_group, incident_ref) "
        "VALUES ('CHG1000001', '2026-10-03 08:00', 'Replace badge reader', 'Swap the broken badge reader.', 'Scheduled', 'Facilities', 'INC1000007')"
    )
    conn.execute(
        "INSERT INTO change_approval (change_number, created_at, approval, state, assignment_group) "
        "VALUES ('CHG1000001', '2026-10-03 09:00', 'Approved', 'Closed', 'CAB')"
    )
    conn.execute(
        "INSERT INTO request_item (number, opened_at, short_description, description, state) "
        "VALUES ('RITM1000001', '2026-10-04 08:00', 'New laptop for new hire', 'Order and prepare a laptop.', 'Open')"
    )
    for task in ("SCTASK1000001", "SCTASK1000002"):
        conn.execute(
            "INSERT INTO request_task (number, opened_at, short_description, description, state, assignment_group, request_item_number) "
            "VALUES (%s, '2026-10-04 09:00', 'Prepare laptop task', 'Image the laptop.', 'Open', 'Desktop', 'RITM1000001')",
            (task,),
        )


@pytest.fixture(autouse=True)
def fresh_tickets(client):
    """Every test starts from the same small set of tickets and an empty audit log."""
    from app import ticket_graph

    with connect() as conn:
        conn.execute(
            "TRUNCATE incident, change_request, change_approval, request_item, request_task, request_item_approval, "
            "ticket_audit, ingest_run, app_audit_log RESTART IDENTITY CASCADE"
        )
        seed(conn)
    ticket_graph.invalidate()
    yield


def pytest_configure(config):
    config.addinivalue_line("markers", "real_ai_pool: use the AI's real (separate) data connection instead of the test shortcut")


@pytest.fixture(autouse=True)
def ai_reads_test_tickets(request, monkeypatch):
    """The older AI and MCP tests only need *some* made-up tickets to read, so they read the test database
    directly. test_ai_data_separation.py is marked real_ai_pool and uses the real isolated connection instead."""
    if request.node.get_closest_marker("real_ai_pool"):
        return
    from app import db

    monkeypatch.setattr(db, "ai_pool", lambda: db.pool)
    monkeypatch.setattr(db, "ai_data_ready", lambda: bool(db.query_one("SELECT EXISTS (SELECT 1 FROM incident) AS e")["e"]))
