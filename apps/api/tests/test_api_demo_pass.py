"""Temporary presentation access (QR code): sign-in, expiry, revocation, and what the guest may and may not do."""
import datetime as dt

import pytest
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, connect

PASS = "unit-test-pass-value-1234567890"


@pytest.fixture(autouse=True)
def pass_on(monkeypatch):
    from app import demo_pass
    from app.config import settings
    from app.routers import auth

    monkeypatch.setattr(settings, "demo_pass_sha256", demo_pass.fingerprint(PASS))
    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2))
    monkeypatch.setattr(settings, "demo_pass_username", "audience")
    auth.clear_login_limits()
    with connect() as conn:
        conn.execute("DELETE FROM app_audit_log WHERE user_id IN (SELECT id FROM app_user WHERE username = 'audience')")
        conn.execute("DELETE FROM app_user WHERE username = 'audience'")
    yield
    with connect() as conn:
        conn.execute("DELETE FROM app_audit_log WHERE user_id IN (SELECT id FROM app_user WHERE username = 'audience')")
        conn.execute("DELETE FROM app_user WHERE username = 'audience'")
    auth.clear_login_limits()


def fresh():
    from app.main import app

    return TestClient(app)


def enter(c=None, value=PASS):
    c = c or fresh()
    return c, c.post("/api/auth/demo-pass", json={"token": value})


def numbers(c, **params):
    r = c.get("/api/tickets", params={"limit": 200, **params})
    assert r.status_code == 200
    return {t["ticket_number"] for t in r.json()["items"]}


def test_a_valid_pass_signs_in_the_low_privilege_account():
    c, r = enter()
    assert r.status_code == 200
    body = r.json()
    assert body["username"] == "audience" and body["role"] == "process_excellence"
    assert set(body["pages"]) == {"home", "dashboards", "reports", "tickets", "learn", "settings"} and body["landing"] == "home"
    assert "ai" not in body["pages"]
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").json()["username"] == "audience"


def test_the_account_has_no_password_so_it_cannot_sign_in_any_other_way():
    enter()
    r = fresh().post("/api/auth/login", json={"username": "audience", "password": PASSWORD})
    assert r.status_code == 401


def test_wrong_pass_is_refused_and_repeated_guessing_is_blocked():
    for _ in range(10):
        assert enter(value="wrong-pass-value")[1].status_code == 403
    assert enter(value="wrong-pass-value")[1].status_code == 429
    assert enter()[1].status_code == 429  # blocked for this address, even with the right pass, until the window passes


def test_correct_passes_are_not_counted_so_a_whole_room_can_enter():
    for _ in range(25):
        assert enter()[1].status_code == 200


def test_after_the_end_time_entry_is_refused_with_a_clear_message(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1))
    r = enter()[1]
    assert r.status_code == 410 and r.json()["detail"] == "This presentation access has ended."


def test_an_open_session_ends_when_the_pass_ends(monkeypatch):
    from app.config import settings

    c, _ = enter()
    assert c.get("/api/tickets").status_code == 200
    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1))
    r = c.get("/api/tickets")
    assert r.status_code == 401 and r.json()["detail"] == "This presentation access has ended."


def test_the_session_token_never_outlives_the_pass(monkeypatch):
    import jwt

    from app.config import settings

    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=10))
    c, _ = enter()
    claims = jwt.decode(c.cookies["access_token"], settings.jwt_secret, algorithms=["HS256"])
    assert claims["exp"] <= (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=10, seconds=5)).timestamp()
    assert claims["pass"] is True


def test_no_session_lasts_longer_than_the_session_cap(monkeypatch):
    import jwt

    from app import demo_pass
    from app.config import settings

    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=5))
    c, _ = enter()
    claims = jwt.decode(c.cookies["access_token"], settings.jwt_secret, algorithms=["HS256"])
    limit = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=demo_pass.SESSION_MAX_HOURS, seconds=5)
    assert claims["exp"] <= limit.timestamp()


