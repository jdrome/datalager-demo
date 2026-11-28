"""The ticket audit log: what is recorded when a ticket's data changes between loads."""
from tests.conftest import connect


def audit(client, number):
    r = client.get(f"/api/tickets/{number}/audit")
    assert r.status_code == 200, r.text
    return r.json()["entries"]


def test_new_ticket_starts_with_a_first_loaded_entry_holding_its_state(as_user):
    entries = audit(as_user("amaya"), "INC1000002")
    assert [e["headline"] for e in entries] == ["First loaded"]
    state = {s["field"]: s["value"] for s in entries[0]["state"]}
    assert state["priority"] == "P3 - Average" and state["assigned_to"] == "Ben Test"
    assert state["assignment_group"] == "Desktop"


def test_reassignment_is_recorded_with_old_and_new_values(as_user):
    with connect() as conn:
        conn.execute("UPDATE incident SET assigned_to = 'Eve Test', assignment_group = 'Service Desk' WHERE number = 'INC1000002'")
    entries = audit(as_user("amaya"), "INC1000002")
    assert [e["headline"] for e in entries] == ["First loaded", "Reassigned"]
    changes = {c["field"]: (c["old"], c["new"]) for c in entries[1]["changes"]}
    assert changes == {"assigned_to": ("Ben Test", "Eve Test"), "assignment_group": ("Desktop", "Service Desk")}
    after = {s["field"]: s["value"] for s in entries[1]["state"]}
    assert after["assigned_to"] == "Eve Test"


def test_state_and_priority_changes_are_named_in_the_headline(as_user):
    with connect() as conn:
        conn.execute("UPDATE incident SET state = 'Resolved' WHERE number = 'INC1000005'")
        conn.execute("UPDATE incident SET priority = 'P4 - Low' WHERE number = 'INC1000005'")
    headlines = [e["headline"] for e in audit(as_user("amaya"), "INC1000005")]
    assert headlines == ["First loaded", "State changed", "Priority changed"]


def test_identical_reload_adds_nothing(as_user):
    with connect() as conn:
        conn.execute("UPDATE incident SET assigned_to = assigned_to WHERE number = 'INC1000002'")
    assert len(audit(as_user("amaya"), "INC1000002")) == 1


def test_updated_at_alone_is_not_listed_as_a_change(as_user):
    with connect() as conn:
        conn.execute("UPDATE incident SET updated_at = '2026-11-01 08:00', state = 'On Hold' WHERE number = 'INC1000005'")
    last = audit(as_user("amaya"), "INC1000005")[-1]
    assert [c["field"] for c in last["changes"]] == ["state"]
    assert last["servicenow_updated_at"].startswith("2026-11-01")


def test_other_ticket_types_are_audited_too(as_user):
    with connect() as conn:
        conn.execute("UPDATE change_request SET state = 'Closed' WHERE number = 'CHG1000001'")
        conn.execute("UPDATE request_task SET assignment_group = 'Network' WHERE number = 'SCTASK1000001'")
    assert [e["headline"] for e in audit(as_user("amaya"), "CHG1000001")] == ["First loaded", "State changed"]
    assert [e["headline"] for e in audit(as_user("amaya"), "SCTASK1000001")] == ["First loaded", "Reassigned"]


def test_audit_log_follows_ticket_visibility(as_user):
    with connect() as conn:
        conn.execute("UPDATE incident SET state = 'Resolved' WHERE number = 'INC1000001'")
    assert len(audit(as_user("amaya"), "INC1000001")) == 2
    assert as_user("carlos").get("/api/tickets/INC1000001/audit").status_code == 404


def test_reference_to_a_hidden_ticket_is_blanked_in_the_log(as_user):
    # INC1000002's parent is the P1: its number must not appear anywhere in what Carlos receives.
    with connect() as conn:
        conn.execute("UPDATE incident SET parent_incident_ref = 'INC1000003' WHERE number = 'INC1000002'")
        conn.execute("UPDATE incident SET parent_incident_ref = 'INC1000001' WHERE number = 'INC1000002'")
    carlos = as_user("carlos").get("/api/tickets/INC1000002/audit")
    assert carlos.status_code == 200 and "INC1000001" not in carlos.text
    parent_changes = [c for e in carlos.json()["entries"] for c in e["changes"] if c["field"] == "parent_incident_ref"]
    assert parent_changes and all(c["new"] is None for c in parent_changes[-1:])
    amaya = as_user("amaya").get("/api/tickets/INC1000002/audit")
    assert "INC1000001" in amaya.text


def test_audit_requires_sign_in(client):
    from fastapi.testclient import TestClient
    from app.main import app

    assert TestClient(app).get("/api/tickets/INC1000002/audit").status_code == 401
