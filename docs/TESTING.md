# Tests and continuous integration

## What is tested

| Where | What | Needs a database? |
|---|---|---|
| `apps/api/tests/test_unit_*.py` | Role page lists, the P1/P2 visibility rule, password hashing, sign-in tokens, CSV conversion rules | No |
| `apps/api/tests/test_api_*.py` | Sign-in, every role against every page, P1/P2 hiding, family tree (including what restricted viewers must never learn), similar tickets, audit log, the Import page, every dashboard chart (shape, naming, empty database), the Home summary, preferences, saved and scheduled reports (email goes to a fake sender), Microsoft sign-in, the MCP server | Yes (a throw-away test database) |
| `apps/web/src/**/*.test.ts(x)` | Date and text helpers, the API wrapper, the menu per role and the small-screen Menu button, card reordering, the Reports page (defaults, saving, schedules), the tour steps per role, the family tree and audit log screens | No |

All test data is made up. No real data is used, and the tests never touch your real database: they create and
drop their own database called `datalager_test`.

## Running them on your computer

Web (from `apps/web`):

```
npm install
npm test
```

API (needs the project's database running: `docker compose up -d db`). From the project folder:

```
cd apps/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
set -a; source ../../.env; set +a
PGHOST=localhost PGPORT=${DB_PORT:-5432} PGUSER=$POSTGRES_USER PGPASSWORD=$POSTGRES_PASSWORD python -m pytest
```

Useful extras: `python -m pytest -k audit` runs only tests with "audit" in their name, and `python -m pytest -x` stops at the first failure.

## Continuous integration (GitHub Actions)

`.github/workflows/ci.yml` runs on every pull request and every merge to `main`:

1. **API tests**: a real PostgreSQL 17 is started, the schema is loaded, and all API tests run. Python packages are checked for known vulnerabilities.
2. **Web tests and build**: `npm ci`, the web tests, the TypeScript check and production build, and an `npm audit` (high or worse fails).
3. **Docker**: the API image builds and `docker-compose.yml` is valid.

A red X on a pull request means one of those failed. Open the failed job, read the last red lines, and fix it
before merging. 

## When you add a feature

Add a test next to it. The cheapest valuable ones are permission tests: "this role must not see/do that".
`apps/api/tests/conftest.py` builds a small family of made-up tickets and four users (amaya, whitney, carlos, admin)
for every test, so a new API test is usually a few lines.
