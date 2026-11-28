# Public demo mode

`PUBLIC_DEMO=true` turns the app into a copy that **anyone can open from a link** (a portfolio, LinkedIn) with **no
sign-in**. It shows only the **invented** tickets in `demo-data/`, and the AI Assistant is off. Hosting steps (Render
free web service + Neon free Postgres): [DEPLOY.md](DEPLOY.md).

## What a visitor gets

| | |
|---|---|
| Sign-in | None. Opening the link signs the visitor in automatically as one dedicated account, `guest`, which has no password |
| Data | Home, Dashboards, Reports and Tickets show the invented tickets (`INC9xxxxxx`, `CHG9xxxxxx`, ...), the same as the AI's demonstration data |
| Role | Process Excellence pages only: Home, Dashboards, Reports, Tickets, Learn, Settings. No AI Assistant, no Import |
| Changes | **View only.** Collaboration notes, saved reports, feedback, profile picture and password changes are refused. Not even display preferences are saved on the server: every visitor shares the one guest account, so a stranger must not be able to change another visitor's screen. Theme and card order still work, but only in that visitor's own browser, until reload |
| Notice | A banner on every page says the tickets are invented and nothing is saved |
| Session | Lasts 8 hours, then the page quietly signs the visitor in again |

## What is switched off, in code

`PUBLIC_DEMO=true` forces these off in `app/config.py`, whatever else is set on the host:

* **AI Assistant**: `AI_ENABLED` is forced `false` and the API key is ignored, so **no request to the AI provider is ever made**.
* **MCP server** (access tokens for outside AI tools), **scheduled and emailed reports**, and **all SMTP settings**.
* **Password sign-in** (`POST /api/auth/login` answers "Sign-in is turned off on this public demo") and **Microsoft sign-in**.
* The **QR-code presentation pass** (`docs/DEMO_PASS.md`).

## How real data is kept out

1. **Its own database.** The demo uses a database of its own (Neon, see DEPLOY.md). Never point it at a database that
   holds anything else.
2. **Made-up data only, loaded by the app.** On first start the app creates the tables and loads `demo-data/` into the
   ordinary ticket tables (`app/bootstrap.py`), only into an empty database. There is no Import page for the guest to reach.
3. **The app refuses to start on anything else.** At start-up it checks that every incident, change, request item and
   request task has a made-up number (the 9xxxxxx range) and that **no account has a password** (or is an admin). If
   not, it stops with a plain message and serves nothing (`app/public_demo.py`). It never deletes or "cleans" anything.
4. **No secrets typed into the service except the database address.** `render.yaml` has no box for an API key,
   mail password or demo password, so none can end up there by accident.
5. Only tokens made for the guest work. A normal sign-in token is refused on this site.

`data/` is in `.gitignore` and `.dockerignore`, and the image copies only `demo-data/`.

## Updating or ending it

* **Update:** merge to `main`; Render redeploys it after the checks pass. The invented data is reloaded only into an empty database.
* **Reset the data:** empty the Neon database (see DEPLOY.md, Part 5) and redeploy; the next start reloads `demo-data/`.
* **Take it down:** Render > `datalager-demo` > Settings > Suspend (or delete the service), and delete the Neon project.

## Limits to know about

* **It is open to the whole internet.** Anyone with the link can use it, search engines may index it, and visitors can
  download CSV exports of the invented tickets. The free plans have little capacity; a crawler can slow the site, and
  constant traffic can use up Neon's monthly compute allowance (DEPLOY.md).
* **The SLA numbers are examples.** They are not any organisation's real service levels (`docs/SLA.md`).
* **Shared guest account.** All visitors are one account. The banner says nothing is saved; the app enforces that.
* **No rate limit on entry.** Opening the page signs a visitor in without a limit (the sign-in limits apply to passwords, which are off).
* **Not penetration-tested.** The protections above are code checks and automated tests, not an outside security review.
* **Not production.** This is a portfolio demo, not a production system.

Code: `app/public_demo.py`, `POST /api/auth/public-demo` in `app/routers/auth.py`, the checks in `app/deps.py`,
`app/bootstrap.py` and `app/main.py`, and the forced-off settings in `app/config.py`. Web: `apps/web/src/auth.tsx`,
`prefs.tsx`, `components/Layout.tsx`. Tests: `apps/api/tests/test_api_public_demo.py`, `apps/web/src/auth.test.tsx`,
`prefs.test.tsx`, `components/Layout.test.tsx`.
