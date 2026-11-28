import { useEffect, useState } from "react";
import Priority from "./Priority";
import Status from "./Status";
import { Link } from "react-router-dom";
import { api } from "../api";

interface Node {
  kind: "ticket" | "restricted" | "missing";
  number?: string;
  type?: string;
  type_label?: string;
  state?: string | null;
  priority?: string | null;
  short_description?: string | null;
  relation_label: string | null;
  focal: boolean;
  children: Node[];
}
interface Family {
  tree: Node;
  count: number;
  truncated: boolean;
}
const SIMILAR_FIRST = 3;

interface Similar {
  ticket_number: string;
  type_label: string;
  short_description: string | null;
  state: string | null;
  priority: string | null;
  shared_words: string[];
  resolution: string | null;
}

function Lock() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

/** Remembers whether a card is open, per viewer. Falls back to open when browser storage is unavailable. */
function useOpen(key: string): [boolean, () => void] {
  const [open, setOpen] = useState(() => {
    try { return localStorage.getItem(key) !== "closed"; } catch { return true; }
  });
  function toggle() {
    setOpen((v) => {
      try { localStorage.setItem(key, v ? "closed" : "open"); } catch { /* ignore */ }
      return !v;
    });
  }
  return [open, toggle];
}

function CardHead({ title, hint, summary, canToggle, open, onToggle, controls }: {
  title: string; hint: string; summary: string; canToggle: boolean; open: boolean; onToggle: () => void; controls: string;
}) {
  return (
    <>
      <div className="card-head">
        <h2>{title}</h2>
        {canToggle && (
          <button type="button" className="fold-btn" aria-expanded={open} aria-controls={controls} onClick={onToggle}>
            {open ? "Hide details" : "Show details"}
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={open ? "chev open" : "chev"}>
              <path d="m6 9 6 6 6-6" />
            </svg>
          </button>
        )}
      </div>
      <p className="muted small" style={{ margin: "4px 0 12px" }}>{canToggle && !open ? summary : hint}</p>
    </>
  );
}

function NodeBox({ node }: { node: Node }) {
  if (node.kind === "restricted") {
    return (
      <div className="tree-node restricted" title="You don't have permission to view this ticket">
        <div className="tree-top"><Lock /> <b>Restricted ticket</b>{node.priority && <span className="badge p1">{node.priority}</span>}</div>
        <div className="tree-sub">{node.type_label}. You do not have permission to view it.</div>
        {node.relation_label && <div className="tree-rel">{node.relation_label}</div>}
      </div>
    );
  }
  if (node.kind === "missing") {
    return (
      <div className="tree-node missing">
        <div className="tree-top"><b>{node.number}</b></div>
        <div className="tree-sub">Not in the loaded data</div>
        {node.relation_label && <div className="tree-rel">{node.relation_label}</div>}
      </div>
    );
  }
  const body = (
    <>
      <div className="tree-top">
        <b>{node.number}</b>
        {node.state && <span className="badge">{node.state}</span>}
        {node.focal && <span className="badge here">You are here</span>}
      </div>
      <div className="tree-sub">{node.type_label}{node.short_description ? ` · ${node.short_description}` : ""}</div>
      {node.relation_label && <div className="tree-rel">{node.relation_label}</div>}
    </>
  );
  return node.focal ? (
    <div className="tree-node focal" aria-current="true">{body}</div>
  ) : (
    <Link className="tree-node" to={`/tickets/${node.number}`}>{body}</Link>
  );
}

function Branch({ node }: { node: Node }) {
  return (
    <li>
      <NodeBox node={node} />
      {node.children.length > 0 && (
        <ul>{node.children.map((c, i) => <Branch key={(c.number ?? "r") + i} node={c} />)}</ul>
      )}
    </li>
  );
}

export default function TicketFamily({ number }: { number: string }) {
  const [family, setFamily] = useState<Family | null>(null);
  const [similar, setSimilar] = useState<Similar[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [familyOpen, toggleFamily] = useOpen("ticketFamily.open");
  const [similarOpen, toggleSimilar] = useOpen("ticketSimilar.open");
  const [allSimilar, setAllSimilar] = useState(false); // the closest three first; the rest on request

  useEffect(() => {
    setFamily(null);
    setSimilar(null);
    setFailed(false);
    setAllSimilar(false);
    const id = encodeURIComponent(number);
    api<Family>(`/tickets/${id}/family`).then(setFamily).catch(() => setFailed(true));
    api<{ items: Similar[] }>(`/tickets/${id}/similar`).then((r) => setSimilar(r.items)).catch(() => setSimilar([]));
  }, [number]);

  const alone = family && family.tree.focal && family.tree.children.length === 0;

  return (
    <>
      <section className="card">
        <CardHead
          title="Ticket family"
          hint="Parents, children, brothers and sisters. Select a ticket to open it."
          summary={family ? `${family.count} tickets in this family.` : ""}
          canToggle={!!family && !alone}
          open={familyOpen}
          onToggle={toggleFamily}
          controls="ticket-family-body"
        />
        {!family && !failed && <p className="skeleton">Loading…</p>}
        {failed && <p className="muted">The ticket family could not be loaded.</p>}
        {alone && <p className="muted">This ticket has no parent or child tickets.</p>}
        {family && !alone && (
          <div id="ticket-family-body" hidden={!familyOpen}>
            <ul className="tree" aria-label={`Family tree of ${number}`}>
              <Branch node={family.tree} />
            </ul>
            {family.truncated && <p className="note">This family is large, so only part of it is shown.</p>}
          </div>
        )}
      </section>

      <section className="card">
        <CardHead
          title="Similar tickets"
          hint="Tickets with similar wording that are not in this family. They may show how the same problem was handled before."
          summary={similar ? `${similar.length} similar ticket${similar.length === 1 ? "" : "s"} found.` : ""}
          canToggle={!!similar && similar.length > 0}
          open={similarOpen}
          onToggle={toggleSimilar}
          controls="ticket-similar-body"
        />
        {!similar && <p className="skeleton">Looking for similar tickets…</p>}
        {similar && similar.length === 0 && <p className="muted">No similar tickets found.</p>}
        {similar && similar.length > 0 && (
          <div id="ticket-similar-body" hidden={!similarOpen}>
          <ul className="similar">
            {(allSimilar ? similar : similar.slice(0, SIMILAR_FIRST)).map((s) => (
              <li key={s.ticket_number}>
                <div className="similar-top">
                  <Link to={`/tickets/${s.ticket_number}`}><b>{s.ticket_number}</b></Link>
                  {s.state && <Status value={s.state} />}
                  <Priority value={s.priority} />
                  <span className="muted small">{s.type_label}</span>
                </div>
                {s.short_description && <div className="similar-desc">{s.short_description}</div>}
                {s.resolution && <div className="similar-res"><span className="muted">How it was closed: </span>{s.resolution}</div>}
                <div className="similar-words">
                  <span className="muted small">Words in common:</span>
                  {s.shared_words.map((w) => <span key={w} className="badge">{w}</span>)}
                </div>
              </li>
            ))}
          </ul>
          {similar.length > SIMILAR_FIRST && (
            <button type="button" className="quiet" style={{ marginTop: 10 }} aria-expanded={allSimilar} onClick={() => setAllSimilar(!allSimilar)}>
              {allSimilar ? "Show fewer" : `Show all ${similar.length} similar tickets`}
            </button>
          )}
          </div>
        )}
      </section>
    </>
  );
}
