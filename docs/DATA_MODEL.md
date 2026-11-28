# Data Model: DataLager

**Status:** Draft v0.1. Describes the column layout of ServiceNow CSV exports. The demo loads invented rows in this layout (`demo-data/`).
**Target database:** PostgreSQL. Source: six ServiceNow CSV exports, one file per table.

---

## 1. Findings that shaped this model

| Finding | Decision |
|---|---|
| `Number` is expected to be unique and never null in incident, change_request, sc_req_item, sc_task | `number` is the primary key of each ticket table |
| Approval rows have no number of their own | Generated `id` primary key |
| Approval rows always belong to a parent ticket | Real foreign keys |
| `sc_task` → `sc_req_item`: a task can lack a matching item | Keep the reference, **no foreign key**; orphans load normally |
| Link columns (`change_request.Incident`, `incident.Caused by Change`, `incident.Parent Incident`) can name a ticket that is not in the export | Keep as text references; resolve links in a view where a match exists |
| `State.1`, `Planned start date.1`, `Planned end date.1` equal their originals on every populated row | Drop the three `.1` columns (the ingest asserts equality and fails if a future file differs) |
| All dates parse as `YYYY-MM-DD HH:MM:SS` | Real `timestamp` columns |
| Booleans are written `true`/`false` (outage is `Yes`/`No`) | Real `boolean` columns |
| `sc_req_item.Stage` has inconsistent spellings (`Completed`, `Request Completed`, `complete`, `operation_failed`, `Request Failed`, `request_approved`, `Request Approved`, ...) | Keep the raw value and add a normalized `stage_group` |
| Person fields hold pseudonyms like `Individual 1234` | Keep exports anonymized; free-text fields may still contain more, so never load real exports into a public site or send them to an AI provider |
| `incident.Global incident` is normally `false` | Not useful for charts |
| No field-level history exists | Timeline is built from timestamps and approval rows (see §5); true field history needs ServiceNow's own audit export |

---

## 2. Conventions

- Column names: `snake_case`, mapped **explicitly** (a mapping table in code, not automatic renaming).
- Text columns: `text` (no length limits). Empty strings become `NULL`.
- Dates: `timestamp` (no time zone; the source carries none; confirm which zone ServiceNow exported in).
- Counts: `integer`. Flags: `boolean`.
- Every ticket table uses `opened_at` for its creation time so the combined view lines up.
- Cross-ticket references are stored as `*_ref` text columns holding the other ticket's number.
- **Full reload:** each ingest run empties and reloads the tables in one transaction, then checks row counts against the CSVs.

---

## 3. Tables

### 3.1 `incident` (source: incident.csv)

| Column | Type | Source column |
|---|---|---|
| number | text PK | Number |
| opened_at | timestamp | Created |
| short_description | text | Short description |
| description | text | Description |
| affected_user | text | Affected user |
| assignment_group | text | Assignment group |
| assigned_to | text | Assigned to |
| problem_ref | text | Problem |
| state | text | State |
| parent_incident_ref | text | Parent Incident |
| priority | text | Priority |
| impact | text | Impact |
| urgency | text | Urgency |
| breach_reason | text | Breach Reason |
| global_incident | boolean | Global incident |
| knowledge_article_reference | text | Knowledge Article Reference |
| category | text | Category |
| subcategory | text | Subcategory |
| updated_at | timestamp | Updated |
| was_p1 | boolean | Was P1 |
| configuration_item | text | Configuration item |
| contact_type | text | Contact type |
| reassignment_count | integer | Reassignment count |
| close_code | text | Close code |
| close_notes | text | Close notes |
| cause_code | text | Cause code |
| cause_sub_code | text | Cause sub-code |
| opened_by_group | text | Opened by group |
| location | text | Location |
| reopen_count | integer | Reopen count |
| caused_by_change_ref | text | Caused by Change |
| business_impact_outage | text | Business impact outage |
| resolved_at | timestamp | Resolved |
| closed_at | timestamp | Closed |
| responsibility_for_outage | text | Responsibility for outage |
| on_hold_reason | text | On hold reason |
| work_notes | text | Work notes |
| risk_register_number | text | Risk register number |
| tags | text | Tags |
| third_party_related_ticket | text | 3rd Party related ticket |
| business_impact | text | Business impact |
| downgrade_reason | text | Downgrade Reason |
| downgrade_type | text | Downgrade Type |
| kb_article | text | KB Article |

Known values: **state** = Closed, Resolved, In Progress, On Hold, New. **priority** = P3 - Average, P4 - Low, P2 - High, P1 - Critical. **impact** has 4 levels, **urgency** has 4 levels, **category** has 10 values plus one null.

### 3.2 `change_request` (source: change_request.csv)

