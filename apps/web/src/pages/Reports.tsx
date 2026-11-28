import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, query } from "../api";
import { isTimestamp, when } from "../format";
import { CollabStatus } from "../components/Collab";
import { SlaStatus, leftText, plainHours, targetText } from "../components/Sla";
import Status from "../components/Status";

interface Source {
  id: string;
  label: string;
  columns: { name: string; label: string; calculated?: boolean }[];
  /** SLA targets and their caveats (incidents only). The numbers live on the server, in one file. */
  sla: { provisional: boolean; targets: { priority: string; hours: number; basis: "clock" | "working"; client_sla: boolean }[]; at_risk_percent: number; limits: string[]; note: string | null } | null;
  default_columns: string[];
  has_priority: boolean;
  /** The filters this source really has, each with the values found in the data. */
  filters: { name: FilterName; label: string; values: string[] }[];
}
interface Preview {
  columns: { name: string; label: string }[];
  rows: Record<string, unknown>[];
  total: number;
  preview_rows: number;
}
type FilterName = "state" | "priority" | "category" | "group" | "sla" | "collab";
type Period = "all" | "last_7_days" | "last_30_days" | "last_90_days" | "custom";
/** Everything that defines a report. This is what a saved report stores. */
interface Config {
  source: string;
  columns: string[];
  state: string | null;
  priority: string | null;
  category: string | null;
  group: string | null;
  sla: string | null;
  collab: string | null;
  period: Period;
  date_from: string | null;
  date_to: string | null;
}
type Frequency = "none" | "daily" | "weekly" | "monthly";
interface Saved {
  id: number;
  name: string;
  config: Config;
  frequency: Exclude<Frequency, "none"> | null;
  hour: number | null;
  weekday: number | null;
  month_day: number | null;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: "sent" | "not_sent" | "failed" | null;
  last_detail: string | null;
}
interface SavedList {
  reports: Saved[];
  max: number;
  email_enabled: boolean;
  email: string | null;
  timezone: string;
}

const PERIODS: { id: Period; label: string }[] = [
  { id: "all", label: "Any date" },
  { id: "last_7_days", label: "Last 7 days" },
  { id: "last_30_days", label: "Last 30 days" },
  { id: "last_90_days", label: "Last 90 days" },
  { id: "custom", label: "Between two dates" },
];
const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const EMPTY_FILTERS: Record<FilterName, string> = { state: "", priority: "", category: "", group: "", sla: "", collab: "" };
const SLA_COLUMNS = ["sla_status", "sla_target_hours", "sla_hours_used", "sla_hours_left"];

/** The SLA columns go right after Priority (or first), so they are on screen without scrolling sideways. */
function withSla(columns: string[]): string[] {
  const rest = columns.filter((c) => !SLA_COLUMNS.includes(c));
  const at = rest.indexOf("priority") + 1;
  return [...rest.slice(0, at), ...SLA_COLUMNS, ...rest.slice(at)];
}

function slaTarget(t: { hours: number; basis: "clock" | "working"; client_sla: boolean }): string {
  return t.client_sla ? targetText(t.hours, t.basis) : `${targetText(t.hours, t.basis)} (internal, no client SLA)`;
}

/** Preview cells that read better as a pill or as words than as a bare value. The CSV keeps the plain values. */
function cell(name: string, v: unknown): ReactNode | undefined {
  if (v === null || v === undefined || v === "") return undefined;
  if (name === "sla_status") return <SlaStatus value={String(v)} />;
  if (name === "collaboration_status") return <CollabStatus label={String(v)} />;
  if (name === "state") return <Status value={String(v)} />;
  if (name === "sla_hours_left") return <span className={Number(v) < 0 ? "sla-over" : undefined}>{leftText(Number(v))}</span>;
  if (name === "sla_target_hours" || name === "sla_hours_used") return plainHours(Number(v));
  return undefined;
}

function hourLabel(hour: number): string {
  const h = hour % 12 === 0 ? 12 : hour % 12;
  return `${h}:00 ${hour < 12 ? "AM" : "PM"}`;
}

