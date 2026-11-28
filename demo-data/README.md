# Sample data (made up)

These six CSV files are **invented**. No value in them comes from any real company's files. They have the
same columns as the real ServiceNow exports, so they load through the same loader, and they are the only data
the demo site shows (and the only data the AI assistant is ever allowed to read).

- Ticket numbers use a `9xxxxxx` range (`INC9000001`, `CHG9000001`, `RITM9000001`, `SCTASK9000001`)
  so a sample ticket cannot be mistaken for a real one.
- About 1,500 incidents over twelve months (most are P3 and closed), 170 changes, 480 request items,
  about 1,000 request tasks, and the matching approvals. A few recent P1 and P2 incidents are open on purpose.
- People are invented names; teams are generic (Service Desk, Network Operations, ...).

Load into the sample database (it does not touch the real one):

```
docker compose --profile demo up -d db_demo
docker compose run --rm --build ingest_demo
```

Rebuild the files (same command, same result): `python demo-data/make_demo_data.py`

These files are safe to commit. The real files live in `data/`, which Git ignores.
