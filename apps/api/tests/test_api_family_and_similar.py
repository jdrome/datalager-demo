"""The family tree and the similar-tickets list, including what restricted viewers must never learn."""
import json


def flatten(node):
    yield node
    for child in node["children"]:
        yield from flatten(child)


def family(client, number):
    r = client.get(f"/api/tickets/{number}/family")
    assert r.status_code == 200, r.text
    return r.json()


def test_incident_chain_shows_parent_child_and_marks_the_viewed_ticket(as_user):
    data = family(as_user("amaya"), "INC1000003")
    tree = data["tree"]
    assert tree["number"] == "INC1000001"
    assert [n["number"] for n in flatten(tree)] == ["INC1000001", "INC1000002", "INC1000003"]
    assert [n["number"] for n in flatten(tree) if n["focal"]] == ["INC1000003"]
    assert data["truncated"] is False


def test_nodes_carry_number_state_and_relation(as_user):
    tree = family(as_user("amaya"), "INC1000002")["tree"]
    child = tree["children"][0]
    assert child["number"] == "INC1000002" and child["state"] == "In Progress"
    assert child["relation_label"] == "Child incident"


def test_brothers_and_sisters_are_included(as_user):
    tree = family(as_user("amaya"), "SCTASK1000001")["tree"]
    assert tree["number"] == "RITM1000001"
    assert {c["number"] for c in tree["children"]} == {"SCTASK1000001", "SCTASK1000002"}


def test_changes_and_the_incidents_they_caused_are_linked(as_user):
    tree = family(as_user("amaya"), "INC1000008")["tree"]
    assert tree["number"] == "INC1000007"
    change = tree["children"][0]
    assert change["number"] == "CHG1000001" and change["relation"] == "change_for_incident"
    assert change["children"][0]["number"] == "INC1000008"


def test_ticket_with_no_relatives_is_a_lone_node(as_user):
    tree = family(as_user("amaya"), "INC1000005")["tree"]
    assert tree["focal"] and tree["children"] == []


def test_restricted_parent_is_masked_for_team_member(as_user):
    data = family(as_user("carlos"), "INC1000002")
    root = data["tree"]
    assert root["kind"] == "restricted" and root["priority"] == "P1 - Critical"
    assert root["children"][0]["number"] == "INC1000002"
    # A restricted node reveals nothing beyond its type and priority.
    assert set(root) == {"kind", "relation", "relation_label", "type", "type_label", "priority", "focal", "children"}
    assert "INC1000001" not in json.dumps(data) and "Plant 4" not in json.dumps(data)


def test_restricted_ancestor_does_not_expose_its_other_relatives(as_user):
    # Give the P1 a second visible child: Carlos sees only the path down to his own ticket.
    from tests.conftest import connect

    with connect() as conn:
        conn.execute(
            "INSERT INTO incident (number, short_description, priority, state, parent_incident_ref) "
            "VALUES ('INC1000009', 'Sibling', 'P3 - Average', 'New', 'INC1000001')"
        )
    carlos = family(as_user("carlos"), "INC1000002")["tree"]
    assert [c["number"] for c in carlos["children"]] == ["INC1000002"]
    amaya = family(as_user("amaya"), "INC1000002")["tree"]
    assert {c["number"] for c in amaya["children"]} == {"INC1000002", "INC1000009"}


def test_restricted_child_is_masked_and_not_expanded(as_user):
    from tests.conftest import connect

    with connect() as conn:
        conn.execute("UPDATE incident SET parent_incident_ref = 'INC1000005' WHERE number = 'INC1000004'")
    tree = family(as_user("carlos"), "INC1000005")["tree"]
    child = tree["children"][0]
    assert child["kind"] == "restricted" and "number" not in child and child["children"] == []
    assert "INC1000004" not in json.dumps(tree)


def test_missing_parent_shows_the_number_but_is_marked_missing(as_user):
    from tests.conftest import connect

    with connect() as conn:
        conn.execute("UPDATE incident SET parent_incident_ref = 'INC8888888' WHERE number = 'INC1000005'")
    tree = family(as_user("amaya"), "INC1000005")["tree"]
    assert tree["kind"] == "missing" and tree["number"] == "INC8888888"


def test_cycles_do_not_loop_forever(as_user):
    from tests.conftest import connect

    with connect() as conn:
        conn.execute("UPDATE incident SET parent_incident_ref = 'INC1000003' WHERE number = 'INC1000001'")
    data = family(as_user("amaya"), "INC1000002")
    assert len(list(flatten(data["tree"]))) == 3


# ---- similar tickets ----

def similar(client, number):
    r = client.get(f"/api/tickets/{number}/similar")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def test_similar_tickets_share_keywords_and_show_how_they_were_closed(as_user):
    items = {i["ticket_number"]: i for i in similar(as_user("amaya"), "INC1000005")}
    assert {"INC1000004", "INC1000006"} <= set(items)
    assert items["INC1000006"]["resolution"] == "Updated the VPN client."
    assert "vpn" in items["INC1000006"]["shared_words"]
    assert "INC1000005" not in items


def test_similar_list_never_includes_restricted_tickets_for_team_members(as_user):
    carlos = {i["ticket_number"] for i in similar(as_user("carlos"), "INC1000005")}
    assert "INC1000006" in carlos and "INC1000004" not in carlos


def test_family_members_are_not_listed_as_similar(as_user):
    listed = {i["ticket_number"] for i in similar(as_user("amaya"), "INC1000002")}
    assert not listed & {"INC1000001", "INC1000003"}
