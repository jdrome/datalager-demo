import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, type ChartData } from "../api";
import ChartCard from "../components/Chart";
import { MoveBar, ReorderControls, useReorder } from "../components/Reorder";
import { usePrefs } from "../prefs";

interface Response {
  charts: ChartData[];
  groups: string[];
  order: string[];
}

export default function Dashboards() {
  const [data, setData] = useState<Response | null>(null);
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const [find, setFind] = useState("");
  const { setPref } = usePrefs();

  useEffect(() => {
    api<Response>("/dashboards").then(setData).catch((e: Error) => setError(e.message));
  }, []);

  const ids = useMemo(() => (data?.charts ?? []).map((c) => c.id), [data]);
  const r = useReorder(ids, data?.order ?? [], (order) => {
    setPref("dashboard_order", order).catch(() => setError("Your layout could not be saved. Try again."));
  });

  const group = data?.groups.includes(params.get("group") ?? "") ? params.get("group")! : "";
  const byId = useMemo(() => new Map((data?.charts ?? []).map((c) => [c.id, c])), [data]);
  const words = find.trim().toLowerCase();
  const matches = (id: string) => {
    const c = byId.get(id);
    return !!c && (!group || c.group === group) && (!words || `${c.title} ${c.question ?? ""}`.toLowerCase().includes(words));
  };
  const visible = r.order.filter(matches);
  // With everything showing, the charts sit under a heading per ticket type so 35 charts read as four short lists.
  const sections = (group ? [group] : data?.groups ?? [])
    .map((g) => ({ name: g, ids: visible.filter((id) => byId.get(id)!.group === g) }))
    .filter((sec) => sec.ids.length > 0);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Dashboards</h1>
          <p>Explore the loaded ServiceNow data. Each chart says which question it answers.</p>
        </div>
        {data && <ReorderControls r={r} what="a chart by its top bar" />}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {!data && !error && <p className="skeleton">Loading…</p>}
      {data && (
        <>
          <div className="dash-bar">
            <div className="tabs" role="group" aria-label="Show charts about" data-tour="chart-groups">
              {["", ...data.groups].map((g) => (
                <button
                  key={g || "all"} type="button" aria-pressed={group === g}
                  onClick={() => setParams(g ? { group: g } : {}, { replace: true })}
                >
                  {g || "Everything"}
                  <span className="count">{g ? data.charts.filter((c) => c.group === g).length : data.charts.length}</span>
                </button>
              ))}
            </div>
            <label className="sr-only" htmlFor="chart-find">Find a chart</label>
            <input id="chart-find" type="search" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a chart, e.g. backlog" />
          </div>
          {words && (
            <p className="result-count" role="status" aria-live="polite">
              <b className="num">{visible.length}</b> {visible.length === 1 ? "chart matches" : "charts match"} “{find.trim()}”.{" "}
              <button type="button" className="link-btn" onClick={() => setFind("")}>Show all charts</button>
            </p>
          )}
          {visible.length === 0 && (
            <div className="empty-state">
              <p><b>No charts match.</b></p>
              <p className="muted">Try a different word, such as “priority”, “backlog” or “approval”.</p>
            </div>
          )}
          {sections.map((sec) => (
            <section key={sec.name} className="chart-section" aria-label={`${sec.name} charts`}>
              {!group && <h2 className="section-title">{sec.name} <span className="muted small">{sec.ids.length} {sec.ids.length === 1 ? "chart" : "charts"}</span></h2>}
              <div className={r.editing ? "charts is-editing" : "charts"}>
                {sec.ids.map((id, i) => {
                  const chart = byId.get(id)!;
                  return (
                    <ChartCard
                      key={id} data={chart} cardProps={r.cardProps(id)}
                      tools={r.editing ? <MoveBar name={chart.title} first={i === 0} last={i === sec.ids.length - 1} onMove={(d) => r.move(id, d, sec.ids)} /> : undefined}
                    />
                  );
                })}
              </div>
            </section>
          ))}
        </>
      )}
    </>
  );
}
