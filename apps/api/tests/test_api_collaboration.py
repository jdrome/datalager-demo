"""Project collaboration: this app's own status and work notes, kept apart from the ServiceNow status.

INC1000003 is "New" in the (made-up) ServiceNow data. Carlos sets its collaboration status to "In progress".
Both must then be true at once, and each filter must look at its own status only.
"""
import pytest

from .conftest import connect

TICKET = "INC1000003"          # ServiceNow status: New
ACTIVE = "INC1000002"          # ServiceNow status: In Progress


@pytest.fixture(autouse=True)
def clean():
    from app.routers import collab as router
    router.clear_limits()
    with connect() as conn:
        conn.execute("TRUNCATE ticket_collab, ticket_note")
    yield


def numbers(response):
    return {t["ticket_number"] for t in response.json()["items"]}


def snapshot():
    with connect() as conn:
        return conn.execute("SELECT md5(string_agg(i::text, '|' ORDER BY number)) FROM incident i").fetchone()[0]


def test_a_ticket_starts_not_started_with_no_notes(as_user):
    body = as_user("amaya").get(f"/api/tickets/{TICKET}/collaboration").json()
    assert body["status"] == "not_started" and body["status_label"] == "Not started" and body["notes"] == []
    assert [o["id"] for o in body["options"]] == ["not_started", "in_progress", "blocked", "complete"]


def test_carlos_sets_status_and_note_and_amaya_sees_them(as_user):
    before = snapshot()
    saved = as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration",
                                   json={"collaboration_status": "in_progress", "note": "Called the plant; waiting on a part."})
    assert saved.status_code == 200 and saved.json()["status_changed"] and saved.json()["note_added"]

    seen = as_user("amaya").get(f"/api/tickets/{TICKET}/collaboration").json()
    assert seen["status"] == "in_progress" and seen["status_label"] == "In progress"
    assert seen["updated_by"] == "Carlos Test"
    note = seen["notes"][0]
    assert note["author_name"] == "Carlos Test" and note["body"] == "Called the plant; waiting on a part."
    assert note["status_to_label"] == "In progress" and note["created_at"]

    # The ServiceNow ticket is exactly as it was: still New, and not one imported value changed.
    detail = as_user("amaya").get(f"/api/tickets/{TICKET}").json()
    assert detail["fields"]["state"] == "New"
    assert snapshot() == before


def test_servicenow_status_filter_ignores_the_collaboration_status(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "in_progress"})
    amaya = as_user("amaya")

    in_progress_in_servicenow = numbers(amaya.get("/api/tickets", params={"state": "In Progress"}))
    assert TICKET not in in_progress_in_servicenow and ACTIVE in in_progress_in_servicenow
    assert TICKET in numbers(amaya.get("/api/tickets", params={"state": "New"}))

    in_progress_for_the_team = numbers(amaya.get("/api/tickets", params={"collaboration": "in_progress"}))
    assert in_progress_for_the_team == {TICKET}          # ACTIVE is In Progress in ServiceNow only

    both = numbers(amaya.get("/api/tickets", params={"state": "New", "collaboration": "in_progress"}))
    assert both == {TICKET}
    assert numbers(amaya.get("/api/tickets", params={"state": "In Progress", "collaboration": "in_progress"})) == set()


def test_reverse_case_servicenow_in_progress_team_not_started(as_user):
    amaya = as_user("amaya")
    assert ACTIVE in numbers(amaya.get("/api/tickets", params={"collaboration": "not_started"}))
    assert ACTIVE not in numbers(amaya.get("/api/tickets", params={"collaboration": "in_progress"}))


def test_complete_does_not_close_the_ticket(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "complete"})
    amaya = as_user("amaya")
    assert amaya.get(f"/api/tickets/{TICKET}").json()["fields"]["state"] == "New"
    assert TICKET in numbers(amaya.get("/api/tickets", params={"open": "yes"}))       # still open in ServiceNow terms
    assert TICKET not in numbers(amaya.get("/api/tickets", params={"state": "Closed"}))


def test_the_list_shows_both_statuses_side_by_side(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "blocked"})
    rows = {t["ticket_number"]: t for t in as_user("amaya").get("/api/tickets", params={"type": "incident"}).json()["items"]}
    assert rows[TICKET]["state"] == "New" and rows[TICKET]["collaboration_status"] == "Blocked"
    assert rows[ACTIVE]["state"] == "In Progress" and rows[ACTIVE]["collaboration_status"] == "Not started"


