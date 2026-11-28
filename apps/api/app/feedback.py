"""The user feedback survey: its questions, the check on every answer, and where responses are kept.

The questions and options follow the team's survey document (DL-User Feedback Survey, 24 questions) and live
here, in one place. The web page draws whatever this file describes, and the same description checks each
answer before it is saved, so the page and the database can never disagree about what was asked.

If the questions change, edit SECTIONS and raise SURVEY_VERSION. Old responses keep their version.
The table is created at API start-up (CREATE TABLE IF NOT EXISTS), so no database reset is needed.
"""
import csv
import io

from psycopg.types.json import Jsonb

from . import db
from .roles import pages_for

SURVEY_VERSION = "2026-11"
MAX_TEXT = 2000
MAX_PER_HOUR = 5
NA = "na"  # "Not applicable" is its own answer, never a point on a scale

DDL = """
CREATE TABLE IF NOT EXISTS feedback_response (
    id              bigserial PRIMARY KEY,
    user_id         bigint REFERENCES app_user (id) ON DELETE SET NULL,
    role            text NOT NULL,
    survey_version  text NOT NULL,
    answers         jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS feedback_response_user_idx ON feedback_response (user_id, created_at);
"""

EASE = ["Very Difficult", "Somewhat Difficult", "Neutral", "Somewhat Easy", "Very Easy"]
RELIABLE = ["Very Unreliable", "Somewhat Unreliable", "Neutral", "Somewhat Reliable", "Very Reliable"]
SPEED = ["Very Slow", "Somewhat Slow", "Neutral", "Somewhat Fast", "Very Fast"]
SATISFIED = ["Very Dissatisfied", "Somewhat Dissatisfied", "Neutral", "Somewhat Satisfied", "Very Satisfied"]


def _opt(label, page=None):
    """An option or grid row. `page` hides it from a role that cannot open that page of the app."""
    return {"id": label, "label": label, "page": page}


