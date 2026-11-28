# data/

Optional, and for local use only: put your own ServiceNow CSV exports here if you want to load them into a
**local** copy of the app (`docker compose run --rm --build ingest`). The public demo does not use this folder; it
loads the invented tickets in `demo-data/`.

The folder is **gitignored on purpose** (only this README is committed). Never put real company data in a public
repository, in a public demo, or into an AI tool.
