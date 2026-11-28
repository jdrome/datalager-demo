#!/usr/bin/env python3
"""
Full reload of the six ServiceNow CSV exports into PostgreSQL.

What it does
  * Reads each CSV with a real CSV parser (quoted fields can contain commas and line breaks).
  * Checks that the expected columns exist, converts types, and renames columns to snake_case.
  * Loads all six tables in ONE transaction: if anything fails, nothing is changed.
  * Compares the rows loaded with the rows read from each file.

What it never does
  * Print record values. Output is table names, column names and counts only.

See docs/DATA_MODEL.md for the column mapping this file implements.
"""
import csv
import os
import sys
import time
from datetime import datetime

import psycopg

DATA_DIR = os.environ.get("DATA_DIR", "/data")
# Set to 1 when loading the made-up sample files (demo-data/): the cross-checks (CHECKS, below) do not
# apply to them and are skipped.
SAMPLE = os.environ.get("INGEST_SAMPLE", "").strip().lower() in ("1", "true", "yes")

# Free-text columns (work notes, descriptions) can be very large.
csv.field_size_limit(2**31 - 1)

TS_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M", "%Y-%m-%d")
TRUE_VALUES = {"true", "yes", "1"}
FALSE_VALUES = {"false", "no", "0"}


# ---------------------------------------------------------------------------
# Column mapping. Each column is (csv_header, table_column, kind).
#   kind: text | ref (trimmed text, used for ticket numbers and links) | ts | bool | int
#   A csv_header written as "@N" means "the Nth column, by position" (used where the
#   header is not a usable field name).
# Tables are listed parents first.
# ---------------------------------------------------------------------------

def stage_group(stage):
    """Clean up the inconsistent spellings in sc_req_item.Stage."""
    if stage is None:
        return "Unknown"
    mapping = {
        "completed": "Completed",
        "request completed": "Completed",
        "complete": "Completed",
        "cancelled": "Cancelled",
        "request cancelled": "Cancelled",
        "request approved": "Approved",
        "request_approved": "Approved",
        "request failed": "Failed",
        "operation_failed": "Failed",
        "waiting for approval": "Waiting for Approval",
        "fulfillment": "Fulfillment",
        "deployment": "Deployment",
    }
    return mapping.get(stage.strip().lower(), stage)


