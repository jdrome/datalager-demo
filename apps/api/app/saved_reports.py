"""Saved reports, and sending them by email on a schedule.

A saved report is a name plus the report definition from the Reports page (source, columns, filters). It belongs
to one person; nobody else can see, run or change it.

Scheduling: a report can be sent daily, weekly or monthly at a chosen hour (in APP_TIMEZONE). `next_run_at` holds
the next time it is due. Once a minute the API checks for due reports (main.py starts that loop) and sends each
one to its owner's own email address (set in Settings), as a CSV attachment.

Honest limits, by design:
  * Nothing is sent unless email is configured (SMTP_HOST and SMTP_FROM). Until then a schedule is kept and
    every due run is recorded as "not sent: email is not connected", which the Reports page shows.
  * A report goes only to the person who owns it, and only while they are active and their role still has
    the Reports page. It is rebuilt from the database at send time, so it always reflects current data.
  * The check runs inside the web service. If the service is asleep (free hosting plans), a due report is
    sent when the service next wakes up.
Every send is written to the audit log (action "report_emailed").
"""
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import db, mailer, prefs
from .audit import audit
from .config import settings
from .roles import pages_for

log = logging.getLogger("reports")

DDL = """
CREATE TABLE IF NOT EXISTS saved_report (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      bigint NOT NULL REFERENCES app_user (id) ON DELETE CASCADE,
    name         text   NOT NULL,
    config       jsonb  NOT NULL,
    frequency    text   CHECK (frequency IN ('daily', 'weekly', 'monthly')),   -- null = not scheduled
    hour         smallint,
    weekday      smallint,                                                    -- 0 = Monday
    month_day    smallint,
    next_run_at  timestamptz,
    last_run_at  timestamptz,
    last_status  text,
    last_detail  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS saved_report_name_idx ON saved_report (user_id, lower(name));
CREATE INDEX IF NOT EXISTS saved_report_due_idx ON saved_report (next_run_at) WHERE next_run_at IS NOT NULL;
"""

MAX_PER_USER = 25
MAX_PER_CHECK = 20
COLUMNS = ("id, name, config, frequency, hour, weekday, month_day, next_run_at, last_run_at, last_status, "
           "last_detail, created_at, updated_at")
APP_NAME = "Data Lager"


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def list_for(user_id: int):
    return db.query_all(f"SELECT {COLUMNS} FROM saved_report WHERE user_id = %s ORDER BY lower(name)", (user_id,))


def get(report_id: int, user_id: int):
    return db.query_one(f"SELECT {COLUMNS} FROM saved_report WHERE id = %s AND user_id = %s", (report_id, user_id))


def create(user_id: int, name: str, config: dict):
    with db.pool.connection() as conn:
        if conn.execute("SELECT count(*) AS n FROM saved_report WHERE user_id = %s", (user_id,)).fetchone()["n"] >= MAX_PER_USER:
            return "full"
        if conn.execute("SELECT 1 FROM saved_report WHERE user_id = %s AND lower(name) = lower(%s)", (user_id, name)).fetchone():
            return "duplicate"
        return conn.execute(
            f"INSERT INTO saved_report (user_id, name, config) VALUES (%s, %s, %s) RETURNING {COLUMNS}",
            (user_id, name, Jsonb(config)),
        ).fetchone()


def update(report_id: int, user_id: int, name: str | None, config: dict | None):
    with db.pool.connection() as conn:
        if name and conn.execute(
            "SELECT 1 FROM saved_report WHERE user_id = %s AND lower(name) = lower(%s) AND id <> %s", (user_id, name, report_id)
        ).fetchone():
            return "duplicate"
        return conn.execute(
            "UPDATE saved_report SET name = COALESCE(%s, name), config = COALESCE(%s, config), updated_at = now() "
            f"WHERE id = %s AND user_id = %s RETURNING {COLUMNS}",
            (name, Jsonb(config) if config is not None else None, report_id, user_id),
        ).fetchone()


def delete(report_id: int, user_id: int):
    db.execute("DELETE FROM saved_report WHERE id = %s AND user_id = %s", (report_id, user_id))


def next_run(frequency: str, hour: int, weekday: int, month_day: int, after: datetime) -> datetime:
    """The first scheduled moment after `after`. Hours are in APP_TIMEZONE; the result is in UTC."""
    local = after.astimezone(ZoneInfo(settings.app_timezone))
    candidate = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if frequency == "daily":
        if candidate <= local:
            candidate += timedelta(days=1)
    elif frequency == "weekly":
        candidate += timedelta(days=(weekday - candidate.weekday()) % 7)
        if candidate <= local:
            candidate += timedelta(days=7)
    else:  # monthly; month_day is 1-28 so every month has it
        candidate = candidate.replace(day=month_day)
        if candidate <= local:
            year, month = (candidate.year + 1, 1) if candidate.month == 12 else (candidate.year, candidate.month + 1)
            candidate = candidate.replace(year=year, month=month)
    return candidate.astimezone(timezone.utc)