# Each question: id, number (as in the survey document), kind, text, and what its kind needs.
#   single / multi : options (+ other=True for a "please specify" box on the "Other" option)
#   scale          : labels for 1..5 (+ na=True for a separate "Not applicable")
#   grid           : rows, each rated on the same 1..5 labels (+ na=True)
#   text           : a free-text answer
# show_if = (question id, [answers]) shows a follow-up only after one of those answers.
# page = "ai" hides a whole question from a role that cannot open that page.
SECTIONS = [
    {"id": "about", "title": "About you", "questions": [
        {"id": "q1", "n": 1, "kind": "single", "text": "What is your primary role?", "other": True, "options": [
            _opt("Executive or Senior Leadership"), _opt("Manager or Team Leader"), _opt("Data Analyst"),
            _opt("IT Service Desk or Support Agent"), _opt("Security Analyst"), _opt("Software Developer"), _opt("Other")]},
        {"id": "q2", "n": 2, "kind": "single", "text": "How long have you been using DataLager?", "options": [
            _opt("Less than 1 month"), _opt("1 to 3 months"), _opt("3 to 6 months"), _opt("6 to 12 months")]},
        {"id": "q3", "n": 3, "kind": "single", "text": "How often do you use DataLager?", "options": [
            _opt("Multiple times per day"), _opt("Daily"), _opt("A few times per week"), _opt("Weekly"),
            _opt("A few times per month"), _opt("Rarely or almost never")]},
        {"id": "q4", "n": 4, "kind": "multi", "text": "Which of the following features do you use?", "options": [
            _opt("Ticketing inquiry", "tickets"), _opt("Reporting", "reports"), _opt("Data Dashboards", "dashboards"),
            _opt("AI Assistant", "ai"), _opt("Other")]},
        {"id": "q5", "n": 5, "kind": "text", "text": "What do you primarily use the tool for?"},
    ]},
    {"id": "ease", "title": "Ease of use", "questions": [
        {"id": "q6", "n": 6, "kind": "scale", "text": "Overall, how easy or intuitive is DataLager to use?", "labels": EASE},
        {"id": "q7", "n": 7, "kind": "scale", "text": "How easy was it to find the features or information you need?", "labels": EASE},
        {"id": "q8", "n": 8, "kind": "scale", "text": "How easy was it to learn the tool without needing extra training or support?", "labels": EASE},
        {"id": "q9", "n": 9, "kind": "grid", "text": "How easy was it to complete each of the following tasks?", "labels": EASE, "rows": [
            _opt("Asking questions or getting answers from the AI assistant", "ai"),
            _opt("Viewing and interpreting data dashboards", "dashboards"),
            _opt("Filtering dashboards", "dashboards"),
            _opt("Filtering or customizing reports", "reports"),
            _opt("Exporting a report in CSV", "reports"),
            # The survey document says "Finding, viewing or updating tickets"; the app is read-only, so nobody can update one.
            _opt("Finding and viewing tickets", "tickets")]},
        {"id": "q10", "n": 10, "kind": "single", "text": "Were there any tasks you found difficult or could not complete?",
         "options": [_opt("Yes"), _opt("No")]},
        {"id": "q11", "n": 11, "kind": "text", "text": "Which task(s) were difficult, and what made it difficult?", "show_if": ("q10", ["Yes"])},
    ]},
    {"id": "reliability", "title": "Bugs and reliability", "questions": [
        {"id": "q12", "n": 12, "kind": "single", "text": "Have you encountered any bugs, errors or crashes while using DataLager?", "options": [
            _opt("Never"), _opt("Once or twice"), _opt("Occasionally (a few times per month)"), _opt("Frequently (weekly or more)")]},
        {"id": "q13", "n": 13, "kind": "multi", "text": "Which feature was affected?", "other": True,
         "show_if": ("q12", ["Once or twice", "Occasionally (a few times per month)", "Frequently (weekly or more)"]), "options": [
            _opt("AI Assistant", "ai"), _opt("Data Dashboards", "dashboards"), _opt("Reporting", "reports"), _opt("Tickets", "tickets"),
            _opt("Sign-in / Sign-out"), _opt("Other")]},
        {"id": "q14", "n": 14, "kind": "text",
         "text": "Please describe what happened. Include what you were doing, any error message, and the browser or device you were using.",
         "show_if": ("q12", ["Once or twice", "Occasionally (a few times per month)", "Frequently (weekly or more)"])},
        {"id": "q15", "n": 15, "kind": "grid", "text": "How would you rate the reliability of each feature?", "labels": RELIABLE, "na": True, "rows": [
            _opt("AI assistant", "ai"), _opt("Data Dashboards", "dashboards"), _opt("Reporting", "reports"), _opt("Tickets", "tickets")]},
    ]},
    {"id": "speed", "title": "Speed", "questions": [
        {"id": "q16", "n": 16, "kind": "grid", "text": "How would you rate the responsiveness and speed of DataLager?", "labels": SPEED, "na": True, "rows": [
            _opt("Overall application load time"), _opt("AI assistant response time", "ai"), _opt("Dashboard loading and refresh", "dashboards"),
            _opt("Reporting generation", "reports"),
            _opt("Ticket search", "tickets"),  # "Ticket search and updates" in the document; the app cannot update tickets
            _opt("Sign-in / Sign-out"), _opt("Exporting data", "reports")]},
        {"id": "q17", "n": 17, "kind": "text",
         "text": "Have you experienced any slowness or delays that affected your productivity? If so, please describe how."},
    ]},
    {"id": "overall", "title": "Overall", "questions": [
        # The document's scale stops at "4-Moderately Satisfied" and uses 5 for "Not Applicable". The missing top
        # answer is restored here and "Not applicable" is kept as a separate choice.
        {"id": "q18", "n": 18, "kind": "scale", "page": "ai", "text": "How satisfied are you with the AI assistant’s accuracy and usefulness?", "na": True,
         "labels": ["Very Dissatisfied", "Moderately Dissatisfied", "Neutral", "Moderately Satisfied", "Very Satisfied"]},
        {"id": "q19", "n": 19, "kind": "text", "text": "What features or improvements would make DataLager more helpful for your work?"},
        {"id": "q20", "n": 20, "kind": "text", "text": "Is there anything the tool currently cannot do that you need it to do?"},
        {"id": "q21", "n": 21, "kind": "scale", "text": "Overall, how satisfied are you with using DataLager?", "labels": SATISFIED},
        {"id": "q22", "n": 22, "kind": "scale", "text": "How likely are you to recommend DataLager to a colleague or peer?",
         "labels": ["Very Unlikely", "Somewhat Unlikely", "Neutral", "Somewhat Likely", "Very Likely"]},
        {"id": "q23", "n": 23, "kind": "text", "text": "What was the main reason for the recommendation score?"},
        {"id": "q24", "n": 24, "kind": "text", "text": "Is there anything else you would like to share about your experience with DataLager?"},
    ]},
]


def ensure_tables():
    with db.pool.connection() as conn:
        conn.execute(DDL)


def _visible(items, pages):
    return [{"id": i["id"], "label": i["label"]} for i in items if i["page"] is None or i["page"] in pages]


def survey_for(role: str) -> dict:
    """The survey as this role should see it: nothing about a page the role cannot open."""
    pages = pages_for(role)
    sections = []
    for section in SECTIONS:
        questions = []
        for q in section["questions"]:
            if q.get("page") and q["page"] not in pages:
                continue
            out = {k: q[k] for k in ("id", "n", "kind", "text") }
            if "options" in q:
                out["options"] = _visible(q["options"], pages)
                out["other"] = bool(q.get("other"))
            if "rows" in q:
                out["rows"] = _visible(q["rows"], pages)
                if not out["rows"]:
                    continue
            if "labels" in q:
                out["labels"] = q["labels"]
                out["na"] = bool(q.get("na"))
            if "show_if" in q:
                out["show_if"] = {"question": q["show_if"][0], "answers": q["show_if"][1]}
            questions.append(out)
        if questions:
            sections.append({"id": section["id"], "title": section["title"], "questions": questions})
    return {"version": SURVEY_VERSION, "sections": sections, "max_text": MAX_TEXT}


