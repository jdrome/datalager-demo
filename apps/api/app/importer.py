"""Loads one uploaded CSV file into the database (admin Import page).

It reuses the column mapping and parsing in apps/ingest/ingest.py, so the Import page and the full
reload read the files in exactly the same way. This file only decides what happens to the rows.

What an import does (the same rules for a check and for a real import):
  * Tables that have a ticket number (incidents, changes, request items, request tasks):
      records whose number is already in the database are UPDATED when something changed, and
      records with a new number are ADDED. Nothing is ever deleted.
  * Approval tables (they have no number of their own): the approvals already stored for the
      tickets named in the file are REPLACED by the ones in the file; other tickets are untouched.
      Importing the same file twice therefore never duplicates approvals.
  * Everything happens in ONE transaction: if anything fails, nothing changes.
  * A "check" runs the whole import and then rolls it back, so it reports exactly what an import
      would do without changing anything.

It never returns or logs record values: only table names, column names and counts.
"""
import ast
import importlib.util
import os
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import cache, db, ticket_audit


class ImportUnavailable(Exception):
    """The loader's column mapping could not be found (see docs/IMPORT.md)."""


class ImportProblem(Exception):
    """Something wrong with the file. The message is safe to show: it contains no record values."""


# Same order as the full reload: parents first.
LABELS = {
    "incident": "Incidents",
    "change_request": "Change requests",
    "change_approval": "Change approvals",
    "request_item": "Request items",
    "request_task": "Request tasks",
    "request_item_approval": "Request item approvals",
}
# Ticket tables are matched on this column (every one is a primary key in the schema).
KEY_COLUMN = {
    "incident": "number",
    "change_request": "number",
    "request_item": "number",
    "request_task": "number",
}

ADVISORY_LOCK = 727_001  # only one import at a time

_loader = None
_loader_lock = threading.Lock()


def _candidate_dirs():
    here = Path(__file__).resolve()
    yield Path(os.environ.get("INGEST_SRC", "/app/ingest_src"))   # inside the Docker container
    yield here.parents[2] / "ingest"                              # running from the repository