def set_schedule(report_id: int, user_id: int, frequency: str, hour: int, weekday: int, month_day: int):
    if frequency == "none":
        return db.query_one(
            "UPDATE saved_report SET frequency = NULL, hour = NULL, weekday = NULL, month_day = NULL, next_run_at = NULL, "
            f"updated_at = now() WHERE id = %s AND user_id = %s RETURNING {COLUMNS}", (report_id, user_id))
    due = next_run(frequency, hour, weekday, month_day, datetime.now(timezone.utc))
    return db.query_one(
        "UPDATE saved_report SET frequency = %s, hour = %s, weekday = %s, month_day = %s, next_run_at = %s, updated_at = now() "
        f"WHERE id = %s AND user_id = %s RETURNING {COLUMNS}",
        (frequency, hour, weekday if frequency == "weekly" else None, month_day if frequency == "monthly" else None,
         due, report_id, user_id))


def record_run(report_id: int, status: str, detail: str):
    db.execute("UPDATE saved_report SET last_run_at = now(), last_status = %s, last_detail = %s WHERE id = %s",
               (status, detail, report_id))


def deliver(report: dict, user: dict):
    """Build the report now and email it to its owner. Returns (status, plain-words detail). Never raises."""
    from .routers import reports  # imported here: reports.py imports this module

    if not user or not user["active"] or "reports" not in pages_for(user["role"]):
        return "not_sent", "Not sent: this account no longer has access to Reports."
    to = prefs.get(user["id"], "report_email")
    if not to or not prefs.email_allowed(to):
        return "not_sent", "Not sent: there is no email address for reports in Settings."
    if not mailer.enabled():
        return "not_sent", "Not sent: email is not connected on this server."
    try:
        config = reports.ReportConfig(**report["config"])
        data, rows, total = reports.csv_bytes(config, settings.report_email_max_rows)
        filters = reports.describe(config)
        lines = [
            f"Your saved report \"{report['name']}\" is attached.",
            "",
            f"Source: {reports.SOURCE_LABEL[config.source]}",
            *(f"{label}: {value}" for label, value in filters.items()),
            f"Rows: {total:,}" + (f" (the attachment holds the first {rows:,})" if total > rows else ""),
            "",
            f"You are receiving this because you scheduled or sent this report in {APP_NAME}.",
            "To change or stop it, open Reports" + (f": {settings.public_url}/reports" if settings.public_url else " in the app."),
        ]
        stamp = datetime.now(ZoneInfo(settings.app_timezone)).strftime("%Y%m%d")
        safe = "".join(ch if ch.isalnum() else "_" for ch in report["name"]).strip("_")[:50] or "report"
        mailer.send(to, f"{APP_NAME} report: {report['name']}", "\n".join(lines), f"{safe}_{stamp}.csv", data)
    except Exception:  # noqa: BLE001 - one failed send must not stop the others
        log.exception("could not send saved report %s", report["id"])
        return "failed", "The email could not be sent. The server's mail settings may be wrong."
    audit(user["id"], "report_emailed", {"report_id": report["id"], "name": report["name"], "rows": rows, "source": config.source})
    return "sent", f"Sent {rows:,} rows to {to}."


def run_due(now: datetime | None = None) -> int:
    """Send every report whose time has come. Safe to run from several processes at once (rows are locked)."""
    now = now or datetime.now(timezone.utc)
    done = 0
    while done < MAX_PER_CHECK:
        with db.pool.connection() as conn:
            report = conn.execute(
                f"SELECT {COLUMNS}, user_id FROM saved_report WHERE next_run_at IS NOT NULL AND next_run_at <= %s "
                "ORDER BY next_run_at FOR UPDATE SKIP LOCKED LIMIT 1", (now,)
            ).fetchone()
            if report is None:
                break
            user = conn.execute(
                "SELECT id, username, display_name, role, active FROM app_user WHERE id = %s", (report["user_id"],)
            ).fetchone()
            status, detail = deliver(report, user)
            conn.execute(
                "UPDATE saved_report SET last_run_at = now(), last_status = %s, last_detail = %s, next_run_at = %s WHERE id = %s",
                (status, detail, next_run(report["frequency"], report["hour"], report["weekday"] or 0, report["month_day"] or 1, now),
                 report["id"]),
            )
        done += 1
    return done
