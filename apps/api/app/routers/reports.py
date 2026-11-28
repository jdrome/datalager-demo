"""Reports page: choose a source, filters and columns, preview, export as CSV, and save the result as a
named report that can be reopened or sent by email on a schedule (see saved_reports.py)."""
import csv
import io
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from psycopg import sql
from pydantic import BaseModel, Field

from .. import cache, charts, collab, db, mailer, prefs, saved_reports, sla
from ..audit import audit
from ..config import settings
from ..deps import require_page
from ..ratelimit import FailureLimiter

router = APIRouter()

SOURCES = {
    "incident": "incident",
    "change": "change_request",
    "request_item": "request_item",
    "request_task": "request_task",
}
SOURCE_LABEL = {
    "incident": "Incidents",
    "change": "Changes",
    "request_item": "Request items",
    "request_task": "Request tasks",
}
DEFAULT_COLUMNS = {
    "incident": ["number", "opened_at", "state", "priority", "category", "subcategory", "assignment_group", "assigned_to", "short_description"],
    "change": ["number", "opened_at", "type", "state", "risk", "approval", "owner_group", "change_owner", "short_description"],
    "request_item": ["number", "opened_at", "state", "stage_group", "item", "short_description"],
    "request_task": ["number", "opened_at", "state", "assignment_group", "assigned_to", "short_description"],
}
# Which real column each optional filter uses, per source. A source without the column does not offer the filter.
FILTER_COLUMN = {
    "state": {"incident": "state", "change": "state", "request_item": "state", "request_task": "state"},
    "priority": {"incident": "priority"},
    "category": {"incident": "category"},
    "group": {"incident": "assignment_group", "change": "owner_group", "request_task": "assignment_group"},
}
FILTER_LABEL = {"state": "ServiceNow status", "priority": "Priority", "category": "Category", "group": "Assignment group",
                "sla": "SLA status", "collab": "Collaboration status"}
# Columns that are worked out by this app, not stored in the ServiceNow export. They are offered next to the
# real columns: the SLA figures for incidents (sla.py) and the team's own collaboration status (collab.py).
COLLAB_COLUMN = "collaboration_status"
LABEL_OVERRIDES = {
    "number": "Ticket Number",
    "state": "ServiceNow Status",
    COLLAB_COLUMN: "Collaboration Status",
    **sla.COLUMNS,
    "opened_at": "Opened",
    "updated_at": "Updated",
    "closed_at": "Closed",
    "resolved_at": "Resolved",
    "assigned_to": "Assigned To",
    "short_description": "Short Description",
}
# Rolling date ranges, counted back from the day the report runs. They are what make a scheduled report useful:
# "last 7 days" means something new every week, where fixed dates would send the same rows each time.
PERIOD_DAYS = {"last_7_days": 7, "last_30_days": 30, "last_90_days": 90}
PERIOD_LABEL = {"all": "Any date", "last_7_days": "Last 7 days", "last_30_days": "Last 30 days",
                "last_90_days": "Last 90 days", "custom": "Between two dates"}
PREVIEW_ROWS = 50


class ReportConfig(BaseModel):
    """Everything that defines a report. This is what a saved report stores."""
    source: str
    columns: list[str] = Field(default_factory=list, max_length=80)
    state: Optional[str] = Field(default=None, max_length=200)
    priority: Optional[str] = Field(default=None, max_length=200)
    category: Optional[str] = Field(default=None, max_length=200)
    group: Optional[str] = Field(default=None, max_length=200)
    sla: Optional[str] = Field(default=None, max_length=40)       # an SLA status (incidents only)
    collab: Optional[str] = Field(default=None, max_length=40)    # a collaboration status id
    period: Literal["all", "last_7_days", "last_30_days", "last_90_days", "custom"] = "all"
    date_from: Optional[date] = None
    date_to: Optional[date] = None


def label_for(column: str) -> str:
    return LABEL_OVERRIDES.get(column, column.replace("_", " ").title())


@lru_cache(maxsize=1)
def allowed_columns():
    """Column names come from the database catalogue, never from the request."""
    tables = list(SOURCES.values())
    rows = db.query_all(
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = ANY(%s) ORDER BY table_name, ordinal_position",
        (tables,),
    )
    result = {t: [] for t in tables}
    for row in rows:
        result[row["table_name"]].append(row["column_name"])
    return result


