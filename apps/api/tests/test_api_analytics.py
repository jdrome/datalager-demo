"""Dashboards charts, the Home summary, the open-tickets filter and per-person preferences."""
import pytest

from app import charts
from tests.conftest import connect


@pytest.fixture(autouse=True)
def clean_prefs(client):
    with connect() as conn:
        conn.execute("TRUNCATE user_pref")
    yield


def test_every_chart_has_a_clear_title_a_group_and_a_question(as_user):
    body = as_user("whitney").get("/api/dashboards").json()
    assert body["groups"] == ["Incidents", "Changes", "Requests", "All tickets"]
    assert [c["id"] for c in body["charts"]] == charts.WIDGET_IDS and len(set(charts.WIDGET_IDS)) == len(charts.WIDGET_IDS)
    vague = {"chart", "graph", "report", "overview", "ticket data"}
    for chart in body["charts"]:
        assert chart["group"] in body["groups"]
        assert chart["question"].strip().endswith((".", "?", ")"))
        assert chart["title"].lower() not in vague and len(chart["title"]) >= 12
        assert chart["title"][0].isupper()
        assert chart["chart"] in {"line", "bar", "pie", "grouped_bar", "stacked_bar", "scatter"}
        for series in chart["series"]:
            assert len(series["values"]) == len(chart["labels"])
    for group in body["groups"]:  # incidents, changes, requests and tickets generally are all covered
        assert sum(c["group"] == group for c in body["charts"]) >= 4


def test_time_based_charts_switch_between_weeks_and_months(as_user):
    pm = as_user("amaya")
    for widget in pm.get("/api/dashboards/widgets").json():
        chart = pm.get(f"/api/dashboards/widgets/{widget['id']}?granularity=week").json()
        assert chart["id"] == widget["id"]
        assert ("granularity" in chart) == widget["granular"]
        if widget["granular"]:
            assert chart["granularity"] == "week"
    assert pm.get("/api/dashboards/widgets/nope").status_code == 404


def test_charts_work_on_an_empty_database(as_user):
    with connect() as conn:
        conn.execute("TRUNCATE incident, change_request, change_approval, request_item, request_task, request_item_approval CASCADE")
    assert as_user("whitney").get("/api/dashboards").status_code == 200
    home = as_user("whitney").get("/api/summary").json()
    assert home["as_of"] is None and home["kpis"] == [] and home["recent"] == []


def test_the_trend_line_is_only_claimed_when_it_is_statistically_meaningful():
    rising = [{"x": float(i), "y": 2.0 * i + (1 if i % 2 else -1)} for i in range(20)]
    fit = charts._fit(rising)
    assert fit["significant"] and fit["r"] > 0.95 and abs(fit["slope"] - 2) < 0.2
    noise = [{"x": float(i), "y": float((i * 7919) % 13)} for i in range(20)]
    assert not charts._fit(noise)["significant"]
    assert charts._fit(rising[:5]) is None  # too few points to say anything
    assert charts._fit([{"x": 1.0, "y": float(i)} for i in range(10)]) is None  # no spread in x


def test_aging_counts_from_the_newest_data_not_from_today(as_user):
    chart = as_user("whitney").get("/api/dashboards/widgets/open_incident_aging").json()
    # The seven open test incidents were opened 2026-10-01 and last updated 2026-10-02: one day old, whatever today is.
    assert chart["labels"][0] == "0-2 days" and chart["series"][0]["values"] == [7, 0, 0, 0, 0]
    assert "Oct 2, 2026" in chart["note"]


def test_home_says_what_needs_attention_now(as_user):
    home = as_user("amaya").get("/api/summary").json()
    assert home["sections"] == ["attention", "kpis", "open", "trend", "workload", "recent"]
    assert home["as_of"].startswith("2026-10-04")
    attention = {item["id"]: item for item in home["attention"]}
    assert attention["open_p1"]["count"] == 1 and attention["open_p2"]["count"] == 1
    assert attention["open_p1"]["link"] == {"type": "incident", "priority": "P1 - Critical", "open": "yes"}
    assert attention["on_hold"]["count"] == 1 and attention["new"]["count"] == 4
    assert [t["open"] for t in home["tiles"]] == [7, 1, 1]
    assert {k["id"] for k in home["kpis"]} == {"incidents_opened", "incidents_resolved", "resolution_time", "fulfillment_time"}
    assert home["trend"]["id"] == "home_ticket_trend" and "granularity" not in home["trend"]
    assert len(home["recent"]) == 8 and home["recent"][0]["ticket_number"].startswith("SCTASK")


