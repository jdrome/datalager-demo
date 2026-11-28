# Ticket audit log

Open any ticket and the **Audit log** card shows how it changed over time: when it was first loaded, and each later
load that changed it, with every field as *old → new* and the ticket as it looked after that change
(state, priority, assigned group and person, descriptions). A reassignment shows up as "Reassigned".

Everyone who can open a ticket can see its audit log, and nobody else: the P1/P2 rules for team members apply
exactly as they do to the ticket (a hidden ticket returns "not found", and numbers of hidden related tickets are blanked).

## How it works

A database trigger on `incident`, `change_request`, `request_item` and `request_task` compares each row that is
inserted or updated with the last version saved for that ticket and writes one row to `ticket_audit`:

| kind | meaning |
|---|---|
| `first_seen` | the ticket was loaded for the first time (or existed before the audit log was added). Holds the whole row. |
| `changed` | something differs from the previous version. Holds `changes` (`{"field": [old, new]}`) and the whole row after the change. |

Rows that did not change add nothing. It works for the admin **Import** page and the command-line loader alike.
The Import page also records who loaded the file and its name. A **Check file** (dry run) records nothing.

The table and trigger are created when the API starts, so no database reset is needed. Existing tickets get a
starting entry the first time the API starts after this change.

## What it cannot tell you (and what would fix it)

The six CSVs are snapshots. So:

- The time shown is **when the data was loaded**, not when the change happened in ServiceNow. The ticket's own
  "ServiceNow last updated" date is shown beside each entry as the best available hint.
- Several changes between two loads appear as **one** entry.
- **Who changed it in ServiceNow** is not in the data.

For true history (exact time, user, every intermediate step) you would need ServiceNow's audit
data (the `sys_audit` / history export for these ticket tables). The table already has the shape for it
(entry time, source, changes, resulting row), so that export could be loaded as another source.

## Housekeeping

- Entries are never edited or deleted by the app. `TRUNCATE` on a ticket table (command-line reload) does not touch them.
- Storage: each entry keeps one copy of the row, so many loads of a large ticket set grow the table. If it ever matters,
  old entries for closed tickets can be pruned with SQL.
