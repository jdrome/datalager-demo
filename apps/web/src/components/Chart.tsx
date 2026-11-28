import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, type ChartData } from "../api";
import { periodLabel } from "../format";

const COLORS = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)"];

/** Shorten a label so it fits `px` of width (about 6.6px a letter at the chart font size). The full text stays in the tooltip. */
function fit(label: string, px: number): string {
  const max = Math.max(4, Math.floor(px / 6.6));
  return label.length > max ? label.slice(0, max - 1).trimEnd() + "…" : label;
}
/** Room for the row labels of a horizontal bar chart: as wide as the longest label, but never more than 42% of the chart. */
function labelWidth(labels: string[], width: number): number {
  return Math.min(190, Math.round(width * 0.42), Math.max(70, Math.max(0, ...labels.map((l) => l.length)) * 6.8 + 12));
}
const fmt = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 1 });

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(480);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.floor(e.contentRect.width))));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

/** Round a maximum up to a tidy axis end and pick a step. */
function niceScale(max: number): { top: number; ticks: number[] } {
  if (max <= 0) return { top: 1, ticks: [0, 1] };
  const rough = max / 4;
  const mag = Math.pow(10, Math.floor(Math.log10(rough)));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= rough) ?? mag * 10;
  const top = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = 0; v <= top + step / 2; v += step) ticks.push(v);
  return { top, ticks };
}

function Legend({ names }: { names: string[] }) {
  return (
    <div className="legend">
      {names.map((n, i) => (
        <span key={n}>
          <i className="sw" style={{ background: COLORS[i % COLORS.length] }} />
          {periodLabel(n)}
        </span>
      ))}
    </div>
  );
}

