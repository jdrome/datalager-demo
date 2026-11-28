# Two data sources: real data and demonstration data

This application is **read-only**. It never writes to ServiceNow and never changes the source data; people import
exported CSV files, and everything else reads them.

| Part of the app | Reads | Notes |
|---|---|---|
| Home, Dashboards, Reports, Tickets (lookup and details), filters, charts, scheduled reports, CSV exports, Settings | **The app's own ticket tables** (`db.pool`) | On the public demo these hold the invented tickets from `demo-data/`. Locally they can hold your own CSVs from `data/` (`docker compose run --rm --build ingest`) or an admin Import. |
| Project collaboration (collaboration status, work notes) | **This app's own tables** (`ticket_collab`, `ticket_note`) | Written by signed-in people. Never copied into the ServiceNow tables, and not readable by the AI. |
| AI Assistant, its tools, its lookups, and the MCP server | **Made-up demonstration tickets only** (`db.ai_pool()`) | Loaded from `demo-data/`. Ticket numbers are `INC9xxxxxx`, `CHG9xxxxxx` and so on. |

The AI Assistant is **not connected** to the main ticket tables. Connecting real company data to an external AI
provider would be a separate governance decision (approved provider, approved hosting) followed by a deliberate code
change. This project does not do that.

## How the two are kept apart

* **Locally** the made-up tickets are in a different database server (`db_demo`). The AI connects only there.
* **On a host with one database** (for example Render with Neon) there is one database, so the made-up tickets live in a separate schema, `ai_demo`
  (`AI_DEMO_SCHEMA`). The AI's connection is opened with `search_path=ai_demo` only, so `incident` can only mean the
  made-up table. That schema holds ticket tables and views only (no users, audit log or chat history).
* The AI tools never write SQL and run read-only. They can use only the AI's own connection. A test
  (`test_ai_data_separation.py`) fails if an AI file refers to the app's connection or to `public.`.
* Before each answer the app checks that every ticket table and view the AI can see really is the made-up copy, and
  that the AI is not pointed at the app's own database. If not, the AI page shows "not available" and answers nothing.
  There is no fallback to the real data.
* `AI_DATA_SOURCE=live` no longer exists. Any value other than `demo` stops the app from starting.
* The reverse also holds: the normal pages never read the made-up data, and `SEED_DEMO_DATA` is off by default so the
  normal pages are never filled with it.

Hardening still possible: a hosted database gives one login, so the separation is by schema and application code, not by a
separate database login. A second database or a database role that can read only `ai_demo` would
add a second lock.

## Where real data must not go

Real company data does not belong in the repository, the Docker image, the web files, documentation, tests, logs, an AI prompt, an MCP result or a
screenshot shared with an AI tool. `data/` is in `.gitignore` and `.dockerignore`; the loader prints counts only;
the web app has no ticket data baked in.

## The public demo is a third arrangement

The hosted demo (`PUBLIC_DEMO=true`, [PUBLIC_DEMO.md](PUBLIC_DEMO.md)) loads the made-up tickets into its **own**
database for **all** the pages, with the AI switched off. It starts only on a database whose tickets are all made-up
and which has no accounts with passwords, so it cannot be pointed at a database holding real data.
