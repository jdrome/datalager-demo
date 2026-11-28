import { useEffect, useState } from "react";
import { api } from "../api";
import { isTimestamp, when, fieldLabel } from "../format";

interface Entry {
  id: number;
  kind: "first_seen" | "changed";
  headline: string;
  recorded_at: string;
  source: string;
  loaded_by: string | null;
  file_name: string | null;
  servicenow_updated_at: string | null;
  changes: { field: string; old: string | number | boolean | null; new: string | number | boolean | null }[];
  state: { field: string; value: string | number | boolean | null }[];
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === "") return "(empty)";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (isTimestamp(v)) return when(v);
  return String(v);
}

/** "2026-11-01T16:30:00.123456+00:00" -> local date and time of the viewer. */
function recorded(value: string): string {
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

const LONG = 120;

function Value({ value }: { value: unknown }) {
  const text = show(value);
  return text.length > LONG || text.includes("\n") ? <div className="audit-long">{text}</div> : <span>{text}</span>;
}

export default function AuditLog({ number }: { number: string }) {
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setEntries(null);
    setFailed(false);
    api<{ entries: Entry[] }>(`/tickets/${encodeURIComponent(number)}/audit`)
      .then((r) => setEntries(r.entries))
      .catch(() => setFailed(true));
  }, [number]);

  return (
    <section className="card">
      <h2 style={{ marginBottom: 4 }}>Audit log</h2>
      <p className="muted small" style={{ marginBottom: 12 }}>How this ticket changed each time new data was loaded.</p>
      {!entries && !failed && <p className="skeleton">Loading…</p>}
      {failed && <p className="muted">The audit log could not be loaded.</p>}
      {entries && entries.length === 0 && <p className="muted">Nothing has been recorded for this ticket yet.</p>}
      {entries && entries.length > 0 && (
        <ol className="timeline audit">
          {entries.map((e) => (
            <li key={e.id}>
              <div><b>{e.headline}</b></div>
              <div className="when">
                Recorded {recorded(e.recorded_at)}
                {e.loaded_by ? ` · loaded by ${e.loaded_by}` : ""}
                {e.file_name ? ` · ${e.file_name}` : ""}
              </div>
              {e.servicenow_updated_at && (
                <div className="when">ServiceNow last updated: {when(e.servicenow_updated_at)}</div>
              )}
              {e.changes.length > 0 && (
                <ul className="audit-changes">
                  {e.changes.map((c) => (
                    <li key={c.field}>
                      <span className="audit-field">{fieldLabel(c.field)}</span>
                      <span className="audit-old"><Value value={c.old} /></span>
                      <span className="audit-arrow" aria-label="changed to">→</span>
                      <span className="audit-new"><Value value={c.new} /></span>
                    </li>
                  ))}
                </ul>
              )}
              <details className="audit-state">
                <summary>{e.kind === "first_seen" ? "Ticket as first loaded" : "Ticket after this change"}</summary>
                <dl className="fields">
                  {e.state.map((s) => (
                    <div key={s.field} style={{ display: "contents" }}>
                      <dt>{fieldLabel(s.field)}</dt>
                      <dd><Value value={s.value} /></dd>
                    </div>
                  ))}
                </dl>
              </details>
            </li>
          ))}
        </ol>
      )}
      <p className="note">
        The export is a snapshot, so each change is detected when a new file is loaded: the time shown is when it was
        loaded, not when it happened in ServiceNow, and who made the change in ServiceNow is not in the data.
      </p>
    </section>
  );
}
