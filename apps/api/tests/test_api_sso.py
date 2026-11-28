"""Sign in with Microsoft. Microsoft is replaced by a fake that signs tokens with a throw-away key,
so every check of "is this really Microsoft saying this" runs for real, with no network."""
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm

from app import microsoft
from app.config import settings
from app.routers import microsoft_signin
from tests.conftest import connect

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
ISSUER = f"https://login.microsoftonline.com/{TENANT}/v2.0"


class FakeMicrosoft:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update(kid="k1", use="sig", alg="RS256")
        self.jwk = jwk

    def token(self, key=None, **overrides):
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": CLIENT, "tid": TENANT, "sub": "sub-1", "oid": "oid-1",
                  "email": "pat@example.org", "name": "Pat Example", "nonce": "?", "iat": now, "exp": now + 600}
        claims.update(overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, key or self.key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def ms(monkeypatch):
    fake = FakeMicrosoft()
    monkeypatch.setattr(settings, "microsoft_client_id", CLIENT)
    monkeypatch.setattr(settings, "microsoft_tenant_id", TENANT)
    monkeypatch.setattr(settings, "microsoft_client_secret", "fake-secret")
    monkeypatch.setattr(settings, "microsoft_redirect_uri", "")
    monkeypatch.setattr(microsoft, "fetch_keys", lambda: {"keys": [fake.jwk]})
    microsoft.clear_key_cache()
    microsoft_signin.clear_limits()
    with connect() as conn:
        conn.execute("DELETE FROM sso_approved")
        conn.execute("DELETE FROM app_audit_log WHERE user_id IN (SELECT id FROM app_user WHERE password_hash IS NULL)")
        conn.execute("DELETE FROM app_user WHERE password_hash IS NULL")
    yield fake
    microsoft_signin.clear_limits()


def approve(email="pat@example.org", role="project_manager", name="Pat Example"):
    with connect() as conn:
        conn.execute("INSERT INTO sso_approved (email, display_name, role) VALUES (%s, %s, %s)", (email, name, role))


def sign_in(ms, monkeypatch, token_key=None, **claims):
    """Run the whole browser journey. Returns (browser, callback response)."""
    from app.main import app
    browser = TestClient(app)
    start = browser.get("/api/auth/microsoft/login", follow_redirects=False)
    query = parse_qs(urlparse(start.headers["location"]).query)
    token = ms.token(key=token_key, nonce=claims.pop("nonce", query["nonce"][0]), **claims)
    monkeypatch.setattr(microsoft, "exchange_code", lambda code, redirect, verifier: token)
    done = browser.get("/api/auth/microsoft/callback",
                       params={"code": "abc", "state": claims.pop("state", query["state"][0])}, follow_redirects=False)
    return browser, done


def error_of(response):
    return parse_qs(urlparse(response.headers["location"]).query).get("sso_error", [None])[0]


# ---------------------------------------------------------------- switch and the start of the journey
def test_buttons_follow_the_settings(client, ms, monkeypatch):
    assert client.get("/api/auth/providers").json() == {"microsoft": True}
    monkeypatch.setattr(settings, "microsoft_client_secret", "")
    assert client.get("/api/auth/providers").json() == {"microsoft": False}
    monkeypatch.setattr(settings, "microsoft_client_secret", "x")
    monkeypatch.setattr(settings, "microsoft_tenant_id", "contoso.onmicrosoft.com")  # must be the tenant ID
    assert client.get("/api/auth/providers").json() == {"microsoft": False}


def test_when_off_the_start_page_just_returns_to_login(client, monkeypatch):
    monkeypatch.setattr(settings, "microsoft_client_secret", "")
    response = client.get("/api/auth/microsoft/login", follow_redirects=False)
    assert error_of(response) == "disabled"


def test_the_trip_to_microsoft_carries_state_nonce_and_pkce(client, ms):
    response = client.get("/api/auth/microsoft/login", follow_redirects=False)
    url = urlparse(response.headers["location"])
    q = {k: v[0] for k, v in parse_qs(url.query).items()}
    assert url.netloc == "login.microsoftonline.com" and url.path == f"/{TENANT}/oauth2/v2.0/authorize"
    assert q["client_id"] == CLIENT and q["response_type"] == "code" and q["code_challenge_method"] == "S256"
    assert q["redirect_uri"].endswith("/api/auth/microsoft/callback") and "client_secret" not in q
    assert len(q["state"]) >= 32 and len(q["nonce"]) >= 32
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/api/auth/microsoft" in cookie


def test_pkce_verifier_matches_the_challenge(ms, monkeypatch):
    from app.main import app
    browser = TestClient(app)
    start = browser.get("/api/auth/microsoft/login", follow_redirects=False)
    q = parse_qs(urlparse(start.headers["location"]).query)
    seen = {}

    def spy(code, redirect, verifier):
        seen["verifier"], seen["redirect"] = verifier, redirect
        return ms.token(nonce=q["nonce"][0])

    monkeypatch.setattr(microsoft, "exchange_code", spy)
    approve()
    browser.get("/api/auth/microsoft/callback", params={"code": "abc", "state": q["state"][0]}, follow_redirects=False)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(seen["verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == q["code_challenge"][0]
    assert seen["redirect"] == q["redirect_uri"][0]


# ---------------------------------------------------------------- a normal sign-in
def test_an_approved_person_signs_in_with_their_approved_role(ms, monkeypatch):
    approve(role="project_manager")
    browser, done = sign_in(ms, monkeypatch)
    assert done.status_code == 303 and error_of(done) is None
    me = browser.get("/api/auth/me").json()
    assert me["username"] == "pat@example.org" and me["role"] == "project_manager" and "ai" in me["pages"]
    with connect() as conn:
        assert conn.execute("SELECT password_hash FROM app_user WHERE username = 'pat@example.org'").fetchone()[0] is None
        assert conn.execute("SELECT oid FROM sso_approved").fetchone()[0] == "oid-1"
        assert conn.execute("SELECT detail FROM app_audit_log WHERE action = 'login' ORDER BY id DESC").fetchone()[0] == {"method": "microsoft"}


def test_the_email_is_matched_ignoring_capital_letters(ms, monkeypatch):
    approve(email="pat@example.org")
    _, done = sign_in(ms, monkeypatch, email="Pat@Example.ORG")
    assert error_of(done) is None


def test_a_microsoft_only_account_cannot_sign_in_with_a_password(client, ms, monkeypatch):
    approve()
    sign_in(ms, monkeypatch)
    assert client.post("/api/auth/login", json={"username": "pat@example.org", "password": "anything-long-1"}).status_code == 401


def test_the_list_decides_the_role_every_time(ms, monkeypatch):
    approve(role="project_manager")
    sign_in(ms, monkeypatch)
    with connect() as conn:
        conn.execute("UPDATE sso_approved SET role = 'team_member'")
    browser, _ = sign_in(ms, monkeypatch)
    assert browser.get("/api/auth/me").json()["role"] == "team_member"


# ---------------------------------------------------------------- who is turned away
def test_someone_not_on_the_list_is_refused_and_recorded(ms, monkeypatch):
    browser, done = sign_in(ms, monkeypatch, email="stranger@example.org")
    assert error_of(done) == "not_approved"
    assert browser.get("/api/auth/me").status_code == 401
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM app_user WHERE username = 'stranger@example.org'").fetchone()[0] == 0
        detail = conn.execute("SELECT detail FROM app_audit_log WHERE action = 'sso_denied'").fetchone()[0]
    assert detail == {"reason": "not_approved", "email": "stranger@example.org"}


def test_a_different_person_with_the_same_email_is_refused(ms, monkeypatch):
    approve()
    sign_in(ms, monkeypatch, oid="oid-1")
    _, done = sign_in(ms, monkeypatch, oid="oid-2")
    assert error_of(done) == "identity_mismatch"


def test_removed_or_disabled_people_cannot_sign_in(ms, monkeypatch):
    approve()
    sign_in(ms, monkeypatch)
    with connect() as conn:
        conn.execute("UPDATE app_user SET active = false WHERE username = 'pat@example.org'")
    browser, done = sign_in(ms, monkeypatch)
    assert error_of(done) == "disabled" and browser.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("override, expected", [
    ({"aud": "someone-elses-app"}, "failed"),
    ({"iss": "https://login.microsoftonline.com/99999999-9999-9999-9999-999999999999/v2.0"}, "failed"),
    ({"tid": "99999999-9999-9999-9999-999999999999"}, "failed"),
    ({"exp": int(time.time()) - 3600}, "expired"),
    ({"nonce": "not-the-one-we-sent"}, "failed"),
    ({"oid": None}, "failed"),
    ({"email": None, "preferred_username": None}, "failed"),
    ({"email": "not-an-email"}, "failed"),
])
def test_tokens_that_are_wrong_in_any_way_are_refused(ms, monkeypatch, override, expected):
    approve()
    browser, done = sign_in(ms, monkeypatch, **override)
    assert error_of(done) == expected
    assert browser.get("/api/auth/me").status_code == 401


def test_a_token_signed_with_someone_elses_key_is_refused(ms, monkeypatch):
    approve()
    forger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    browser, done = sign_in(ms, monkeypatch, token_key=forger)
    assert error_of(done) == "failed" and browser.get("/api/auth/me").status_code == 401


def test_an_unsigned_token_is_refused(ms, monkeypatch):
    approve()
    from app.main import app
    browser = TestClient(app)
    start = browser.get("/api/auth/microsoft/login", follow_redirects=False)
    q = parse_qs(urlparse(start.headers["location"]).query)
    now = int(time.time())
    unsigned = jwt.encode({"iss": ISSUER, "aud": CLIENT, "tid": TENANT, "sub": "s", "oid": "o", "email": "pat@example.org",
                           "nonce": q["nonce"][0], "iat": now, "exp": now + 600}, key=None, algorithm="none")
    monkeypatch.setattr(microsoft, "exchange_code", lambda *a: unsigned)
    done = browser.get("/api/auth/microsoft/callback", params={"code": "x", "state": q["state"][0]}, follow_redirects=False)
    assert error_of(done) == "failed"


def test_state_must_match_and_a_missing_cookie_is_refused(ms, monkeypatch):
    approve()
    from app.main import app
    browser = TestClient(app)
    start = browser.get("/api/auth/microsoft/login", follow_redirects=False)
    q = parse_qs(urlparse(start.headers["location"]).query)
    monkeypatch.setattr(microsoft, "exchange_code", lambda *a: ms.token(nonce=q["nonce"][0]))
    wrong = browser.get("/api/auth/microsoft/callback", params={"code": "x", "state": "forged"}, follow_redirects=False)
    assert error_of(wrong) == "failed"
    no_cookie = TestClient(app).get("/api/auth/microsoft/callback", params={"code": "x", "state": q["state"][0]}, follow_redirects=False)
    assert error_of(no_cookie) == "expired"


def test_cancelling_at_microsoft_returns_politely(ms):
    from app.main import app
    done = TestClient(app).get("/api/auth/microsoft/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert error_of(done) == "cancelled"


def test_repeated_failures_from_one_address_are_blocked(ms, monkeypatch):
    from app.main import app
    for _ in range(20):
        TestClient(app).get("/api/auth/microsoft/callback", params={"code": "x", "state": "y"}, follow_redirects=False)
    approve()
    _, done = sign_in(ms, monkeypatch)
    assert error_of(done) == "blocked"


# ---------------------------------------------------------------- the administrators' list
def test_only_administrators_manage_the_list(as_user):
    for who in ("amaya", "whitney", "carlos"):
        assert as_user(who).get("/api/sso-users").status_code == 403
        assert as_user(who).post("/api/sso-users", json={"email": "a@b.co", "display_name": "A", "role": "admin"}).status_code == 403
    assert as_user("admin").get("/api/sso-users").status_code == 200


def test_an_administrator_approves_changes_and_removes(as_user, ms, monkeypatch):
    admin = as_user("admin")
    added = admin.post("/api/sso-users", json={"email": " Pat@Example.org ", "display_name": "Pat", "role": "process_excellence"})
    assert added.status_code == 200
    assert admin.post("/api/sso-users", json={"email": "pat@example.org", "display_name": "Pat", "role": "admin"}).status_code == 409
    row = admin.get("/api/sso-users").json()["users"][0]
    assert row["email"] == "pat@example.org" and row["role"] == "process_excellence" and row["signed_in"] is False

    browser, _ = sign_in(ms, monkeypatch)
    assert browser.get("/api/auth/me").json()["role"] == "process_excellence"
    assert admin.patch(f"/api/sso-users/{row['id']}", json={"role": "team_member"}).status_code == 200
    assert browser.get("/api/auth/me").json()["role"] == "team_member"  # takes effect on the open session

    assert admin.delete(f"/api/sso-users/{row['id']}").status_code == 200
    assert browser.get("/api/auth/me").status_code == 401  # their open session ends
    assert admin.get("/api/sso-users").json()["users"] == []
    with connect() as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM app_audit_log WHERE action LIKE 'sso_user_%' ORDER BY id")]
    assert actions == ["sso_user_approved", "sso_user_changed", "sso_user_removed"]


def test_bad_input_is_rejected(as_user):
    admin = as_user("admin")
    assert admin.post("/api/sso-users", json={"email": "nope", "display_name": "A", "role": "admin"}).status_code == 422
    assert admin.post("/api/sso-users", json={"email": "a@b.co", "display_name": "A", "role": "emperor"}).status_code == 422
    assert admin.patch("/api/sso-users/99999", json={"role": "admin"}).status_code == 404
    assert admin.delete("/api/sso-users/99999").status_code == 404


def test_an_administrator_cannot_remove_or_demote_their_own_approval(as_user, ms, monkeypatch):
    approve(email="boss@example.org", role="admin", name="Boss")
    boss, _ = sign_in(ms, monkeypatch, email="boss@example.org", oid="oid-boss")
    own = boss.get("/api/sso-users").json()["own_id"]
    assert own is not None
    assert boss.delete(f"/api/sso-users/{own}").status_code == 409
    assert boss.patch(f"/api/sso-users/{own}", json={"role": "team_member"}).status_code == 409


def test_re_approving_someone_who_was_removed_switches_them_back_on(as_user, ms, monkeypatch):
    admin = as_user("admin")
    row_id = admin.post("/api/sso-users", json={"email": "pat@example.org", "display_name": "Pat", "role": "project_manager"}).json()["id"]
    sign_in(ms, monkeypatch)
    admin.delete(f"/api/sso-users/{row_id}")
    admin.post("/api/sso-users", json={"email": "pat@example.org", "display_name": "Pat", "role": "project_manager"})
    browser, done = sign_in(ms, monkeypatch)
    assert error_of(done) is None and browser.get("/api/auth/me").status_code == 200


# ---------------------------------------------------------------- linking to an existing account
def test_a_linked_approval_signs_in_to_the_existing_account(as_user, ms, monkeypatch):
    admin = as_user("admin")
    offered = [a["username"] for a in admin.get("/api/sso-users").json()["accounts"]]
    assert "amaya" in offered
    added = admin.post("/api/sso-users", json={"email": "pat@example.org", "display_name": "Amaya", "role": "project_manager", "link_username": "amaya"})
    assert added.status_code == 200
    assert "amaya" not in [a["username"] for a in admin.get("/api/sso-users").json()["accounts"]]  # one link per account

    browser, done = sign_in(ms, monkeypatch)
    assert error_of(done) is None
    me = browser.get("/api/auth/me").json()
    assert me["username"] == "amaya" and me["role"] == "project_manager"
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM app_user WHERE username = 'pat@example.org'").fetchone()[0] == 0
        assert conn.execute("SELECT password_hash FROM app_user WHERE username = 'amaya'").fetchone()[0] is not None  # password still works

    row = admin.get("/api/sso-users").json()["users"][0]
    assert admin.delete(f"/api/sso-users/{row['id']}").status_code == 200
    with connect() as conn:  # removing the link must not switch the real account off
        assert conn.execute("SELECT active FROM app_user WHERE username = 'amaya'").fetchone()[0] is True


def test_bad_or_repeated_links_are_refused(as_user, ms):
    admin = as_user("admin")
    body = {"email": "pat@example.org", "display_name": "Pat", "role": "project_manager"}
    assert admin.post("/api/sso-users", json={**body, "link_username": "nobody"}).status_code == 422
    assert admin.post("/api/sso-users", json={**body, "link_username": "amaya"}).status_code == 200
    assert admin.post("/api/sso-users", json={**body, "email": "other@example.org", "link_username": "amaya"}).status_code == 409
