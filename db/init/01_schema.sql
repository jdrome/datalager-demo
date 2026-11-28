-- DataLager: database schema (see docs/DATA_MODEL.md)
--
-- Runs automatically ONCE, the first time the database volume is created.
-- To rebuild from scratch:  docker compose down -v   then   docker compose up -d db

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Ticket tables (one per ServiceNow CSV)
-- ---------------------------------------------------------------------------

CREATE TABLE incident (
    number                      text PRIMARY KEY,
    opened_at                   timestamp,
    short_description           text,
    description                 text,
    affected_user               text,
    assignment_group            text,
    assigned_to                 text,
    problem_ref                 text,
    state                       text,
    parent_incident_ref         text,
    priority                    text,
    impact                      text,
    urgency                     text,
    breach_reason               text,
    global_incident             boolean,
    knowledge_article_reference text,
    category                    text,
    subcategory                 text,
    updated_at                  timestamp,
    was_p1                      boolean,
    configuration_item          text,
    contact_type                text,
    reassignment_count          integer,
    close_code                  text,
    close_notes                 text,
    cause_code                  text,
    cause_sub_code              text,
    opened_by_group             text,
    location                    text,
    reopen_count                integer,
    caused_by_change_ref        text,
    business_impact_outage      text,
    resolved_at                 timestamp,
    closed_at                   timestamp,
    responsibility_for_outage   text,
    on_hold_reason              text,
    work_notes                  text,
    risk_register_number        text,
    tags                        text,
    third_party_related_ticket  text,
    business_impact             text,
    downgrade_reason            text,
    downgrade_type              text,
    kb_article                  text
);

CREATE TABLE change_request (
    number                      text PRIMARY KEY,
    type                        text,
    opened_at                   timestamp,
    sub_type                    text,
    task_type                   text,
    configuration_item          text,
    short_description           text,
    owner_group                 text,
    outage                      boolean,
    state                       text,
    approval                    text,
    close_code                  text,
    failure_code                text,
    success_code                text,
    process_failure             text,
    change_owner                text,   -- column 16 of the export: the person responsible for managing the change
    requested_by                text,
    planned_start_at            timestamp,
    brewery                     text,
    brewery_locations           text,
    work_notes                  text,
    planned_end_at              timestamp,
    risk                        text,
    description                 text,
    change_plan                 text,
    verification_plan           text,
    backout_plan                text,
    purpose_of_change           text,
    incident_ref                text,
    problem_ref                 text,
    enhancement_ref             text,
    sap_impact                  text,
    sap_transport_required      text,
    environment                 text,
    project                     text,
    comments_and_work_notes     text
);

CREATE TABLE change_approval (
    id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    change_number               text REFERENCES change_request (number),
    task_type                   text,
    assignment_group            text,
    short_description           text,
    created_at                  timestamp,
    work_notes                  text,
    approval                    text,
    state                       text
);

CREATE TABLE request_item (
    number                      text PRIMARY KEY,
    item                        text,
    description                 text,
    short_description           text,
    opened_at                   timestamp,
    updated_at                  timestamp,
    closed_at                   timestamp,
    stage                       text,
    stage_group                 text,   -- cleaned-up version of stage (see docs/DATA_MODEL.md section 4)
    state                       text,
    parent_ref                  text,
    request_ref                 text,
    requested_for               text,
    opened_by                   text,
    approval                    text,
    approval_history            text,
    approval_set                text,
    location                    text,
    work_notes                  text,
    fulfilled_at                timestamp,
    order_guide                 text
);

-- request_item_number is deliberately NOT a foreign key: a handful of tasks
-- point at request items that are not in the export.
CREATE TABLE request_task (
    number                      text PRIMARY KEY,
    item                        text,
    state                       text,
    short_description           text,
    assignment_group            text,
    assigned_to                 text,
    parent_ref                  text,
    opened_by                   text,
    approval                    text,
    approval_history            text,
    approval_set                text,
    request_ref                 text,
    request_item_number         text,
    sla_flag                    boolean,
    opened_at                   timestamp,
    updated_at                  timestamp,
    additional_comments         text,
    description                 text,
    work_notes                  text,
    active                      boolean
);

