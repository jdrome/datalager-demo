# Putting the demo online for $0 (GitHub + Render + Neon)

```
Your GitHub repository  ->  Render free web service  ->  Neon free Postgres
```

* **Render** runs the app (the web pages and the API together, built from the `Dockerfile`). `render.yaml` describes it.
* **Neon** holds the database. Render's own free database is deleted after 30 days; Neon's free database is not
  (see "Limits" below).
* The site shows **invented tickets only**, with no sign-in and the AI off ([PUBLIC_DEMO.md](PUBLIC_DEMO.md)).

This is a demo/portfolio setup, not a production deployment. The numbers below are the providers' **current free-tier
terms** as last checked (November 2026). They can change, so look at the linked pages before you rely on them.

**You never type a password into GitHub.** The database address (it contains a password) goes only into Render's
Environment page.

---

## Part 1. Put the code in your own GitHub repository

If the code is currently in another (team/organisation) repository, do **not** push from that folder. Make a clean copy
with a fresh history. Recommended, because old history can still hold files or wording you removed.

1. On github.com click **+ > New repository**. Name it (for example `datalager-demo`), choose **Public**, and leave
   "Add a README", ".gitignore" and "license" **unticked**. Click **Create repository**. Keep the page open.
2. In a terminal, from the project folder you were working in (after you have reviewed and committed the cleanup branch),
   export just the files, with no history:
   ```
   mkdir ~/Desktop/datalager-demo
   git archive HEAD | tar -x -C ~/Desktop/datalager-demo
   cd ~/Desktop/datalager-demo
   ```
3. Check that no data or secrets came along:
   ```
   ls data                      # should show only README.md
   ls -a | grep "^.env$"        # should print nothing
   ```
4. Start the new repository and push it (replace `YOUR-NAME`):
   ```
   git init -b main
   git add .
   git commit -m "DataLager demo: first commit"
   git remote add origin https://github.com/YOUR-NAME/datalager-demo.git
   git push -u origin main
   ```
5. Reload the GitHub page: your files are there. Check the Actions tab; the CI workflow should run and go green.

If you ever see a remote name or URL that is not your own repository, run `git remote -v` and stop before pushing.

---

## Part 2. Create the database on Neon