| Column | Type | Source column |
|---|---|---|
| number | text PK | Number |
| type | text | Type |
| opened_at | timestamp | Created |
| sub_type | text | Sub type |
| task_type | text | Task type |
| configuration_item | text | Configuration item |
| short_description | text | Short description |
| owner_group | text | Owner group |
| outage | boolean | Outage (Yes/No) |
| state | text | State |
| approval | text | Approval |
| close_code | text | Close code |
| failure_code | text | Failure code |
| success_code | text | Success code |
| process_failure | text | Process failure |
| change_owner | text | column 16, read by position because its header is not a field name. The Change Owner: the person responsible for managing the change . Values are anonymized IDs of the form `INDIVIDUAL ####` |
| requested_by | text | Requested by |
| planned_start_at | timestamp | Planned start date |
| brewery | text | Brewery |
| brewery_locations | text | Brewery locations |
| work_notes | text | Work notes |
| planned_end_at | timestamp | Planned end date |
| risk | text | Risk |
| description | text | Description |
| change_plan | text | Change plan |
| verification_plan | text | Verification plan |
| backout_plan | text | Backout plan |
| purpose_of_change | text | Purpose of Change |
| incident_ref | text | Incident |
| problem_ref | text | Problem |
| enhancement_ref | text | Enhancement |
| sap_impact | text | SAP impact |
| sap_transport_required | text | SAP transport required |
| environment | text | Environment |
| project | text | Project |
| comments_and_work_notes | text | Comments and Work notes |

Dropped: `State.1`, `Planned start date.1`, `Planned end date.1`.
Known values: **state** = Closed, Pending, Canceled, Review, Work in Progress, Pre-approve, Build and Test. **type** = Normal, Standard, Expedited, Hypercare, Request for Awareness, Emergency. **risk** = Medium, Low, Standard, High, RFA (+4 null). **approval** = Approved, Not Yet Requested, Requested, Rejected.
There is no `updated_at` or `closed_at` on changes.

### 3.3 `change_approval` (source: change_approvals.csv)

| Column | Type | Source column |
|---|---|---|
| id | bigint PK (generated) | none |
| change_number | text FK → change_request.number | Parent |
| task_type | text | Task type |
| assignment_group | text | Assignment group |
| short_description | text | Short description |
| created_at | timestamp | Created |
| work_notes | text | Work notes |
| approval | text | Approval |
| state | text | State |

### 3.4 `request_item` (source: sc_req_item.csv)

| Column | Type | Source column |
|---|---|---|
| number | text PK | Number |
| item | text | Item |
| description | text | Description |
| short_description | text | Short description |
| opened_at | timestamp | Opened |
| updated_at | timestamp | Updated |
| closed_at | timestamp | Closed |
| stage | text | Stage (raw) |
| stage_group | text | derived from Stage (see §4) |
| state | text | State |
| parent_ref | text | Parent |
| request_ref | text | Request |
| requested_for | text | Requested for |
| opened_by | text | Opened by |
| approval | text | Approval |
| approval_history | text | Approval history |
| approval_set | text | Approval set |
| location | text | Location |
| work_notes | text | Work notes |
| fulfilled_at | timestamp | Fulfilled Time |
| order_guide | text | Order Guide |

Known values: **state** = Closed Complete, Closed Cancelled, Fulfilled, Open, Closed Incomplete, Pending, Closed Rejected, Unsatisfied Fulfillment. No assignee or assignment group exists on this table.

### 3.5 `request_task` (source: sc_task.csv)

| Column | Type | Source column |
|---|---|---|
| number | text PK | Number |
| item | text | Item |
| state | text | State |
| short_description | text | Short description |
| assignment_group | text | Assignment group |
| assigned_to | text | Assigned to |
| parent_ref | text | Parent |
| opened_by | text | Opened by |
| approval | text | Approval |
| approval_history | text | Approval history |
| approval_set | text | Approval set |
| request_ref | text | Request |
| request_item_number | text (no FK; 4 orphans) | Request item |
| sla_flag | boolean | SLA Flag |
| opened_at | timestamp | Created |
| updated_at | timestamp | Updated |
| additional_comments | text | Additional comments |
| description | text | Description |
| work_notes | text | Work notes |
| active | boolean | Active |

Known values: **state** = Closed Complete, Closed Cancelled, Closed Incomplete, Open, Work in Progress, Pending.

### 3.6 `request_item_approval` (source: ritm_approvals.csv)

| Column | Type | Source column |
|---|---|---|
| id | bigint PK (generated) | none |
| request_item_number | text FK → request_item.number | Parent |
| task_type | text | Task type |
| assignment_group | text | Assignment group |
| short_description | text | Short description |
| created_at | timestamp | Created |
| approval | text | Approval |
| state | text | State |

### 3.7 Application tables

