# Importing data (admin only)

The **Import** tab lets an admin load a ServiceNow CSV export into the database from the browser.
Only the `admin` role sees the tab. Every import endpoint (`/api/import/*`) rejects other roles with 403.

## Using it

1. Sign in as **admin** and open **Import**.
2. Pick the **file type** (Incidents, Change requests, Change approvals, Request items, Request tasks, Request item approvals).
3. Drag a `.csv` file onto the dashed box, or press **Choose file**.
4. Press **Check file**. Nothing is changed; you see how many records would be added or updated.
5. Press **Import into the database** to apply it.

Load parents before children: incidents, change requests and request items first, then request tasks and the two approval files.

## What an import does

| File type | Behaviour |
|---|---|
| Incidents, change requests, request items, request tasks | Matched on `number`. New numbers are added, existing ones updated only if a value changed. **Nothing is deleted.** |
| Change approvals, request item approvals | For every ticket named in the file, its stored approvals are replaced by the file's. Other tickets are untouched. |

- The whole file loads in one transaction. Any error means nothing is changed.
- A file that repeats a number, has a blank number, or points at a ticket that is not in the database is rejected with a plain message.
- Only one import runs at a time.
- Each real import is recorded in `ingest_run` (shown under **Recent loads**) and in `app_audit_log` (counts only, never row contents).

## Settings and limits

- `IMPORT_MAX_MB` (default 250) caps the upload size.
- The API container reads the column mapping from `apps/ingest/ingest.py` (mounted read-only at `/app/ingest_src`), so the page and the command-line loader always agree.
- Files must be UTF-8 CSV exports with the usual ServiceNow headers.

## After pulling this change

```
docker compose up -d --build api
docker compose restart web
```
