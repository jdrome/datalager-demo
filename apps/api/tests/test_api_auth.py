"""Sign in, sign out, who am I, change password."""
from fastapi.testclient import TestClient

from tests.conftest import PASSWORD, connect


def fresh_client():
    from app.main import app

    return TestClient(app)


def login(client, username, password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_login_sets_an_http_only_cookie_and_returns_role_pages():
    c = fresh_client()
    r = login(c, "carlos")
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "team_member" and set(body["pages"]) == {"tickets", "learn", "settings"}
    assert body["landing"] == "tickets"
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").json()["username"] == "carlos"


def test_username_is_not_case_sensitive():
    assert login(fresh_client(), "AMAYA").status_code == 200


def test_wrong_password_and_unknown_user_look_the_same():
    wrong = login(fresh_client(), "amaya", "nope-nope-nope")
    unknown = login(fresh_client(), "nobody", "nope-nope-nope")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_deactivated_user_cannot_sign_in():
    assert login(fresh_client(), "retired").status_code == 401


def test_me_requires_sign_in():
    assert fresh_client().get("/api/auth/me").status_code == 401


def test_garbage_cookie_is_rejected():
    c = fresh_client()
    c.cookies.set("access_token", "not.a.token")
    assert c.get("/api/auth/me").status_code == 401


def test_bearer_token_also_works():
    c = fresh_client()
    token = login(c, "admin").cookies["access_token"]
    other = fresh_client()
    assert other.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()["username"] == "admin"


def test_logout_ends_the_session():
    c = fresh_client()
    login(c, "whitney")
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401


def test_failed_login_is_logged_without_the_typed_username():
    login(fresh_client(), "typed-a-password-here", "x-wrong")
    with connect() as conn:
        rows = conn.execute("SELECT action, detail::text FROM app_audit_log WHERE action = 'login_failed'").fetchall()
    assert rows and "typed-a-password-here" not in rows[0][1]


def test_change_password_needs_the_current_password_and_a_long_new_one():
    with connect() as conn:
        from app.security import hash_password
        conn.execute(
            "INSERT INTO app_user (username, display_name, role, password_hash) VALUES ('pwuser', 'Pw User', 'team_member', %s) "
            "ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash",
            (hash_password(PASSWORD),),
        )
    c = fresh_client()
    login(c, "pwuser")
    assert c.post("/api/auth/change-password", json={"current_password": "wrong-wrong-1", "new_password": "a-new-long-password"}).status_code == 400
    assert c.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert c.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "a-new-long-password"}).status_code == 200
    assert login(fresh_client(), "pwuser").status_code == 401
    assert login(fresh_client(), "pwuser", "a-new-long-password").status_code == 200
