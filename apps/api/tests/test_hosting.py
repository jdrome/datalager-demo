"""Hosting features: sign-in rate limit, security headers, web-app serving, first-start setup."""
import os
import time

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import bootstrap, db
from app.frontend import mount_frontend
from app.ratelimit import FailureLimiter
from app.routers import auth as auth_router
from tests.conftest import PASSWORD, TEST_DB, connect


@pytest.fixture(autouse=True)
def reset_limits():
    auth_router.clear_login_limits()
    yield
    auth_router.clear_login_limits()


def new_client():
    from app.main import app

    return TestClient(app)


# ---- rate limiter ----

def test_limiter_blocks_after_the_limit_and_recovers_when_failures_age_out():
    now = [0.0]
    limiter = FailureLimiter(3, 60, clock=lambda: now[0])
    for _ in range(3):
        assert not limiter.blocked("k")
        limiter.record("k")
    assert limiter.blocked("k") and not limiter.blocked("other")
    now[0] = 61
    assert not limiter.blocked("k")


def test_limiter_reset_forgets_failures():
    limiter = FailureLimiter(2, 60)
    limiter.record("k"); limiter.record("k")
    limiter.reset("k")
    assert not limiter.blocked("k")


def test_repeated_wrong_passwords_are_blocked_even_for_the_right_password():
    c = new_client()
    for _ in range(5):
        assert c.post("/api/auth/login", json={"username": "amaya", "password": "wrong-wrong-1"}).status_code == 401
    blocked = c.post("/api/auth/login", json={"username": "amaya", "password": PASSWORD})
    assert blocked.status_code == 429 and "Too many" in blocked.json()["detail"]
    # Someone else from the same address can still sign in (per-person limit, not a lock-out of everyone).
    assert c.post("/api/auth/login", json={"username": "carlos", "password": PASSWORD}).status_code == 200


def test_a_successful_sign_in_clears_the_count():
    c = new_client()
    for _ in range(4):
        c.post("/api/auth/login", json={"username": "whitney", "password": "wrong-wrong-1"})
    assert c.post("/api/auth/login", json={"username": "whitney", "password": PASSWORD}).status_code == 200
    for _ in range(4):
        assert c.post("/api/auth/login", json={"username": "whitney", "password": "wrong-wrong-1"}).status_code == 401


# ---- security headers and docs ----

def test_api_responses_are_never_cached_and_carry_basic_security_headers():
    r = new_client().get("/api/health")
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "permissions-policy" in r.headers


def test_api_docs_are_off_unless_enabled():
    c = new_client()
    assert c.get("/api/docs").status_code == 404
    assert c.get("/api/openapi.json").status_code == 404


# ---- serving the web app ----