/** "Every Monday at 8:00 AM" */
export function scheduleText(r: Pick<Saved, "frequency" | "hour" | "weekday" | "month_day">): string {
  if (!r.frequency || r.hour === null) return "Not scheduled";
  const at = `at ${hourLabel(r.hour)}`;
  if (r.frequency === "daily") return `Every day ${at}`;
  if (r.frequency === "weekly") return `Every ${WEEKDAYS[r.weekday ?? 0]} ${at}`;
  return `On day ${r.month_day ?? 1} of every month ${at}`;
}

/** When the next email goes out, in the viewer's own time: "Mon, Nov 16, 8:00 AM". */
function nextText(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function ScheduleForm({ report, list, onSaved, onClose }: { report: Saved; list: SavedList; onSaved: () => Promise<void>; onClose: () => void }) {
  const [frequency, setFrequency] = useState<Frequency>(report.frequency ?? "weekly");
  const [hour, setHour] = useState(report.hour ?? 8);
  const [weekday, setWeekday] = useState(report.weekday ?? 0);
  const [monthDay, setMonthDay] = useState(report.month_day ?? 1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(`/reports/saved/${report.id}/schedule`, {
        method: "PUT",
        body: JSON.stringify({ frequency, hour, weekday, month_day: monthDay }),
      });
      await onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the schedule.");
    } finally {
      setBusy(false);
    }
  }

  if (!list.email) {
    return (
      <div className="schedule-form">
        <p>Scheduled reports are emailed to you, and you have not added an email address yet.</p>
        <p><Link to="/settings">Add your email in Settings</Link>, then come back here.</p>
        <div className="row"><button type="button" onClick={onClose}>Close</button></div>
      </div>
    );
  }
  return (
    <form className="schedule-form" onSubmit={submit}>
      <div className="filters" style={{ marginBottom: 0 }}>
        <label>
          Send
          <select value={frequency} onChange={(e) => setFrequency(e.target.value as Frequency)}>
            <option value="none">Never (not scheduled)</option>
            <option value="daily">Every day</option>
            <option value="weekly">Every week</option>
            <option value="monthly">Every month</option>
          </select>
        </label>
        {frequency === "weekly" && (
          <label>
            On
            <select value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
              {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
            </select>
          </label>
        )}
        {frequency === "monthly" && (
          <label>
            On day
            <select value={monthDay} onChange={(e) => setMonthDay(Number(e.target.value))}>
              {Array.from({ length: 28 }, (_, i) => <option key={i + 1} value={i + 1}>{i + 1}</option>)}
            </select>
          </label>
        )}
        {frequency !== "none" && (
          <label>
            At ({list.timezone.replace(/_/g, " ")} time)
            <select value={hour} onChange={(e) => setHour(Number(e.target.value))}>
              {Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{hourLabel(i)}</option>)}
            </select>
          </label>
        )}
        <button className="primary" disabled={busy}>Save schedule</button>
        <button type="button" onClick={onClose}>Cancel</button>
      </div>
      {frequency !== "none" && (
        <p className="muted small">
          It will be emailed to <b>{list.email}</b> as a CSV file, built from the data at that moment.
          {report.config.period === "all" || report.config.period === "custom"
            ? " Tip: a report with a rolling range such as “Last 7 days” shows something new each time."
            : ""}
        </p>
      )}
      {!list.email_enabled && frequency !== "none" && (
        <p className="notice">
          Email is not connected on this server yet, so nothing will be sent. Your schedule is saved and will start
          working once an administrator connects a mail service.
        </p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

export default function Reports() {
  const [sources, setSources] = useState<Source[]>([]);
  const [sourceId, setSourceId] = useState("incident");
  const [chosen, setChosen] = useState<string[]>([]);
  const [filters, setFilters] = useState<Record<FilterName, string>>(EMPTY_FILTERS);
  const [period, setPeriod] = useState<Period>("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [colsOpen, setColsOpen] = useState(false); // the long column list stays folded until asked for
  const [colFind, setColFind] = useState("");
  const latest = useRef(0); // only the newest preview request may fill the table
  const shown = useRef(false);

  const [saved, setSaved] = useState<SavedList | null>(null);
  const [openId, setOpenId] = useState<number | null>(null); // the saved report loaded into the builder
  const [name, setName] = useState("");
  const [saveMsg, setSaveMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [scheduling, setScheduling] = useState<number | null>(null);
  const [confirming, setConfirming] = useState<number | null>(null);
  const [rowMsg, setRowMsg] = useState<{ id: number; ok: boolean; text: string } | null>(null);

  const loadSaved = useCallback(async () => {
    try {
      setSaved(await api<SavedList>("/reports/saved"));
    } catch {
      /* the builder still works without the saved list */
    }
  }, []);

  const source = sources.find((s) => s.id === sourceId);

  const config = useMemo<Config>(() => ({
    source: sourceId,
    columns: chosen,
    state: filters.state || null,
    priority: filters.priority || null,
    category: filters.category || null,
    group: filters.group || null,
    sla: filters.sla || null,
    collab: filters.collab || null,
    period,
    date_from: period === "custom" && dateFrom ? dateFrom : null,
    date_to: period === "custom" && dateTo ? dateTo : null,
  }), [sourceId, chosen, filters, period, dateFrom, dateTo]);

  const qs = useMemo(() => query({ ...config, columns: config.columns.join(",") }), [config]);

  const run = useCallback(async (queryString: string) => {
    const mine = ++latest.current;
    setBusy(true);
    setError("");
    try {
      const result = await api<Preview>(`/reports/preview${queryString}`);
      if (mine !== latest.current) return; // a newer change is already on its way
      shown.current = true;
      setPreview(result);
    } catch (e) {
      if (mine === latest.current) setError(e instanceof Error ? e.message : "Could not build the report.");
    } finally {
      if (mine === latest.current) setBusy(false);
    }
  }, []);

  // First visit: load the sources and start from the default incident report, so the page is never empty.
  useEffect(() => {
    api<Source[]>("/reports/sources")
      .then((list) => {
        setSources(list);
        const first = list.find((s) => s.id === "incident") ?? list[0];
        if (first) {
          setSourceId(first.id);
          setChosen(first.default_columns);
        }
      })
      .catch((e: Error) => setError(e.message));
    void loadSaved();
  }, [loadSaved]);

  // The preview follows every change by itself. It waits a moment so a burst of clicks is one request,
  // and the previous rows stay on screen (dimmed) until the new ones arrive.
  const ready = sources.length > 0 && chosen.length > 0;
  useEffect(() => {
    if (!ready) return;
    const timer = window.setTimeout(() => void run(qs), shown.current ? 300 : 0);
    return () => window.clearTimeout(timer);
  }, [qs, ready, run]);

  function changeSource(id: string) {
    const next = sources.find((s) => s.id === id);
    setSourceId(id);
    setChosen(next?.default_columns ?? []);
    setFilters(EMPTY_FILTERS); // each source has its own statuses and groups
    setOpenId(null);
    setName("");
    setSaveMsg(null);
  }

  function setFilter(key: FilterName, value: string) {
    setFilters((f) => ({ ...f, [key]: value }));
  }

  function toggle(column: string) {
    setChosen((c) => (c.includes(column) ? c.filter((x) => x !== column) : [...c, column]));
  }

  function startNew() {
    changeSource("incident");
    setPeriod("all");
    setDateFrom("");
    setDateTo("");
  }

  function openSaved(report: Saved) {
    const c = report.config;
    setSourceId(c.source);
    setChosen(c.columns);
    setFilters({ state: c.state ?? "", priority: c.priority ?? "", category: c.category ?? "", group: c.group ?? "", sla: c.sla ?? "", collab: c.collab ?? "" });
    setPeriod(c.period);
    setDateFrom(c.date_from ?? "");
    setDateTo(c.date_to ?? "");
    setOpenId(report.id);
    setName(report.name);
    setSaveMsg(null);
    document.getElementById("report-builder")?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }

  async function save(asNew: boolean) {
    const trimmed = name.trim();
    if (!trimmed) return setSaveMsg({ ok: false, text: "Give the report a name first." });
    setSaveMsg(null);
    try {
      if (openId !== null && !asNew) {
        await api(`/reports/saved/${openId}`, { method: "PUT", body: JSON.stringify({ name: trimmed, config }) });
        setSaveMsg({ ok: true, text: "Changes saved." });
      } else {
        const made = await api<Saved>("/reports/saved", { method: "POST", body: JSON.stringify({ name: trimmed, config }) });
        setOpenId(made.id);
        setSaveMsg({ ok: true, text: `Saved as “${trimmed}”. It is in your saved reports above, where you can also schedule it.` });
      }
      await loadSaved();
    } catch (e) {
      setSaveMsg({ ok: false, text: e instanceof Error ? e.message : "Could not save the report." });
    }
  }

  async function remove(report: Saved) {
    if (confirming !== report.id) return setConfirming(report.id);
    setConfirming(null);
    try {
      await api(`/reports/saved/${report.id}`, { method: "DELETE" });
      if (openId === report.id) {
        setOpenId(null);
        setName("");
      }
      await loadSaved();
    } catch (e) {
      setRowMsg({ id: report.id, ok: false, text: e instanceof Error ? e.message : "Could not delete the report." });
    }
  }

  async function sendNow(report: Saved) {
    setRowMsg({ id: report.id, ok: true, text: "Sending…" });
    try {
      const result = await api<{ detail: string }>(`/reports/saved/${report.id}/send`, { method: "POST" });
      setRowMsg({ id: report.id, ok: true, text: result.detail });
    } catch (e) {
      setRowMsg({ id: report.id, ok: false, text: e instanceof Error ? e.message : "Could not send the report." });
    }
    await loadSaved();
  }

  function summary(c: Config): string {
    const label = sources.find((s) => s.id === c.source)?.label ?? c.source;
    const parts = [c.state, c.priority, c.category, c.group, c.sla && `SLA ${c.sla}`, c.collab && `Collaboration: ${c.collab}`].filter(Boolean) as string[];
    if (c.period !== "all") {
      parts.push(c.period === "custom" ? [c.date_from, c.date_to].filter(Boolean).join(" to ") : PERIODS.find((p) => p.id === c.period)!.label);
    }
    return [label, ...parts, `${c.columns.length} columns`].join(" · ");
  }

  const openReport = saved?.reports.find((r) => r.id === openId) ?? null;
  const chosenLabels = chosen.map((c) => source?.columns.find((x) => x.name === c)?.label ?? c);
  const filtersUsed = Object.values(filters).filter(Boolean).length + (period !== "all" ? 1 : 0);
  const usesSla = chosen.some((c) => SLA_COLUMNS.includes(c));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Reports</h1>
          <p>Build a table of tickets and download it for Excel. Save a report to reopen it later or have it emailed to you on a schedule.</p>
        </div>
      </div>

      <section className="card saved-reports" aria-labelledby="saved-title" data-tour="saved-reports">
        <div className="card-head">
          <h2 id="saved-title">Saved reports</h2>
          {saved && saved.reports.length > 0 && <span className="muted small">{saved.reports.length} of {saved.max}</span>}
        </div>
        {saved && saved.reports.length === 0 && (
          <p className="muted" style={{ marginTop: 6 }}>
            None yet. Build a report below, give it a name and press <b>Save report</b> to keep it here.
          </p>
        )}
        {saved && saved.reports.length > 0 && (
          <ul className="saved-list">
            {saved.reports.map((r) => (
              <li key={r.id} className={r.id === openId ? "is-open" : undefined}>
                <div className="saved-row">
                  <div className="saved-main">
                    <b>{r.name}</b>
                    <span className="muted small">{summary(r.config)}</span>
                    <span className="small">
                      <span className={r.frequency ? "badge sched" : "badge"}>{scheduleText(r)}</span>
                      {r.frequency && r.next_run_at && <span className="muted"> Next: {nextText(r.next_run_at)}</span>}
                    </span>
                    {r.last_run_at && r.last_detail && (
                      <span className={`small ${r.last_status === "sent" ? "ok" : r.last_status === "failed" ? "error" : "muted"}`}>
                        Last run {nextText(r.last_run_at)}: {r.last_detail}
                      </span>
                    )}
                    {rowMsg?.id === r.id && <span className={`small ${rowMsg.ok ? "ok" : "error"}`} role="status">{rowMsg.text}</span>}
                  </div>
                  <div className="saved-actions">
                    <button type="button" className="primary" onClick={() => openSaved(r)}>Open</button>
                    <button type="button" onClick={() => setScheduling(scheduling === r.id ? null : r.id)} aria-expanded={scheduling === r.id}>Schedule</button>
                    {saved.email_enabled && saved.email && <button type="button" onClick={() => sendNow(r)}>Email me now</button>}
                    <button type="button" onClick={() => remove(r)} aria-label={`Delete ${r.name}`}>
                      {confirming === r.id ? "Click again to delete" : "Delete"}
                    </button>
                  </div>
                </div>
                {scheduling === r.id && <ScheduleForm report={r} list={saved} onSaved={loadSaved} onClose={() => setScheduling(null)} />}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card stack" id="report-builder" style={{ marginTop: 16 }} aria-labelledby="builder-title" data-tour="report-builder">
        <div className="card-head">
          <h2 id="builder-title">{openReport ? <>Editing “{openReport.name}”</> : "Build a report"}</h2>
          {openReport && <button type="button" onClick={startNew}>Start a new report</button>}
        </div>
        <div className="step">
          <h3><span className="step-n" aria-hidden="true">1</span> What to report on</h3>
          <div className="filters">
            <label>
              Ticket type
              <select value={sourceId} onChange={(e) => changeSource(e.target.value)}>
                {sources.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
              </select>
            </label>
          </div>
        </div>

        <div className="step">
          <h3><span className="step-n" aria-hidden="true">2</span> Narrow it down <span className="muted small">optional</span></h3>
          <div className="filters">
            {source?.filters.map((f) => (
              <label key={f.name}>
                {f.label}
                <select value={filters[f.name]} onChange={(e) => setFilter(f.name, e.target.value)}>
                  <option value="">Any {/^(ServiceNow|SLA)/.test(f.label) ? f.label : f.label.toLowerCase()}</option>
                  {/* keeps a saved value visible even if it is no longer in the data */}
                  {filters[f.name] && !f.values.includes(filters[f.name]) && <option>{filters[f.name]}</option>}
                  {f.values.map((v) => <option key={v}>{v}</option>)}
                </select>
              </label>
            ))}
            <label>
              Opened
              <select value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
                {PERIODS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </label>
            {period === "custom" && (
              <>
                <label>
                  From
                  <input type="date" value={dateFrom} max={dateTo || undefined} onChange={(e) => setDateFrom(e.target.value)} />
                </label>
                <label>
                  To
                  <input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => setDateTo(e.target.value)} />
                </label>
              </>
            )}
            {filtersUsed > 0 && (
              <button type="button" className="quiet" onClick={() => { setFilters(EMPTY_FILTERS); setPeriod("all"); setDateFrom(""); setDateTo(""); }}>
                Clear filters
              </button>
            )}
          </div>
        </div>

        <div className="step">
          <h3><span className="step-n" aria-hidden="true">3</span> Columns</h3>
          <div className="col-summary">
            <p>
              <b>{chosen.length}</b> of {source?.columns.length ?? 0} chosen:{" "}
              <span className="muted">{chosenLabels.slice(0, 6).join(", ")}{chosenLabels.length > 6 ? ` and ${chosenLabels.length - 6} more` : ""}</span>
            </p>
            <span className="col-buttons">
              {source?.sla && !usesSla && (
                <button type="button" onClick={() => setChosen(withSla)}>Add SLA columns</button>
              )}
              <button type="button" aria-expanded={colsOpen} aria-controls="column-picker" onClick={() => setColsOpen(!colsOpen)}>
                {colsOpen ? "Done choosing" : "Change columns"}
              </button>
            </span>
          </div>
          {source?.sla && (usesSla || filters.sla) && (
            <p className="sla-note" role="note">
              <b>SLA targets{source.sla.provisional ? " (provisional)" : ""}:</b>{" "}
              {source.sla.targets.map((t) => `${t.priority} ${slaTarget(t)}`).join(" · ")}.{" "}
              Measured from Opened to Resolved. P1 and P2 count every hour; P3 and P4 skip weekends (Monday to Friday, 24 hours a day,
              no holidays). Hours used and left are in the same unit as the target. Time on hold is not subtracted.
            </p>
          )}
          {colsOpen && (
            <fieldset id="column-picker" className="col-picker">
              <legend className="sr-only">Columns to include</legend>
              <div className="col-tools">
                <label className="sr-only" htmlFor="col-find">Find a column</label>
                <input id="col-find" type="search" value={colFind} onChange={(e) => setColFind(e.target.value)} placeholder="Find a column" />
                <button type="button" className="quiet" onClick={() => setChosen(source?.default_columns ?? [])}>Reset to the usual columns</button>
              </div>
              {[true, false].map((calculated) => {
                const list = (source?.columns ?? []).filter((c) => Boolean(c.calculated) === calculated && c.label.toLowerCase().includes(colFind.trim().toLowerCase()));
                if (list.length === 0) return null;
                return (
                  <div key={String(calculated)} className="col-group">
                    <h4>{calculated ? "Worked out by Data Lager" : "From ServiceNow"}</h4>
                    <div className="report-cols">
                      {list.map((c) => (
                        <label key={c.name}>
                          <input type="checkbox" checked={chosen.includes(c.name)} onChange={() => toggle(c.name)} />
                          {c.label}
                        </label>
                      ))}
                    </div>
                  </div>
                );
              })}
            </fieldset>
          )}
          {chosen.length === 0 && <p className="error small" role="alert">Choose at least one column to build the report.</p>}
        </div>

        <div className="report-actions">
          <a className="btn primary" href={`/api/reports/export${qs}`} aria-disabled={chosen.length === 0} download>
            Download CSV{preview && !busy ? ` (${preview.total.toLocaleString()} ${preview.total === 1 ? "row" : "rows"})` : ""}
          </a>
          <span className="save-group">
            <label className="sr-only" htmlFor="report-name">Report name</label>
            <input id="report-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Name it to save it, e.g. Open P1 incidents" />
            <button type="button" onClick={() => save(false)} disabled={chosen.length === 0}>{openReport ? "Save changes" : "Save report"}</button>
            {openReport && <button type="button" onClick={() => save(true)} disabled={chosen.length === 0}>Save as new</button>}
          </span>
        </div>
        {saveMsg && <p className={saveMsg.ok ? "ok" : "error"} role="status">{saveMsg.text}</p>}
        {error && <p className="error" role="alert">{error}</p>}
      </section>

      {!preview && busy && <p className="skeleton" role="status">Building the preview…</p>}
      {preview && (
        <section style={{ marginTop: 20 }} aria-labelledby="preview-title">
          <div className="result-bar">
            <h2 id="preview-title">Preview</h2>
            <p className="result-count" role="status" aria-live="polite">
              <b className="num">{preview.total.toLocaleString()}</b> matching {preview.total === 1 ? "row" : "rows"}
              {preview.total > preview.preview_rows ? `. Showing the first ${preview.preview_rows}; the CSV has all of them.` : "."}
              {busy ? " Updating…" : ""}
            </p>
          </div>
          {preview.rows.length === 0 ? (
            <p className="empty">
              Nothing matches these filters.
              {period !== "all" ? " The date range may be newer than the loaded data: try “Any date”." : " Try removing a filter."}
            </p>
          ) : (
            <div className={busy ? "table-wrap is-busy" : "table-wrap"} style={{ maxHeight: 520, overflow: "auto" }} aria-busy={busy}>
              <table>
                <thead>
                  <tr>{preview.columns.map((c) => <th key={c.name} scope="col">{c.label}</th>)}</tr>
                </thead>
                <tbody>
                  {preview.rows.map((r, i) => (
                    <tr key={i}>
                      {preview.columns.map((c) => {
                        const v = r[c.name];
                        const special = cell(c.name, v);
                        if (special !== undefined) return <td key={c.name} className="nowrap">{special}</td>;
                        const text = v === null || v === undefined ? "" : isTimestamp(v) ? when(v) : String(v);
                        return <td key={c.name} className={text.length > 60 ? "wrap" : "nowrap"}>{text.length > 200 ? text.slice(0, 200) + "…" : text}</td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </>
  );
}
