import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import AuditLog from "../components/AuditLog";
import Collaboration, { CollabStatus } from "../components/Collab";
import { SlaStatus, slaHeading, slaLine, type SlaFigures } from "../components/Sla";
import Collapsible from "../components/Collapsible";
import TicketFamily from "../components/TicketFamily";
import Priority from "../components/Priority";
import Status from "../components/Status";
import { fieldLabel, isTimestamp, when, words } from "../format";

type Row = Record<string, string | number | boolean | null>;
interface Detail {
  ticket_number: string;
  ticket_type: string;
  type_label: string;
  fields: Row;
  approvals: Row[];
  tasks: Row[];
  links_to: { ticket_number: string; link_type: string; target_found: boolean }[];
  linked_from: { ticket_number: string; ticket_type: string; link_type: string }[];
  sla: SlaFigures | null;
}
interface Timeline {
  events: { event_at: string; event_type: string; detail: string | null }[];
}

/**
 * The ticket's fields in the groups people think in, instead of the order of the database columns.
 * A field that is not listed here still shows, under "Other details", so nothing is ever hidden.
 */
const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Summary", keys: ["short_description", "description", "item", "purpose_of_change"] },
  { title: "Status and priority", keys: ["state", "stage", "stage_group", "priority", "impact", "urgency", "risk", "approval", "approval_set",
    "approval_history", "active", "on_hold_reason", "was_p1", "global_incident", "sla_flag", "outage", "business_impact_outage", "business_impact",
    "sap_impact", "sap_transport_required", "downgrade_type", "downgrade_reason", "breach_reason"] },
  { title: "People and teams", keys: ["affected_user", "requested_for", "requested_by", "opened_by", "opened_by_group", "assignment_group",
    "assigned_to", "owner_group", "change_owner", "reassignment_count"] },
  { title: "Classification", keys: ["type", "sub_type", "task_type", "category", "subcategory", "configuration_item", "contact_type", "location",
    "environment", "project", "brewery", "brewery_locations", "order_guide", "tags"] },
  { title: "Dates", keys: ["opened_at", "updated_at", "planned_start_at", "planned_end_at", "resolved_at", "fulfilled_at", "closed_at"] },
  { title: "Plan", keys: ["change_plan", "verification_plan", "backout_plan"] },
  { title: "Resolution", keys: ["close_code", "close_notes", "cause_code", "cause_sub_code", "success_code", "failure_code", "process_failure",
    "responsibility_for_outage", "reopen_count"] },
  { title: "Linked records", keys: ["problem_ref", "parent_incident_ref", "caused_by_change_ref", "incident_ref", "enhancement_ref", "parent_ref",
    "request_ref", "request_item_number", "knowledge_article_reference", "kb_article", "risk_register_number", "third_party_related_ticket"] },
  { title: "Notes", keys: ["work_notes", "comments_and_work_notes", "additional_comments"] },
];
const GROUPED = new Set(GROUPS.flatMap((g) => g.keys));
const LONG_TEXT = new Set(["description", "work_notes", "comments_and_work_notes", "additional_comments", "close_notes", "change_plan",
  "verification_plan", "backout_plan", "purpose_of_change", "approval_history"]);

/** The handful of facts people look for first, shown as a strip under the title. The first name that has a value wins. */
const FACTS: { label: string; keys: string[] }[] = [
  { label: "ServiceNow status", keys: ["state"] },
  { label: "Priority", keys: ["priority"] },
  { label: "Risk", keys: ["risk"] },
  { label: "Assigned to", keys: ["assigned_to", "change_owner"] },
  { label: "Team", keys: ["assignment_group", "owner_group"] },
  { label: "Requested for", keys: ["requested_for"] },
  { label: "Opened", keys: ["opened_at"] },
];

/** One closing date is enough for the strip: the most final one the ticket has. The rest are under Dates. */
const END_FACTS: { label: string; key: string }[] = [
  { label: "Closed", key: "closed_at" },
  { label: "Resolved", key: "resolved_at" },
  { label: "Fulfilled", key: "fulfilled_at" },
  { label: "Last updated", key: "updated_at" },
];

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (isTimestamp(v)) return when(v);
  return String(v);
}