TABLES = [
    {
        "table": "incident",
        "file": "incident.csv",
        "baseline": 23334,
        "key": "number",
        "columns": [
            ("Number", "number", "ref"),
            ("Created", "opened_at", "ts"),
            ("Short description", "short_description", "text"),
            ("Description", "description", "text"),
            ("Affected user", "affected_user", "text"),
            ("Assignment group", "assignment_group", "text"),
            ("Assigned to", "assigned_to", "text"),
            ("Problem", "problem_ref", "ref"),
            ("State", "state", "text"),
            ("Parent Incident", "parent_incident_ref", "ref"),
            ("Priority", "priority", "text"),
            ("Impact", "impact", "text"),
            ("Urgency", "urgency", "text"),
            ("Breach Reason", "breach_reason", "text"),
            ("Global incident", "global_incident", "bool"),
            ("Knowledge Article Reference", "knowledge_article_reference", "text"),
            ("Category", "category", "text"),
            ("Subcategory", "subcategory", "text"),
            ("Updated", "updated_at", "ts"),
            ("Was P1", "was_p1", "bool"),
            ("Configuration item", "configuration_item", "text"),
            ("Contact type", "contact_type", "text"),
            ("Reassignment count", "reassignment_count", "int"),
            ("Close code", "close_code", "text"),
            ("Close notes", "close_notes", "text"),
            ("Cause code", "cause_code", "text"),
            ("Cause sub-code", "cause_sub_code", "text"),
            ("Opened by group", "opened_by_group", "text"),
            ("Location", "location", "text"),
            ("Reopen count", "reopen_count", "int"),
            ("Caused by Change", "caused_by_change_ref", "ref"),
            ("Business impact outage", "business_impact_outage", "text"),
            ("Resolved", "resolved_at", "ts"),
            ("Closed", "closed_at", "ts"),
            ("Responsibility for outage", "responsibility_for_outage", "text"),
            ("On hold reason", "on_hold_reason", "text"),
            ("Work notes", "work_notes", "text"),
            ("Risk register number", "risk_register_number", "text"),
            ("Tags", "tags", "text"),
            ("3rd Party related ticket", "third_party_related_ticket", "text"),
            ("Business impact", "business_impact", "text"),
            ("Downgrade Reason", "downgrade_reason", "text"),
            ("Downgrade Type", "downgrade_type", "text"),
            ("KB Article", "kb_article", "text"),
        ],
    },
    {
        "table": "change_request",
        "file": "change_request.csv",
        "baseline": 1969,
        "key": "number",
        # The export has three columns that appear twice; the second copy must equal the first.
        "drop_equal": [
            ("State", "State.1"),
            ("Planned start date", "Planned start date.1"),
            ("Planned end date", "Planned end date.1"),
        ],
        "columns": [
            ("Number", "number", "ref"),
            ("Type", "type", "text"),
            ("Created", "opened_at", "ts"),
            ("Sub type", "sub_type", "text"),
            ("Task type", "task_type", "text"),
            ("Configuration item", "configuration_item", "text"),
            ("Short description", "short_description", "text"),
            ("Owner group", "owner_group", "text"),
            ("Outage", "outage", "bool"),
            ("State", "state", "text"),
            ("Approval", "approval", "text"),
            ("Close code", "close_code", "text"),
            ("Failure code", "failure_code", "text"),
            ("Success code", "success_code", "text"),
            ("Process failure", "process_failure", "text"),
            ("@16", "change_owner", "text"),  # column 16 is the Change Owner; its header is not a field name, so it is read by position
            ("Requested by", "requested_by", "text"),
            ("Planned start date", "planned_start_at", "ts"),
            ("Brewery", "brewery", "text"),
            ("Brewery locations", "brewery_locations", "text"),
            ("Work notes", "work_notes", "text"),
            ("Planned end date", "planned_end_at", "ts"),
            ("Risk", "risk", "text"),
            ("Description", "description", "text"),
            ("Change plan", "change_plan", "text"),
            ("Verification plan", "verification_plan", "text"),
            ("Backout plan", "backout_plan", "text"),
            ("Purpose of Change", "purpose_of_change", "text"),
            ("Incident", "incident_ref", "ref"),
            ("Problem", "problem_ref", "ref"),
            ("Enhancement", "enhancement_ref", "ref"),
            ("SAP impact", "sap_impact", "text"),
            ("SAP transport required", "sap_transport_required", "text"),
            ("Environment", "environment", "text"),
            ("Project", "project", "text"),
            ("Comments and Work notes", "comments_and_work_notes", "text"),
        ],
    },
    {
        "table": "change_approval",
        "file": "change_approvals.csv",
        "baseline": 9942,
        "fk": ("change_number", "change_request"),
        "columns": [
            ("Parent", "change_number", "ref"),
            ("Task type", "task_type", "text"),
            ("Assignment group", "assignment_group", "text"),
            ("Short description", "short_description", "text"),
            ("Created", "created_at", "ts"),
            ("Work notes", "work_notes", "text"),
            ("Approval", "approval", "text"),
            ("State", "state", "text"),
        ],
    },
    {
        "table": "request_item",
        "file": "sc_req_item.csv",
        "baseline": 17501,
        "key": "number",
        "derived": [("stage_group", "stage", stage_group)],
        "columns": [
            ("Number", "number", "ref"),
            ("Item", "item", "text"),
            ("Description", "description", "text"),
            ("Short description", "short_description", "text"),
            ("Opened", "opened_at", "ts"),
            ("Updated", "updated_at", "ts"),
            ("Closed", "closed_at", "ts"),
            ("Stage", "stage", "text"),
            ("State", "state", "text"),
            ("Parent", "parent_ref", "ref"),
            ("Request", "request_ref", "ref"),
            ("Requested for", "requested_for", "text"),
            ("Opened by", "opened_by", "text"),
            ("Approval", "approval", "text"),
            ("Approval history", "approval_history", "text"),
            ("Approval set", "approval_set", "text"),
            ("Location", "location", "text"),
            ("Work notes", "work_notes", "text"),
            ("Fulfilled Time", "fulfilled_at", "ts"),
            ("Order Guide", "order_guide", "text"),
        ],
    },
    {
        "table": "request_task",
        "file": "sc_task.csv",
        "baseline": 16321,
        "columns": [
            ("Number", "number", "ref"),
            ("Item", "item", "text"),
            ("State", "state", "text"),
            ("Short description", "short_description", "text"),
            ("Assignment group", "assignment_group", "text"),
            ("Assigned to", "assigned_to", "text"),
            ("Parent", "parent_ref", "ref"),
            ("Opened by", "opened_by", "text"),
            ("Approval", "approval", "text"),
            ("Approval history", "approval_history", "text"),
            ("Approval set", "approval_set", "text"),
            ("Request", "request_ref", "ref"),
            ("Request item", "request_item_number", "ref"),
            ("SLA Flag", "sla_flag", "bool"),
            ("Created", "opened_at", "ts"),
            ("Updated", "updated_at", "ts"),
            ("Additional comments", "additional_comments", "text"),
            ("Description", "description", "text"),
            ("Work notes", "work_notes", "text"),
            ("Active", "active", "bool"),
        ],
    },
    {
        "table": "request_item_approval",
        "file": "ritm_approvals.csv",
        "baseline": 5379,
        "fk": ("request_item_number", "request_item"),
        "columns": [
            ("Parent", "request_item_number", "ref"),
            ("Task type", "task_type", "text"),
            ("Assignment group", "assignment_group", "text"),
            ("Short description", "short_description", "text"),
            ("Created", "created_at", "ts"),
            ("Approval", "approval", "text"),
            ("State", "state", "text"),
        ],
    },
]

