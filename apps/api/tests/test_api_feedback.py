"""The feedback survey: what each role is asked, what is accepted, where it is stored, and who can read it."""
import csv
import io

import pytest

from app import db, feedback


@pytest.fixture(autouse=True)
def empty_table(client):
    db.execute("DELETE FROM feedback_response")


def questions(survey):
    return {q["id"]: q for s in survey["sections"] for q in s["questions"]}


def send(c, answers, version=feedback.SURVEY_VERSION):
    return c.post("/api/feedback", json={"version": version, "answers": answers})


def test_must_be_signed_in(client):
    assert client.get("/api/feedback/survey").status_code == 401
    assert client.post("/api/feedback", json={"version": feedback.SURVEY_VERSION, "answers": {"q2": "Daily"}}).status_code == 401
    assert client.get("/api/feedback/export").status_code == 401


def test_the_survey_has_all_24_questions_in_five_sections(as_user):
    survey = as_user("amaya").get("/api/feedback/survey").json()
    assert survey["version"] == feedback.SURVEY_VERSION
    assert [s["title"] for s in survey["sections"]] == ["About you", "Ease of use", "Bugs and reliability", "Speed", "Overall"]
    qs = questions(survey)
    assert sorted(q["n"] for q in qs.values()) == list(range(1, 25))
    assert qs["q11"]["show_if"] == {"question": "q10", "answers": ["Yes"]}
    assert qs["q18"]["labels"][-1] == "Very Satisfied" and qs["q18"]["na"] is True
    assert survey["last_sent_at"] is None


def test_a_team_member_is_not_asked_about_pages_they_cannot_open(as_user):
    qs = questions(as_user("carlos").get("/api/feedback/survey").json())
    assert "q18" not in qs  # the AI assistant question
    assert [r["id"] for r in qs["q9"]["rows"]] == ["Finding and viewing tickets"]
    assert [o["id"] for o in qs["q4"]["options"]] == ["Ticketing inquiry", "Other"]
    assert [r["id"] for r in qs["q16"]["rows"]] == ["Overall application load time", "Ticket search", "Sign-in / Sign-out"]


def test_a_response_is_stored_with_who_when_and_version(as_user):
    c = as_user("amaya")
    answers = {
        "q1": "Other", "q1_other": "  Scrum master ", "q4": ["Reporting", "Ticketing inquiry"], "q5": "Weekly status report",
        "q6": 4, "q9": {"Exporting a report in CSV": 5, "Filtering dashboards": 2}, "q10": "Yes", "q11": "Finding the export",
        "q15": {"Tickets": "na", "Reporting": 3}, "q18": "na", "q21": 5, "q24": "",
    }
    r = send(c, answers)
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["received_at"]
    row = db.query_one("SELECT f.*, u.username FROM feedback_response f JOIN app_user u ON u.id = f.user_id")
    assert row["username"] == "amaya" and row["role"] == "project_manager" and row["survey_version"] == feedback.SURVEY_VERSION
    saved = row["answers"]
    assert saved["q1_other"] == "Scrum master"
    assert saved["q4"] == ["Ticketing inquiry", "Reporting"]  # survey order
    assert saved["q15"] == {"Reporting": 3, "Tickets": "na"}
    assert "q24" not in saved  # empty answers are not stored
    assert c.get("/api/feedback/survey").json()["last_sent_at"]
    assert db.query_one("SELECT count(*) AS n FROM app_audit_log WHERE action = 'feedback_submitted'")["n"] == 1
    # The audit entry records that feedback was sent, never what it said.
    detail = db.query_one("SELECT detail FROM app_audit_log WHERE action = 'feedback_submitted'")["detail"]
    assert "Weekly status report" not in str(detail)


@pytest.mark.parametrize("answers", [
    {},                                    # nothing answered
    {"q5": "   "},                         # only blanks
    {"q2": "Ten years"},                   # not an option
    {"q6": 6}, {"q6": 0}, {"q6": "5"}, {"q6": True}, {"q6": "na"},  # off the scale; q6 has no "not applicable"
    {"q4": "Reporting"},                   # select-all must be a list
    {"q4": ["Reporting", "Telepathy"]},
    {"q9": {"Making coffee": 3}},          # not a row
    {"q9": {"Filtering dashboards": "na"}},  # q9 has no "not applicable"
    {"q99": "x"}, {"q5_other": "x"}, {"q2_extra": "x"},  # not questions
    {"q5": "x" * 2001},
    "just text",
])
def test_anything_that_is_not_an_answer_is_refused_and_nothing_is_stored(as_user, answers):
    assert send(as_user("amaya"), answers).status_code == 422
    assert db.query_one("SELECT count(*) AS n FROM feedback_response")["n"] == 0


def test_a_role_cannot_answer_a_question_it_was_not_asked(as_user):
    assert send(as_user("carlos"), {"q18": 4}).status_code == 422
    assert send(as_user("carlos"), {"q9": {"Filtering dashboards": 4}}).status_code == 422
    assert send(as_user("carlos"), {"q9": {"Finding and viewing tickets": 4}}).status_code == 200


def test_follow_ups_only_count_when_the_earlier_answer_calls_for_them(as_user):
    send(as_user("amaya"), {"q10": "No", "q11": "left over from before", "q12": "Never", "q13": ["Tickets"], "q14": "old text",
                            "q1": "Data Analyst", "q1_other": "stale"})
    saved = db.query_one("SELECT answers FROM feedback_response")["answers"]
    assert saved == {"q10": "No", "q12": "Never", "q1": "Data Analyst"}


def test_an_old_copy_of_the_survey_is_told_to_reload(as_user):
    r = send(as_user("amaya"), {"q21": 5}, version="2020-01")
    assert r.status_code == 409 and "Reload" in r.json()["detail"]


def test_sending_over_and_over_is_limited(as_user):
    c = as_user("whitney")
    for _ in range(feedback.MAX_PER_HOUR):
        assert send(c, {"q21": 3}).status_code == 200
    assert send(c, {"q21": 3}).status_code == 429
    assert send(as_user("amaya"), {"q21": 3}).status_code == 200  # someone else is not affected


def test_only_an_admin_can_download_responses(as_user):
    send(as_user("amaya"), {"q1": "Other", "q1_other": "=HYPERLINK(1)", "q6": 4, "q15": {"Tickets": "na"}, "q4": ["Reporting", "Other"], "q5": "-risky"})
    for who in ("amaya", "whitney", "carlos"):
        assert as_user(who).get("/api/feedback/export").status_code == 403
    r = as_user("admin").get("/api/feedback/export")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 1
    row = rows[0]
    assert row["From"] == "Amaya Test" and row["App role"] == "project_manager"
    assert row["Q6. Overall, how easy or intuitive is DataLager to use?"] == "4 - Somewhat Easy"
    assert row["Q15. Tickets"] == "Not applicable"
    assert row["Q4. Which of the following features do you use?"] == "Reporting; Other"
    assert row["Q1. Other (specified)"].startswith("'=") and row["Q5. What do you primarily use the tool for?"].startswith("'-")
    assert len([k for k in row if k.startswith("Q")]) == 40  # every question, grid row and "Other" note has a column