def loader():
    """The ingest module (column mapping and CSV parser), loaded once."""
    global _loader
    with _loader_lock:
        if _loader is not None:
            return _loader
        for folder in _candidate_dirs():
            path = folder / "ingest.py"
            if path.is_file():
                spec = importlib.util.spec_from_file_location("data_lager_ingest", path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                _loader = module
                return module
    raise ImportUnavailable(
        "The Import page cannot find the loader's column mapping (apps/ingest/ingest.py). "
        "Restart the API with `docker compose up -d --build api`."
    )


def file_types():
    """What the page offers: id, label and the file name the ServiceNow export usually has."""
    ingest = loader()
    out = []
    for spec in ingest.TABLES:
        label = LABELS.get(spec["table"], spec["table"])
        out.append({
            "id": spec["table"],
            "label": label,
            "file_name": spec["file"],
            "kind": "records" if spec["table"] in KEY_COLUMN else "approvals",
        })
    return out


def _friendly(message, label):
    """Shorten the loader's 'expected columns not found' list: a wrong file type misses dozens."""
    marker = "expected columns not found: "
    if marker in message:
        try:
            names = ast.literal_eval(message.split(marker, 1)[1])
        except (ValueError, SyntaxError):
            return message
        shown = ", ".join(names[:4])
        return (
            f"This file does not look like the {label} export: {len(names)} expected "
            f"column{'s' if len(names) != 1 else ''} not found (for example: {shown}). "
            "Check that you chose the right file type."
        )
    return message


def _spec(table):
    for spec in loader().TABLES:
        if spec["table"] == table:
            return spec
    raise ImportProblem("Unknown file type.")


def run(table, path, commit, user_id=None, file_name=None):
    """Check (commit=False) or perform (commit=True) an import. Returns a summary of counts."""
    ingest = loader()
    spec = _spec(table)
    columns = ingest.table_columns(spec)
    column_list = ", ".join(columns)
    key = KEY_COLUMN.get(table)
    fk = spec.get("fk")
    started = time.time()

    stats = {"rows": 0, "issues": {}, "unexpected_columns": []}
    summary = {
        "table": table,
        "label": LABELS.get(table, table),
        "committed": False,
    }

    with db.pool.connection() as conn:
        conn.execute("SET LOCAL statement_timeout = '900s'")
        ticket_audit.set_context(conn, "import", user_id, file_name)
        locked = conn.execute("SELECT pg_try_advisory_xact_lock(%s) AS ok", (ADVISORY_LOCK,)).fetchone()["ok"]
        if not locked:
            raise ImportProblem("Another import is running. Wait for it to finish, then try again.")

        parent_keys = defaultdict(set)
        if fk:
            parent_table = fk[1]
            parent_keys[parent_table] = {
                r["number"] for r in conn.execute(f"SELECT number FROM {parent_table}").fetchall()
            }

        conn.execute(f"CREATE TEMP TABLE import_stage ON COMMIT DROP AS SELECT {column_list} FROM {table} WITH NO DATA")
        try:
            with conn.cursor() as cur:
                with cur.copy(f"COPY import_stage ({column_list}) FROM STDIN") as copy:
                    for row in ingest.read_table(spec, parent_keys, stats, path=path):
                        copy.write_row(row)
        except ingest.IngestError as error:
            raise ImportProblem(_friendly(str(error), summary["label"])) from None
        except UnicodeDecodeError:
            raise ImportProblem("This file is not UTF-8 text. Export it from ServiceNow as a CSV and try again.") from None

        rows = stats["rows"]
        summary["rows_read"] = rows
        summary["unconverted"] = stats["issues"]
        summary["unexpected_columns"] = stats["unexpected_columns"]
        if rows == 0:
            raise ImportProblem("The file has a header but no records.")

        if key:
            missing = conn.execute(f"SELECT count(*) AS n FROM import_stage WHERE {key} IS NULL").fetchone()["n"]
            if missing:
                raise ImportProblem(f"{missing:,} records have no {key}; every record needs one.")
            dupes = conn.execute(
                f"SELECT count(*) - count(DISTINCT {key}) AS n FROM import_stage"
            ).fetchone()["n"]
            if dupes:
                raise ImportProblem(f"The file lists the same {key} more than once ({dupes:,} repeats).")

            existing = conn.execute(
                f"SELECT count(*) AS n FROM import_stage s JOIN {table} t ON t.{key} = s.{key}"
            ).fetchone()["n"]
            updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c != key)
            old_values = ", ".join(f"{table}.{c}" for c in columns if c != key)
            new_values = ", ".join(f"EXCLUDED.{c}" for c in columns if c != key)
            cur = conn.execute(
                f"INSERT INTO {table} ({column_list}) SELECT {column_list} FROM import_stage "
                f"ON CONFLICT ({key}) DO UPDATE SET {updates} "
                f"WHERE ({old_values}) IS DISTINCT FROM ({new_values})"
            )
            touched = cur.rowcount
            added = rows - existing
            changed = touched - added
            summary.update({
                "kind": "records",
                "added": added,
                "changed": changed,
                "unchanged": existing - changed,
            })
        else:
            fk_column = fk[0]
            unlinked = conn.execute(f"SELECT count(*) AS n FROM import_stage WHERE {fk_column} IS NULL").fetchone()["n"]
            parents = conn.execute(f"SELECT count(DISTINCT {fk_column}) AS n FROM import_stage").fetchone()["n"]
            removed = conn.execute(
                f"DELETE FROM {table} WHERE {fk_column} IN (SELECT {fk_column} FROM import_stage)"
            ).rowcount
            conn.execute(f"INSERT INTO {table} ({column_list}) SELECT {column_list} FROM import_stage")
            summary.update({
                "kind": "approvals",
                "added": rows,
                "replaced_tickets": parents,
                "removed": removed,
                "unlinked": unlinked,
            })

        summary["total_after"] = conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        summary["seconds"] = round(time.time() - started, 1)

        if commit:
            cache.clear()   # charts and Home are worked out again from the new data
            summary["committed"] = True
        else:
            conn.rollback()   # a check changes nothing
    return summary


def record_run(table, filename, summary, started_at, status, notes=None):
    """One line in ingest_run for a real import (the same table the full reload writes to)."""
    rows_read = summary.get("rows_read") if summary else None
    loaded = None
    if summary and summary.get("kind") == "records":
        loaded = summary["added"] + summary["changed"]
    elif summary:
        loaded = summary.get("added")
    db.execute(
        "INSERT INTO ingest_run (table_name, source_file, rows_read, rows_loaded, started_at, finished_at, status, notes) "
        "VALUES (%s, %s, %s, %s, %s, now(), %s, %s)",
        (table, filename, rows_read, loaded, started_at, status, (notes or "")[:500] or None),
    )


def history(limit=12):
    return db.query_all(
        "SELECT table_name, source_file, rows_read, rows_loaded, started_at, finished_at, status, notes "
        "FROM ingest_run ORDER BY id DESC LIMIT %s",
        (limit,),
    )


def now():
    return datetime.now().astimezone()