def test_attention_links_open_exactly_those_tickets(as_user):
    pm = as_user("amaya")
    for item in pm.get("/api/summary").json()["attention"]:
        if item["link"]:
            assert pm.get("/api/tickets", params=item["link"]).json()["total"] == item["count"], item["id"]


def test_open_filter_uses_each_ticket_types_own_definition(as_user):
    pm = as_user("amaya")
    assert pm.get("/api/tickets?open=yes&type=incident").json()["total"] == 7  # INC1000006 is Closed
    assert pm.get("/api/tickets?open=yes").json()["total"] == 7 + 1 + 1 + 2
    assert pm.get("/api/tickets?open=maybe").status_code == 422
    assert as_user("carlos").get("/api/tickets?open=yes&type=incident").json()["total"] == 5  # no P1/P2 for team members


def test_home_and_dashboards_stay_closed_to_team_members(as_user):
    assert as_user("carlos").get("/api/summary").status_code == 403
    assert as_user("carlos").get("/api/dashboards").status_code == 403


def test_each_person_keeps_their_own_card_order_and_theme(as_user):
    pm, pe = as_user("amaya"), as_user("whitney")
    assert pm.get("/api/prefs").json() == {"dashboard_order": [], "home_order": [], "theme": "system",
                                           "report_email": None, "tour_seen": False, "email_enabled": False}
    order = ["tickets_by_type", "incidents_over_time", "tickets_by_type"]
    assert pm.put("/api/prefs/dashboard_order", json={"value": order}).json()["value"] == ["tickets_by_type", "incidents_over_time"]
    assert pm.put("/api/prefs/home_order", json={"value": ["recent", "attention"]}).status_code == 200
    assert pm.put("/api/prefs/theme", json={"value": "dark"}).status_code == 200
    assert pm.get("/api/dashboards").json()["order"] == ["tickets_by_type", "incidents_over_time"]
    assert pm.get("/api/summary").json()["order"] == ["recent", "attention"]
    assert pe.get("/api/dashboards").json()["order"] == [] and pe.get("/api/prefs").json()["theme"] == "system"
    assert pm.put("/api/prefs/theme", json={"value": None}).json()["value"] == "system"  # null = back to default
    assert as_user("carlos").put("/api/prefs/theme", json={"value": "light"}).status_code == 200  # everyone has preferences


@pytest.mark.parametrize("key, value", [
    ("theme", "neon"), ("dashboard_order", "tickets_by_type"), ("dashboard_order", ["<script>"]),
    ("dashboard_order", ["x"] * 101), ("home_order", [1, 2]), ("report_email", "not-an-email"), ("tour_seen", "yes"),
])
def test_bad_preferences_are_refused(as_user, key, value):
    assert as_user("amaya").put(f"/api/prefs/{key}", json={"value": value}).status_code == 422


def test_unknown_preferences_do_not_exist(as_user, client):
    assert as_user("amaya").put("/api/prefs/is_admin", json={"value": True}).status_code == 404
    assert client.get("/api/prefs").status_code == 401


def test_time_based_charts_open_on_the_weekly_view(as_user):
    """Weekly is the default; Monthly is still there when asked for."""
    from app import charts
    assert charts.DEFAULT_GRANULARITY == "week"
    pm = as_user("amaya")
    opened = pm.get("/api/dashboards").json()["charts"]
    granular = [c for c in opened if "granularity" in c]
    assert granular and all(c["granularity"] == "week" for c in granular)
    one = granular[0]["id"]
    assert pm.get(f"/api/dashboards/widgets/{one}").json()["granularity"] == "week"
    monthly = pm.get(f"/api/dashboards/widgets/{one}?granularity=month").json()
    assert monthly["granularity"] == "month" and all(len(label) == 7 for label in monthly["labels"])
    assert pm.get(f"/api/dashboards/widgets/{one}?granularity=day").status_code == 422   # not an option the charts have
    # the charts without a time axis are untouched
    assert any("granularity" not in c for c in opened)
