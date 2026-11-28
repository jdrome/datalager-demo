import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, query, type TicketRow } from "../api";
import { when } from "../format";
import Priority from "../components/Priority";
import Status from "../components/Status";
import { CollabStatus, type CollabOption } from "../components/Collab";

interface Filters {
  types: { id: string; label: string }[];
  states: string[];
  priorities: string[];
  collaboration_statuses: CollabOption[];
}
interface Result {
  total: number;
  items: TicketRow[];
}
const PAGE = 25;
const OPEN_MEANS = "Incidents that are New, In Progress or On Hold; changes that are not Closed or Canceled; requests and tasks that are not closed.";

export default function Tickets() {
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useState<Filters | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState(params.get("q") ?? "");

  const q = params.get("q") ?? "";
  const type = params.get("type") ?? "";
  const state = params.get("state") ?? "";
  const priority = params.get("priority") ?? "";
  const collaboration = params.get("collaboration") ?? "";  // this app's status; `state` above is ServiceNow's
  const child = params.get("child_ticket") ?? "";
  const open = params.get("open") === "yes" ? "yes" : "";
  const dateFrom = params.get("date_from") ?? "";
  const dateTo = params.get("date_to") ?? "";
  const offset = Number(params.get("offset") ?? 0) || 0;
  // The less common filters stay folded away unless one of them is in use.
  const [more, setMore] = useState(Boolean(child || dateFrom || dateTo));

  useEffect(() => {
    api<Filters>("/tickets/filters").then(setFilters).catch((e: Error) => setError(e.message));
  }, []);

  useEffect(() => setSearch(q), [q]); // a search from the menu, or the Back button, shows in the box

  // The old rows stay on screen (dimmed) while the next ones load, so the page never jumps to blank.
  useEffect(() => {
    let live = true;
    setError("");
    setBusy(true);
    api<Result>(
      "/tickets" + query({ q, type, state, priority, collaboration, child_ticket: child, open, date_from: dateFrom, date_to: dateTo, limit: PAGE, offset }),
    )
      .then((r) => live && setResult(r))
      .catch((e: Error) => live && setError(e.message))
      .finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [q, type, state, priority, collaboration, child, open, dateFrom, dateTo, offset]);

  function set(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    next.delete("offset");
    setParams(next);
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    set("q", search.trim());
  }
  function page(delta: number) {
    const next = new URLSearchParams(params);
    next.set("offset", String(Math.max(0, offset + delta)));
    setParams(next);
    window.scrollTo?.({ top: 0 });
  }
  function clear() {
    setSearch("");
    setParams({});
  }

  const typeLabel = (id: string) => filters?.types.find((x) => x.id === id)?.label ?? id;
  // What is narrowing the list right now, in words, each with its own way out.
  const active: { key: string; text: string }[] = [
    q && { key: "q", text: `Search: “${q}”` },
    type && { key: "type", text: `Type: ${typeLabel(type)}` },
    state && { key: "state", text: `ServiceNow status: ${state}` },
    collaboration && { key: "collaboration", text: `Collaboration status: ${filters?.collaboration_statuses.find((o) => o.id === collaboration)?.label ?? collaboration}` },
    priority && { key: "priority", text: `Priority: ${priority}` },
    open && { key: "open", text: "Open tickets only" },
    child && { key: "child_ticket", text: child === "yes" ? "Has a parent ticket" : "Has no parent ticket" },
    dateFrom && { key: "date_from", text: `Opened from ${dateFrom}` },
    dateTo && { key: "date_to", text: `Opened to ${dateTo}` },
  ].filter(Boolean) as { key: string; text: string }[];
  const hiddenCount = [child, dateFrom, dateTo].filter(Boolean).length;

  const total = result?.total ?? 0;
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(offset + PAGE, total);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Tickets</h1>
          <p>Find any incident, change or request. Open one to see its details, history and related tickets.</p>
        </div>
      </div>

      <div className="find" data-tour="ticket-filters">
        <form className="search-bar" role="search" onSubmit={submit}>
          <label className="sr-only" htmlFor="ticket-search">Search tickets</label>
          <input
            id="ticket-search" type="search" value={search} onChange={(e) => setSearch(e.target.value)}
            placeholder="Ticket number or keywords" enterKeyHint="search"
          />
          <button className="primary">Search</button>
        </form>

        <div className="filters">
          <label>
            Type
            <select value={type} onChange={(e) => set("type", e.target.value)}>
              <option value="">All types</option>
              {filters?.types.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </select>
          </label>
          <label>
            ServiceNow status
            <select value={state} onChange={(e) => set("state", e.target.value)}>
              <option value="">Any status</option>
              {filters?.states.map((s) => <option key={s}>{s}</option>)}
            </select>
          </label>
          <label title="Your team's own status in Data Lager. It is separate from the ServiceNow status.">
            Collaboration status
            <select value={collaboration} onChange={(e) => set("collaboration", e.target.value)}>
              <option value="">Any</option>
              {filters?.collaboration_statuses.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
            </select>
          </label>
          <label>
            Priority
            <select value={priority} onChange={(e) => set("priority", e.target.value)}>
              <option value="">Any priority</option>
              {filters?.priorities.map((p) => <option key={p}>{p}</option>)}
            </select>
          </label>
          <label className="check" title={OPEN_MEANS}>
            <input type="checkbox" checked={open === "yes"} onChange={(e) => set("open", e.target.checked ? "yes" : "")} />
            Open tickets only
          </label>
          <button type="button" className="quiet" aria-expanded={more} aria-controls="more-filters" onClick={() => setMore(!more)}>
            {more ? "Fewer filters" : "More filters"}{!more && hiddenCount > 0 ? ` (${hiddenCount})` : ""}
          </button>
        </div>

        {more && (
          <div className="filters" id="more-filters">
            <label>
              Opened from
              <input type="date" value={dateFrom} max={dateTo || undefined} onChange={(e) => set("date_from", e.target.value)} />
            </label>
            <label>
              Opened to
              <input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => set("date_to", e.target.value)} />
            </label>
            <label>
              Parent ticket
              <select value={child} onChange={(e) => set("child_ticket", e.target.value)}>
                <option value="">Any</option>
                <option value="yes">Has a parent</option>
                <option value="no">Has no parent</option>
              </select>
            </label>
          </div>
        )}
      </div>

      <div className="result-bar">
        <p className="result-count" role="status" aria-live="polite">
          {result
            ? <><b className="num">{total.toLocaleString()}</b> {total === 1 ? "ticket" : "tickets"}{active.length > 0 ? " match" + (total === 1 ? "es" : "") : " in total"}{busy ? " · updating…" : ""}</>
            : !error && "Loading tickets…"}
        </p>
        {active.length > 0 && (
          <ul className="active-filters" aria-label="Filters in use">
            {active.map((f) => (
              <li key={f.key}>
                <button type="button" className="filter-chip" onClick={() => { if (f.key === "q") setSearch(""); set(f.key, ""); }} aria-label={`Remove filter: ${f.text}`}>
                  {f.text}<span aria-hidden="true">×</span>
                </button>
              </li>
            ))}
            {active.length > 1 && <li><button type="button" className="link-btn" onClick={clear}>Clear all</button></li>}
          </ul>
        )}
      </div>

      {error && <p className="error" role="alert">{error}</p>}
      {result && result.items.length === 0 && !busy && (
        <div className="empty-state">
          <p><b>No tickets match.</b></p>
          <p className="muted">Check the ticket number, try fewer words, or remove a filter.</p>
          {active.length > 0 && <button type="button" onClick={clear}>Clear all filters</button>}
        </div>
      )}
      {result && result.items.length > 0 && (
        <>
          <div className={busy ? "table-wrap cards-on-phone is-busy" : "table-wrap cards-on-phone"} aria-busy={busy}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Number</th><th scope="col">Type</th><th scope="col">Priority</th><th scope="col">ServiceNow status</th>
                  <th scope="col">Collaboration</th><th scope="col">Short description</th><th scope="col">Assigned to</th><th scope="col">Opened</th>
                </tr>
              </thead>
              <tbody>
                {result.items.map((t) => (
                  <tr key={t.ticket_number}>
                    <td className="nowrap c-num"><Link className="row-link" to={`/tickets/${t.ticket_number}`}>{t.ticket_number}</Link></td>
                    <td className="nowrap">{typeLabel(t.ticket_type)}</td>
                    <td>{t.priority ? <Priority value={t.priority} /> : null}</td>
                    <td className="nowrap c-main" data-label="ServiceNow status"><Status value={t.state} /></td>
                    <td className="nowrap c-main" data-label="Collaboration">
                      {t.collaboration_status === "Not started" ? <span className="muted small">Not started</span> : <CollabStatus label={t.collaboration_status} />}
                    </td>
                    <td className="wrap c-main">{t.short_description}</td>
                    <td className="c-main" data-label="Assigned to">{t.assigned_to}</td>
                    <td className="nowrap c-main" data-label="Opened">{when(t.opened_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {total > PAGE && (
            <nav className="pager" aria-label="Pages of results">
              <button disabled={offset === 0} onClick={() => page(-PAGE)}>← Previous</button>
              <span className="muted num">{from.toLocaleString()}–{to.toLocaleString()} of {total.toLocaleString()}</span>
              <button disabled={offset + PAGE >= total} onClick={() => page(PAGE)}>Next →</button>
            </nav>
          )}
        </>
      )}
    </>
  );
}
