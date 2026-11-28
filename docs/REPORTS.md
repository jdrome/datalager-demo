# Reports

The Reports page builds a table of tickets, previews it, downloads it as CSV, saves it under a name, and can
email a saved report on a schedule.

## Building a report

A report is: a source (incidents, changes, request items or request tasks), columns, optional filters (status,
priority, category, assignment group: only the ones that source really has), and a date range on "opened".
The range can be fixed dates or rolling: last 7, 30 or 90 days, counted back from the day the report runs.

- Incident reports start with Category and Subcategory chosen, next to number, opened, status, priority,
  assignment group, assigned to and short description.
- The page opens with the default incident report already previewed. Filter choices are read from the data, so
  picking one never leads to a value that does not exist.
- The preview refreshes by itself about a third of a second after any change, and keeps the previous rows on
  screen (dimmed) until the new ones arrive. It shows the first 50 rows and the total. Download CSV streams every row.
- The builder is three labelled steps: ticket type, optional filters, columns. The full column list stays folded
  behind **Change columns**, because the usual columns suit most reports.

Safety: column names are checked against the database's own list of columns for that table, and filter values are
passed as query parameters, so a request cannot reach another table or inject SQL. Text that looks like a
spreadsheet formula is neutralised in the CSV. Every download is written to the audit log.

## SLA and collaboration columns

Besides the columns from the export, a report can include columns the app works out, listed under "Worked out by
Data Lager" in the column picker:

- **SLA** (incidents only): status, target, time used and time left, plus an "SLA status" filter. P1 and P2 count every hour,
  P3 and P4 skip weekends, and P4 is an internal target (it has no SLA); see `docs/SLA.md`.
- **Collaboration Status**: the team's own status for the ticket, plus a filter. It is a separate column from
  **ServiceNow Status**, and each filter looks only at its own status; see `docs/COLLABORATION.md`.

## Saved reports

`POST /api/reports/saved` stores a name and the report definition in the `saved_report` table. A report belongs to
the person who saved it; nobody else can list, open, change, schedule or delete it. Each person can keep up to 25,
and names must be unique per person. A definition that could not run (an unknown column, a filter the source does
not have) is refused before it is stored.

## Scheduled email

A saved report can be sent every day, every week (pick the weekday) or every month (pick day 1 to 28), at a chosen
hour in `APP_TIMEZONE`.

How it works (`apps/api/app/saved_reports.py`):

1. Saving a schedule stores the next due time in `next_run_at`.
2. Once a minute the API looks for due reports (`run_due`, started in `main.py`). It locks each row while it works,
   so two servers never send the same report twice.
3. The report is rebuilt from the database at that moment and emailed as a CSV attachment to the owner's own
   address, the one they entered under Settings > Email for scheduled reports.
4. The result is stored on the report ("Sent 42 rows to ...", or why it was not sent) and shown on the Reports
   page. Sends are written to the audit log as `report_emailed`.

A report is **not** sent when: email is not configured, the owner has no address saved, the owner's account is
switched off, or their role no longer has the Reports page. The schedule is kept and the reason is shown.

"Email me now" sends a saved report immediately (at most 5 per person every 10 minutes). It only appears when
email is connected, and it is the quickest way to check that the mail settings work.

### Connecting email

Email uses standard SMTP from Python's standard library (`app/mailer.py`), so it works with whatever mail service
the organisation already has. Nothing is sent until these are set:

| Setting | Meaning |
|---|---|
| `SMTP_HOST` | The mail server, for example `smtp.office365.com`. **Empty means email is off.** |
| `SMTP_FROM` | The address reports are sent from. Required. |
| `SMTP_PORT` | `587` (STARTTLS, the default) or `465` (SSL) |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | The sign-in for the mail server. Keep the password only in `.env` or the host's settings. |
| `REPORT_EMAIL_DOMAINS` | Optional. Only these domains may be saved as a report address, for example `example.com`. |
| `REPORT_EMAIL_MAX_ROWS` | Largest attachment, default 20,000 rows. A bigger report is cut to this and the email says so. |
| `PUBLIC_URL` | Optional. The site's address, for the link in the email. |

While email is off, the page says so wherever a schedule is shown: schedules can be saved, each due run is recorded
as "Not sent: email is not connected on this server", and nothing pretends to have been delivered.

To try it locally without a real mail account, run a mail catcher such as MailHog or Mailpit and point `SMTP_HOST`
at it with `SMTP_PORT` set to its port and `SMTP_STARTTLS=false`.

### What production still needs

- **A mail service and its sign-in.** Sending has been tested against a local stand-in mail server (a real SMTP
  conversation, without encryption or sign-in) and with automated tests, not with a real provider. The first
  "Email me now" against the real service is the real test.
- **A server that stays awake.** The check runs inside the web service. On a host that sleeps when idle, a due
  report goes out when the service next wakes up. For reliable timing use an always-on instance, or have the
  host's scheduler call the same `run_due` function.
- **A decision on who may receive data by email.** Reports contain ticket data. Set `REPORT_EMAIL_DOMAINS` to the
  organisation's own domain so reports cannot be sent to personal addresses.