| Table | Purpose | Key columns |
|---|---|---|
| `app_user` | Accounts | id, username (unique), display_name, password_hash, role, active, created_at |
| `ingest_run` | One row per file load | id, table_name, source_file, rows_read, rows_loaded, rows_rejected, started_at, finished_at, status |
| `app_audit_log` | Sign-ins, report exports and emails, AI questions, imports, admin actions | id, user_id, action, detail, at |
| `user_pref` | Each person's own preferences: card order on Dashboards and Home, colour theme, report email, tour seen | user_id, key, value (json), updated_at |
| `saved_report` | Named reports and their email schedules (`docs/REPORTS.md`) | id, user_id, name, config (json), frequency, hour, weekday, month_day, next_run_at, last_run_at, last_status |
| `feedback_response` | Answers to the feedback survey (`docs/FEEDBACK.md`) | id, user_id, role, survey_version, answers (json), created_at |
| `ticket_collab`, `ticket_note` | The team's own collaboration status and work notes per ticket; never part of the ServiceNow data (`docs/COLLABORATION.md`) | ticket_number, status, updated_by / author_id, author_name, body, status_to, created_at |
| `ticket_audit` | What changed on a ticket each time data was loaded (`docs/AUDIT_LOG.md`) | see that guide |
| `ai_chat_message`, `ai_saved_prompt` | AI Assistant history and saved prompts (`docs/AI.md`) | user_id, text |
| `api_token` | Access tokens for the MCP server, stored as fingerprints only (`docs/MCP.md`) | user_id, token_hash, expires_at |
| `sso_approved` | Who may sign in with Microsoft, and their role (`docs/SSO.md`) | email, role, oid, user_id |
| `app_user_avatar` | Profile pictures | user_id, content_type, data |

The first three are in `db/init/01_schema.sql`. The others are created by the API when it starts
(`CREATE TABLE IF NOT EXISTS` in the module that owns them), so adding one never needs a database reset.

Roles: `project_manager`, `team_member`, `process_excellence`, `admin`.

---

## 4. Normalization rules

**`request_item.stage_group`** (the Completed, Cancelled, Approved and Failed groups are the usual ServiceNow groupings; Waiting for Approval, Fulfillment and Deployment are our own and are this app's own):

| Raw stage | stage_group |
|---|---|
| Completed, Request Completed, complete | Completed |
| Cancelled, Request Cancelled | Cancelled |
| Request Approved, request_approved | Approved |
| Request Failed, operation_failed | Failed |
| Waiting for Approval | Waiting for Approval |
| Fulfillment | Fulfillment |
| Deployment | Deployment |
| (null) | Unknown |

Unmapped future values load as-is into `stage_group` and are reported in the ingest summary.

---

## 5. Views

**`v_ticket`**: one row per ticket across all four types, so lookup, lists, and the Home counts run on one source.

| Column | incident | change | request_item | request_task |
|---|---|---|---|---|
| ticket_number | number | number | number | number |
| ticket_type | 'incident' | 'change' | 'request_item' | 'request_task' |
| short_description | yes | yes | yes | yes |
| state | yes | yes | yes | yes |
| priority | yes | null | null | null |
| assignment_group | yes | owner_group | null | yes |
| assigned_to | yes | null | null | yes |
| opened_at | yes | yes | yes | yes |
| updated_at | yes | null | yes | yes |
| closed_at | closed_at | null | closed_at | null |

**`v_ticket_timeline`** (history v0): one row per event for a ticket, built from what exists today.
- incident: opened, updated, resolved, closed
- change: opened, plus each `change_approval` row (created_at, approval, state)
- request_item: opened, updated, fulfilled, closed, plus each `request_item_approval` row
- request_task: opened, updated

**`v_ticket_link`**: cross-ticket references (incident→change, change→incident, parent incident, task→request item) with a `target_found` flag, so the UI links only tickets that exist.

**Charts do not use views.** Every Dashboards and Home figure is a plain query in `apps/api/app/charts.py` or
`routers/summary.py`, run when the page is opened. At this data size that takes well under a second, and it keeps
each chart's definition in one readable place. `docs/DASHBOARDS.md` lists the charts and the fields each one uses.

---

## 6. Indexes

- Primary keys on every `number`.
- `opened_at` on all four ticket tables.
- `state`, `priority`, `assignment_group` on incident.
- `change_approval(change_number)`, `request_item_approval(request_item_number)`, `request_task(request_item_number)`.
- `pg_trgm` index on `number` and `short_description` for ticket search.

---

## 7. Ingest rules

1. Read each CSV with a real CSV parser (UTF-8, header row). Quoted fields contain commas and line breaks.
2. **Check headers** against the expected list; stop with a clear error if one is missing or new.
3. Rename columns using the explicit mapping; assert the three `.1` columns equal their originals, then drop them.
4. Empty string to `NULL`; parse timestamps, booleans, and integers; record any failure in `ingest_run` (never silently).
5. Load in one transaction (truncate, then insert), then compare the loaded row count to the CSV row count for each table.
6. Rebuild nothing else: views read the tables directly.

**Row counts:** after a load, each table's row count should equal the number of data rows in its CSV (the loader prints both and fails if they differ). The loader also supports optional cross-checks (`CHECKS` in `apps/ingest/ingest.py`), empty by default.

---

## 8. Open items

1. ~~What column 16 on changes means.~~ Resolved: it is the Change Owner (`change_owner`).
2. ~~Confirm the `stage_group` mapping.~~ Resolved: the grouping is documented. Still open: any stage values the ingest reports as not in the cleanup map.
3. Confirm `request_task.parent_ref` always equals `request_item_number` (the loader reports any unmatched rows).
4. Why some incident links from changes have no matching incident (likely outside the export window).
5. Which time zone the exported timestamps use.
6. Whether ServiceNow can export its history/audit data (would populate `ticket_event`).
