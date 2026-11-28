# Architecture

Data Lager turns ServiceNow ticket exports into dashboards, reports, ticket lookup and an AI assistant.
It is **read-only towards ServiceNow**: it shows exported data and never writes anything back.

## The parts

```
 ServiceNow CSV exports (6 files)
        │  apps/ingest (command line)  or  the Import page (admins)
        ▼
 PostgreSQL ── ticket tables, views, and the app's own tables
        ▲
        │  SQL (psycopg, one connection pool)
 FastAPI service (apps/api) ── sign-in, roles, every page's data, AI, MCP, report emails
        ▲
        │  JSON over /api, session cookie
 React web app (apps/web) ── Vite + TypeScript, no UI or chart library
```

Locally, Docker Compose runs the database, the API and the web dev server as three containers. Online (Render)
there is one container: the API also serves the built web app (`app/frontend.py`), next to a managed database.

## Where things are

| Folder | What is in it |
|---|---|
| `apps/api/app/routers/` | One file per page or feature: `summary` (Home), `dashboards`, `reports`, `tickets`, `ai`, `import_data`, `prefs`, `profile`, `auth`, `microsoft_signin`, `mcp_tokens` |
| `apps/api/app/` | Shared logic: `charts.py` (every chart), `saved_reports.py` and `mailer.py` (scheduled reports), `prefs.py`, `roles.py` and `access.py` (who sees what), `definitions.py` (what "open" means), `ticket_graph.py`, `ticket_audit.py`, `importer.py`, `mcp_server.py`, `microsoft.py` |
| `apps/web/src/pages/` | One file per page: Home, Dashboards, Reports, Tickets, TicketDetail, AiPage, Import, Learn, Settings, Login |
| `apps/web/src/components/` | Shared pieces: `Chart.tsx` (every chart shape), `Reorder.tsx` (card order), `Layout.tsx` (menu), and others |
| `apps/web/src/tour/`, `learn/` | The tour steps and the Learn guides, as plain data |
| `apps/web/src/styles.css` | All styling. Colours are variables at the top; light and dark are two sets of values |
| `db/init/01_schema.sql` | Ticket tables, views, indexes and the core app tables |

## How a page gets its data

1. The browser calls `/api/...`. The session cookie goes with it automatically.
2. `deps.current_user` reads the cookie and re-reads the person from the database (so deactivating someone works at once).
3. `deps.require_page("...")` checks the person's role may use that page (`roles.py`). The web app hides pages too,
   but only the API check counts.
4. Ticket queries add `access.ticket_visibility(user)`, which hides P1 and P2 incidents from team members.
5. The router runs plain SQL and returns JSON. Column and table names never come from the request; filter values
   are always passed as parameters.

## Main features and their guides

| Feature | Guide |
|---|---|
| Home and Dashboards (charts, card order) | `docs/DASHBOARDS.md` |
| Reports, saved reports, scheduled email | `docs/REPORTS.md` |
| Settings, light and dark mode, small screens, Learn and the tour | `docs/UI.md` |
| The feedback survey: questions, storage, who can read responses | `docs/FEEDBACK.md` |
| SLA figures for incidents (example targets, weekends skipped for P3/P4, one config file) | `docs/SLA.md` |
| Project collaboration: the app's own status and work notes on a ticket | `docs/COLLABORATION.md` |
| What was slow and how it was fixed; hosting limits | `docs/PERFORMANCE.md` |
| Roles and ticket visibility | `docs/ACCESS.md` |
| Tables, views and the cleaning rules | `docs/DATA_MODEL.md` |
| AI Assistant, and the MCP server for outside AI tools | `docs/AI.md`, `docs/MCP.md` |
| Password and Microsoft sign-in | `docs/SSO.md` |
| Loading data, and the per-ticket audit log | `docs/IMPORT.md`, `docs/AUDIT_LOG.md` |
| Running, deploying, testing | `docs/RUNNING.md`, `docs/DEPLOY.md`, `docs/TESTING.md` |

## Design decisions

- **Read-only towards ServiceNow.** Nobody needs to update tickets from here, so there is no
  ServiceNow write-back anywhere. The one thing people can write about a ticket is the app's own collaboration
  status and notes, stored in the app's own tables; the imported ticket is never changed (`docs/COLLABORATION.md`).
- **One generic chart shape.** Every chart is the same JSON (`charts.py`), drawn by one component (`Chart.tsx`) with
  hand-written SVG. No chart library, so the bundle stays small and a new chart is one Python function.
- **Business definitions in one file.** What counts as "open" is in `definitions.py`, used by Home, Dashboards and
  the Tickets filter alike, so the numbers always agree.
- **"Now" is the newest data.** The data is an export, so ages and "last 30 days" are counted from the newest
  activity in the data (`charts.as_of`), and the Home page shows that date.
- **AI reads structured data only.** The assistant answers through a fixed set of read-only query tools. It never
  becomes the source of truth and cannot change anything.
- **App tables create themselves.** Features that need a table create it at start-up, so updating the app never
  needs a database reset.
- **No new dependencies for this round.** Card dragging, the tour, themes, the scheduler and email use the browser
  and Python standard libraries.
- **Plain CSS with variables.** One stylesheet; themes are two sets of values for the same variables.

## Current limits

- **Two data sources, kept apart.** The normal pages read the main ticket tables; the AI Assistant reads only made-up
  tickets (`docs/DATA_BOUNDARY.md`).
- **Data arrives by file.** There is no live ServiceNow connection. Someone exports CSVs and an admin imports them.
- **Timestamps are shown as stored.** The export's time zone is not confirmed (see `docs/DATA_MODEL.md`, open items).
- **Chart and Home results are kept until new data is loaded** (`cache.py`, `docs/PERFORMANCE.md`). The cache is in
  the web process's memory, so it assumes one web instance.
- **SLA targets** are example values for the demo; P4 has no client SLA, so its target is internal. Holidays and on-hold time are not excluded (`docs/SLA.md`).
- **Scheduled reports need a mail service** and a server that stays awake (`docs/REPORTS.md`).
- **One web instance is assumed** for sign-in rate limiting and the "Email me now" limit, which live in memory.
  The report scheduler itself is safe with several instances (it locks rows).
- **Some fields may be sparse in the real export.** Charts built on a field that is empty show "No data to show yet".
- **Changes have no resolution time and approvals have no decision time** in the exports, so those are not charted.

## Before any real production use

1. **Data agreement and hosting.** Real company data needs its owner's approval for wherever it is hosted and for
   any AI provider it is sent to. This project is a demo and makes no such claim.
2. **Sign-in.** Use the organisation's own Microsoft tenant (`docs/SSO.md`) and remove the demo password accounts.
3. **Email.** Connect the organisation's mail service and set `REPORT_EMAIL_DOMAINS` so reports can only go to its
   own addresses.
4. **A live feed.** Replace file import with a scheduled pull from ServiceNow (still read-only).
5. **Paid, always-on hosting, backups and monitoring.** The free Render plan sleeps, and free database tiers have limits.
6. **Move in-memory limits to the database** if more than one web instance runs.
