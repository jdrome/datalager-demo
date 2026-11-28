"""P1 and P2 incidents are for project managers, process excellence and admins only."""
import json

import pytest

RESTRICTED = ["INC1000001", "INC1000004"]  # a P1 and a P2
VISIBLE_TO_ALL = ["INC1000002", "INC1000005", "CHG1000001", "RITM1000001"]


def numbers(client, **params):
    r = client.get("/api/tickets", params={"limit": 200, **params})
    assert r.status_code == 200
    return {t["ticket_number"] for t in r.json()["items"]}, r.json()["total"]


def test_team_member_list_leaves_out_p1_and_p2(as_user):
    listed, total = numbers(as_user("carlos"))
    assert not listed & set(RESTRICTED)
    assert set(VISIBLE_TO_ALL) <= listed
    assert total == len(listed)


@pytest.mark.parametrize("user", ["amaya", "whitney", "admin"])
def test_high_priority_roles_see_all_tickets(as_user, user):
    listed, _ = numbers(as_user(user))
    assert set(RESTRICTED) <= listed


def test_counts_do_not_hint_at_hidden_tickets(as_user):
    _, carlos_total = numbers(as_user("carlos"))
    _, amaya_total = numbers(as_user("amaya"))
    assert amaya_total - carlos_total == len(RESTRICTED)


@pytest.mark.parametrize("number", RESTRICTED)
@pytest.mark.parametrize("path", ["", "/timeline", "/audit", "/family", "/similar"])
def test_hidden_ticket_is_not_found_for_team_member(as_user, number, path):
    assert as_user("carlos").get(f"/api/tickets/{number}{path}").status_code == 404


@pytest.mark.parametrize("number", RESTRICTED)
def test_same_ticket_opens_for_project_manager(as_user, number):
    assert as_user("amaya").get(f"/api/tickets/{number}").status_code == 200


def test_unknown_number_gives_the_same_answer_as_a_hidden_one(as_user):
    hidden = as_user("carlos").get("/api/tickets/INC1000001")
    missing = as_user("carlos").get("/api/tickets/INC9999999")
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()


def test_searching_for_a_hidden_number_finds_nothing(as_user):
    assert numbers(as_user("carlos"), q="INC1000001")[0] == set()
    assert numbers(as_user("carlos"), q="network outage")[0] == set()
    assert "INC1000001" in numbers(as_user("amaya"), q="network outage")[0]


def test_filter_lists_leave_out_hidden_priorities(as_user):
    carlos = as_user("carlos").get("/api/tickets/filters").json()["priorities"]
    amaya = as_user("amaya").get("/api/tickets/filters").json()["priorities"]
    assert not any(p.startswith(("P1", "P2")) for p in carlos)
    assert any(p.startswith("P1") for p in amaya)


def test_reference_to_a_hidden_ticket_is_blanked_in_details(as_user):
    # INC1000002's parent is the P1.
    carlos = as_user("carlos").get("/api/tickets/INC1000002").json()
    amaya = as_user("amaya").get("/api/tickets/INC1000002").json()
    assert carlos["fields"]["parent_incident_ref"] is None
    assert amaya["fields"]["parent_incident_ref"] == "INC1000001"
    assert "INC1000001" not in json.dumps(carlos)
    assert all(link["ticket_number"] != "INC1000001" for link in carlos["links_to"])


def test_child_ticket_filter(as_user):
    c = as_user("amaya")
    yes, _ = numbers(c, child_ticket="yes")
    no, _ = numbers(c, child_ticket="no")
    assert {"INC1000002", "INC1000003", "INC1000008", "CHG1000001", "SCTASK1000001"} <= yes
    assert {"INC1000001", "INC1000004", "INC1000007", "RITM1000001"} <= no
    assert not yes & no
    assert c.get("/api/tickets", params={"child_ticket": "maybe"}).status_code == 422