/* ---------- horizontal bars: one series, labels on the bars ---------- */
function Bars({ data, tall }: { data: ChartData; tall: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const values = data.series[0]?.values ?? [];
  const labelW = labelWidth(data.labels, width);
  const rowH = tall ? 46 : 34;
  const h = Math.max(1, data.labels.length) * rowH;
  const max = Math.max(1, ...values);
  const barMax = Math.max(20, width - labelW - 56);
  return (
    <div ref={ref} className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={data.title}>
        {data.labels.map((l, i) => {
          const w = (values[i] / max) * barMax;
          const y = i * rowH;
          return (
            <g key={l}>
              <title>{`${l}: ${fmt(values[i])} ${data.unit}`}</title>
              <text x={labelW - 10} y={y + rowH / 2 + 4} textAnchor="end">{fit(l, labelW - 12)}</text>
              <rect x={labelW} y={y + 5} width={Math.max(w, values[i] > 0 ? 2 : 0)} height={rowH - 12} rx={4} fill={COLORS[0]} />
              <text className="val" x={labelW + w + 8} y={y + rowH / 2 + 4}>{fmt(values[i])}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ---------- horizontal stacked bars: one row per label, one coloured segment per series ---------- */
function StackedBars({ data, tall }: { data: ChartData; tall: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const labelW = labelWidth(data.labels, width);
  const rowH = tall ? 46 : 34;
  const h = Math.max(1, data.labels.length) * rowH;
  const totals = data.labels.map((_, i) => data.series.reduce((sum, s) => sum + (s.values[i] ?? 0), 0));
  const max = Math.max(1, ...totals);
  const barMax = Math.max(20, width - labelW - 56);
  return (
    <div ref={ref} className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={data.title}>
        {data.labels.map((l, i) => {
          const y = i * rowH;
          let x = labelW;
          return (
            <g key={l}>
              <text x={labelW - 10} y={y + rowH / 2 + 4} textAnchor="end">
                <title>{l}</title>
                {fit(l, labelW - 12)}
              </text>
              {data.series.map((s, si) => {
                const v = s.values[i] ?? 0;
                const w = (v / max) * barMax;
                const rect = v > 0 ? (
                  <rect key={s.name} x={x} y={y + 5} width={Math.max(w, 1)} height={rowH - 12} fill={COLORS[si % COLORS.length]} stroke="var(--surface)" strokeWidth={1}>
                    <title>{`${l}, ${s.name}: ${fmt(v)} (${Math.round((v / (totals[i] || 1)) * 100)}%)`}</title>
                  </rect>
                ) : null;
                x += w;
                return rect;
              })}
              <text className="val" x={x + 8} y={y + rowH / 2 + 4}>{fmt(totals[i])}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ---------- scatter: one dot per point, with a best-fit line when the relationship is real ---------- */
function Scatter({ data, tall }: { data: ChartData; tall: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const points = data.points ?? [];
  const m = { l: 52, r: 18, t: 12, b: 44 };
  const h = tall ? 440 : 270;
  const xs = niceScale(Math.max(0, ...points.map((p) => p.x)));
  const ys = niceScale(Math.max(0, ...points.map((p) => p.y)));
  const x = (v: number) => m.l + (v / xs.top) * (width - m.l - m.r);
  const y = (v: number) => m.t + (1 - v / ys.top) * (h - m.t - m.b);
  const line = data.fit?.significant ? data.fit : null;
  const clampY = (v: number) => Math.min(ys.top, Math.max(0, v));
  const p = hover === null ? null : points[hover];
  return (
    <div ref={ref} className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={data.title} onMouseLeave={() => setHover(null)}>
        {ys.ticks.map((t) => (
          <g key={`y${t}`}>
            <line x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={m.l - 8} y={y(t) + 4} textAnchor="end">{fmt(t)}</text>
          </g>
        ))}
        {xs.ticks.map((t) => (
          <g key={`x${t}`}>
            <line x1={x(t)} x2={x(t)} y1={y(0)} y2={y(0) + 4} stroke="var(--grid)" />
            <text x={x(t)} y={h - m.b + 18} textAnchor="middle">{fmt(t)}</text>
          </g>
        ))}
        <text x={(m.l + width - m.r) / 2} y={h - 6} textAnchor="middle">{data.x_label}</text>
        <text transform={`translate(13 ${(m.t + h - m.b) / 2}) rotate(-90)`} textAnchor="middle">{data.y_label}</text>
        {line && (
          <line
            x1={x(0)} y1={y(clampY(line.intercept))} x2={x(xs.top)} y2={y(clampY(line.intercept + line.slope * xs.top))}
            stroke="var(--s2)" strokeWidth={2} strokeDasharray="6 4"
          />
        )}
        {points.map((pt, i) => (
          <circle
            key={pt.label} cx={x(pt.x)} cy={y(pt.y)} r={hover === i ? 6 : 4} fill="var(--s1)" fillOpacity={hover === null || hover === i ? 0.75 : 0.3}
            stroke="var(--surface)" strokeWidth={1} onMouseEnter={() => setHover(i)}
          >
            <title>{`${periodLabel(pt.label, true)}: ${fmt(pt.x)} / ${fmt(pt.y)}`}</title>
          </circle>
        ))}
      </svg>
      {p && (
        <div className="tip" style={{ left: `${Math.min(Math.max((x(p.x) / width) * 100, 18), 82)}%`, top: (y(p.y) / h) * 100 + "%" }}>
          <b>{periodLabel(p.label, true)}</b>
          <div>{data.x_label}: {fmt(p.x)}</div>
          <div>{data.y_label}: {fmt(p.y)}</div>
        </div>
      )}
    </div>
  );
}

/* ---------- lines ---------- */
function Lines({ data, tall }: { data: ChartData; tall: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const gid = useId().replace(/:/g, "");
  const m = { l: 44, r: 26, t: 12, b: 30 };
  const h = tall ? 420 : 250;
  const n = data.labels.length;
  const short = data.labels.map((l) => periodLabel(l));
  const max = Math.max(0, ...data.series.flatMap((s) => s.values));
  const { top, ticks } = niceScale(max);
  const plotW = width - m.l - m.r;
  const x = (i: number) => m.l + (n <= 1 ? plotW / 2 : (i / (n - 1)) * plotW);
  const y = (v: number) => m.t + (1 - v / top) * (h - m.t - m.b);
  // Show as many x labels as fit without touching, always including the newest one.
  const slot = Math.max(...short.map((l) => l.length), 1) * 6.6 + 18;
  const every = Math.ceil(n / Math.max(2, Math.floor(plotW / slot)));
  const showLabel = (i: number) => (n - 1 - i) % every === 0;
  const dots = n <= (tall ? 30 : 16);
  const base = y(0);

  function move(e: React.MouseEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - box.left) / box.width) * width;
    let best = 0;
    for (let i = 1; i < n; i++) if (Math.abs(x(i) - px) < Math.abs(x(best) - px)) best = i;
    setHover(best);
  }

  return (
    <div ref={ref} className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={data.title} onMouseMove={move} onMouseLeave={() => setHover(null)}>
        <defs>
          {data.series.map((_, si) => (
            <linearGradient key={si} id={`${gid}-${si}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={COLORS[si % COLORS.length]} stopOpacity={0.22} />
              <stop offset="100%" stopColor={COLORS[si % COLORS.length]} stopOpacity={0} />
            </linearGradient>
          ))}
        </defs>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={m.l - 8} y={y(t) + 4} textAnchor="end">{fmt(t)}</text>
          </g>
        ))}
        {data.labels.map((l, i) =>
          showLabel(i) ? (
            <g key={l}>
              <line x1={x(i)} x2={x(i)} y1={base} y2={base + 4} stroke="var(--grid)" />
              <text x={x(i)} y={h - 9} textAnchor="middle">{short[i]}</text>
            </g>
          ) : null,
        )}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={base} stroke="var(--muted)" strokeDasharray="3 3" />}
        {data.series.map((s, si) => {
          const color = COLORS[si % COLORS.length];
          const pts = s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
          return (
            <g key={s.name}>
              {n > 1 && data.series.length === 1 && (
                <polygon points={`${x(0)},${base} ${pts} ${x(n - 1)},${base}`} fill={`url(#${gid}-${si})`} />
              )}
              <polyline fill="none" stroke={color} strokeWidth={tall ? 2.5 : 2} strokeLinejoin="round" strokeLinecap="round" points={pts} />
              {(n === 1 || dots) &&
                s.values.map((v, i) => <circle key={i} cx={x(i)} cy={y(v)} r={n === 1 ? 4 : 3} fill={color} />)}
              {hover !== null && (
                <circle cx={x(hover)} cy={y(s.values[hover])} r={5} fill={color} stroke="var(--surface)" strokeWidth={2} />
              )}
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div
          className="tip"
          style={{
            left: `${Math.min(Math.max((x(hover) / width) * 100, 12), 88)}%`,
            top: m.t + 4,
          }}
        >
          <b>{periodLabel(data.labels[hover], true)}</b>
          {data.series.map((s) => (
            <div key={s.name}>{data.series.length > 1 ? `${s.name}: ` : ""}{fmt(s.values[hover])} {data.unit}</div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ---------- grouped columns ---------- */
function GroupedBars({ data, tall }: { data: ChartData; tall: boolean }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const m = { l: 44, r: 14, t: 18, b: 30 };
  const h = tall ? 420 : 260;
  const max = Math.max(0, ...data.series.flatMap((s) => s.values));
  const { top, ticks } = niceScale(max);
  const y = (v: number) => m.t + (1 - v / top) * (h - m.t - m.b);
  const groupW = (width - m.l - m.r) / Math.max(1, data.labels.length);
  const k = data.series.length;
  const barW = Math.min(tall ? 72 : 48, (groupW * 0.7) / k);
  const gap = 2;
  return (
    <div ref={ref} className="chart-wrap">
      <svg viewBox={`0 0 ${width} ${h}`} role="img" aria-label={data.title}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} stroke="var(--grid)" />
            <text x={m.l - 8} y={y(t) + 4} textAnchor="end">{fmt(t)}</text>
          </g>
        ))}
        {data.labels.map((l, gi) => {
          const cx = m.l + groupW * gi + groupW / 2;
          const start = cx - (k * barW + (k - 1) * gap) / 2;
          return (
            <g key={l}>
              <text x={cx} y={h - 8} textAnchor="middle">{fit(l, groupW - 4)}</text>
              {data.series.map((s, si) => {
                const v = s.values[gi];
                const bx = start + si * (barW + gap);
                return (
                  <g key={s.name}>
                    <title>{`${l}, ${periodLabel(s.name, true)}: ${fmt(v)} ${data.unit}`}</title>
                    <rect x={bx} y={y(v)} width={barW} height={Math.max(0, y(0) - y(v))} rx={3} fill={COLORS[si % COLORS.length]} />
                    <text className="val" x={bx + barW / 2} y={y(v) - 5} textAnchor="middle">{fmt(v)}</text>
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

/* ---------- donut ---------- */
function Donut({ data, tall }: { data: ChartData; tall: boolean }) {
  const [hover, setHover] = useState<number | null>(null);
  const values = data.series[0]?.values ?? [];
  const total = values.reduce((a, b) => a + b, 0) || 1;
  const R = 80, r = 50, c = 100;
  let angle = -Math.PI / 2;
  const arcs = values.map((v, i) => {
    const a0 = angle;
    const a1 = angle + (v / total) * Math.PI * 2;
    angle = a1;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const p = (rad: number, a: number) => `${c + rad * Math.cos(a)},${c + rad * Math.sin(a)}`;
    const full = v / total > 0.9999;
    const d = full
      ? `M ${c},${c - R} A ${R},${R} 0 1 1 ${c - 0.01},${c - R} L ${c - 0.01},${c - r} A ${r},${r} 0 1 0 ${c},${c - r} Z`
      : `M ${p(R, a0)} A ${R},${R} 0 ${large} 1 ${p(R, a1)} L ${p(r, a1)} A ${r},${r} 0 ${large} 0 ${p(r, a0)} Z`;
    return { d, i };
  });
  return (
    <div className="chart-wrap" style={{ display: "flex", gap: 24, alignItems: "center", flexWrap: "wrap" }}>
      <svg viewBox="0 0 200 200" style={{ width: tall ? 300 : 180, flex: "0 0 auto" }} role="img" aria-label={data.title}>
        {arcs.map(({ d, i }) => (
          <path
            key={i}
            d={d}
            fill={COLORS[i % COLORS.length]}
            stroke="var(--surface)"
            strokeWidth={2}
            opacity={hover === null || hover === i ? 1 : 0.45}
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
          >
            <title>{`${data.labels[i]}: ${fmt(values[i])} (${Math.round((values[i] / total) * 100)}%)`}</title>
          </path>
        ))}
        <text x={c} y={c - 2} textAnchor="middle" className="val" style={{ fontSize: 22 }}>{fmt(total)}</text>
        <text x={c} y={c + 16} textAnchor="middle">{data.unit}</text>
      </svg>
      <table style={{ width: "auto", minWidth: 180, border: 0 }}>
        <tbody>
          {data.labels.map((l, i) => (
            <tr key={l}>
              <td style={{ border: 0, padding: "4px 12px 4px 0" }}>
                <i className="sw" style={{ background: COLORS[i % COLORS.length], marginRight: 8 }} />
                {l}
              </td>
              <td className="num right" style={{ border: 0, padding: "4px 12px" }}>{fmt(values[i])}</td>
              <td className="num right muted" style={{ border: 0, padding: "4px 0" }}>{Math.round((values[i] / total) * 100)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DataTable({ data }: { data: ChartData }) {
  if (data.chart === "scatter") {
    return (
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>Week</th><th className="right">{data.x_label}</th><th className="right">{data.y_label}</th></tr>
          </thead>
          <tbody>
            {(data.points ?? []).map((p) => (
              <tr key={p.label}>
                <td>{periodLabel(p.label, true)}</td>
                <td className="num right">{fmt(p.x)}</td>
                <td className="num right">{fmt(p.y)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th />
            {data.series.map((s) => (
              <th key={s.name} className="right">{periodLabel(s.name)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.labels.map((l, i) => (
            <tr key={l}>
              <td>{periodLabel(l, true)}</td>
              {data.series.map((s) => (
                <td key={s.name} className="num right">{fmt(s.values[i])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type Gran = "week" | "month";

/** The Week / Month switch. Plain buttons with aria-pressed, so it works with keyboard and screen readers. */
function GranularityToggle({ value, onChange, busy }: { value: Gran; onChange: (g: Gran) => void; busy: boolean }) {
  return (
    <div className="seg" role="group" aria-label="Group by">
      {(["week", "month"] as const).map((g) => (
        <button key={g} type="button" aria-pressed={value === g} disabled={busy && value !== g} onClick={() => value !== g && onChange(g)}>
          {g === "week" ? "Weekly" : "Monthly"}
        </button>
      ))}
    </div>
  );
}

function ChartBody({ data, tall }: { data: ChartData; tall: boolean }) {
  const multi = data.series.length > 1 && data.chart !== "pie";
  return (
    <>
      {data.chart === "bar" && <Bars data={data} tall={tall} />}
      {data.chart === "stacked_bar" && <StackedBars data={data} tall={tall} />}
      {data.chart === "scatter" && <Scatter data={data} tall={tall} />}
      {data.chart === "line" && <Lines data={data} tall={tall} />}
      {data.chart === "grouped_bar" && <GroupedBars data={data} tall={tall} />}
      {data.chart === "pie" && <Donut data={data} tall={tall} />}
      {multi && <Legend names={data.series.map((s) => s.name)} />}
    </>
  );
}

/** A centred window over the page. Esc, the Close button or a click outside closes it; Tab stays inside. */
function Modal({ labelId, onClose, children }: { labelId: string; onClose: () => void; children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    ref.current?.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    return () => {
      document.body.style.overflow = overflow;
      opener?.focus?.();
    };
  }, []);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab" || !ref.current) return;
    const items = Array.from(ref.current.querySelectorAll<HTMLElement>("button:not(:disabled), [href], input, select, [tabindex]:not([tabindex='-1'])"));
    if (items.length === 0) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  return createPortal(
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} className="modal card" role="dialog" aria-modal="true" aria-labelledby={labelId} onKeyDown={onKeyDown}>
        {children}
      </div>
    </div>,
    document.body,
  );
}

/** Each group of charts has its own accent colour (a chip on the card), so a mixed page is easy to scan. */
export const GROUP_CLASS: Record<string, string> = {
  Incidents: "g-incidents",
  Changes: "g-changes",
  Requests: "g-requests",
  "All tickets": "g-all",
};

export default function ChartCard({ data: initial, tools, cardProps }: {
  data: ChartData;
  /** Extra controls shown above the chart (the Move buttons while customising the layout). */
  tools?: React.ReactNode;
  /** Extra attributes for the card element (drag and drop while customising). */
  cardProps?: React.HTMLAttributes<HTMLElement>;
}) {
  const [data, setData] = useState(initial);
  const [table, setTable] = useState(false);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const titleId = useId();
  const expandId = useId();

  // The page re-sent this chart (a reload): take the new one.
  useEffect(() => setData(initial), [initial]);

  async function setGranularity(g: Gran) {
    const ticket = ++latest.current;
    setBusy(true);
    setError("");
    try {
      const next = await api<ChartData>(`/dashboards/widgets/${data.id}?granularity=${g}`);
      if (ticket === latest.current) setData(next);
    } catch (e) {
      if (ticket === latest.current) setError((e as Error).message);
    } finally {
      if (ticket === latest.current) setBusy(false);
    }
  }

  const empty = data.chart === "scatter"
    ? (data.points ?? []).length === 0
    : data.labels.length === 0 || data.series.every((s) => s.values.every((v) => !v));

  function panel(expanded: boolean) {
    const id = expanded ? expandId : titleId;
    return (
      <>
        <div className="chart-head">
          <div className="chart-top">
            {data.group ? <span className={`chip-group ${GROUP_CLASS[data.group] ?? ""}`}>{data.group}</span> : <span />}
            <div className="chart-actions">
            {data.granularity && <GranularityToggle value={data.granularity} onChange={setGranularity} busy={busy} />}
            {!empty && (
              <button type="button" onClick={() => setTable(!table)} aria-pressed={table}>
                {table ? "Show chart" : "Show table"}
              </button>
            )}
            {expanded ? (
              <button type="button" data-autofocus onClick={() => setOpen(false)}>Close</button>
            ) : (
              <button type="button" className="icon-btn" onClick={() => setOpen(true)} aria-label={`Expand ${data.title}`} title="Expand">
                <svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d="M8.5 1.5h4v4M5.5 12.5h-4v-4M12.5 1.5 8 6M1.5 12.5 6 8" />
                </svg>
              </button>
            )}
            </div>
          </div>
          <h2 id={id}>{data.title}</h2>
          {data.question && <p className="chart-q">{data.question}</p>}
          {data.unit && <p className="muted small">Shown in: {data.unit}</p>}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <div className={busy ? "chart-body is-busy" : "chart-body"} aria-busy={busy}>
          {empty ? <p className="empty">No data to show yet.</p> : table ? <DataTable data={data} /> : <ChartBody data={data} tall={expanded} />}
        </div>
        {data.note && !empty && <p className="note">{data.note}</p>}
      </>
    );
  }

  return (
    <>
      <section className="card chart-card" aria-labelledby={titleId} data-chart={data.id} {...cardProps}>
        {tools}
        {panel(false)}
      </section>
      {open && (
        <Modal labelId={expandId} onClose={() => setOpen(false)}>
          {panel(true)}
        </Modal>
      )}
    </>
  );
}
