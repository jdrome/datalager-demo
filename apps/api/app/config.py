"""Settings, read from environment variables (set in docker-compose.yml and .env)."""
import datetime as dt
import os
import re


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def parse_expiry(value: str):
    """An ISO 8601 date and time WITH a time zone (2026-11-20T19:30:00-06:00 or ...Z), or None."""
    if not value:
        return None
    try:
        when = dt.datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else None


DEMO_PASS_MAX_DAYS = 14


class Settings:
    cookie_name = "access_token"

    def __init__(self):
        self.jwt_secret = os.environ.get("JWT_SECRET", "")
        self.token_hours = int(os.environ.get("TOKEN_HOURS", "8"))
        # Set COOKIE_SECURE=true once the app is served over HTTPS.
        self.cookie_secure = os.environ.get("COOKIE_SECURE", "false").strip().lower() == "true"

        # ---- AI assistant (see docs/AI.md) ----
        self.ai_enabled = _flag("AI_ENABLED", True)
        self.ai_provider = os.environ.get("AI_PROVIDER", "anthropic").strip().lower()
        self.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        self.ai_model = os.environ.get("AI_MODEL", "claude-sonnet-5-5").strip()
        # How long chart and Home results may be reused when no new data has been loaded (see cache.py). 0 = never reuse.
        self.cache_seconds = int(os.environ.get("CACHE_SECONDS", "300"))
        # The AI assistant reads DEMONSTRATION data only: made-up tickets in a separate store (see db.py).
        # There is no setting that points it at the real ticket database. Everything else in the app uses the real data.
        self.ai_data_source = "demo"
        self._ai_data_source_asked = os.environ.get("AI_DATA_SOURCE", "").strip().lower()
        # Where the made-up tickets live when they share the database server with the real data: the name of a
        # separate schema inside it (Render, which has one database). Empty = a separate database server (docker-compose).
        self.ai_demo_schema = os.environ.get("AI_DEMO_SCHEMA", "").strip()
        # The AI only ever sees made-up tickets, so their text may be shared with the provider by default.
        # Set AI_SEND_TICKET_TEXT=false to withhold descriptions and names anyway.
        self.ai_send_ticket_text = _flag("AI_SEND_TICKET_TEXT", True)
        # Chat history kept per person for this many days (0 = do not keep any).
        self.ai_history_days = int(os.environ.get("AI_HISTORY_DAYS", "14"))
        self.ai_max_tool_rounds = int(os.environ.get("AI_MAX_TOOL_ROUNDS", "6"))
        self.ai_max_output_tokens = int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "1024"))
        # Cost guard: tokens one user may use in any 24 hours.
        self.ai_daily_token_limit = int(os.environ.get("AI_DAILY_TOKEN_LIMIT", "200000"))
        self.app_timezone = os.environ.get("APP_TIMEZONE", "America/Chicago")

        # ---- Hosting (see docs/DEPLOY.md) ----
        # The interactive API docs page is for developers: off unless asked for (docker-compose turns it on).
        self.enable_api_docs = _flag("ENABLE_API_DOCS", False)
        # Folder holding the built web app. When it exists, the API serves the web app too (production).
        self.static_dir = os.environ.get("STATIC_DIR", "/app/static")
        # Sign-in brute-force protection: this many failed attempts within the window blocks further tries.
        self.login_max_failures = int(os.environ.get("LOGIN_MAX_FAILURES", "5"))
        self.login_window_minutes = int(os.environ.get("LOGIN_WINDOW_MINUTES", "15"))

        # ---- MCP server (see docs/MCP.md) ----
        # Lets approved AI tools (Claude Desktop and similar) ask read-only questions about the tickets, as the
        # person who created the access token. Off unless switched on.
        self.mcp_enabled = _flag("MCP_ENABLED", False)
        # Browser pages may not call the MCP endpoint unless their address is listed here (comma separated).
        # Desktop and server-side AI tools send no Origin header and are not affected.
        self.mcp_allowed_origins = {o.strip().rstrip("/") for o in os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",") if o.strip()}
        self.mcp_calls_per_minute = int(os.environ.get("MCP_CALLS_PER_MINUTE", "60"))
        self.mcp_token_default_days = int(os.environ.get("MCP_TOKEN_DEFAULT_DAYS", "30"))
        self.mcp_token_max_days = int(os.environ.get("MCP_TOKEN_MAX_DAYS", "90"))

        # ---- Microsoft sign-in (see docs/SSO.md) ----
        # All three must be set to switch it on. The secret lives only in the host's settings, never in the repo.
        self.microsoft_client_id = os.environ.get("MICROSOFT_CLIENT_ID", "").strip()
        self.microsoft_tenant_id = os.environ.get("MICROSOFT_TENANT_ID", "").strip().lower()
        self.microsoft_client_secret = os.environ.get("MICROSOFT_CLIENT_SECRET", "").strip()
        # Optional. By default the address Microsoft returns people to is worked out from the request.
        self.microsoft_redirect_uri = os.environ.get("MICROSOFT_REDIRECT_URI", "").strip()
        self.microsoft_authority = os.environ.get("MICROSOFT_AUTHORITY", "https://login.microsoftonline.com").strip().rstrip("/")

        # ---- Scheduled reports by email (see docs/REPORTS.md) ----
        # Email is sent only when SMTP_HOST and SMTP_FROM are set. Until then schedules are saved but nothing
        # is sent, and the Reports page says so. The password lives only in the host's settings.
        self.smtp_host = os.environ.get("SMTP_HOST", "").strip()
        self.smtp_port = int(os.environ.get("SMTP_PORT", "587"))
        self.smtp_username = os.environ.get("SMTP_USERNAME", "").strip()
        self.smtp_password = os.environ.get("SMTP_PASSWORD", "")
        self.smtp_from = os.environ.get("SMTP_FROM", "").strip()
        self.smtp_starttls = _flag("SMTP_STARTTLS", True)
        # Optional: only these email domains may receive reports (comma separated, e.g. "example.com").
        self.report_email_domains = {d.strip().lower().lstrip("@") for d in os.environ.get("REPORT_EMAIL_DOMAINS", "").split(",") if d.strip()}
        # Largest report attached to an email, in rows. Bigger reports are cut to this size and the email says so.
        self.report_email_max_rows = int(os.environ.get("REPORT_EMAIL_MAX_ROWS", "20000"))
        # The background check for due schedules (once a minute). Tests switch it off and run the check directly.
        self.report_scheduler_enabled = _flag("REPORT_SCHEDULER_ENABLED", True)
        # The site's public address, used for the link in report emails (optional).
        self.public_url = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

        # ---- Temporary presentation access (see docs/DEMO_PASS.md) ----
        # A QR code can open the app for a room of people for a limited time, without typing a password. It works only
        # while DEMO_PASS_SHA256 (the fingerprint of the pass in the link) AND a valid DEMO_PASS_EXPIRES_AT are set.
        # Remove DEMO_PASS_SHA256 to switch it off. The pass itself is never stored here, only its fingerprint.
        self.demo_pass_sha256 = os.environ.get("DEMO_PASS_SHA256", "").strip().lower()
        self.demo_pass_expires_raw = os.environ.get("DEMO_PASS_EXPIRES_AT", "").strip()
        self.demo_pass_expires_at = parse_expiry(self.demo_pass_expires_raw)
        self.demo_pass_username = (os.environ.get("DEMO_PASS_USERNAME", "audience").strip() or "audience").lower()

        # ---- Import page (admin only, see docs/IMPORT.md) ----
        # Largest CSV file the Import page accepts, in megabytes.
        self.import_max_mb = int(os.environ.get("IMPORT_MAX_MB", "250"))

        # ---- Public portfolio demo (see docs/PUBLIC_DEMO.md) ----
        # For a copy of the app anyone may open from a link (a portfolio, LinkedIn): no sign-in, made-up tickets only.
        # Everything that could spend money, send something out or open a way in is switched OFF here, in code, so a
        # forgotten setting on the host cannot turn it back on. The app also refuses to start when its database holds
        # anything but made-up tickets or any account with a password (public_demo.py).
        self.public_demo = _flag("PUBLIC_DEMO", False)
        if self.public_demo:
            self.ai_enabled = False            # no AI requests, whatever keys are in the host's settings
            self.anthropic_api_key = ""
            self.ai_demo_schema = ""           # the AI's separate copy of the tickets is not needed
            self.mcp_enabled = False           # no access tokens for outside AI tools
            self.report_scheduler_enabled = False
            self.smtp_host = self.smtp_username = self.smtp_password = self.smtp_from = ""  # nothing is ever emailed
            self.microsoft_client_id = self.microsoft_tenant_id = self.microsoft_client_secret = ""
            self.demo_pass_sha256 = ""         # the QR-code pass is for the real site, not this one
            self.demo_pass_expires_raw = ""
            self.demo_pass_expires_at = None

    def validate(self):
        if self._ai_data_source_asked not in ("", "demo"):
            raise RuntimeError(
                "AI_DATA_SOURCE can only be 'demo' (or left empty). The AI assistant is deliberately not connected "
                "to the real ticket data; see docs/AI.md."
            )
        bad_name = self.ai_demo_schema and (
            not re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", self.ai_demo_schema)
            or self.ai_demo_schema in ("public", "pg_catalog", "information_schema")
        )
        if bad_name:
            raise RuntimeError("AI_DEMO_SCHEMA must be a plain lowercase name such as ai_demo (not 'public').")
        if self.demo_pass_sha256:
            if not re.fullmatch(r"[0-9a-f]{64}", self.demo_pass_sha256):
                raise RuntimeError("DEMO_PASS_SHA256 must be the 64-character fingerprint printed by `python -m app.manage new-demo-pass`.")
            if self.demo_pass_expires_at is None:
                raise RuntimeError(
                    "DEMO_PASS_EXPIRES_AT is missing or not valid. Use a date, time and zone such as 2026-11-20T19:30:00-06:00. "
                    "A presentation pass must always have an end time."
                )
            if self.demo_pass_expires_at > dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=DEMO_PASS_MAX_DAYS):
                raise RuntimeError(f"DEMO_PASS_EXPIRES_AT is more than {DEMO_PASS_MAX_DAYS} days away. A presentation pass must be short-lived.")
        if len(self.jwt_secret) < 32:
            raise RuntimeError(
                "JWT_SECRET is missing or shorter than 32 characters. "
                "Add a long random value to your .env file (see docs/RUNNING.md)."
            )


settings = Settings()