1. Go to <https://neon.com> and sign up (the GitHub button is the easiest).
2. Click **New project** (or **Create project**).
   * **Name:** `datalager-demo`
   * **Postgres version:** the default is fine (17 or newer).
   * **Region:** choose the one closest to your Render region. `render.yaml` uses Render's **Ohio**, so pick **AWS US East 2 (Ohio)** if offered, otherwise US East. Both services must be in the same part of the world or every page is slower. You cannot change a Neon project's region later.
   * Leave the defaults for everything else (the default branch, which Neon now names `production`, database `neondb`, autoscaling at the free plan's size).
   * Click **Create**.
3. On the project page click **Connect**. In the dialog:
   * Make sure the **branch** is the default one (Neon calls it `production`; the name does not matter) and the **database** is `neondb`.
   * **Turn "Connection pooling" OFF.** You want the *direct* connection: its host does **not** contain `-pooler`.
     (The app sets a per-query time limit when it connects, and Neon's pooler refuses that setting.)
   * Copy the connection string. It looks like `postgresql://USER:PASSWORD@ep-something.us-east-2.aws.neon.tech/neondb?sslmode=require`.
   * Treat it like a password. Do not paste it into GitHub, a chat, or a file in the repository.
4. **`pg_trgm`** (fuzzy search): the app's schema runs `CREATE EXTENSION IF NOT EXISTS pg_trgm;` itself, and Neon supports
   that extension, so you normally do nothing. If the first deploy fails with a message about `pg_trgm`, open Neon's **SQL
   Editor**, run `CREATE EXTENSION IF NOT EXISTS pg_trgm;` once, and redeploy.
5. **Schema and demo data: nothing to do by hand.** On its first start the app (with `PUBLIC_DEMO=true`) creates the tables
   from `db/init/01_schema.sql` and loads the invented tickets from `demo-data/` into the empty database
   (`app/bootstrap.py`). Restarts change nothing. It refuses to load into a database that already holds anything else.

---

## Part 3. Create the web service on Render

1. Go to <https://render.com> and sign up with your **personal** GitHub account. Allow it to see your new repository.
   (A Render account is separate from the team's; use your own so the demo is yours.)
2. Click **New + > Blueprint**, pick your repository and branch `main`. Render reads `render.yaml` and shows one
   web service, `datalager-demo`. There is **no database** in the file.
3. Render asks for one secret value, **`DATABASE_URL`**. Paste the Neon connection string from Part 2.
   * This is the *only* place the string goes. It is stored by Render, not in GitHub.
   * You can change it later in Render > `datalager-demo` > **Environment**.
4. Click **Apply**. The first build takes about 5-10 minutes. When it says **Live**, open the address
   (`https://datalager-demo-xxxx.onrender.com`).
5. **If the Blueprint option is missing or fails:** use **New + > Web Service**, pick the repository, **Runtime: Docker**,
   plan **Free**, Health Check Path `/api/health`, and add the environment variables listed in `render.yaml`
   (`PUBLIC_DEMO=true`, `AI_ENABLED=false`, `MCP_ENABLED=false`, `REPORT_SCHEDULER_ENABLED=false`, `COOKIE_SECURE=true`,
   `ENABLE_API_DOCS=false`, `APP_TIMEZONE`, a random `JWT_SECRET`, and `DATABASE_URL`).

### Changing `DATABASE_URL` later, and redeploying

Render > `datalager-demo` > **Environment** > edit `DATABASE_URL` > **Save**. Render redeploys by itself. If it does not:
**Manual Deploy > Deploy latest commit**. Updates to the code: merge into `main`; Render redeploys after the GitHub checks pass.

---

## Part 4. Check that it works

Open the site and go through this list.

- [ ] The page loads without asking you to sign in, with a banner saying the tickets are invented.
      (The first load after a quiet spell can take about a minute; see "Sleeping" below.)
- [ ] In Render > **Logs** you see `PUBLIC_DEMO is on: loading the made-up demo data` on the first start, and no red errors.
- [ ] `https://YOUR-SERVICE.onrender.com/api/health` shows a short OK message (this also proves Render can reach Neon).
- [ ] **Home** shows numbers and recent activity; **Dashboards** show charts.
- [ ] **Tickets**: the list loads; search for `VPN` and results appear; open a ticket and see its details, history and
      related tickets; "Similar tickets" shows results.
- [ ] **Reports**: build a report, see the preview, download a CSV. The SLA columns show values.
- [ ] Trying to save something (a note, a saved report) is refused, as designed. There is no sign-in form.
- [ ] The AI Assistant is not offered (it is off on the public demo by design).
- [ ] In Neon > **Tables** you see the app's tables with rows. Nothing in the app depends on any Render database.

---

## Part 5. If you used Render's own database before

The old Render Postgres is no longer needed. Before deleting it, make sure the new site works (Part 4 all ticked).
The demo can always be rebuilt from the repository: `demo-data/` plus the schema recreate everything in an empty
Neon database, so nothing is lost by removing the old one. Then in Render delete the old database (and any old
Blueprint that still lists it) so it cannot be billed or confuse you later.

**Starting over with an empty Neon database:** Neon > **SQL Editor** > run
`DROP SCHEMA public CASCADE; CREATE SCHEMA public;` and redeploy; the app reloads the demo data. (Or delete the Neon
project and create a new one.)

---

## What to expect from the free tiers (checked November 2026)

| | Render free web service | Neon Free |
|---|---|---|
| Cost | $0 | $0 |
| Sleeping | Spins down after **15 minutes** without incoming traffic. The next visit waits about a minute while it starts. | Compute suspends after **5 minutes** with no connections. The first query after that adds a short delay. Stored data is kept. |
| Allowance | **750 free instance hours per workspace per month** (one always-on service is about 730 hours). | **100 compute-hours (CU-hours) per project per month**, **1 GB** of storage per project, 5 GB public network transfer per month, 10 branches. |
| Files | The disk is wiped on every restart (the app stores nothing on disk). | n/a |
| Credit card | Not stated as required for free web services. | Not stated as required for Free. |

Note: Neon changes its limits from time to time. Read the live pages before relying on any number:
<https://neon.com/docs/introduction/plans> and <https://render.com/docs/free>.

**What causes sleep.** Render sleeps the web service when nobody has visited for 15 minutes. Neon suspends its compute
5 minutes after the last connection closes. Visitors then see a slow first page, not an error (the app retries and
tests connections before using them).

**If the Neon compute allowance runs out.** The compute is suspended until the allowance resets at the start of the next
month, so the site shows errors until then. Your data is **not deleted** because of inactivity or because the
allowance ran out.

**If the storage limit is reached.** Writes fail. This demo is small (a few MB), so this is not expected.

**Can you be charged unexpectedly?** On Free plans the providers stop or limit service rather than bill you, but
this is not a guarantee: it can change, and upgrading, adding a paid add-on or creating a paid resource (for example a
paid Render database from an old Blueprint) does bill you. Keep an eye on both billing pages after setup.

**One real risk to know about.** While the Render service is awake, its health check (`/api/health`) runs a tiny
database query, which keeps Neon's compute awake too. A bot or monitor visiting the site around the clock could keep
both awake all month and use up Neon's 100 CU-hours before the month ends. If that happens, the site is down until the
reset. To reduce the risk: do not add an uptime pinger, and watch Neon's usage page after sharing the link widely.

**Network limits.** Render's free web services can block outgoing mail ports (the demo sends no email). Neon's 5 GB
monthly transfer is far more than this demo uses.

This is "the current free-tier configuration with current limits", not "free forever".

---

## Troubleshooting

| What you see | Likely cause | Fix |
|---|---|---|
| Render build fails | A code or Docker error | Open the failed deploy's log and read the last red lines |
| Service starts, then stops with "No database address was provided" | `DATABASE_URL` empty | Add it in Render > Environment |
| `password authentication failed` | Wrong or old string | Copy the string again from Neon > Connect |
| Errors mentioning `statement_timeout` or "unsupported startup parameter" | You used the **pooled** string (`-pooler` in the host) | Use the direct string (Connection pooling OFF) |
| "refuses to start" about ticket numbers or accounts | The database holds something other than the invented tickets | Use an empty Neon database |
| `permission denied to create extension "pg_trgm"` | Rare privilege issue | Run `CREATE EXTENSION IF NOT EXISTS pg_trgm;` in Neon's SQL Editor and redeploy |
| First page takes a minute | Render waking up | Expected on the free plan |

## Security notes

- Secrets live only in Render's Environment page: `DATABASE_URL` and `JWT_SECRET` (generated by Render). Never in Git.
- Do **not** add `ANTHROPIC_API_KEY`, SMTP or Microsoft settings to the public service; the demo ignores them anyway.
- Cookies are `Secure` and `HttpOnly`. The API documentation page is off (`ENABLE_API_DOCS=false`).
- The demo contains invented data only. **Never load real company data into this site.**