export default function TicketDetail() {
  const { number = "" } = useParams();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [error, setError] = useState("");
  const [showEmpty, setShowEmpty] = useState(false);
  const [collabLabel, setCollabLabel] = useState("");
  const navigate = useNavigate();
  const location = useLocation();
  // Arriving from a list inside the app: go back to it, filters and page intact. Arriving from a link: go to the list.
  const cameFromApp = location.key !== "default";
  const back = cameFromApp
    ? <button type="button" className="back link-btn" onClick={() => navigate(-1)}>← Back</button>
    : <Link className="back" to="/tickets">← All tickets</Link>;

  useEffect(() => {
    setDetail(null);
    setTimeline(null);
    setError("");
    setCollabLabel("");
    api<Detail>(`/tickets/${encodeURIComponent(number)}`).then(setDetail).catch((e: Error) => setError(e.message));
    api<Timeline>(`/tickets/${encodeURIComponent(number)}/timeline`).then(setTimeline).catch(() => setTimeline({ events: [] }));
  }, [number]);

  if (error) {
    return (
      <>
        {back}
        <div className="empty-state">
          <p className="error" role="alert"><b>{number}</b>: {error}</p>
          <p className="muted">The number may be mistyped, or the ticket may not be in the loaded data.</p>
          <Link className="btn" to={`/tickets?q=${encodeURIComponent(number)}`}>Search for “{number}” instead</Link>
        </div>
      </>
    );
  }
  if (!detail) return <p className="skeleton">Loading…</p>;

  const fields = detail.fields;
  const entries = Object.entries(fields).filter(([k]) => k !== "number");
  const hidden = entries.filter(([, v]) => show(v) === "").length;
  const keep = (k: string) => k in fields && k !== "number" && (showEmpty || show(fields[k]) !== "");
  const groups = [
    ...GROUPS.map((g) => ({ title: g.title, keys: g.keys.filter(keep) })),
    { title: "Other details", keys: entries.map(([k]) => k).filter((k) => !GROUPED.has(k) && keep(k)) },
  ].filter((g) => g.keys.length > 0);

  const used = new Set<string>();
  const facts = FACTS.flatMap((f) => {
    const key = f.keys.find((k) => show(fields[k]) !== "");
    if (!key || used.has(f.label)) return [];
    used.add(f.label);
    return [{ label: f.label, key, text: show(fields[key]) }];
  }).slice(0, 5);  // the two app-level facts (collaboration, SLA) are added in the markup below
  const end = END_FACTS.find((f) => show(fields[f.key]) !== "");
  if (end) facts.push({ label: end.label, key: end.key, text: show(fields[end.key]) });

  function fact(f: { label: string; key: string; text: string }) {
    return (
      <div key={f.label}>
        <dt>{f.label}</dt>
        <dd>{f.key === "state" ? <Status value={f.text} /> : f.key === "priority" ? <Priority value={f.text} /> : f.text}</dd>
      </div>
    );
  }

  function value(k: string) {
    const text = show(fields[k]);
    if (text === "") return <span className="muted">–</span>;
    if (LONG_TEXT.has(k)) return <Collapsible key={detail!.ticket_number + k} text={text} label={`full ${fieldLabel(k).toLowerCase()}`} />;
    return text;
  }

  return (
    <>
      {back}
      <div className="page-head ticket-head">
        <div>
          <h1>{detail.ticket_number} <span className="badge type-badge">{detail.type_label}</span></h1>
          {fields.short_description ? <p className="ticket-title">{String(fields.short_description)}</p> : null}
        </div>
      </div>

      {(
        <dl className="facts" aria-label="Key facts">
          {/* The statuses come first, side by side, each under its own name: ServiceNow's, the team's, then the SLA. */}
          {facts.filter((f) => f.key === "state").map(fact)}
          <div className="fact-collab">
            <dt>Collaboration status</dt>
            <dd>{collabLabel ? <a href="#collaboration" className="fact-link"><CollabStatus label={collabLabel} /></a> : <span className="muted">…</span>}</dd>
          </div>
          {facts.filter((f) => f.key === "priority").map(fact)}
          {detail.sla && detail.sla.sla_target_hours !== null && (
            <div className="fact-sla">
              <dt>{slaHeading(detail.sla)}</dt>
              <dd><SlaStatus value={detail.sla.sla_status} /> <span className="small fact-sub">{slaLine(detail.sla)}</span></dd>
            </div>
          )}
          {facts.filter((f) => f.key !== "state" && f.key !== "priority").map(fact)}
        </dl>
      )}

      <div className="detail-grid">
        <div className="stack">
          <section className="card" aria-labelledby="details-title">
            <div className="card-head">
              <h2 id="details-title">Details</h2>
              {hidden > 0 && (
                <button type="button" className="quiet" aria-pressed={showEmpty} onClick={() => setShowEmpty(!showEmpty)}>
                  {showEmpty ? "Hide empty fields" : `Show ${hidden} empty fields`}
                </button>
              )}
            </div>
            {groups.map((g) => (
              <div key={g.title} className="field-group">
                <h3>{g.title}</h3>
                <dl className="fields">
                  {g.keys.map((k) => (
                    <div key={k} style={{ display: "contents" }}>
                      <dt>{fieldLabel(k)}</dt>
                      <dd>{value(k)}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </section>

          {detail.approvals.length > 0 && (
            <section className="card">
              <h2 style={{ marginBottom: 12 }}>Approvals</h2>
              <div className="table-wrap">
                <table>
                  <thead><tr><th scope="col">Created</th><th scope="col">Approval</th><th scope="col">Status</th><th scope="col">Team</th></tr></thead>
                  <tbody>
                    {detail.approvals.map((a, i) => (
                      <tr key={i}>
                        <td className="nowrap">{when(String(a.created_at ?? ""))}</td>
                        <td>{show(a.approval)}</td>
                        <td>{show(a.state)}</td>
                        <td>{show(a.assignment_group)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {detail.tasks.length > 0 && (
            <section className="card">
              <h2 style={{ marginBottom: 12 }}>Tasks</h2>
              <div className="table-wrap">
                <table>
                  <thead><tr><th scope="col">Task</th><th scope="col">ServiceNow status</th><th scope="col">Team</th><th scope="col">Assigned to</th><th scope="col">Opened</th></tr></thead>
                  <tbody>
                    {detail.tasks.map((t) => (
                      <tr key={String(t.number)}>
                        <td className="nowrap"><Link to={`/tickets/${t.number}`}>{String(t.number)}</Link></td>
                        <td><Status value={show(t.state)} /></td>
                        <td>{show(t.assignment_group)}</td>
                        <td>{show(t.assigned_to)}</td>
                        <td className="nowrap">{when(String(t.opened_at ?? ""))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <TicketFamily number={detail.ticket_number} />

          <AuditLog number={detail.ticket_number} />
        </div>

        <div className="stack">
          <Collaboration number={detail.ticket_number} onChange={(d) => setCollabLabel(d.status_label)} />

          <section className="card">
            <h2 style={{ marginBottom: 12 }}>History</h2>
            {!timeline && <p className="skeleton">Loading…</p>}
            {timeline && timeline.events.length === 0 && <p className="muted">No dated events for this ticket.</p>}
            {timeline && timeline.events.length > 0 && (
              <ol className="timeline">
                {timeline.events.map((e, i) => (
                  <li key={i}>
                    <div><b>{e.event_type}</b>{e.detail ? ` · ${e.detail}` : ""}</div>
                    <div className="when">{when(e.event_at)}</div>
                  </li>
                ))}
              </ol>
            )}
            <p className="note">Built from the opened, updated, resolved and closed dates and the approvals. Field-by-field changes are in the audit log.</p>
          </section>

          {(detail.links_to.length > 0 || detail.linked_from.length > 0) && (
            <section className="card">
              <h2 style={{ marginBottom: 12 }}>Related tickets</h2>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {detail.links_to.map((l) => (
                  <li key={`to-${l.ticket_number}`}>
                    {l.target_found ? <Link to={`/tickets/${l.ticket_number}`}>{l.ticket_number}</Link> : <span>{l.ticket_number}</span>}
                    <span className="muted"> · {words(l.link_type)}{l.target_found ? "" : " (not in the loaded data)"}</span>
                  </li>
                ))}
                {detail.linked_from.map((l) => (
                  <li key={`from-${l.ticket_number}`}>
                    <Link to={`/tickets/${l.ticket_number}`}>{l.ticket_number}</Link>
                    <span className="muted"> · refers to this ticket</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