# Optional cross-checks against known row counts: (label, SQL, expected count). Empty here because the
# sample files in demo-data/ are loaded without checks. Add entries if you load a fixed set of your own files;
# a difference is reported but is not an error.
CHECKS = []


class IngestError(Exception):
    pass


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def dedupe_headers(header):
    """Name repeated headers State, State.1, State.2 ... (so duplicates can be told apart)."""
    seen = {}
    out = []
    for name in header:
        name = name.strip()
        if name in seen:
            seen[name] += 1
            out.append(f"{name}.{seen[name]}")
        else:
            seen[name] = 0
            out.append(name)
    return out


def convert(value, kind):
    """Convert one CSV cell. Empty -> None. Raises ValueError if it cannot be converted."""
    value = value.replace("\x00", "")  # Postgres text cannot hold NUL characters
    if value.strip() == "":
        return None
    if kind == "text":
        return value
    value = value.strip()
    if kind == "ref":
        return value
    if kind == "ts":
        for fmt in TS_FORMATS:
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                pass
        raise ValueError("timestamp")
    if kind == "bool":
        low = value.lower()
        if low in TRUE_VALUES:
            return True
        if low in FALSE_VALUES:
            return False
        raise ValueError("boolean")
    if kind == "int":
        return int(float(value))
    raise ValueError(f"unknown kind {kind}")


def normalised(cell):
    return cell.strip()


def table_columns(spec):
    return [c[1] for c in spec["columns"]] + [d[0] for d in spec.get("derived", [])]


def read_table(spec, parent_keys, stats, path=None):
    """Yield one converted tuple per CSV record. Fills in `stats` as it goes.

    `path` defaults to the table's file in DATA_DIR. The admin Import page passes the uploaded file.
    """
    path = path or os.path.join(DATA_DIR, spec["file"])
    if not os.path.isfile(path):
        raise IngestError(f"{spec['file']}: file not found in {DATA_DIR}")

    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        try:
            header = dedupe_headers(next(reader))
        except StopIteration:
            raise IngestError(f"{spec['file']}: file is empty")

        index_of = {name: i for i, name in enumerate(header)}
        picks = []      # (position in file, kind, table column)
        used = set()
        missing = []
        for source, column, kind in spec["columns"]:
            if source.startswith("@"):
                position = int(source[1:]) - 1
                if position >= len(header):
                    missing.append(f"column number {source[1:]}")
                    continue
            else:
                position = index_of.get(source)
                if position is None:
                    missing.append(source)
                    continue
            picks.append((position, kind, column))
            used.add(position)

        duplicate_pairs = []
        for original, copy_name in spec.get("drop_equal", []):
            for name in (original, copy_name):
                if name not in index_of:
                    missing.append(name)
            if original in index_of and copy_name in index_of:
                duplicate_pairs.append((index_of[original], index_of[copy_name], copy_name))
                used.add(index_of[copy_name])
        if missing:
            raise IngestError(f"{spec['file']}: expected columns not found: {missing}")

        stats["unexpected_columns"] = [header[i] for i in range(len(header)) if i not in used]

        column_names = [p[2] for p in picks]
        derived = [(column_names.index(src), fn) for _, src, fn in spec.get("derived", [])]
        key_index = column_names.index(spec["key"]) if "key" in spec else None
        fk_index, fk_parent = None, None
        if "fk" in spec:
            fk_index = column_names.index(spec["fk"][0])
            fk_parent = spec["fk"][1]

        width = len(header)
        count = 0
        for raw in reader:
            if not raw:
                continue  # blank line
            count += 1
            if len(raw) != width:
                raise IngestError(
                    f"{spec['file']}: record {count} has {len(raw)} fields, expected {width}"
                )

            row = []
            for position, kind, column in picks:
                try:
                    row.append(convert(raw[position], kind))
                except ValueError:
                    stats["issues"][column] = stats["issues"].get(column, 0) + 1
                    row.append(None)

            for first, second, name in duplicate_pairs:
                if normalised(raw[first]) != normalised(raw[second]):
                    raise IngestError(
                        f"{spec['file']}: repeated column '{name}' differs from its original "
                        f"at record {count}; the files have changed shape"
                    )

            for source_index, function in derived:
                row.append(function(row[source_index]))

            if key_index is not None and row[key_index] is not None:
                parent_keys[spec["table"]].add(row[key_index])
            if fk_index is not None and row[fk_index] is not None:
                if row[fk_index] not in parent_keys[fk_parent]:
                    raise IngestError(
                        f"{spec['file']}: record {count} points at a parent record "
                        f"that is not in the export"
                    )

            yield tuple(row)

        stats["rows"] = count


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def log(message=""):
    print(message, flush=True)


