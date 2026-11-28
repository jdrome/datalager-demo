"""Database access. Connection settings come from the standard PG* environment variables."""
import os
import threading

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

def use_database_url():
    """Hosting providers hand out one DATABASE_URL. Spread it into the PG* variables so that everything
    that connects (this app, the loader, the tools) works the same way as with docker-compose."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or os.environ.get("PGHOST"):
        return
    parts = conninfo_to_dict(url)
    for key, name in (("host", "PGHOST"), ("port", "PGPORT"), ("user", "PGUSER"),
                      ("password", "PGPASSWORD"), ("dbname", "PGDATABASE")):
        if parts.get(key):
            os.environ[name] = str(parts[key])
    # Neon and most hosted databases require TLS: carry the URL's ?sslmode=... into libpq's own variables.
    for key, name in (("sslmode", "PGSSLMODE"), ("channel_binding", "PGCHANNELBINDING")):
        if parts.get(key):
            os.environ.setdefault(name, str(parts[key]))


use_database_url()

# conninfo="" means: take host, port, user, password and database from the PG* variables.
# Every query is stopped after two minutes so one bad request cannot hang the app.
pool = ConnectionPool(
    conninfo="",
    kwargs={"row_factory": dict_row, "options": "-c statement_timeout=120000"},
    min_size=1,
    max_size=10,
    open=False,
    # A serverless database (Neon) closes idle connections when it suspends. Test a connection before handing it
    # out, so the first visitor after a quiet spell gets a fresh one instead of an error.
    check=ConnectionPool.check_connection,
)


def query_all(sql, params=None):
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchall()


def query_one(sql, params=None):
    with pool.connection() as conn:
        return conn.execute(sql, params).fetchone()


def execute(sql, params=None):
    with pool.connection() as conn:
        conn.execute(sql, params)


# ---------------------------------------------------------------------------
# The AI assistant's own connection. It NEVER uses `pool` above.
#
# The AI reads made-up (demonstration) tickets only. Everything else in the app (Home, Dashboards,
# Tickets, Reports, Settings) reads the real ticket data through `pool`. There is no setting that
# points the AI at `pool`. The made-up tickets live in one of two places:
#
#   * a separate database server (docker-compose: the `db_demo` container, reached with DEMO_PG*), or
#   * a separate SCHEMA inside the main database (AI_DEMO_SCHEMA, e.g. "ai_demo"; used on Render, which has
#     one database). The AI's connection then sees ONLY that schema (search_path), so a table name such as
#     `incident` can only mean the made-up one.
#
# `ai_data_ready()` checks this on every use and answers "not ready" (the AI stays off) if the AI's
# connection could be reading the real tables. It never falls back to `pool`.
# ---------------------------------------------------------------------------
_demo_pool = None
_demo_lock = threading.Lock()
_POOL_OPTIONS = "-c statement_timeout=120000"
# Tables and views that hold ticket data. The AI's connection must resolve every one of them to the made-up copy.
TICKET_RELATIONS = ("incident", "change_request", "change_approval", "request_item", "request_task",
                    "request_item_approval", "v_ticket", "v_ticket_timeline", "v_ticket_link")


def _main_target():
    """(host, port, database) the main pool connects to, from the same PG* variables."""
    return (os.environ.get("PGHOST", ""), os.environ.get("PGPORT", "5432"), os.environ.get("PGDATABASE", ""))


def _demo_conninfo():
    from .config import settings

    if settings.ai_demo_schema:
        # Same server and credentials as the app; separation is by schema (see above).
        return make_conninfo(
            host=os.environ.get("PGHOST", ""), port=os.environ.get("PGPORT", "5432"),
            dbname=os.environ.get("PGDATABASE", ""), user=os.environ.get("PGUSER", ""),
            password=os.environ.get("PGPASSWORD", ""), connect_timeout="5",
        )
    return make_conninfo(
        host=os.environ.get("DEMO_PGHOST", "db_demo"),
        port=os.environ.get("DEMO_PGPORT", "5432"),
        dbname=os.environ.get("DEMO_PGDATABASE", "servicenow_demo"),
        user=os.environ.get("DEMO_PGUSER", os.environ.get("PGUSER", "")),
        password=os.environ.get("DEMO_PGPASSWORD", os.environ.get("PGPASSWORD", "")),
        connect_timeout="5",
    )


def _demo_pool_options():
    from .config import settings

    if settings.ai_demo_schema:
        return f"{_POOL_OPTIONS} -c search_path={settings.ai_demo_schema}"
    return _POOL_OPTIONS


def demo_pool():
    """The made-up-data pool. Opened on first use, so the API starts even if it is not reachable."""
    global _demo_pool
    with _demo_lock:
        if _demo_pool is None:
            _demo_pool = ConnectionPool(
                conninfo=_demo_conninfo(),
                kwargs={"row_factory": dict_row, "options": _demo_pool_options()},
                min_size=1,   # keep one connection open, so opening the AI page does not pay to reconnect each time
                max_size=5,
                timeout=6,
                open=False,
                check=ConnectionPool.check_connection,
            )
            _demo_pool.open()
        return _demo_pool


def close_demo_pool():
    global _demo_pool
    with _demo_lock:
        if _demo_pool is not None:
            _demo_pool.close()
            _demo_pool = None


def ai_pool():
    """The pool the AI tools read from: always the made-up data, never `pool`."""
    return demo_pool()


def ai_query_all(sql, params=None):
    with ai_pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


class _DictConn:
    """Lets the isolation check read rows by column name on any connection (the pools use dict rows already)."""

    def __init__(self, conn):
        self._conn = conn

    def cursor(self, **kwargs):
        return self._conn.cursor(**kwargs)

    def execute(self, sql, params=None):
        return self._conn.cursor(row_factory=dict_row).execute(sql, params)


def relation_schema(conn, name):
    """The schema a bare table or view name resolves to on this connection (None if it resolves to nothing)."""
    row = conn.cursor(row_factory=dict_row).execute(
        "SELECT c.relnamespace::regnamespace::text AS s FROM pg_class c WHERE c.oid = to_regclass(%s)", (name,)
    ).fetchone()
    return row["s"] if row else None


def ai_isolation_problem(conn=None):
    """None when the AI's connection can only see the made-up tickets, else a short reason. Never returns data."""
    from .config import settings

    def check(c):
        c = _DictConn(c)
        if settings.ai_demo_schema:
            schemas = [r["s"] for r in c.execute("SELECT unnest(current_schemas(false)) AS s").fetchall()]
            if schemas != [settings.ai_demo_schema]:
                return "the AI's connection can see more than its own schema"
            for name in TICKET_RELATIONS:
                found = relation_schema(c, name)
                if found != settings.ai_demo_schema:
                    return f"{name} is not the made-up copy"
            return None
        # Separate server: it must not be the same database the app uses.
        where = c.execute("SELECT coalesce(inet_server_port(), 0)::text AS port, current_database() AS db").fetchone()
        main_host, main_port, main_db = _main_target()
        demo = conninfo_to_dict(_demo_conninfo())
        if (demo.get("host", ""), str(demo.get("port", "5432")), demo.get("dbname", "")) == (main_host, str(main_port), main_db):
            return "the AI is pointed at the same database as the rest of the app"
        return None

    if conn is not None:
        return check(conn)
    with ai_pool().connection() as c:
        return check(c)


def ai_data_ready() -> bool:
    """True when the AI's data store is separate from the real data and holds made-up tickets."""
    try:
        with ai_pool().connection() as conn:
            if ai_isolation_problem(conn) is not None:
                return False
            return conn.execute("SELECT EXISTS (SELECT 1 FROM incident)").fetchone()["exists"]
    except Exception:  # noqa: BLE001 - any failure means "not ready"
        return False
