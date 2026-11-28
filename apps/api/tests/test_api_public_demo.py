"""Public portfolio demo (PUBLIC_DEMO=true): no sign-in, made-up tickets only, AI and every outward path off."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, connect


@pytest.fixture(autouse=True)
def demo_on(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "public_demo", True)
    with connect() as conn:
        conn.execute("DELETE FROM app_user WHERE username = 'guest'")
    yield
    with connect() as conn:
        conn.execute("DELETE FROM app_user WHERE username = 'guest'")


def fresh():
    from app.main import app

    return TestClient(app)


def enter(c=None):
    c = c or fresh()
    return c, c.post("/api/auth/public-demo")


# ---- visitors get in without signing in, as a low-privilege guest ----

def test_opening_the_demo_signs_in_a_low_privilege_guest_with_no_credentials():
    c, r = enter()
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "guest" and body["role"] == "process_excellence" and body["public_demo"] is True
    assert set(body["pages"]) == {"home", "dashboards", "reports", "tickets", "learn", "settings"}
    assert "ai" not in body["pages"] and "import" not in body["pages"]
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").json()["username"] == "guest"


def test_the_guest_can_use_the_data_pages():
    c, _ = enter()
    assert c.get("/api/tickets").status_code == 200
    assert c.get("/api/summary").status_code == 200
    assert c.get("/api/dashboards").status_code == 200
    assert c.get("/api/reports/sources").status_code == 200


def test_the_session_is_capped_at_the_session_length():
    import jwt

    from app import public_demo
    from app.config import settings

    c, _ = enter()
    claims = jwt.decode(c.cookies["access_token"], settings.jwt_secret, algorithms=["HS256"])
    limit = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=public_demo.SESSION_HOURS, seconds=5)
    assert claims["exp"] <= limit.timestamp() and claims["pass"] is True


def test_the_entry_point_does_not_exist_when_the_mode_is_off(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "public_demo", False)
    assert enter()[1].status_code == 404
    assert fresh().get("/api/tickets").status_code == 401  # normal sites still need a sign-in


def test_protected_routes_still_need_a_session():
    c = fresh()
    assert c.get("/api/tickets").status_code == 401
    assert c.get("/api/auth/me").status_code == 401


# ---- the guest is view-only, and cannot reach anything that costs money or leaves the site ----

def test_the_guest_is_view_only_with_no_exceptions_not_even_preferences():
    c, _ = enter()
    r = c.post("/api/tickets/INC1000005/collaboration", json={"collaboration_status": "in_progress"})
    assert r.status_code == 403 and "view-only" in r.json()["detail"]
    assert c.post("/api/feedback", json={"version": 1, "answers": {}}).status_code == 403
    assert c.post("/api/reports/saved", json={"name": "x", "config": {}}).status_code == 403
    assert c.post("/api/reports/saved/1/send").status_code == 403
    assert c.put("/api/profile/avatar", content=b"x").status_code == 403
    assert c.post("/api/auth/change-password", json={"current_password": "x", "new_password": "y" * 12}).status_code == 403
    # Every visitor shares this one account, so even a preference must not be saved where strangers could see it.
    r = c.put("/api/prefs/report_email", json={"value": "someone@example.com"})
    assert r.status_code == 403 and "view-only" in r.json()["detail"]
    assert c.put("/api/prefs/theme", json={"value": "dark"}).status_code == 403
    assert c.get("/api/prefs").status_code == 200  # reading is fine


def test_the_guest_can_never_reach_the_ai_assistant_import_or_access_tokens():
    c, _ = enter()
    assert c.get("/api/ai/status").status_code == 403
    assert c.post("/api/ai/ask", json={"question": "How many tickets are open?"}).status_code == 403
    assert c.get("/api/mcp-tokens").status_code == 403
    assert c.get("/api/import/types").status_code == 403
    assert c.get("/api/sso-users").status_code == 403


def test_the_settings_force_every_outward_path_off_even_if_the_host_turns_them_on(monkeypatch):
    from app.config import Settings

    for name, value in {
        "PUBLIC_DEMO": "true", "AI_ENABLED": "true", "ANTHROPIC_API_KEY": "sk-test-not-real", "AI_DEMO_SCHEMA": "ai_demo",
        "MCP_ENABLED": "true", "REPORT_SCHEDULER_ENABLED": "true", "SMTP_HOST": "smtp.example.com", "SMTP_FROM": "a@example.com",
        "SMTP_PASSWORD": "not-real", "MICROSOFT_CLIENT_ID": "x", "MICROSOFT_TENANT_ID": "y", "MICROSOFT_CLIENT_SECRET": "z",
        "DEMO_PASS_SHA256": "a" * 64, "DEMO_PASS_EXPIRES_AT": "2030-01-01T00:00:00Z",
    }.items():
        monkeypatch.setenv(name, value)
    s = Settings()
    assert s.public_demo is True
    assert not s.ai_enabled and s.anthropic_api_key == "" and s.ai_demo_schema == ""
    assert not s.mcp_enabled and not s.report_scheduler_enabled
    assert s.smtp_host == "" and s.smtp_from == "" and s.smtp_password == ""
    assert not (s.microsoft_client_id or s.microsoft_tenant_id or s.microsoft_client_secret)
    assert s.demo_pass_sha256 == "" and s.demo_pass_expires_at is None
    s.validate()  # and the switched-off pass does not trip the start-up checks


def test_no_ai_provider_is_ever_created_in_the_public_demo(monkeypatch):
    """Even with a key present in the environment, the settings in this mode leave the provider switched off."""
    from app.ai import providers
    from app.config import Settings

    monkeypatch.setenv("PUBLIC_DEMO", "true")
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(providers, "settings", Settings())
    monkeypatch.setattr(providers, "_cached", None)
    monkeypatch.setattr(providers, "_override", None)
    assert providers.get_provider() is None


# ---- no other way in ----

def test_password_sign_in_is_turned_off_even_with_a_correct_password():
    c = fresh()
    r = c.post("/api/auth/login", json={"username": "amaya", "password": PASSWORD})
    assert r.status_code == 403 and "set-cookie" not in r.headers
    assert c.get("/api/auth/me").status_code == 401


def test_a_normal_sign_in_token_is_refused_while_the_demo_is_on(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "public_demo", False)
    c = fresh()
    assert c.post("/api/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200
    monkeypatch.setattr(settings, "public_demo", True)
    assert c.get("/api/auth/me").status_code == 401  # the token is genuine, but this is a demo-only site
    assert c.get("/api/import/types").status_code == 401


def test_a_guest_session_token_for_any_other_account_is_refused():
    from app.config import settings
    from app.security import create_pass_token

    with connect() as conn:
        uid = conn.execute("SELECT id FROM app_user WHERE username = 'admin'").fetchone()[0]
    end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    c = fresh()
    c.cookies.set("access_token", create_pass_token(uid, settings.jwt_secret, end, 1))
    assert c.get("/api/auth/me").status_code == 401


def test_the_guest_account_has_no_password_and_will_not_open_a_stronger_one():
    from app.security import hash_password

    enter()
    r = fresh().post("/api/auth/login", json={"username": "guest", "password": PASSWORD})
    assert r.status_code == 403
    with connect() as conn:
        conn.execute("UPDATE app_user SET password_hash = %s WHERE username = 'guest'", (hash_password(PASSWORD),))
    assert enter()[1].status_code == 503
    with connect() as conn:
        conn.execute("UPDATE app_user SET password_hash = NULL, role = 'admin' WHERE username = 'guest'")
    assert enter()[1].status_code == 503


def test_deactivating_the_guest_ends_sessions_at_once():
    c, _ = enter()
    with connect() as conn:
        conn.execute("UPDATE app_user SET active = false WHERE username = 'guest'")
    assert c.get("/api/auth/me").status_code == 401
    assert enter()[1].status_code == 503


# ---- the guard that keeps real data and real accounts out ----

def test_the_database_guard_refuses_real_looking_tickets_and_password_accounts():
    from app import public_demo

    # The shared test database holds INC1000001 and friends (not 9xxxxxx numbers) and accounts with passwords.
    assert "not made-up" in public_demo.unsafe_reason(lambda sql, params=(): "FROM incident" in sql)
    assert "accounts" in public_demo.unsafe_reason(lambda sql, params=(): "app_user" in sql)
    assert public_demo.unsafe_reason(lambda sql, params=(): False) is None
    with pytest.raises(RuntimeError, match="not made-up"):
        public_demo.check_database()


def test_the_app_refuses_to_start_on_a_database_that_is_not_made_up_data_only():
    from app.main import app

    with pytest.raises(RuntimeError, match="PUBLIC_DEMO"):
        with TestClient(app):
            pass


def test_first_start_loads_made_up_tickets_and_no_accounts_and_is_repeatable(monkeypatch):
    from app import bootstrap

    name = "datalager_public_demo_e2e"
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    try:
        monkeypatch.setenv("PGDATABASE", name)
        monkeypatch.setenv("DEMO_USER_PASSWORD", "a-long-demo-password")  # ignored in this mode
        monkeypatch.setenv("SEED_DEMO_DATA", "false")
        bootstrap.main()
        bootstrap.main()  # a restart changes nothing
        with connect(name) as conn:
            assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] > 100
            assert conn.execute("SELECT count(*) FROM incident WHERE number !~ '^INC9[0-9]{6}$'").fetchone()[0] == 0
            assert conn.execute("SELECT count(*) FROM app_user").fetchone()[0] == 0
            assert conn.execute("SELECT to_regclass('ai_demo.incident')").fetchone()[0] is None
    finally:
        with connect("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_first_start_stops_without_deleting_anything_when_real_looking_tickets_exist(monkeypatch):
    from app import bootstrap

    name = "datalager_public_demo_guard"
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    try:
        monkeypatch.setenv("PGDATABASE", name)
        with connect(name) as conn:
            conn.execute(bootstrap.SCHEMA.read_text())
            conn.execute("INSERT INTO incident (number, short_description) VALUES ('INC0012345', 'a stand-in for a real ticket')")
        with pytest.raises(SystemExit):
            bootstrap.main()
        with connect(name) as conn:
            assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] == 1
    finally:
        with connect("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_the_render_blueprint_has_no_database_and_no_secret_values():
    """Plain-text checks (the test tools have no YAML reader): one free web service, DATABASE_URL typed into Render."""
    import re

    from tests.conftest import ROOT

    text = (ROOT / "render.yaml").read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))  # comments may name what to avoid
    assert re.search(r"key: PUBLIC_DEMO\s+value: \"true\"", code) and re.search(r"key: AI_ENABLED\s+value: \"false\"", code)
    # The database is on Neon: no database block, and DATABASE_URL is a secret Render asks for (never a value in Git).
    assert "databases:" not in code and "fromDatabase" not in code
    assert re.search(r"key: DATABASE_URL\s+sync: false", code)
    assert "plan: free" in code
    for forbidden in ("ANTHROPIC_API_KEY", "DEMO_USER_PASSWORD", "SMTP_", "MICROSOFT_", "AI_DEMO_SCHEMA", "postgres://", "postgresql://"):
        assert forbidden not in code
