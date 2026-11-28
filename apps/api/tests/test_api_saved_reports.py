"""Saved reports and sending them by email on a schedule. Email goes to a fake sender, so nothing leaves the machine."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from app import mailer, saved_reports
from app.config import settings
from app.routers import reports
from tests.conftest import connect

CONFIG = {"source": "incident", "columns": ["number", "priority", "category"], "state": "New", "period": "all"}


@pytest.fixture(autouse=True)
def clean(client, monkeypatch):
    with connect() as conn:
        conn.execute("TRUNCATE saved_report, user_pref")
    reports.clear_limits()
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    monkeypatch.setattr(settings, "report_email_domains", set())
    yield


@pytest.fixture
def outbox(monkeypatch):
    """Switch email on, and catch every message instead of sending it."""
    sent = []
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_from", "reports@example.test")
    monkeypatch.setattr(mailer, "send", lambda to, subject, body, name=None, data=None: sent.append(
        {"to": to, "subject": subject, "body": body, "name": name, "data": data}))
    return sent


def save(who, name="New incidents", config=CONFIG):
    return who.post("/api/reports/saved", json={"name": name, "config": config})


def make_due(report_id):
    with connect() as conn:
        conn.execute("UPDATE saved_report SET next_run_at = now() - interval '1 minute' WHERE id = %s", (report_id,))


def test_incident_reports_start_with_category_and_subcategory_chosen(as_user):
    sources = {s["id"]: s for s in as_user("whitney").get("/api/reports/sources").json()}
    defaults = sources["incident"]["default_columns"]
    assert "category" in defaults and "subcategory" in defaults
    assert {"number", "opened_at", "state", "priority", "assignment_group", "assigned_to", "short_description"} <= set(defaults)
    for source in sources.values():  # every default column really exists, so the first preview is never an error
        assert set(source["default_columns"]) <= {c["name"] for c in source["columns"]}
        assert as_user("whitney").get(f"/api/reports/preview?source={source['id']}").json()["total"] > 0
    filters = {f["name"]: f["values"] for f in sources["incident"]["filters"]}
    assert set(filters) == {"state", "priority", "category", "group", "sla", "collab"} and "New" in filters["state"]
    assert [f["name"] for f in sources["request_item"]["filters"]] == ["state", "collab"]  # only filters the source really has


def test_filters_narrow_the_report_and_wrong_ones_are_refused(as_user):
    pe = as_user("whitney")
    assert pe.get("/api/reports/preview?source=incident&group=Network").json()["total"] == 4
    assert pe.get("/api/reports/preview?source=change&group=Facilities").json()["total"] == 1
    assert pe.get("/api/reports/preview?source=incident&period=last_7_days").json()["total"] == 0  # test tickets are from 2026-10-01
    assert pe.get("/api/reports/preview?source=incident&date_from=2026-10-01&date_to=2026-10-01").json()["total"] == 8
    assert pe.get("/api/reports/preview?source=request_item&category=Network").status_code == 400
    assert pe.get("/api/reports/preview?source=incident&period=someday").status_code == 400
    assert pe.get("/api/reports/preview?source=incident&date_from=2026-10-05&date_to=2026-10-01").status_code == 400


def test_a_report_is_saved_reopened_renamed_and_deleted(as_user):
    pe = as_user("whitney")
    saved = save(pe).json()
    assert saved["name"] == "New incidents" and saved["config"]["columns"] == ["number", "priority", "category"]
    listing = pe.get("/api/reports/saved").json()
    assert [r["name"] for r in listing["reports"]] == ["New incidents"] and listing["email_enabled"] is False
    assert save(pe, "new INCIDENTS").status_code == 409  # same name, different capitals
    renamed = pe.put(f"/api/reports/saved/{saved['id']}", json={"name": "Fresh incidents", "config": {**CONFIG, "state": None}}).json()
    assert renamed["name"] == "Fresh incidents" and renamed["config"]["state"] is None
    assert pe.delete(f"/api/reports/saved/{saved['id']}").status_code == 200
    assert pe.get("/api/reports/saved").json()["reports"] == []
    with connect() as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM app_audit_log WHERE action LIKE 'report_%' ORDER BY id")]
    assert actions == ["report_saved", "report_saved", "report_deleted"]


def test_a_report_that_could_not_run_is_not_saved(as_user):
    pe = as_user("whitney")
    assert save(pe, config={**CONFIG, "columns": ["number", "password_hash"]}).status_code == 400
    assert save(pe, config={**CONFIG, "source": "app_user"}).status_code == 400
    assert save(pe, name=" ").status_code in (400, 422)
    assert save(pe, name="x" * 81).status_code == 422


def test_saved_reports_are_private_to_their_owner(as_user):
    mine = save(as_user("whitney")).json()["id"]
    other = as_user("amaya")
    assert other.get("/api/reports/saved").json()["reports"] == []
    assert other.put(f"/api/reports/saved/{mine}", json={"name": "Mine now"}).status_code == 404
    assert other.put(f"/api/reports/saved/{mine}/schedule", json={"frequency": "daily"}).status_code == 404
    assert other.post(f"/api/reports/saved/{mine}/send").status_code == 404
    assert other.delete(f"/api/reports/saved/{mine}").status_code == 404
    assert as_user("carlos").get("/api/reports/saved").status_code == 403  # team members have no Reports page


def test_there_is_a_limit_on_saved_reports(as_user, monkeypatch):
    monkeypatch.setattr(saved_reports, "MAX_PER_USER", 2)
    pe = as_user("whitney")
    assert save(pe, "One").status_code == 200 and save(pe, "Two").status_code == 200
    assert save(pe, "Three").status_code == 409


def test_next_run_times_follow_the_app_time_zone(monkeypatch):
    monkeypatch.setattr(settings, "app_timezone", "America/Chicago")
    chicago = ZoneInfo("America/Chicago")
    wednesday_noon = datetime(2026, 11, 11, 12, 0, tzinfo=chicago)

    def local(frequency, hour=8, weekday=0, month_day=1, after=wednesday_noon):
        return saved_reports.next_run(frequency, hour, weekday, month_day, after).astimezone(chicago)

    assert local("daily") == datetime(2026, 11, 12, 8, 0, tzinfo=chicago)            # 8:00 has passed today
    assert local("daily", hour=15) == datetime(2026, 11, 11, 15, 0, tzinfo=chicago)  # later today
    assert local("weekly", weekday=0) == datetime(2026, 11, 16, 8, 0, tzinfo=chicago)  # next Monday
    assert local("weekly", weekday=2) == datetime(2026, 11, 18, 8, 0, tzinfo=chicago)  # Wednesday 8:00 has passed: next week
    assert local("monthly", month_day=1) == datetime(2026, 12, 1, 8, 0, tzinfo=chicago)
    assert local("monthly", month_day=20) == datetime(2026, 11, 20, 8, 0, tzinfo=chicago)
    december = datetime(2026, 12, 15, 12, 0, tzinfo=chicago)
    assert local("monthly", month_day=1, after=december) == datetime(2027, 1, 1, 8, 0, tzinfo=chicago)
    assert saved_reports.next_run("daily", 8, 0, 1, wednesday_noon).tzinfo == timezone.utc


def test_a_schedule_needs_an_email_address_first(as_user):
    pe = as_user("whitney")
    report = save(pe).json()["id"]
    assert pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "weekly", "weekday": 0, "hour": 8}).status_code == 409
    assert pe.put("/api/prefs/report_email", json={"value": " Whitney@Example.org "}).json()["value"] == "whitney@example.org"
    scheduled = pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "weekly", "weekday": 0, "hour": 8}).json()
    assert scheduled["frequency"] == "weekly" and scheduled["weekday"] == 0 and scheduled["next_run_at"] is not None
    off = pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "none"}).json()
    assert off["frequency"] is None and off["next_run_at"] is None
    assert pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "hourly"}).status_code == 422
    assert pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "daily", "hour": 24}).status_code == 422


def test_a_due_report_is_emailed_to_its_owner_with_the_csv_attached(as_user, outbox):
    pe = as_user("whitney")
    pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"})
    report = save(pe).json()["id"]
    pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "daily", "hour": 8})
    assert saved_reports.run_due() == 0 and outbox == []  # not due yet

    make_due(report)
    assert saved_reports.run_due() == 1
    [mail] = outbox
    assert mail["to"] == "whitney@example.org" and "New incidents" in mail["subject"]
    assert "ServiceNow status: New" in mail["body"] and "Rows: 4" in mail["body"]
    lines = mail["data"].decode("utf-8-sig").splitlines()
    assert lines[0] == "Ticket Number,Priority,Category" and len(lines) == 1 + 4 and mail["name"].endswith(".csv")

    after = pe.get("/api/reports/saved").json()["reports"][0]
    assert after["last_status"] == "sent" and "4 rows" in after["last_detail"]
    assert datetime.fromisoformat(after["next_run_at"]) > datetime.now(timezone.utc)  # moved on to the next day
    assert saved_reports.run_due() == 0 and len(outbox) == 1  # and it is not sent twice
    with connect() as conn:
        detail = conn.execute("SELECT detail FROM app_audit_log WHERE action = 'report_emailed'").fetchone()[0]
    assert detail["rows"] == 4 and detail["name"] == "New incidents"


def test_without_email_settings_nothing_is_sent_and_the_page_is_told(as_user):
    pe = as_user("whitney")
    pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"})
    report = save(pe).json()["id"]
    pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "daily", "hour": 8})
    make_due(report)
    assert saved_reports.run_due() == 1
    after = pe.get("/api/reports/saved").json()["reports"][0]
    assert after["last_status"] == "not_sent" and "not connected" in after["last_detail"]
    assert after["next_run_at"] is not None  # the schedule is kept for when email is connected
    assert pe.post(f"/api/reports/saved/{report}/send").status_code == 409


def test_a_report_is_not_sent_once_its_owner_loses_access(as_user, outbox):
    pe = as_user("whitney")
    pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"})
    report = save(pe).json()["id"]
    pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "daily", "hour": 8})
    make_due(report)
    with connect() as conn:
        conn.execute("UPDATE app_user SET role = 'team_member' WHERE username = 'whitney'")
    try:
        assert saved_reports.run_due() == 1 and outbox == []
        with connect() as conn:
            assert "no longer has access" in conn.execute("SELECT last_detail FROM saved_report").fetchone()[0]
    finally:
        with connect() as conn:
            conn.execute("UPDATE app_user SET role = 'process_excellence' WHERE username = 'whitney'")


def test_send_now_emails_the_report_and_is_rate_limited(as_user, outbox):
    pe = as_user("whitney")
    report = save(pe).json()["id"]
    assert pe.post(f"/api/reports/saved/{report}/send").status_code == 409  # no email address yet
    pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"})
    for _ in range(5):
        assert pe.post(f"/api/reports/saved/{report}/send").json()["status"] == "sent"
    assert pe.post(f"/api/reports/saved/{report}/send").status_code == 429
    assert len(outbox) == 5


def test_a_mail_failure_is_reported_plainly_and_does_not_stop_other_reports(as_user, outbox, monkeypatch):
    pe = as_user("whitney")
    pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"})
    first, second = save(pe, "One").json()["id"], save(pe, "Two").json()["id"]
    for report in (first, second):
        pe.put(f"/api/reports/saved/{report}/schedule", json={"frequency": "daily", "hour": 8})
        make_due(report)

    def broken(*args, **kwargs):
        raise OSError("connection refused: smtp-password=hunter2")

    monkeypatch.setattr(mailer, "send", broken)
    assert saved_reports.run_due() == 2
    for row in pe.get("/api/reports/saved").json()["reports"]:
        assert row["last_status"] == "failed" and "hunter2" not in row["last_detail"]
    assert pe.post(f"/api/reports/saved/{first}/send").status_code == 502


def test_reports_can_be_limited_to_the_organisations_email_domain(as_user, monkeypatch):
    monkeypatch.setattr(settings, "report_email_domains", {"example.org"})
    pe = as_user("whitney")
    assert pe.put("/api/prefs/report_email", json={"value": "whitney@gmail.com"}).status_code == 422
    assert pe.put("/api/prefs/report_email", json={"value": "whitney@example.org"}).status_code == 200


def test_the_real_sender_speaks_smtp(monkeypatch):
    """mailer.send against a stand-in SMTP class: checks STARTTLS, sign-in and the attachment, without a network."""
    calls = []

    class FakeSmtp:
        def __init__(self, host, port, timeout=None):
            calls.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            calls.append(("quit",))

        def starttls(self, context=None):
            calls.append(("starttls",))

        def login(self, username, password):
            calls.append(("login", username))

        def send_message(self, message):
            calls.append(("send", message))

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSmtp)
    for name, value in (("smtp_host", "smtp.example.test"), ("smtp_port", 587), ("smtp_from", "reports@example.test"),
                        ("smtp_username", "reports"), ("smtp_password", "secret"), ("smtp_starttls", True)):
        monkeypatch.setattr(settings, name, value)
    mailer.send("whitney@example.org", "Subject", "Body", "report.csv", b"a,b\n1,2\n")
    assert [c[0] for c in calls] == ["connect", "starttls", "login", "send", "quit"]
    message = calls[3][1]
    assert message["To"] == "whitney@example.org" and message["From"] == "reports@example.test"
    [attachment] = list(message.iter_attachments())
    assert attachment.get_filename() == "report.csv" and attachment.get_content_type() == "text/csv"

    monkeypatch.setattr(settings, "smtp_host", "")
    with pytest.raises(RuntimeError):
        mailer.send("whitney@example.org", "Subject", "Body")