def calculated_columns(source_id: str) -> dict:
    """name -> SQL for the columns this app works out for a source."""
    columns = {}
    if source_id == "incident":
        columns.update(sla.expressions(cache.cached("as_of", charts.as_of)))
    columns[COLLAB_COLUMN] = sql.SQL(collab.status_sql(f'"{SOURCES[source_id]}".number'))
    return columns


def calculated_names(source_id: str) -> list:
    return (list(sla.COLUMNS) if source_id == "incident" else []) + [COLLAB_COLUMN]


def filter_values(source_id: str) -> dict:
    """The values each filter can take for this source, read from the data, so no choice leads to an empty report."""
    table = sql.Identifier(SOURCES[source_id])
    values = {}
    for name, per_source in FILTER_COLUMN.items():
        column = per_source.get(source_id)
        if not column:
            continue
        rows = db.query_all(sql.SQL("SELECT DISTINCT {c} AS v FROM {t} WHERE {c} IS NOT NULL ORDER BY 1 LIMIT 500").format(
            c=sql.Identifier(column), t=table))
        values[name] = [r["v"] for r in rows]
    if source_id == "incident":
        values["sla"] = sla.STATUSES
    values["collab"] = [o["label"] for o in collab.options()]
    return values


@router.get("/sources")
def sources(user=Depends(require_page("reports"))):
    allowed = allowed_columns()
    return [
        {
            "id": source_id,
            "label": SOURCE_LABEL[source_id],
            "columns": [{"name": c, "label": label_for(c)} for c in allowed[table]]
                       + [{"name": c, "label": label_for(c), "calculated": True} for c in calculated_names(source_id)],
            "sla": sla.describe() if source_id == "incident" else None,
            "default_columns": DEFAULT_COLUMNS[source_id],
            "has_priority": source_id == "incident",
            "filters": [{"name": name, "label": FILTER_LABEL[name], "values": values}
                        for name, values in filter_values(source_id).items()],
        }
        for source_id, table in SOURCES.items()
    ]


def today_local() -> date:
    return datetime.now(ZoneInfo(settings.app_timezone)).date()


def build(config: ReportConfig, today: date | None = None):
    """Turn a report definition into safe SQL. Returns (columns, select, count, params)."""
    source = config.source
    if source not in SOURCES:
        raise HTTPException(status_code=400, detail=f"source must be one of: {', '.join(SOURCES)}")
    table = SOURCES[source]
    allowed = allowed_columns()[table]

    chosen = [c.strip() for c in config.columns if c and c.strip()] or DEFAULT_COLUMNS[source]
    chosen = list(dict.fromkeys(chosen))
    calculated = calculated_columns(source)
    unknown = [c for c in chosen if c not in allowed and c not in calculated]
    if unknown:
        raise HTTPException(status_code=400, detail=f"unknown columns for {source}: {', '.join(unknown[:5])}")

    clauses, params = [], []
    if config.sla:
        if source != "incident":
            raise HTTPException(status_code=400, detail="SLA status applies to incidents only.")
        if config.sla not in sla.STATUSES:
            raise HTTPException(status_code=400, detail=f"sla must be one of: {', '.join(sla.STATUSES)}")
        clauses.append(sql.SQL("{} = %s").format(calculated["sla_status"]))
        params.append(config.sla)
    if config.collab:
        by_label = {o["label"]: o["id"] for o in collab.options()}
        status_id = by_label.get(config.collab, config.collab)
        if status_id not in collab.STATUSES:
            raise HTTPException(status_code=400, detail=f"collab must be one of: {', '.join(by_label)}")
        clauses.append(sql.SQL(collab.filter_sql(f'"{table}".number', status_id)))
        params.append(status_id)
    for name in FILTER_COLUMN:
        value = getattr(config, name)
        if not value:
            continue
        column = FILTER_COLUMN[name].get(source)
        if not column:
            raise HTTPException(status_code=400, detail=f"{FILTER_LABEL[name].lower()} does not apply to {SOURCE_LABEL[source].lower()}")
        clauses.append(sql.SQL("{} = %s").format(sql.Identifier(column)))
        params.append(value)

    date_from, date_to = config.date_from, config.date_to
    if config.period in PERIOD_DAYS:
        today = today or today_local()
        date_from, date_to = today - timedelta(days=PERIOD_DAYS[config.period]), today
    elif config.period == "all":
        date_from = date_to = None
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=400, detail="The start date is after the end date.")
    if date_from:
        clauses.append(sql.SQL("opened_at >= %s"))
        params.append(date_from)
    if date_to:
        clauses.append(sql.SQL("opened_at < %s"))
        params.append(date_to + timedelta(days=1))

    where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("")
    table_id = sql.Identifier(table)
    select = sql.SQL("SELECT {cols} FROM {table}{where} ORDER BY opened_at DESC NULLS LAST, number").format(
        cols=sql.SQL(", ").join(
            sql.SQL("{} AS {}").format(calculated[c], sql.Identifier(c)) if c in calculated else sql.Identifier(c)
            for c in chosen),
        table=table_id, where=where)
    count = sql.SQL("SELECT count(*) AS n FROM {table}{where}").format(table=table_id, where=where)
    return chosen, select, count, params