def test_switching_the_pass_off_ends_open_sessions_and_blocks_new_ones(monkeypatch):
    from app.config import settings

    c, _ = enter()
    monkeypatch.setattr(settings, "demo_pass_sha256", "")
    assert c.get("/api/tickets").status_code == 401
    assert enter()[1].status_code == 410  # the same friendly message for any pass once it is off


def test_deactivating_the_account_ends_sessions_at_once():
    c, _ = enter()
    with connect() as conn:
        conn.execute("UPDATE app_user SET active = false WHERE username = 'audience'")
    assert c.get("/api/auth/me").status_code == 401
    assert enter()[1].status_code == 503


def test_the_pass_will_not_open_an_account_with_a_password_or_a_stronger_role():
    from app.security import hash_password

    with connect() as conn:
        conn.execute("INSERT INTO app_user (username, display_name, role, password_hash) VALUES ('audience', 'x', 'admin', %s)", (hash_password(PASSWORD),))
    assert enter()[1].status_code == 503
    with connect() as conn:
        conn.execute("UPDATE app_user SET role = 'process_excellence' WHERE username = 'audience'")  # still has a password
    assert enter()[1].status_code == 503


def test_the_guest_sees_what_process_excellence_sees_including_p1_and_p2():
    c, _ = enter()
    assert {"INC1000001", "INC1000004", "INC1000005"} <= numbers(c)
    assert c.get("/api/tickets/INC1000001").status_code == 200
    assert c.get("/api/summary").status_code == 200
    assert c.get("/api/dashboards").status_code == 200
    assert c.get("/api/reports/sources").status_code == 200


def test_the_guest_can_never_reach_the_ai_assistant_which_costs_money():
    c, _ = enter()
    assert c.get("/api/ai/status").status_code == 403
    assert c.get("/api/ai/history").status_code == 403
    assert c.post("/api/ai/ask", json={"question": "How many tickets are open?"}).status_code == 403
    assert c.get("/api/mcp-tokens").status_code == 403


def test_the_guest_cannot_open_admin_only_pages():
    c, _ = enter()
    for path in ("/api/import/types", "/api/sso-users"):
        assert c.get(path).status_code == 403, path


def test_the_guest_is_view_only_apart_from_display_preferences():
    c, _ = enter()
    note = c.post("/api/tickets/INC1000005/collaboration", json={"collaboration_status": "in_progress"})
    assert note.status_code == 403 and "view-only" in note.json()["detail"]
    assert c.post("/api/feedback", json={"version": 1, "answers": {}}).status_code == 403
    assert c.post("/api/reports/saved", json={"name": "x", "config": {}}).status_code == 403
    assert c.post("/api/reports/saved/1/send").status_code == 403
    assert c.put("/api/profile/avatar", content=b"x").status_code == 403
    assert c.put("/api/prefs/theme", json={"value": "dark"}).status_code != 403


def test_normal_sign_in_and_writing_are_unchanged_by_the_pass():
    carlos = fresh()
    assert carlos.post("/api/auth/login", json={"username": "carlos", "password": PASSWORD}).status_code == 200
    r = carlos.post("/api/tickets/INC1000005/collaboration", json={"collaboration_status": "in_progress"})
    assert r.status_code == 200


def test_protected_routes_still_need_a_session():
    c = fresh()
    assert c.get("/api/tickets").status_code == 401
    assert c.get("/api/auth/me").status_code == 401


def test_the_pass_is_never_written_to_the_audit_log():
    enter(value="wrong-pass-value")
    enter()
    with connect() as conn:
        rows = conn.execute("SELECT action, detail::text FROM app_audit_log").fetchall()
    assert any(a == "login" and "demo_pass" in d for a, d in rows)
    assert not any(PASS in (d or "") or "wrong-pass-value" in (d or "") for _, d in rows)


def test_a_far_future_or_missing_end_time_is_refused_at_start_up(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "demo_pass_expires_at", None)
    with pytest.raises(RuntimeError):
        settings.validate()
    monkeypatch.setattr(settings, "demo_pass_expires_at", dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=60))
    with pytest.raises(RuntimeError):
        settings.validate()