def test_notes_stay_with_their_ticket_newest_first(as_user):
    carlos, amaya = as_user("carlos"), as_user("amaya")
    carlos.post(f"/api/tickets/{TICKET}/collaboration", json={"note": "first"})
    amaya.post(f"/api/tickets/{TICKET}/collaboration", json={"note": "second"})
    carlos.post(f"/api/tickets/{ACTIVE}/collaboration", json={"note": "other ticket"})
    mine = amaya.get(f"/api/tickets/{TICKET}/collaboration").json()["notes"]
    assert [(n["body"], n["author_name"]) for n in mine] == [("second", "Amaya Test"), ("first", "Carlos Test")]
    other = amaya.get(f"/api/tickets/{ACTIVE}/collaboration").json()["notes"]
    assert [n["body"] for n in other] == ["other ticket"]


def test_status_survives_a_data_reload(as_user, client):
    """A full reload empties and refills the ticket tables; the team's status and notes must still be there."""
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "in_progress", "note": "kept"})
    with connect() as conn:
        row = conn.execute("SELECT * FROM incident WHERE number = %s", (TICKET,)).fetchone()
        conn.execute("DELETE FROM incident WHERE number = %s", (TICKET,))
        placeholders = ", ".join(["%s"] * len(row))
        conn.execute(f"INSERT INTO incident VALUES ({placeholders})", row)
    seen = as_user("amaya").get(f"/api/tickets/{TICKET}/collaboration").json()
    assert seen["status"] == "in_progress" and seen["notes"][0]["body"] == "kept"


@pytest.mark.parametrize("body", [{}, {"note": "   "}, {"collaboration_status": "Resolved"}, {"collaboration_status": "In Progress"},
                                  {"note": "x" * 2001}])
def test_bad_input_is_refused(as_user, body):
    assert as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json=body).status_code == 422


def test_setting_the_same_status_again_changes_nothing(as_user):
    carlos = as_user("carlos")
    carlos.post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "blocked"})
    assert carlos.post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "blocked"}).status_code == 422
    assert len(carlos.get(f"/api/tickets/{TICKET}/collaboration").json()["notes"]) == 1


def test_hidden_tickets_have_no_collaboration_for_team_members(as_user):
    as_user("amaya").post("/api/tickets/INC1000001/collaboration", json={"note": "P1 note"})
    carlos = as_user("carlos")
    assert carlos.get("/api/tickets/INC1000001/collaboration").status_code == 404
    assert carlos.post("/api/tickets/INC1000001/collaboration", json={"note": "x"}).status_code == 404
    assert "INC1000001" not in numbers(carlos.get("/api/tickets", params={"collaboration": "not_started"}))


def test_signed_out_people_cannot_read_or_write(client):
    from fastapi.testclient import TestClient
    from app.main import app
    anonymous = TestClient(app)
    assert anonymous.get(f"/api/tickets/{TICKET}/collaboration").status_code == 401
    assert anonymous.post(f"/api/tickets/{TICKET}/collaboration", json={"note": "x"}).status_code == 401


def test_audit_log_records_the_save_but_not_the_note_text(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "blocked", "note": "secret words"})
    with connect() as conn:
        detail = conn.execute("SELECT detail::text FROM app_audit_log WHERE action = 'collaboration_saved' ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert TICKET in detail and "blocked" in detail and "secret words" not in detail


def test_reports_keep_the_two_statuses_in_two_columns(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "in_progress"})
    amaya = as_user("amaya")
    preview = amaya.get("/api/reports/preview", params={"source": "incident", "columns": "number,state,collaboration_status"}).json()
    assert [c["label"] for c in preview["columns"]] == ["Ticket Number", "ServiceNow Status", "Collaboration Status"]
    rows = {r["number"]: r for r in preview["rows"]}
    assert rows[TICKET]["state"] == "New" and rows[TICKET]["collaboration_status"] == "In progress"

    by_servicenow = amaya.get("/api/reports/preview", params={"source": "incident", "columns": "number", "state": "In Progress"}).json()
    assert TICKET not in {r["number"] for r in by_servicenow["rows"]}
    by_team = amaya.get("/api/reports/preview", params={"source": "incident", "columns": "number", "collab": "In progress"}).json()
    assert {r["number"] for r in by_team["rows"]} == {TICKET} and by_team["total"] == 1


def test_no_route_can_change_a_servicenow_ticket(client):
    """The only write routes under /api/tickets are the collaboration ones (this app's own notes and status)."""
    from app.main import app
    writes = sorted((path, method.upper()) for path, methods in app.openapi()["paths"].items()
                    if path.startswith("/api/tickets") for method in methods if method not in ("get", "head", "options"))
    assert writes == [("/api/tickets/{number}/collaboration", "POST"),
                      ("/api/tickets/{number}/collaboration/notes/{note_id}", "DELETE"),
                      ("/api/tickets/{number}/collaboration/notes/{note_id}", "PUT")]