def _text(value):
    if not isinstance(value, str):
        raise ValueError("Send text for this answer.")
    value = value.strip()
    if len(value) > MAX_TEXT:
        raise ValueError(f"Please keep each written answer under {MAX_TEXT:,} characters.")
    return value


def _rating(value, q):
    if value == NA and q.get("na"):
        return NA
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= len(q["labels"]):
        raise ValueError("Choose one of the answers offered.")
    return value


def clean(answers, role: str) -> dict:
    """Check a response against the survey this role was shown. Returns only real, non-empty answers.

    Raises ValueError (with a message fit to show the person) for anything that is not an answer to a question
    that was asked. Empty answers are simply left out: every question is optional.
    """
    if not isinstance(answers, dict):
        raise ValueError("Send the answers as a list of questions and answers.")
    questions = {q["id"]: q for s in survey_for(role)["sections"] for q in s["questions"]}
    out = {}
    for key, value in answers.items():
        base, _, suffix = str(key).partition("_")
        q = questions.get(base)
        if q is None or (suffix and not (suffix == "other" and q.get("other"))):
            raise ValueError("That response does not match the current survey. Reload the page and try again.")
        if suffix == "other":
            value = _text(value)
        elif q["kind"] == "text":
            value = _text(value)
        elif q["kind"] == "single":
            if value not in [o["id"] for o in q["options"]]:
                raise ValueError("Choose one of the answers offered.")
        elif q["kind"] == "multi":
            allowed = [o["id"] for o in q["options"]]
            if not isinstance(value, list) or any(v not in allowed for v in value):
                raise ValueError("Choose from the answers offered.")
            value = [v for v in allowed if v in value]  # no repeats, survey order
        elif q["kind"] == "scale":
            value = _rating(value, q)
        elif q["kind"] == "grid":
            rows = [r["id"] for r in q["rows"]]
            if not isinstance(value, dict) or any(r not in rows for r in value):
                raise ValueError("Choose from the answers offered.")
            value = {r: _rating(value[r], q) for r in rows if r in value and value[r] is not None}
        if value in ("", [], {}, None):
            continue
        out[key] = value
    # A follow-up answer only counts if the answer that reveals it was given; an "Other" note needs "Other" chosen.
    for q in questions.values():
        if "show_if" in q and out.get(q["show_if"]["question"]) not in q["show_if"]["answers"]:
            out.pop(q["id"], None)
            out.pop(q["id"] + "_other", None)
        chosen = out.get(q["id"])
        if q.get("other") and "Other" not in (chosen if isinstance(chosen, list) else [chosen]):
            out.pop(q["id"] + "_other", None)
    if not out:
        raise ValueError("Answer at least one question before sending.")
    return out


def too_many(user_id) -> bool:
    row = db.query_one(
        "SELECT count(*) AS n FROM feedback_response WHERE user_id = %s AND created_at > now() - interval '1 hour'", (user_id,))
    return row["n"] >= MAX_PER_HOUR


def save(user, answers: dict):
    return db.query_one(
        "INSERT INTO feedback_response (user_id, role, survey_version, answers) VALUES (%s, %s, %s, %s) RETURNING id, created_at",
        (user["id"], user["role"], SURVEY_VERSION, Jsonb(answers)),
    )


def last_sent(user_id):
    row = db.query_one("SELECT max(created_at) AS at FROM feedback_response WHERE user_id = %s", (user_id,))
    return row["at"]


def _columns():
    """One CSV column per question, grid row and "Other" note, in survey order."""
    cols = []
    for section in SECTIONS:
        for q in section["questions"]:
            if q["kind"] == "grid":
                cols += [(f'Q{q["n"]}. {r["label"]}', q, r["id"]) for r in q["rows"]]
            else:
                cols.append((f'Q{q["n"]}. {q["text"]}', q, None))
                if q.get("other"):
                    cols.append((f'Q{q["n"]}. Other (specified)', q, "other"))
    return cols


def _cell(q, part, answers):
    if part == "other":
        value = answers.get(q["id"] + "_other")
    else:
        value = answers.get(q["id"])
        if q["kind"] == "grid":
            value = (value or {}).get(part)
    if value is None:
        return ""
    if value == NA:
        return "Not applicable"
    if isinstance(value, int) and "labels" in q:
        return f'{value} - {q["labels"][value - 1]}'
    if isinstance(value, list):
        return "; ".join(value)
    text = str(value)
    # A written answer that a spreadsheet would run as a formula is stored as plain text instead.
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def export_csv() -> str:
    cols = _columns()
    rows = db.query_all(
        """SELECT f.created_at, f.survey_version, f.role, f.answers, u.display_name
           FROM feedback_response f LEFT JOIN app_user u ON u.id = f.user_id ORDER BY f.created_at""")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Submitted", "Survey version", "From", "App role"] + [c[0] for c in cols])
    for r in rows:
        writer.writerow([r["created_at"].isoformat(timespec="seconds"), r["survey_version"], r["display_name"] or "(account removed)", r["role"]]
                        + [_cell(q, part, r["answers"]) for _, q, part in cols])
    return buffer.getvalue()
