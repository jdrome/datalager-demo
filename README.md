# DataLager

A web app that turns six ServiceNow-style exports (incidents, changes, request items, request tasks and their
approvals) into dashboards, ticket lookup, reports and an AI assistant, with access that depends on the person's role.

This repository is a **portfolio demo**. It contains **only invented data** (`demo-data/`), it is not a production
system, and it makes no claim of being approved for use with any organisation's real data.

## What it does

- **Home**: what needs attention now, the last 30 days against the 30 before, open work, and recent activity.
- **Dashboards**: 35 charts about incidents, changes, requests and all tickets; each says which question it answers. People can reorder them.
- **Reports**: build a table of tickets, preview it, download a CSV, save it under a name, and (outside the public demo) have it emailed on a schedule.
- **Tickets**: search and filter, full ticket details, a family tree of related tickets, similar tickets, and an audit log of how a ticket changed.
- **AI Assistant** (project managers and admins; switched off on the public demo): asks questions through a fixed set of read-only tools. It reads **made-up demonstration tickets only** (see [data boundary](docs/DATA_BOUNDARY.md)).
- **SLA figures** for incidents in Reports and on the ticket page, from example targets kept in one file ([SLA](docs/SLA.md)).
- **Project collaboration**: a team's own status and work notes on a ticket, kept apart from the ServiceNow status ([Collaboration](docs/COLLABORATION.md)).
- **Import** (admins only): load a ServiceNow CSV export from the browser.
- **Learn and Settings**: short guides and a guided tour that follows the person's role; profile picture, password, and light or dark mode.
- It is **read-only** towards ServiceNow: it shows exported data and never writes anything back.
- **Roles**: Project Manager, Process Excellence, Team Member and Admin. Team members cannot see P1/P2 incidents.

## The public demo

With `PUBLIC_DEMO=true` the app shows the invented tickets to anyone, with no sign-in (visitors are a view-only
`guest`), the AI off, and every write refused. It refuses to start on a database that holds anything but invented
tickets. Details: [Public demo](docs/PUBLIC_DEMO.md). Hosting it for $0 (Render free web service + Neon free
Postgres): [Deploying](docs/DEPLOY.md).

## Run it on your computer

You need Docker Desktop. Full steps are in [docs/RUNNING.md](docs/RUNNING.md). In short:

```
cp .env.example .env            # then edit the passwords and JWT_SECRET
docker compose up -d db
docker compose run --rm --build ingest_demo     # or `ingest`, with your own CSVs in data/
docker compose up -d --build api
docker compose run --rm api python -m app.manage create-demo-users
docker compose up -d web
```

Open http://localhost:5173. `demo-data/` holds the invented tickets. `data/` is for your own exports, is gitignored,
and must never be committed.

## Layout

| Folder | What is in it |
|---|---|
| `apps/api` | FastAPI backend (sign-in, roles, tickets, reports, AI, import, audit log) |
| `apps/web` | React + Vite + TypeScript front end |
| `apps/ingest` | Command-line loader for the six CSVs |
| `db` | Database schema |
| `demo-data` | Invented sample data and the script that generates it |
| `docs` | Guides: start with `docs/ARCHITECTURE.md` |
| `.github` | GitHub Actions workflow (tests and build) |
| `render.yaml` | Render Blueprint for the public demo |

## Documentation

Start here: [Architecture](docs/ARCHITECTURE.md)

Run it: [Running locally](docs/RUNNING.md) · [Deploying (Render + Neon)](docs/DEPLOY.md) · [Public demo](docs/PUBLIC_DEMO.md) · [Tests and CI](docs/TESTING.md)

Features: [Dashboards and Home](docs/DASHBOARDS.md) · [Reports](docs/REPORTS.md) · [Settings, themes, Learn and the tour](docs/UI.md) · [Feedback survey](docs/FEEDBACK.md) ·
[Data boundary](docs/DATA_BOUNDARY.md) · [AI assistant](docs/AI.md) · [MCP server](docs/MCP.md) · [Import](docs/IMPORT.md) · [Audit log](docs/AUDIT_LOG.md) ·
[Ticket family tree](docs/TICKET_GRAPH.md) · [Branding](docs/BRANDING.md)

Data and access: [Data model](docs/DATA_MODEL.md) · [Who sees what](docs/ACCESS.md) · [Microsoft sign-in](docs/SSO.md)
