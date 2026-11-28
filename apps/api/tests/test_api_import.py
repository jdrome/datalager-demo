"""The admin Import page's API, using the made-up files in demo-data/."""
import csv
import pathlib

import pytest

from tests.conftest import connect

DEMO = pathlib.Path(__file__).resolve().parents[3] / "demo-data"
FILES = {
    "incident": "incident.csv",
    "change_request": "change_request.csv",
    "request_item": "sc_req_item.csv",
    "request_task": "sc_task.csv",
    "change_approval": "change_approvals.csv",
    "request_item_approval": "ritm_approvals.csv",
}


@pytest.fixture(autouse=True)
def empty_tables(client):
    """The shared seed is not wanted here: start from empty ticket tables."""
    with connect() as conn:
        conn.execute(
            "TRUNCATE incident, change_request, change_approval, request_item, request_task, request_item_approval, "
            "ticket_audit, ingest_run, app_audit_log RESTART IDENTITY CASCADE"
        )
    yield


def csv_rows(name):
    with open(DEMO / FILES[name], newline="", encoding="utf-8-sig") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def send(client, table, check=False, data=None, name=None):
    body = data if data is not None else (DEMO / FILES[table]).read_bytes()
    return client.post(
        f"/api/import/{table}" + ("/check" if check else ""),
        content=body,
        headers={"Content-Type": "text/csv", "X-File-Name": name or FILES[table]},
    )


def count(table):
    with connect() as conn:
        return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_lists_the_six_file_types(as_user):
    r = as_user("admin").get("/api/import/types").json()
    assert {t["id"] for t in r["types"]} == set(FILES) and r["max_mb"] > 0


def test_check_reports_what_would_happen_and_changes_nothing(as_user):
    r = send(as_user("admin"), "incident", check=True)
    assert r.status_code == 200
    body = r.json()
    assert body["committed"] is False and body["added"] == body["rows_read"] == csv_rows("incident")
    assert count("incident") == 0


def test_import_loads_records_then_a_repeat_changes_nothing(as_user):
    admin = as_user("admin")
    first = send(admin, "incident").json()
    assert first["committed"] is True and first["added"] == csv_rows("incident") and count("incident") == first["added"]
    again = send(admin, "incident").json()
    assert again["added"] == 0 and again["changed"] == 0 and again["unchanged"] == first["added"]


def test_import_detects_a_changed_record_and_audits_it_with_who_and_which_file(as_user):
    admin = as_user("admin")
    send(admin, "incident")
    import io

    # Change one cell in the first data row, using the csv module so quoting stays correct.
    rows = list(csv.reader(io.StringIO((DEMO / FILES["incident"]).read_text(encoding="utf-8-sig"))))
    header = rows[0]
    number = rows[1][0]
    rows[1][header.index("Assigned to")] = "Dana Imported"
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    result = send(admin, "incident", data=out.getvalue().encode(), name="update.csv").json()
    assert result["changed"] == 1 and result["added"] == 0
    entry = as_user("admin").get(f"/api/tickets/{number}/audit").json()["entries"][-1]
    assert entry["loaded_by"] == "Admin Test" and entry["file_name"] == "update.csv"
    assert any(c["field"] == "assigned_to" and c["new"] == "Dana Imported" for c in entry["changes"])


def test_approvals_replace_those_of_the_tickets_named_in_the_file(as_user):
    admin = as_user("admin")
    send(admin, "change_request")
    first = send(admin, "change_approval").json()
    assert first["added"] == csv_rows("change_approval") == count("change_approval")
    again = send(admin, "change_approval").json()
    assert again["removed"] == first["added"] and count("change_approval") == first["added"]


def test_approvals_for_an_unknown_ticket_are_refused(as_user):
    r = send(as_user("admin"), "change_approval")  # no change requests loaded yet
    assert r.status_code == 400 and count("change_approval") == 0


def test_wrong_file_type_gets_a_short_friendly_error(as_user):
    r = send(as_user("admin"), "change_request", data=(DEMO / FILES["incident"]).read_bytes())
    assert r.status_code == 400
    assert "does not look like" in r.json()["detail"] and len(r.json()["detail"]) < 400
    assert count("change_request") == 0


def test_duplicate_numbers_in_a_file_are_refused(as_user):
    import io

    rows = list(csv.reader(io.StringIO((DEMO / FILES["incident"]).read_text(encoding="utf-8-sig"))))
    out = io.StringIO()
    csv.writer(out).writerows(rows[:3] + [rows[2]])  # header, two records, then the second one again
    r = send(as_user("admin"), "incident", data=out.getvalue().encode())
    assert r.status_code == 400 and "more than once" in r.json()["detail"]
    assert count("incident") == 0


def test_empty_file_and_unknown_type_are_refused(as_user):
    admin = as_user("admin")
    assert send(admin, "incident", data=b"").status_code == 400
    assert admin.post("/api/import/nonsense", content=b"a\n1\n", headers={"Content-Type": "text/csv"}).status_code == 404


def test_file_that_is_not_utf8_is_refused_without_a_crash(as_user):
    r = send(as_user("admin"), "incident", data=b"Number\n\xff\xfe\xfa\n")
    assert r.status_code == 400


def test_real_imports_are_recorded_in_history_and_never_with_row_contents(as_user):
    admin = as_user("admin")
    send(admin, "incident")
    runs = admin.get("/api/import/history").json()["runs"]
    assert runs and runs[0]["table_name"] == "incident" and runs[0]["status"] == "ok"
    with connect() as conn:
        detail = conn.execute("SELECT detail::text FROM app_audit_log WHERE action = 'import_run'").fetchone()[0]
    assert "Assigned" not in detail and "INC" not in detail
