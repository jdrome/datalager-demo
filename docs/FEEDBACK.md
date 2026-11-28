# Feedback survey

People can tell the team how the app is working for them through **Give feedback** in the menu (every role has it)
or the card at the bottom of the Learn page. There is no popup and no banner: it never interrupts work.

## The questions

The 24 questions are written as a survey for users of the app. They live in one place,
`apps/api/app/feedback.py` (`SECTIONS`). The web page draws whatever that file describes, and the same
description checks every answer before it is saved. To change a question, edit `SECTIONS` and raise
`SURVEY_VERSION`; older responses keep the version they were answered under.

The page shows the questions in five steps that follow the document's own topics: About you, Ease of use,
Bugs and reliability, Speed, Overall. Every question is optional. A draft is kept in the browser until it is sent.

### Where the page differs from the document, and why

| Question | Document | App | Reason |
|---|---|---|---|
| 18 | Scale ends "4-Moderately Satisfied, 5-Not Applicable" | 1 to 5 ending in "Very Satisfied", plus a separate "Not applicable" | The top answer was missing, which looks like a typo |
| 9, 16 | "Finding, viewing or updating tickets", "Ticket search and updates" | "Finding and viewing tickets", "Ticket search" | The app is read-only; nobody can update a ticket |
| 15, 16 | "Rate 1 to 6", where 6 is Not Applicable | 1 to 5, with "N/A" beside it | So "not applicable" is never counted as the best score |
| 11, 13, 14 | "If yes…", "If you encountered a bug…" | Shown only after the answer that calls for them | Nobody has to read a question that does not apply |
| 13, 16 | "Login-in/ Log-off", "Sign-in/Sign-off" | "Sign-in / Sign-out" | One name for the same thing |
| 4, 9, 13, 15, 16, 18 | Lists every feature | Only the features the person's role can open | A team member cannot rate Reports or the AI Assistant |

Not changed, but worth knowing: question 2 stops at "6 to 12 months", and question 9 has no "not applicable"
(a row can simply be left blank).

## What is stored

One table, `feedback_response`, created at start-up:

| Column | What |
|---|---|
| `user_id` | Who sent it. Kept so the team can follow up on a bug report; the page says so before sending. Set to empty if the account is deleted. |
| `role` | Their app role at the time |
| `survey_version` | Which version of the questions they answered |
| `answers` | The answers, as JSON, keyed by question (`q6`, `q9`, `q1_other`, …). Ratings are 1 to 5, or `"na"`. Unanswered questions are left out. |
| `created_at` | When it arrived |

Nothing else is collected: no browser details, no IP address, no email.

## Who can do what

| Action | Who | Endpoint |
|---|---|---|
| Read the survey | Any signed-in person | `GET /api/feedback/survey` |
| Send a response | Any signed-in person, up to 5 an hour | `POST /api/feedback` |
| Download all responses as CSV | Administrators only | `GET /api/feedback/export` (button in Settings, Administration) |

Sending and downloading are both written to the audit log. The audit entry says that feedback was sent, never what it said.
There is no screen for browsing responses; the CSV has one row per response and one column per question.

## Before production

- **Decide whether responses should be anonymous.** Today they carry the sender's name. To make them anonymous, stop
  saving `user_id` in `feedback.save()` and remove the "From" column in `export_csv()`; the rate limit would then need
  another key.
- **Decide how long to keep responses**, and who besides administrators should read them.
- **Nobody is notified** when feedback arrives. If that is wanted, send a message from `routers/feedback.py` using the
  same mail service the scheduled reports use (docs/REPORTS.md).
