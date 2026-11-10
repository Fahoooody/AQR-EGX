import { useId, useState } from "react";
import { day, money } from "../lib";
import { ScrollRegion } from "../scrollRegion";

export interface SimplePoint { date: string; value: number }

/** Linear segments preserve the actual stored observations, including irregular date gaps. */
export function SimpleChart({ points, label, currency = "EGP", compact = false }: {
  points: SimplePoint[]; label: string; currency?: string; compact?: boolean;
}) {
  const id = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  // Store the date, so changing the history range cannot silently move the selected observation.
  const [selected, setSelected] = useState<string | null>(null);
  if (!points.length) return <div className={`simple-chart-empty ${compact ? "compact" : ""}`}><span>No recorded history yet</span></div>;
  const width = 520, height = compact ? 115 : 205, pad = 8;
  const min = Math.min(...points.map((p) => p.value)), max = Math.max(...points.map((p) => p.value));
  const times = points.map((p) => Date.parse(p.date));
  const start = times[0]!, end = times[times.length - 1]!;
  const coordinates = points.map((p, i) => ({
    x: end === start ? width / 2 : pad + ((times[i]! - start) / (end - start)) * (width - pad * 2),
    y: max === min ? height / 2 : 24 + (1 - (p.value - min) / (max - min)) * (height - 56),
  }));
  const path = coordinates.map((p, i) => `${i ? "L" : "M"}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(" ");
  const selectedIndex = points.findIndex((p) => p.date === selected);
  const active = hover !== null && hover < points.length ? hover : selectedIndex >= 0 ? selectedIndex : points.length - 1;
  const point = points[active]!, at = coordinates[active]!;
  const choose = (index: number) => { setHover(null); setSelected(points[index]!.date); };
  return <figure className={`simple-chart ${compact ? "compact" : ""}`}>
    <figcaption className="simple-chart-caption">{day(point.date)} <strong>{money(point.value, currency)}</strong></figcaption>
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={`${label}: ${points.length} recorded values, ${day(points[0]!.date)} to ${day(points[points.length - 1]!.date)}. First ${money(points[0]!.value, currency)}, last ${money(points[points.length - 1]!.value, currency)}.`}
      onPointerLeave={() => setHover(null)} onPointerMove={(e) => {
        const rect = e.currentTarget.getBoundingClientRect();
        const x = ((e.clientX - rect.left) / rect.width) * width;
        let closest = 0;
        coordinates.forEach((p, i) => { if (Math.abs(p.x - x) < Math.abs(coordinates[closest]!.x - x)) closest = i; });
        setHover(closest);
      }}>
      <defs>
        <linearGradient id={`${id}-line`}><stop stopColor="var(--chart-start, #f26398)" /><stop offset="1" stopColor="var(--chart-end, #bd66ff)" /></linearGradient>
        <linearGradient id={`${id}-fill`} x1="0" y1="0" x2="0" y2="1"><stop stopColor="var(--chart-end, #bd66ff)" stopOpacity=".42" /><stop offset="1" stopColor="var(--chart-start, #f26398)" stopOpacity="0" /></linearGradient>
      </defs>
      {[.25, .6, .95].map((n) => <path key={n} d={`M0 ${height * n} H${width}`} className="simple-chart-grid" />)}
      {points.length > 1 ? <><path d={`${path} L${coordinates[coordinates.length - 1]!.x},${height} L${coordinates[0]!.x},${height} Z`} fill={`url(#${id}-fill)`} /><path d={path} fill="none" stroke={`url(#${id}-line)`} strokeWidth="2.3" vectorEffect="non-scaling-stroke" /></> : null}
      {!compact ? <path d={`M${at.x},${at.y} V${height}`} stroke="var(--text-3)" strokeDasharray="4 5" /> : null}
      <circle cx={at.x} cy={at.y} r={compact ? 5 : 6} fill={`url(#${id}-line)`} stroke="var(--text)" strokeWidth="1.5" />
    </svg>
    {!compact && points.length > 1 ? <><p className="tiny simple-chart-hint">Drag or use arrow keys to browse history</p><div className="simple-chart-scrubber">
      <button type="button" className="btn small" aria-label="Previous recorded value" disabled={active === 0} onClick={() => choose(active - 1)}>‹</button>
      <label><span className="sr-only">Browse recorded portfolio values</span><input type="range" min={0} max={points.length - 1} step={1} value={active}
        aria-valuetext={`${day(point.date)}, ${money(point.value, currency)}`} onChange={(e) => choose(Number(e.target.value))} /></label>
      <button type="button" className="btn small" aria-label="Next recorded value" disabled={active === points.length - 1} onClick={() => choose(active + 1)}>›</button>
    </div></> : null}
    {!compact ? <div className="simple-chart-dates"><span>{day(points[0]!.date)}</span><span>Recorded portfolio value</span><span>{day(points[points.length - 1]!.date)}</span></div> : null}
    {!compact ? <details className="simple-chart-values"><summary>View recorded values</summary><ScrollRegion className="table-wrap" label="Recorded values"><table><thead><tr><th scope="col">Date</th><th scope="col" className="num">Value ({currency})</th></tr></thead><tbody>{points.map((p) => <tr key={p.date}><td>{day(p.date)}</td><td className="num">{money(p.value, currency)}</td></tr>)}</tbody></table></ScrollRegion></details> : null}
  </figure>;
}
