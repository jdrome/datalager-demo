# Project collaboration (this app's own status and work notes)

People can coordinate their work around a ticket without touching ServiceNow: on any ticket page, the
**Project collaboration** card lets a signed-in person set a **Collaboration status** and add **work notes**.
Everyone who may see the ticket sees the status, every note, who wrote it and when.

## Two statuses, never mixed

| | ServiceNow status | Collaboration status |
|---|---|---|
| Comes from | The imported ServiceNow export (`state` column) | This app (`ticket_collab` table) |
| Who changes it | Nobody here. Only a new import | Any signed-in person who can see the ticket |
| Values | Whatever the export contains (New, In Progress, On Hold, Resolved, Closed, ...) | Not started, In progress, Blocked, Complete |
| Means | Where the ticket is in ServiceNow's lifecycle | How far the team's own work on it is |
| Looks like | A round pill | A square tag with a coloured edge |
| Filter on Tickets | "ServiceNow status" | "Collaboration status" |
| Column on Reports | "ServiceNow Status" | "Collaboration Status" |

- The screens never show a bare "Status" for either of them.
- "Complete" means the team's own work is complete. The ticket can still be open in ServiceNow, and still counts as open
  everywhere in the app.
- A ticket that is **New** in ServiceNow and **In progress** for the team shows both. Filtering by ServiceNow status
  "In Progress" does **not** return it; filtering by Collaboration status "In progress" does. The two filters can be combined.
- Home, Dashboards, "open tickets" and the SLA figures use ServiceNow data only.

## Read-only towards ServiceNow

The collaboration feature writes to two tables of its own and to nothing else. It does not update any imported
ticket row and sends nothing to ServiceNow. The only routes under `/api/tickets` that are not reads are the collaboration ones
(`POST .../collaboration`, and `PUT` / `DELETE .../collaboration/notes/{id}`), and a test fails if another one appears.

## Storage

| Table | Holds |
|---|---|
| `ticket_collab` | One row per ticket that has had a status set: ticket number, status, who set it, when |
| `ticket_note` | One row per note or status change: ticket number, author, the text, the status it changed to (if any), when, and when and by whom it was last edited |

- They point at a ticket by its **number** only. Nothing from the ticket is copied.
- There is deliberately no foreign key to the ticket tables: a full reload empties and refills those, and the team's
  notes must survive it. If a later export no longer contains a ticket, its notes stay in the table but are not shown.
- Authors are the app's own accounts (`app_user`). A note keeps the author's name as written, so it still reads
  correctly if the account is later removed.
- Both tables are created at start-up; no database reset is needed. To change the list of statuses, edit `STATUSES`
  in `apps/api/app/collab.py`.

## Rules

- Who: anyone signed in who can open the ticket. Team members cannot see P1/P2 incidents, so they cannot read or
  write collaboration on them either.
- Notes are up to 2,000 characters.
- **Editing and deleting a note:** the person who wrote it can, and so can an admin. Nobody else. The page shows
  Edit and Delete only on notes the person may change, and the server checks again on every request (403 for someone
  else's note); the database statement itself also carries the rule (`collab.edit_note`, `collab.delete_note`).
  - An edit keeps the note's author, its place in the thread and its original time. It is marked "edited", with the
    editor's name when that was not the author (`edited_at`, `edited_by`). Earlier wording is not kept.
  - Delete asks "Delete this note?" first, then removes the entry from the thread for good, without reloading the page.
    This covers every kind of entry: a plain note, a note that came with a status change ("started on it", Not started
    to In progress), and a bare "status changed" line.
  - Deleting an entry never changes the collaboration status itself (the confirmation says so) and never touches
    the ServiceNow ticket or its ServiceNow status.
  - A bare "status changed" line has no text, so it can be deleted but not edited.
- These are this app's notes. They are not ServiceNow work notes and are never sent to ServiceNow.
- Each save, edit and delete is recorded in the audit log (who, which ticket, which note, whether it was their own).
  The note text is not copied there.
- The AI Assistant and the MCP server cannot read these tables (`docs/DATA_BOUNDARY.md`).

## Not built yet

Keeping earlier versions of an edited note, mentioning or notifying a colleague, assigning the work to a person, and showing
collaboration on Home or Dashboards.