CREATE TABLE request_item_approval (
    id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_item_number         text REFERENCES request_item (number),
    task_type                   text,
    assignment_group            text,
    short_description           text,
    created_at                  timestamp,
    approval                    text,
    state                       text
);

-- ---------------------------------------------------------------------------
-- Application tables
-- ---------------------------------------------------------------------------

CREATE TABLE app_user (
    id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username                    text NOT NULL UNIQUE,
    display_name                text NOT NULL,
    password_hash               text,   -- null for accounts that only use Microsoft sign-in
    role                        text NOT NULL
                                CHECK (role IN ('project_manager', 'team_member', 'process_excellence', 'admin')),
    active                      boolean NOT NULL DEFAULT true,
    created_at                  timestamptz NOT NULL DEFAULT now()
);

-- Security log: sign-ins, failed sign-ins, report exports (never passwords or typed usernames).
CREATE TABLE app_audit_log (
    id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at                          timestamptz NOT NULL DEFAULT now(),
    user_id                     bigint REFERENCES app_user (id),
    action                      text NOT NULL,
    detail                      jsonb
);
CREATE INDEX app_audit_log_at_idx ON app_audit_log (at);

CREATE TABLE ingest_run (
    id                          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_name                  text NOT NULL,
    source_file                 text,
    rows_read                   integer,
    rows_loaded                 integer,
    rows_rejected               integer NOT NULL DEFAULT 0,
    started_at                  timestamptz NOT NULL,
    finished_at                 timestamptz,
    status                      text NOT NULL,
    notes                       text
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------

CREATE INDEX incident_opened_at_idx          ON incident (opened_at);
CREATE INDEX incident_state_idx              ON incident (state);
CREATE INDEX incident_priority_idx           ON incident (priority);
CREATE INDEX incident_assignment_group_idx   ON incident (assignment_group);
CREATE INDEX change_request_opened_at_idx    ON change_request (opened_at);
CREATE INDEX change_request_state_idx        ON change_request (state);
CREATE INDEX request_item_opened_at_idx      ON request_item (opened_at);
CREATE INDEX request_item_state_idx          ON request_item (state);
CREATE INDEX request_task_opened_at_idx      ON request_task (opened_at);
CREATE INDEX request_task_state_idx          ON request_task (state);
CREATE INDEX request_task_request_item_idx   ON request_task (request_item_number);
CREATE INDEX change_approval_change_idx      ON change_approval (change_number);
CREATE INDEX request_item_approval_item_idx  ON request_item_approval (request_item_number);

-- Fast "contains" search on ticket numbers and short descriptions
CREATE INDEX incident_number_trgm_idx        ON incident       USING gin (number gin_trgm_ops);
CREATE INDEX incident_short_desc_trgm_idx    ON incident       USING gin (short_description gin_trgm_ops);
CREATE INDEX change_number_trgm_idx          ON change_request USING gin (number gin_trgm_ops);
CREATE INDEX change_short_desc_trgm_idx      ON change_request USING gin (short_description gin_trgm_ops);
CREATE INDEX request_item_number_trgm_idx    ON request_item   USING gin (number gin_trgm_ops);
CREATE INDEX request_item_short_desc_trgm_idx ON request_item  USING gin (short_description gin_trgm_ops);
CREATE INDEX request_task_number_trgm_idx    ON request_task   USING gin (number gin_trgm_ops);
CREATE INDEX request_task_short_desc_trgm_idx ON request_task  USING gin (short_description gin_trgm_ops);

-- ---------------------------------------------------------------------------
-- Views
-- ---------------------------------------------------------------------------

-- One row per ticket across all four ticket types.
CREATE VIEW v_ticket AS
SELECT number                       AS ticket_number,
       'incident'::text             AS ticket_type,
       short_description,
       state,
       priority,
       assignment_group,
       assigned_to,
       opened_at,
       updated_at,
       closed_at
FROM incident
UNION ALL
SELECT number, 'change'::text, short_description, state,
       NULL::text, owner_group, NULL::text,
       opened_at, NULL::timestamp, NULL::timestamp
FROM change_request
UNION ALL
SELECT number, 'request_item'::text, short_description, state,
       NULL::text, NULL::text, NULL::text,
       opened_at, updated_at, closed_at
FROM request_item
UNION ALL
SELECT number, 'request_task'::text, short_description, state,
       NULL::text, assignment_group, assigned_to,
       opened_at, updated_at, NULL::timestamp
FROM request_task;

-- Ticket history v0: lifecycle events from timestamps and approval records.
CREATE VIEW v_ticket_timeline AS
SELECT number AS ticket_number, 'incident'::text AS ticket_type,
       opened_at AS event_at, 'Opened'::text AS event_type, NULL::text AS detail
FROM incident WHERE opened_at IS NOT NULL
UNION ALL
SELECT number, 'incident', updated_at, 'Updated', NULL
FROM incident WHERE updated_at IS NOT NULL
UNION ALL
SELECT number, 'incident', resolved_at, 'Resolved', NULL
FROM incident WHERE resolved_at IS NOT NULL
UNION ALL
SELECT number, 'incident', closed_at, 'Closed', NULL
FROM incident WHERE closed_at IS NOT NULL
UNION ALL
SELECT number, 'change', opened_at, 'Opened', NULL
FROM change_request WHERE opened_at IS NOT NULL
UNION ALL
SELECT change_number, 'change', created_at, 'Approval',
       concat_ws(' - ', approval, state, assignment_group)
FROM change_approval WHERE change_number IS NOT NULL AND created_at IS NOT NULL
UNION ALL
SELECT number, 'request_item', opened_at, 'Opened', NULL
FROM request_item WHERE opened_at IS NOT NULL
UNION ALL
SELECT number, 'request_item', updated_at, 'Updated', NULL
FROM request_item WHERE updated_at IS NOT NULL
UNION ALL
SELECT number, 'request_item', fulfilled_at, 'Fulfilled', NULL
FROM request_item WHERE fulfilled_at IS NOT NULL
UNION ALL
SELECT number, 'request_item', closed_at, 'Closed', NULL
FROM request_item WHERE closed_at IS NOT NULL
UNION ALL
SELECT request_item_number, 'request_item', created_at, 'Approval',
       concat_ws(' - ', approval, state, assignment_group)
FROM request_item_approval WHERE request_item_number IS NOT NULL AND created_at IS NOT NULL
UNION ALL
SELECT number, 'request_task', opened_at, 'Opened', NULL
FROM request_task WHERE opened_at IS NOT NULL
UNION ALL
SELECT number, 'request_task', updated_at, 'Updated', NULL
FROM request_task WHERE updated_at IS NOT NULL;

-- Links between tickets. target_found is false when the other ticket is not in the export.
CREATE VIEW v_ticket_link AS
SELECT i.number AS from_number, 'incident'::text AS from_type,
       i.parent_incident_ref AS to_number, 'parent_incident'::text AS link_type,
       EXISTS (SELECT 1 FROM incident p WHERE p.number = i.parent_incident_ref) AS target_found
FROM incident i WHERE i.parent_incident_ref IS NOT NULL
UNION ALL
SELECT i.number, 'incident', i.caused_by_change_ref, 'caused_by_change',
       EXISTS (SELECT 1 FROM change_request c WHERE c.number = i.caused_by_change_ref)
FROM incident i WHERE i.caused_by_change_ref IS NOT NULL
UNION ALL
SELECT c.number, 'change', c.incident_ref, 'related_incident',
       EXISTS (SELECT 1 FROM incident p WHERE p.number = c.incident_ref)
FROM change_request c WHERE c.incident_ref IS NOT NULL
UNION ALL
SELECT t.number, 'request_task', t.request_item_number, 'request_item',
       EXISTS (SELECT 1 FROM request_item r WHERE r.number = t.request_item_number)
FROM request_task t WHERE t.request_item_number IS NOT NULL;
