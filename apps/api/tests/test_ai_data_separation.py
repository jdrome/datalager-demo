"""The AI assistant reads made-up tickets only; the rest of the app reads the real data.

These tests build the layout used on Render (the made-up tickets in their own schema, `ai_demo`, inside the same
database as the app's tickets) and check that nothing the AI can do reaches the app's tickets. In the throw-away
test database the app's tickets are INC1000001 and so on; the made-up tickets use numbers starting INC9.
Everything here is invented; no real data is used.
"""
import pathlib
import re

import psycopg
import pytest

from app import bootstrap, db, mcp_server
from app.ai import tools
from app.config import Settings, settings

from .conftest import connect

pytestmark = pytest.mark.real_ai_pool
SCHEMA = "ai_demo"
APP_DIR = pathlib.Path(__file__).resolve().parents[1] / "app"
USER = {"id": 1, "role": "project_manager", "username": "amaya"}


@pytest.fixture(scope="module", autouse=True)
def demo_schema(database):
    """Create and fill the made-up-data schema the way the first-start setup does, and point the AI at it."""
    mp = pytest.MonkeyPatch()
    mp.setattr(settings, "ai_demo_schema", SCHEMA)
    with connect() as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        bootstrap.ensure_ai_demo_schema(conn)
    db.close_demo_pool()
    yield
    db.close_demo_pool()
    with connect() as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    mp.undo()


def numbers(rows):
    return [r["number"] for r in rows]


def test_the_ai_connection_sees_only_made_up_tickets():
    ai = numbers(db.ai_query_all("SELECT number FROM incident"))
    assert ai and all(n.startswith("INC9") for n in ai)
    assert "INC1000001" not in ai
    assert "INC1000001" in numbers(db.query_all("SELECT number FROM incident"))  # the app still reads its own


def test_every_ticket_table_and_view_resolves_to_the_made_up_copy():
    for name in db.TICKET_RELATIONS:
        with db.ai_pool().connection() as conn:
            assert db.relation_schema(conn, name) == SCHEMA, name
    assert db.ai_isolation_problem() is None
    assert db.ai_data_ready() is True


def test_the_ai_cannot_even_name_the_apps_people_or_logs():
    for name in ("app_user", "app_audit_log", "feedback_response", "saved_report", "ticket_collab", "ticket_note"):
        assert db.ai_query_all("SELECT to_regclass(%s) AS r", (name,))[0]["r"] is None, name
    assert not db.ai_query_all("SELECT 1 FROM pg_namespace WHERE nspname = 'public' AND nspname = ANY(current_schemas(false))")


def test_the_made_up_schema_has_no_people_tables():
    with connect() as conn:
        tables = {r[0] for r in conn.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = %s", (SCHEMA,))}
    assert "app_user" not in tables and "app_audit_log" not in tables and "incident" in tables


def test_the_isolation_check_fails_closed_when_the_connection_is_too_wide():
    with connect() as conn:  # a plain connection: its search_path includes public
        assert db.ai_isolation_problem(conn)


def test_the_isolation_check_refuses_a_demo_server_that_is_the_real_one(monkeypatch):
    monkeypatch.setattr(settings, "ai_demo_schema", "")
    import os
    for name, value in (("DEMO_PGHOST", os.environ["PGHOST"]), ("DEMO_PGPORT", os.environ["PGPORT"]),
                        ("DEMO_PGDATABASE", os.environ["PGDATABASE"])):
        monkeypatch.setenv(name, value)
    with connect() as conn:
        assert "same database" in db.ai_isolation_problem(conn)


def test_tools_answer_from_made_up_tickets_only():
    assert tools.BY_NAME
    text, is_error, _ = tools.run_tool(USER, "get_overview", {})
    assert not is_error and "INC1000001" not in text
    text, is_error, _ = tools.run_tool(USER, "count_tickets", {"group_by": "none"})
    assert not is_error
    import json
    total = json.loads(text)
    flat = json.dumps(total)
    # the app has 8 incidents + 1 change + 1 item + 2 tasks = 12; the made-up set is far larger
    assert '"count": 12' not in flat and '"total": 12' not in flat


def test_looking_up_an_app_ticket_by_number_finds_nothing():
    for name, args in (("get_ticket", {"number": "INC1000001"}), ("get_ticket_details", {"number": "INC1000001"})):
        if name in tools.BY_NAME:
            text, is_error, _ = tools.run_tool(USER, name, args)
            assert is_error or "Plant 4" not in text
            assert "Plant 4 network outage" not in text


def test_similar_ticket_search_works_in_the_isolated_schema():
    demo_incident = db.ai_query_all("SELECT number FROM incident WHERE state ILIKE 'closed%' ORDER BY number LIMIT 1")[0]["number"]
    text, is_error, summary = tools.run_tool(USER, "find_similar_tickets", {"number": demo_incident})
    assert "INC1000" not in text
    assert "does not exist" not in text  # the similarity() wrapper is found


def test_mcp_tool_calls_use_the_made_up_data():
    reply = mcp_server.handle_message(USER, None, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                   "params": {"name": "get_overview", "arguments": {}}})
    body = reply["result"]["content"][0]["text"]
    assert not reply["result"]["isError"] and "INC1000001" not in body


