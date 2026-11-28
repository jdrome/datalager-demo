# Running the project locally

## One-time setup

1. Install Docker Desktop and make sure it is running.
2. Put your own six ServiceNow CSV exports in `data/` (gitignored; they must never be committed), or skip this step
   and load the invented tickets from `demo-data/` instead (`docker compose run --rm --build ingest_demo`):
   `incident.csv`, `change_request.csv`, `sc_req_item.csv`, `sc_task.csv`,
   `change_approvals.csv`, `ritm_approvals.csv`
3. From the project folder, create your settings file and change the passwords in it:

   ```
   copy .env.example .env
   ```

4. Make a signing secret for sign-in tokens and paste it into `.env` as `JWT_SECRET=`:

   ```
   docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

## Start the database

```
docker compose up -d db
```

The first start creates the tables and views from `db/init/01_schema.sql`.

## Load the data

```
docker compose run --rm --build ingest
```

This reads the CSVs, loads all six tables in one transaction, and prints row counts and
cross-checks. It prints counts and column names only, never record values. If anything
fails, nothing is changed. You can run it again at any time: each run replaces the data.

## Start the API and create users

```
docker compose up -d --build api
docker compose run --rm api python -m app.manage create-demo-users
```

The second command makes four demo accounts (amaya = project manager, carlos = team member,
whitney = process excellence, admin = admin) and asks for one shared password (10+ characters).
Create real users with `python -m app.manage create-user`, and list them with `list-users`.

Open http://localhost:8000/api/docs, sign in through `POST /api/auth/login`, and try the
endpoints. Re-running the ingest does not remove users.

## Start the web app

```
docker compose up -d web
```

Open http://localhost:5173 and sign in with one of the demo users. The first start installs
packages and takes a minute or two; watch it with `docker compose logs -f web` until it says
`Local: http://localhost:5173/`. Code changes in `apps/web/src` appear in the browser right away.

What each role sees: project manager gets every page except Import; process excellence gets
Home, Dashboards, Reports, Tickets, Learn and Settings; team member gets Tickets, Learn and Settings;
admin gets everything. The full table is in `docs/ACCESS.md`.

## Scheduled reports by email (optional)

Saving and scheduling reports works out of the box, but no email is sent until you connect a mail
service. Add `SMTP_HOST` and `SMTP_FROM` (and usually `SMTP_USERNAME` and `SMTP_PASSWORD`) to `.env`,
then run `docker compose up -d api`. Until then the Reports page says "Email is not connected".
Details and a way to try it locally without a real mail account are in `docs/REPORTS.md`.

## Turn on the AI assistant (optional)

The AI page (project managers and admins only) needs your own Anthropic API key.

1. Create a key at https://console.anthropic.com (API keys; add a few dollars of credit first).
2. Open `.env` and paste it after `ANTHROPIC_API_KEY=` (no spaces or quotes). Save.
3. Start the sample database and load the made-up tickets (the AI reads only these, never the main ticket tables;
   see `docs/AI.md` and `docs/DATA_BOUNDARY.md`). Add `COMPOSE_PROFILES=demo` and `DEMO_DB_PORT=5434`
   to your `.env` (they are in `.env.example`) so a plain `docker compose up -d` starts it too:
   ```
   docker compose --profile demo up -d db_demo
   docker compose run --rm --build ingest_demo
   ```
4. Rebuild the API so it picks up the new packages and settings:
   ```
   docker compose up -d --build api
   ```
5. Sign in as `amaya` and open **AI Assistant**. It shows a "Demonstration data" label.

The AI page uses only made-up tickets by default, so nothing real is sent to the AI provider. Every
other page keeps using the main ticket tables. See `docs/AI.md`.

## Look at the data

Quick check from the terminal:

```
docker compose exec db psql -U analytics -d servicenow_analytics -c "SELECT ticket_type, count(*) FROM v_ticket GROUP BY ticket_type ORDER BY 2 DESC;"
```

(Use the user and database names from your `.env` if you changed them.)

Or use pgAdmin in the browser:

```
docker compose --profile admin up -d pgadmin
```

Open http://localhost:5050 and sign in with the pgAdmin email and password from `.env`.
Add a server: host `db`, port `5432`, database, user and password from `.env`.

## Stop, reset

- Stop everything, keep the data: `docker compose down`
- Delete the database completely (re-run the load and create the users again afterwards; this also deletes users):
  `docker compose down -v`

Use `down -v` after changing `db/init/01_schema.sql`, because that file only runs when the
database is first created.

## Data handling rules

- Any real data stays in `data/` and in the local database volume. Do not commit it,
  paste it into AI tools, or put it on public pages.
- `.env` holds passwords and is gitignored. Commit only `.env.example`.