# ---------------------------------------------------------------- editing and deleting notes
def add(as_user, who, text, ticket=TICKET, status=None):
    body = {"note": text, **({"collaboration_status": status} if status else {})}
    return as_user(who).post(f"/api/tickets/{ticket}/collaboration", json=body).json()["notes"][0]["id"]


def notes(as_user, who, ticket=TICKET):
    return as_user(who).get(f"/api/tickets/{ticket}/collaboration").json()["notes"]


def url(note_id, ticket=TICKET):
    return f"/api/tickets/{ticket}/collaboration/notes/{note_id}"


def test_author_can_edit_their_own_note(as_user):
    before = snapshot()
    note_id = add(as_user, "carlos", "frist draft")
    original = notes(as_user, "carlos")[0]
    assert original["can_edit"] is True and original["edited_at"] is None

    edited = as_user("carlos").put(url(note_id), json={"note": "first draft"})
    assert edited.status_code == 200
    note = edited.json()["notes"][0]
    assert note["id"] == note_id and note["body"] == "first draft"            # same note, new text
    assert note["author_name"] == "Carlos Test" and note["created_at"] == original["created_at"]
    assert note["edited_at"] is not None and note["edited_by"] is None        # "edited", by the author
    assert snapshot() == before


def test_author_can_delete_their_own_note(as_user):
    before = snapshot()
    keep = add(as_user, "carlos", "keep")
    gone = add(as_user, "carlos", "delete me")
    assert as_user("carlos").delete(url(gone)).status_code == 200
    assert [n["id"] for n in notes(as_user, "amaya")] == [keep]
    with connect() as conn:
        assert conn.execute("SELECT count(*) FROM ticket_note WHERE id = %s", (gone,)).fetchone()[0] == 0
    assert snapshot() == before


def test_another_person_cannot_edit_or_delete_a_note(as_user):
    note_id = add(as_user, "carlos", "carlos wrote this")
    seen_by_amaya = notes(as_user, "amaya")[0]
    assert seen_by_amaya["can_edit"] is False                # the page offers her no buttons...
    amaya = as_user("amaya")                                   # ...and the server refuses a hand-made request
    assert amaya.put(url(note_id), json={"note": "changed by amaya"}).status_code == 403
    assert amaya.delete(url(note_id)).status_code == 403
    assert as_user("whitney").delete(url(note_id)).status_code == 403
    assert [(n["id"], n["body"], n["edited_at"]) for n in notes(as_user, "carlos")] == [(note_id, "carlos wrote this", None)]


def test_the_database_statement_itself_refuses_a_stranger(client):
    """Even if a route forgot to check, the UPDATE and DELETE change nothing for someone who is not the author or an admin."""
    from app import collab
    with connect() as conn:
        carlos, amaya, admin = (conn.execute("SELECT id FROM app_user WHERE username = %s", (u,)).fetchone()[0] for u in ("carlos", "amaya", "admin"))
        note_id = conn.execute("INSERT INTO ticket_note (ticket_number, author_id, author_name, body) VALUES (%s, %s, 'Carlos Test', 'mine') RETURNING id",
                               (TICKET, carlos)).fetchone()[0]
    stranger = {"id": amaya, "role": "project_manager"}
    assert collab.edit_note(TICKET, note_id, stranger, "hacked") is False
    assert collab.delete_note(TICKET, note_id, stranger) is False
    assert collab.edit_note("INC1000002", note_id, {"id": carlos, "role": "team_member"}, "wrong ticket") is False
    assert collab.edit_note(TICKET, note_id, {"id": admin, "role": "admin"}, "fixed by admin") is True
    assert collab.delete_note(TICKET, note_id, {"id": carlos, "role": "team_member"}) is True


def test_admin_can_edit_another_persons_note(as_user):
    before = snapshot()
    note_id = add(as_user, "carlos", "carlos wrote this")
    assert notes(as_user, "admin")[0]["can_edit"] is True
    assert as_user("admin").put(url(note_id), json={"note": "tidied by an admin"}).status_code == 200
    note = notes(as_user, "amaya")[0]
    assert note["body"] == "tidied by an admin" and note["author_name"] == "Carlos Test"   # still Carlos's note
    assert note["edited_by"] == "Admin Test" and note["edited_at"] is not None
    assert snapshot() == before


def test_admin_can_delete_another_persons_note(as_user):
    before = snapshot()
    note_id = add(as_user, "carlos", "remove me")
    assert as_user("admin").delete(url(note_id)).status_code == 200
    assert notes(as_user, "carlos") == []
    assert snapshot() == before