def test_ai_status_says_demo_and_never_links_tickets(as_user):
    status = as_user("amaya").get("/api/ai/status").json()
    assert status["data_source"] == "demo" and status["link_tickets"] is False


def test_the_core_pages_still_read_the_apps_tickets(as_user):
    found = as_user("amaya").get("/api/tickets", params={"q": "INC1000001"}).json()
    assert "INC1000001" in str(found)
    assert "INC9" not in str(found)


def test_the_ai_cannot_be_switched_to_the_real_data(monkeypatch):
    monkeypatch.setenv("AI_DATA_SOURCE", "live")
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    with pytest.raises(RuntimeError, match="only be 'demo'"):
        Settings().validate()
    monkeypatch.setenv("AI_DATA_SOURCE", "demo")
    Settings().validate()


@pytest.mark.parametrize("bad", ["public", "Ai Demo", "x;drop", "pg_catalog"])
def test_schema_name_is_checked(monkeypatch, bad):
    monkeypatch.setenv("AI_DEMO_SCHEMA", bad)
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    with pytest.raises(RuntimeError, match="AI_DEMO_SCHEMA"):
        Settings().validate()


def test_purge_refuses_when_real_looking_tickets_exist():
    with connect() as conn:
        bootstrap.purge_demo_tickets(conn)
        assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] == 8


def test_purge_clears_only_when_everything_is_made_up():
    with connect() as conn:
        conn.execute("TRUNCATE incident, change_request, change_approval, request_item, request_task, request_item_approval CASCADE")
        conn.execute("INSERT INTO incident (number, opened_at) VALUES ('INC9000001', now())")
        conn.execute("INSERT INTO change_request (number, opened_at) VALUES ('CHG9000001', now())")
        bootstrap.purge_demo_tickets(conn)
        assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM change_request").fetchone()[0] == 0


def test_ai_code_never_touches_the_apps_connection():
    """A guard against someone later wiring the AI to the real tickets: these files may use only the AI's own connection."""
    files = [APP_DIR / "ai" / n for n in ("tools.py", "service.py", "providers.py", "anthropic_provider.py")] + [APP_DIR / "mcp_server.py"]
    for path in files:
        code = path.read_text()
        # the AI must not read the result cache (real chart data) or the team's notes either
        assert not re.search(r"\bcache\.|\bcollab\.|ticket_note|ticket_collab|from \.\. import .*\b(cache|collab)\b", code), path.name
        for forbidden in (r"db\.pool\b", r"db\.query_all", r"db\.query_one", r"db\.execute", r"\bpublic\.", r"db\._demo", r"psycopg\.connect"):
            assert not re.search(forbidden, code), f"{path.name} uses {forbidden}"
    assert "ai_pool" in (APP_DIR / "ai" / "tools.py").read_text()


def test_no_setting_points_the_ai_at_the_real_database():
    code = (APP_DIR / "db.py").read_text()
    body = code[code.index("def ai_pool"):code.index("def ai_query_all")]
    assert "return demo_pool()" in body and "return pool" not in body and "db.pool" not in body