@pytest.fixture
def web_dir(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app shell</html>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log('hi')")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("outside the web folder")
    return tmp_path


def make_app(web_dir):
    app = FastAPI()

    @app.get("/api/ping")
    def ping():
        return {"pong": True}

    assert mount_frontend(app, str(web_dir))
    return TestClient(app)


def test_web_app_is_served_with_single_page_fallback(web_dir):
    c = make_app(web_dir)
    assert "app shell" in c.get("/").text
    assert "app shell" in c.get("/tickets/INC1").text  # a page of the single-page app
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/assets/app-abc123.js").status_code == 200
    assert c.get("/favicon.svg").text == "<svg/>"


def test_api_routes_win_and_unknown_api_paths_stay_404_json(web_dir):
    c = make_app(web_dir)
    assert c.get("/api/ping").json() == {"pong": True}
    r = c.get("/api/nope")
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


def test_files_outside_the_web_folder_cannot_be_read(web_dir):
    c = make_app(web_dir)
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
        assert "outside the web folder" not in c.get(path).text


def test_nothing_is_mounted_without_a_built_web_app(tmp_path):
    assert mount_frontend(FastAPI(), str(tmp_path)) is False


# ---- first-start setup ----

def test_database_url_is_spread_into_pg_variables(monkeypatch):
    for name in ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://app_user:s3cret@db.internal:6543/appdb")
    db.use_database_url()
    assert (os.environ["PGHOST"], os.environ["PGPORT"], os.environ["PGUSER"], os.environ["PGDATABASE"]) == (
        "db.internal", "6543", "app_user", "appdb")
    assert os.environ["PGPASSWORD"] == "s3cret"


def test_database_url_never_overrides_explicit_settings(monkeypatch):
    monkeypatch.setenv("PGHOST", "explicit-host")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@other-host/d")
    db.use_database_url()
    assert os.environ["PGHOST"] == "explicit-host"


@pytest.fixture
def scratch_db():
    name = "datalager_bootstrap_test"
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    with connect(name) as conn:
        yield conn
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_bootstrap_creates_the_schema_once_and_the_demo_accounts_once(scratch_db):
    conn = scratch_db
    assert bootstrap.create_schema_if_empty(conn) is True
    assert bootstrap.create_schema_if_empty(conn) is False  # second start: nothing to do
    assert bootstrap.tickets_exist(conn) is False
    assert bootstrap.create_demo_users_if_none(conn, "a-long-demo-password") == 4
    assert bootstrap.create_demo_users_if_none(conn, "a-long-demo-password") == 0
    roles = {r[0]: r[1] for r in conn.execute("SELECT username, role FROM app_user")}
    assert roles == {"amaya": "project_manager", "carlos": "team_member", "whitney": "process_excellence", "admin": "admin"}


def test_bootstrap_end_to_end_loads_demo_data_and_users(monkeypatch):
    """The whole first-start path on an empty database, exactly as the production container runs it."""
    name = "datalager_bootstrap_e2e"
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    try:
        monkeypatch.setenv("PGDATABASE", name)
        monkeypatch.setenv("SEED_DEMO_DATA", "true")
        monkeypatch.setenv("DEMO_USER_PASSWORD", "a-long-demo-password")
        bootstrap.main()
        bootstrap.main()  # a restart changes nothing
        with connect(name) as conn:
            assert conn.execute("SELECT count(*) FROM incident").fetchone()[0] > 100
            assert conn.execute("SELECT count(*) FROM app_user").fetchone()[0] == 4
            assert conn.execute("SELECT count(*) FROM change_approval").fetchone()[0] > 0
    finally:
        with connect("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_bootstrap_refuses_a_short_demo_password(monkeypatch):
    name = "datalager_bootstrap_short"
    with connect("postgres") as admin:
        admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        admin.execute(f"CREATE DATABASE {name}")
    try:
        monkeypatch.setenv("PGDATABASE", name)
        monkeypatch.delenv("SEED_DEMO_DATA", raising=False)
        monkeypatch.setenv("DEMO_USER_PASSWORD", "short")
        with pytest.raises(SystemExit):
            bootstrap.main()
    finally:
        with connect("postgres") as admin:
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_database_url_options_for_hosted_databases_are_passed_on(monkeypatch):
    """Neon-style URLs carry ?sslmode=require&channel_binding=require; libpq must see them as PG* variables."""
    import os

    from app import db

    names = ("PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE", "PGSSLMODE", "PGCHANNELBINDING")
    saved = {n: os.environ.pop(n, None) for n in names}
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@ep-x.example.neon.tech/neondb?sslmode=require&channel_binding=require")
    try:
        db.use_database_url()
        assert os.environ["PGHOST"] == "ep-x.example.neon.tech" and os.environ["PGDATABASE"] == "neondb"
        assert os.environ["PGSSLMODE"] == "require" and os.environ["PGCHANNELBINDING"] == "require"
    finally:
        for n in names:
            os.environ.pop(n, None)
            if saved[n] is not None:
                os.environ[n] = saved[n]


def test_the_pool_checks_connections_before_use():
    from app import db

    assert db.pool._check is not None