def test_a_note_can_only_be_reached_through_its_own_ticket(as_user):
    note_id = add(as_user, "carlos", "on ticket three")
    carlos = as_user("carlos")
    assert carlos.put(url(note_id, ACTIVE), json={"note": "moved"}).status_code == 404
    assert carlos.delete(url(note_id, ACTIVE)).status_code == 404
    assert carlos.delete(url(999999)).status_code == 404
    assert notes(as_user, "carlos")[0]["body"] == "on ticket three" and notes(as_user, "carlos", ACTIVE) == []


def test_team_member_cannot_touch_notes_on_a_ticket_hidden_from_them(as_user):
    note_id = add(as_user, "amaya", "about the P1", ticket="INC1000001")
    carlos = as_user("carlos")
    assert carlos.put(url(note_id, "INC1000001"), json={"note": "x"}).status_code == 404
    assert carlos.delete(url(note_id, "INC1000001")).status_code == 404


def test_a_note_that_came_with_a_status_change_can_be_deleted_and_the_status_stays(as_user):
    """Carlos: "started on it", Not started -> In progress. He deletes the note; the ticket is still In progress for the team."""
    before = snapshot()
    note_id = add(as_user, "carlos", "started on it", status="in_progress")
    result = as_user("carlos").delete(url(note_id))
    assert result.status_code == 200
    assert result.json()["notes"] == []                               # gone from the thread, the whole entry
    assert result.json()["status"] == "in_progress"                   # the collaboration status itself is untouched
    assert as_user("amaya").get(f"/api/tickets/{TICKET}").json()["fields"]["state"] == "New"   # and so is ServiceNow's
    assert TICKET in numbers(as_user("amaya").get("/api/tickets", params={"collaboration": "in_progress"}))
    assert as_user("carlos").delete(url(note_id)).status_code == 404  # already deleted
    assert snapshot() == before


def test_a_bare_status_change_line_can_be_deleted_but_not_edited(as_user):
    as_user("carlos").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "blocked"})
    entry = notes(as_user, "carlos")[0]
    assert entry["body"] == "" and entry["can_delete"] is True and entry["can_edit"] is False
    assert notes(as_user, "amaya")[0]["can_delete"] is False
    assert as_user("carlos").put(url(entry["id"]), json={"note": "text"}).status_code == 422
    assert as_user("amaya").delete(url(entry["id"])).status_code == 403
    assert as_user("admin").delete(url(entry["id"])).json()["status"] == "blocked"
    assert notes(as_user, "carlos") == []


def test_delete_flags_follow_the_same_rule_as_the_server(as_user):
    add(as_user, "carlos", "by carlos")
    assert [n["can_delete"] for n in notes(as_user, "carlos")] == [True]      # the author
    assert [n["can_delete"] for n in notes(as_user, "admin")] == [True]       # an admin
    assert [n["can_delete"] for n in notes(as_user, "amaya")] == [False]      # anyone else
    assert [n["can_delete"] for n in notes(as_user, "whitney")] == [False]


def test_status_can_still_be_changed_after_notes_are_deleted(as_user):
    first = add(as_user, "carlos", "one", status="in_progress")
    as_user("carlos").delete(url(first))
    saved = as_user("amaya").post(f"/api/tickets/{TICKET}/collaboration", json={"collaboration_status": "complete", "note": "done"}).json()
    assert saved["status"] == "complete" and [n["body"] for n in saved["notes"]] == ["done"]


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_an_edit_needs_real_text(as_user, text):
    note_id = add(as_user, "carlos", "fine")
    assert as_user("carlos").put(url(note_id), json={"note": text}).status_code == 422
    assert notes(as_user, "carlos")[0]["body"] == "fine"


def test_signed_out_people_cannot_edit_or_delete(as_user):
    from fastapi.testclient import TestClient
    from app.main import app
    note_id = add(as_user, "carlos", "mine")
    anonymous = TestClient(app)
    assert anonymous.put(url(note_id), json={"note": "x"}).status_code == 401
    assert anonymous.delete(url(note_id)).status_code == 401


def test_edits_and_deletes_are_logged_without_the_text(as_user):
    note_id = add(as_user, "carlos", "private words")
    as_user("admin").put(url(note_id), json={"note": "other private words"})
    as_user("admin").delete(url(note_id))
    with connect() as conn:
        rows = conn.execute("SELECT action, detail::text FROM app_audit_log WHERE action LIKE 'collaboration_note_%' ORDER BY id").fetchall()
    assert [r[0] for r in rows] == ["collaboration_note_edited", "collaboration_note_deleted"]
    assert all("private words" not in r[1] and TICKET in r[1] and '"own_note": false' in r[1] for r in rows)