def from_query(
    source: str,
    columns: Optional[str] = Query(None, description="comma-separated column names"),
    priority: Optional[str] = None,
    state: Optional[str] = None,
    category: Optional[str] = None,
    group: Optional[str] = None,
    sla: Optional[str] = None,
    collab: Optional[str] = None,
    period: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> ReportConfig:
    if period is None:  # older links carry only dates
        period = "custom" if (date_from or date_to) else "all"
    if period not in PERIOD_LABEL:
        raise HTTPException(status_code=400, detail=f"period must be one of: {', '.join(PERIOD_LABEL)}")
    return ReportConfig(
        source=source, columns=[c for c in (columns or "").split(",") if c.strip()],
        state=state or None, priority=priority or None, category=category or None, group=group or None,
        sla=sla or None, collab=collab or None, period=period, date_from=date_from, date_to=date_to,
    )


def describe(config: ReportConfig) -> dict:
    """The filters in plain words, for the audit log and for report emails."""
    filters = {FILTER_LABEL[name]: getattr(config, name) for name in FILTER_LABEL if getattr(config, name)}
    if config.period == "custom":
        if config.date_from:
            filters["Opened from"] = str(config.date_from)
        if config.date_to:
            filters["Opened to"] = str(config.date_to)
    elif config.period != "all":
        filters["Opened"] = PERIOD_LABEL[config.period]
    return filters


@router.get("/preview")
def preview(config: ReportConfig = Depends(from_query), user=Depends(require_page("reports"))):
    chosen, select, count, params = build(config)
    total = db.query_one(count, params)["n"]
    rows = db.query_all(select + sql.SQL(" LIMIT %s"), params + [PREVIEW_ROWS])
    return {
        "columns": [{"name": c, "label": label_for(c)} for c in chosen],
        "rows": rows,
        "total": total,
        "preview_rows": PREVIEW_ROWS,
    }


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        # Stops spreadsheet programs from running text that looks like a formula.
        return "'" + value
    return value


def csv_stream(chosen, select, params):
    """The report as CSV text, a batch at a time (so a large report never sits in memory)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    buffer.write("﻿")  # byte-order mark, so Excel reads accents correctly
    writer.writerow([label_for(c) for c in chosen])
    yield buffer.getvalue()
    with db.pool.connection() as conn:
        with conn.cursor(name="report_export") as cursor:
            cursor.execute(select, params)
            while True:
                batch = cursor.fetchmany(1000)
                if not batch:
                    break
                buffer.seek(0)
                buffer.truncate()
                for row in batch:
                    writer.writerow([_csv_cell(row[c]) for c in chosen])
                yield buffer.getvalue()


def csv_bytes(config: ReportConfig, max_rows: int):
    """The report as one CSV file, for an email attachment. Returns (bytes, rows in the file, total matching rows)."""
    chosen, select, count, params = build(config)
    total = db.query_one(count, params)["n"]
    data = "".join(csv_stream(chosen, select + sql.SQL(" LIMIT %s"), params + [max_rows])).encode("utf-8")
    return data, min(total, max_rows), total


@router.get("/export")
def export(config: ReportConfig = Depends(from_query), user=Depends(require_page("reports"))):
    chosen, select, count, params = build(config)
    total = db.query_one(count, params)["n"]
    audit(user["id"], "report_export", {
        "source": config.source, "columns": chosen, "rows": total,
        "filters": {"priority": config.priority, "state": config.state, "category": config.category,
                    "group": config.group, "sla": config.sla, "collab": config.collab, "period": config.period,
                    "date_from": str(config.date_from) if config.date_from else None,
                    "date_to": str(config.date_to) if config.date_to else None},
    })
    filename = f"{config.source}_report_{date.today():%Y%m%d}.csv"
    return StreamingResponse(
        csv_stream(chosen, select, params),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------- saved reports and schedules
class SaveBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    config: ReportConfig


class UpdateBody(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    config: Optional[ReportConfig] = None


class ScheduleBody(BaseModel):
    frequency: Literal["none", "daily", "weekly", "monthly"]
    hour: int = Field(default=8, ge=0, le=23)
    weekday: int = Field(default=0, ge=0, le=6, description="0 = Monday")
    month_day: int = Field(default=1, ge=1, le=28)


_send_now = FailureLimiter(5, 600)  # "Send now" is limited to 5 emails per person every 10 minutes


def clear_limits():
    _send_now.clear()


def _name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise HTTPException(status_code=422, detail="Give the report a name.")
    return name


def _own(report_id: int, user):
    report = saved_reports.get(report_id, user["id"])
    if report is None:
        raise HTTPException(status_code=404, detail="That saved report was not found.")
    return report


@router.get("/saved")
def list_saved(user=Depends(require_page("reports"))):
    return {
        "reports": saved_reports.list_for(user["id"]),
        "max": saved_reports.MAX_PER_USER,
        "email_enabled": mailer.enabled(),
        "email": prefs.get(user["id"], "report_email"),
        "timezone": settings.app_timezone,
    }


@router.post("/saved")
def save(body: SaveBody, user=Depends(require_page("reports"))):
    build(body.config)  # refuses unknown columns and filters before anything is stored
    result = saved_reports.create(user["id"], _name(body.name), body.config.model_dump(mode="json"))
    if result == "duplicate":
        raise HTTPException(status_code=409, detail="You already have a report with that name. Choose another name.")
    if result == "full":
        raise HTTPException(status_code=409, detail=f"You can keep up to {saved_reports.MAX_PER_USER} saved reports. Delete one first.")
    audit(user["id"], "report_saved", {"report_id": result["id"], "name": result["name"], "source": body.config.source})
    return result


@router.put("/saved/{report_id}")
def update(report_id: int, body: UpdateBody, user=Depends(require_page("reports"))):
    _own(report_id, user)
    if body.config:
        build(body.config)
    result = saved_reports.update(
        report_id, user["id"], _name(body.name) if body.name is not None else None,
        body.config.model_dump(mode="json") if body.config else None)
    if result == "duplicate":
        raise HTTPException(status_code=409, detail="You already have a report with that name. Choose another name.")
    audit(user["id"], "report_saved", {"report_id": report_id, "name": result["name"], "source": result["config"]["source"]})
    return result


@router.delete("/saved/{report_id}")
def delete(report_id: int, user=Depends(require_page("reports"))):
    report = _own(report_id, user)
    saved_reports.delete(report_id, user["id"])
    audit(user["id"], "report_deleted", {"report_id": report_id, "name": report["name"]})
    return {"deleted": 1}


@router.put("/saved/{report_id}/schedule")
def schedule(report_id: int, body: ScheduleBody, user=Depends(require_page("reports"))):
    _own(report_id, user)
    if body.frequency != "none" and not prefs.get(user["id"], "report_email"):
        raise HTTPException(status_code=409, detail="Add the email address for your reports in Settings first.")
    result = saved_reports.set_schedule(report_id, user["id"], body.frequency, body.hour, body.weekday, body.month_day)
    audit(user["id"], "report_schedule_set", {"report_id": report_id, "frequency": body.frequency})
    return result


@router.post("/saved/{report_id}/send")
def send_now(report_id: int, user=Depends(require_page("reports"))):
    """Email this report to yourself now. Also the way to check that email delivery works."""
    report = _own(report_id, user)
    if not mailer.enabled():
        raise HTTPException(status_code=409, detail="Email is not connected on this server, so nothing was sent.")
    if not prefs.get(user["id"], "report_email"):
        raise HTTPException(status_code=409, detail="Add the email address for your reports in Settings first.")
    key = str(user["id"])
    if _send_now.blocked(key):
        raise HTTPException(status_code=429, detail="You have sent several reports in the last few minutes. Try again shortly.")
    _send_now.record(key)
    status, detail = saved_reports.deliver(report, user)
    saved_reports.record_run(report_id, status, detail)
    if status != "sent":
        raise HTTPException(status_code=502, detail=detail)
    return {"status": status, "detail": detail}
