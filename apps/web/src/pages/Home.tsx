import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, query, type AttentionItem, type HomeSummary, type Kpi } from "../api";
import ChartCard from "../components/Chart";
import Priority from "../components/Priority";
import Status from "../components/Status";
import { MoveBar, ReorderControls, useReorder } from "../components/Reorder";
import { when } from "../format";
import { usePrefs } from "../prefs";

const TYPE_LABEL: Record<string, string> = { incident: "Incident", change: "Change", request_item: "Request item", request_task: "Request task" };
const TILE_TYPE: Record<string, string> = { incidents: "incident", changes: "change", requests: "request_item" };
const SECTION_NAME: Record<string, string> = {
  attention: "Needs attention",
  kpis: "Last 30 days",
  open: "Open right now",
  trend: "Ticket volume",
  workload: "Open work by team",
  recent: "Recent activity",
};

const number = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 1 });

function Attention({ items }: { items: AttentionItem[] }) {
  const quiet = items.every((i) => i.count === 0);
  return (
    <section className="card" aria-labelledby="home-attention" data-tour="home-attention">
      <h2 id="home-attention">Needs attention</h2>
      {quiet && <p className="ok" style={{ marginTop: 6 }}>Nothing needs attention right now.</p>}
      <ul className="attention">
        {items.map((item) => {
          const body = (
            <>
              <span className="num count">{item.count.toLocaleString()}</span>
              <span>
                <b>{item.label}</b>
                <span className="muted small">{item.hint}</span>
              </span>
              {item.link && item.count > 0 && <span className="go" aria-hidden="true">View →</span>}
            </>
          );
          const cls = `attention-item level-${item.count === 0 ? "none" : item.level}`;
          return (
            <li key={item.id}>
              {item.link && item.count > 0
                ? <Link className={cls} to={`/tickets${query(item.link)}`}>{body}</Link>
                : <div className={cls}>{body}</div>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function KpiCard({ kpi, days }: { kpi: Kpi; days: number }) {
  const change = kpi.change_pct;
  // Whether a rise is good depends on the measure: more resolved is good, longer resolution time is not.
  const good = change === null || change === 0 ? null : (change > 0) === (kpi.better === "up");
  return (
    <div className="card kpi">
      <div className="label">{kpi.label}</div>
      <div className="big num">
        {kpi.value === null ? "–" : number(kpi.value)}
        <span className="unit">{kpi.unit}</span>
      </div>
      {change === null ? (
        <div className="sub">No earlier period to compare with.</div>
      ) : (
        <div className="sub">
          <span className={`delta ${good === null ? "" : good ? "is-good" : "is-bad"}`}>
            {change > 0 ? "▲" : change < 0 ? "▼" : "•"} {Math.abs(change)}%
            <span className="sr-only">{change > 0 ? " higher" : change < 0 ? " lower" : " no change"}{good === null ? "" : good ? ", an improvement" : ", worse"}</span>
          </span>{" "}
          vs. the {days} days before ({kpi.previous === null ? "–" : number(kpi.previous)})
        </div>
      )}
    </div>
  );
}

export default function Home() {
  const [data, setData] = useState<HomeSummary | null>(null);
  const [error, setError] = useState("");
  const { setPref } = usePrefs();

  useEffect(() => {
    api<HomeSummary>("/summary").then(setData).catch((e: Error) => setError(e.message));
  }, []);

  const r = useReorder(data?.sections ?? [], data?.order ?? [], (order) => {
    setPref("home_order", order).catch(() => setError("Your layout could not be saved. Try again."));
  });

  function section(id: string): ReactNode {
    if (!data) return null;
    switch (id) {
      case "attention":
        return <Attention items={data.attention} />;
      case "kpis":
        return (
          <section aria-labelledby="home-kpis" data-tour="home-kpis">
            <h2 id="home-kpis" className="section-title">Last {data.window_days} days <span className="muted small">compared with the {data.window_days} days before</span></h2>
            <div className="tiles kpis">{data.kpis.map((k) => <KpiCard key={k.id} kpi={k} days={data.window_days} />)}</div>
          </section>
        );
      case "open":
        return (
          <section aria-labelledby="home-open">
            <h2 id="home-open" className="section-title">Open right now</h2>
            <div className="tiles">
              {data.tiles.map((t) => (
                <Link key={t.id} to={`/tickets?type=${TILE_TYPE[t.id]}&open=yes`} className={`tile-link t-${t.id}`}>
                  <div className="card tile">
                    <div className="label">{t.label}</div>
                    <div className="big num">{t.open.toLocaleString()}</div>
                    <div className="sub">of {t.total.toLocaleString()} in total</div>
                    <div className="sub" style={{ marginTop: 6 }}>Open means: {t.open_means}</div>
                  </div>
                </Link>
              ))}
            </div>
          </section>
        );
      case "trend":
        return <ChartCard data={data.trend} />;
      case "workload":
        return <ChartCard data={data.workload} />;
      case "recent":
        return (
          <section className="card" aria-labelledby="home-recent">
            <h2 id="home-recent">Recent activity</h2>
            {data.recent.length === 0 ? <p className="empty">No tickets have been loaded yet.</p> : (
              <ul className="recent">
                {data.recent.map((e) => (
                  <li key={e.ticket_number}>
                    <div className="recent-top">
                      <Link to={`/tickets/${e.ticket_number}`}>{e.ticket_number}</Link>
                      <span className="badge">{TYPE_LABEL[e.ticket_type] ?? e.ticket_type}</span>
                      <Priority value={e.priority} />
                      <Status value={e.state} />
                      <span className="muted small">{e.event_type} · {when(e.event_at)}</span>
                    </div>
                    <div className="recent-desc">{e.short_description}</div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      default:
        return null;
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Home</h1>
          <p>
            What you need to know right now.
            {data?.as_of && <> Data as of <b>{when(data.as_of)}</b> (the newest activity in the loaded data).</>}
          </p>
        </div>
        {data && <ReorderControls r={r} what="a section by its top bar" />}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <p className="skeleton">Loading…</p>}
      {data && (
        <div className={r.editing ? "home-grid is-editing" : "home-grid"}>
          {r.order.map((id, i) => (
            <div key={id} className={`home-section s-${id}`} {...r.cardProps(id)}>
              {r.editing && <MoveBar name={SECTION_NAME[id] ?? id} first={i === 0} last={i === r.order.length - 1} onMove={(d) => r.move(id, d)} />}
              {section(id)}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
