"""DataLager API."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool

from . import avatars, cache, collab, db, feedback, mcp_server, mcp_tokens, prefs, public_demo, saved_reports, sso_users, ticket_audit
from .frontend import mount_frontend
from .ai import store as ai_store
from .config import settings
from .routers import ai, auth, collab as collab_router, dashboards, feedback as feedback_router, import_data, mcp_tokens as mcp_tokens_router, microsoft_signin, prefs as prefs_router, profile, reports, summary, tickets


REPORT_CHECK_SECONDS = 60


async def send_due_reports():
    """Once a minute, send the saved reports whose scheduled time has come (see saved_reports.py)."""
    while True:
        await asyncio.sleep(REPORT_CHECK_SECONDS)
        try:
            await run_in_threadpool(saved_reports.run_due)
        except Exception:  # noqa: BLE001 - a failed check must not stop the next one
            logging.getLogger("reports").exception("scheduled report check failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate()
    db.pool.open()
    db.pool.wait(timeout=30)
    if settings.public_demo:
        public_demo.check_database()  # refuses to start on a database with real tickets or password accounts
    ai_store.ensure_tables()
    ai_store.purge_old()
    avatars.ensure_tables()
    ticket_audit.ensure_tables()
    mcp_tokens.ensure_tables()
    sso_users.ensure_tables()
    prefs.ensure_tables()
    saved_reports.ensure_tables()
    feedback.ensure_tables()
    collab.ensure_tables()
    avatars.seed_defaults()
    cache.warm_up()
    scheduler = asyncio.create_task(send_due_reports()) if settings.report_scheduler_enabled else None
    yield
    if scheduler:
        scheduler.cancel()
    db.close_demo_pool()
    db.pool.close()


app = FastAPI(
    title="DataLager API",
    description="Sign in first with POST /api/auth/login; your browser then keeps the session cookie.",
    docs_url="/api/docs" if settings.enable_api_docs else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.enable_api_docs else None,
    lifespan=lifespan,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.cookie_secure:  # only meaningful (and only safe to promise) over HTTPS
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    path = request.url.path
    if path.startswith("/api/"):
        if not path.startswith("/api/docs"):
            response.headers["Cache-Control"] = "no-store"
    else:
        # The web app's pages: scripts only from this site. (Styles allow inline because the screens use style attributes.)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        )
    return response


app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(summary.router, prefix="/api/summary", tags=["home"])
app.include_router(dashboards.router, prefix="/api/dashboards", tags=["dashboards"])
app.include_router(tickets.router, prefix="/api/tickets", tags=["tickets"])
app.include_router(collab_router.router, prefix="/api/tickets", tags=["collaboration"])
app.include_router(reports.router, prefix="/api/reports", tags=["reports"])
app.include_router(ai.router, prefix="/api/ai", tags=["ai"])
app.include_router(profile.router, prefix="/api/profile", tags=["profile"])
app.include_router(prefs_router.router, prefix="/api/prefs", tags=["profile"])
app.include_router(feedback_router.router, prefix="/api/feedback", tags=["feedback"])
app.include_router(import_data.router, prefix="/api/import", tags=["import"])
app.include_router(microsoft_signin.router, prefix="/api/auth", tags=["auth"])
app.include_router(microsoft_signin.admin_router, prefix="/api/sso-users", tags=["auth"])
app.include_router(mcp_tokens_router.router, prefix="/api/mcp-tokens", tags=["mcp"])
app.include_router(mcp_server.router, prefix="/api/mcp", tags=["mcp"])


@app.get("/api/health", tags=["health"])
def health():
    db.query_one("SELECT 1")
    return {"status": "ok"}


# Production: also serve the built web app. This must come last so that it never hides an /api route.
mount_frontend(app, settings.static_dir)