def main():
    run_started = datetime.now().astimezone()
    parent_keys = {spec["table"]: set() for spec in TABLES}
    current_table = None
    summaries = []

    log("DataLager - data load")
    log(f"Reading CSV files from {DATA_DIR}")
    log("")

    try:
        with psycopg.connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE " + ", ".join(spec["table"] for spec in TABLES)
                    + " RESTART IDENTITY CASCADE"
                )

                for spec in TABLES:
                    current_table = spec["table"]
                    stats = {"rows": 0, "issues": {}, "unexpected_columns": []}
                    started = time.time()
                    columns = table_columns(spec)

                    with cur.copy(
                        f"COPY {spec['table']} ({', '.join(columns)}) FROM STDIN"
                    ) as copy:
                        for row in read_table(spec, parent_keys, stats):
                            copy.write_row(row)

                    cur.execute(f"SELECT count(*) FROM {spec['table']}")
                    loaded = cur.fetchone()[0]
                    if loaded != stats["rows"]:
                        raise IngestError(
                            f"{spec['table']}: read {stats['rows']} rows but loaded {loaded}"
                        )

                    if SAMPLE:
                        baseline = "(sample data)"
                    else:
                        baseline = (
                            "matches the earlier count"
                            if loaded == spec["baseline"]
                            else f"DIFFERENT from the earlier count ({spec['baseline']:,})"
                        )
                    log(f"{spec['table']:<24} {loaded:>8,} rows  ({time.time() - started:.1f}s)  {baseline}")
                    if stats["issues"]:
                        details = ", ".join(f"{c}: {n:,}" for c, n in stats["issues"].items())
                        log(f"    could not convert (stored as empty): {details}")
                    if stats["unexpected_columns"]:
                        log(f"    columns in the file that were not loaded: {stats['unexpected_columns']}")
                    summaries.append((spec, loaded, stats))

                log("")
                log("Cross-checks" + (" (skipped for sample data)" if SAMPLE else ""))
                for label, sql, expected in ([] if SAMPLE else CHECKS):
                    cur.execute(sql)
                    actual = cur.fetchone()[0]
                    verdict = "OK" if actual == expected else f"DIFFERENT (earlier count was {expected:,})"
                    log(f"  {label}: {actual:,}  {verdict}")

                cur.execute(
                    "SELECT stage, stage_group, count(*) FROM request_item "
                    "GROUP BY stage, stage_group ORDER BY stage_group, stage"
                )
                known = {"Completed", "Cancelled", "Approved", "Failed", "Waiting for Approval",
                         "Fulfillment", "Deployment", "Unknown"}
                unmapped = [(s, g, n) for s, g, n in cur.fetchall() if g not in known]
                if unmapped:
                    log("")
                    log("Request item stages not in the cleanup map (loaded as they are):")
                    for stage, group, n in unmapped:
                        log(f"  {stage}: {n:,}")

                for spec, loaded, stats in summaries:
                    notes = "; ".join(f"{c}: {n} could not be converted" for c, n in stats["issues"].items())
                    cur.execute(
                        "INSERT INTO ingest_run (table_name, source_file, rows_read, rows_loaded, "
                        "started_at, finished_at, status, notes) "
                        "VALUES (%s, %s, %s, %s, %s, now(), 'ok', %s)",
                        (spec["table"], spec["file"], stats["rows"], loaded, run_started, notes or None),
                    )
        # leaving the `with` block commits everything

        log("")
        log("Load complete. All six tables were loaded in a single transaction.")
        return 0

    except Exception as error:  # noqa: BLE001 - report anything, then roll back
        log("")
        log("LOAD FAILED. Nothing was changed in the database.")
        log(f"  {type(error).__name__}: {error}")
        log("  (Check this text for real values before sharing it.)")
        try:
            with psycopg.connect() as conn:
                conn.execute(
                    "INSERT INTO ingest_run (table_name, started_at, finished_at, status, notes) "
                    "VALUES (%s, %s, now(), 'failed', %s)",
                    (current_table or "(none)", run_started, str(error)[:500]),
                )
        except Exception:  # noqa: BLE001 - logging the failure must never hide the failure
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
