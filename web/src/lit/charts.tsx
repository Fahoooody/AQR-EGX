// Lit Instrument charts. Plain SVG and HTML, with no new dependency. Each mark encodes a defined quantity, values stay
// readable without hovering, and a missing value is a gap, never a zero. Keep lightweight-charts for price charts.
import { useMemo, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { UNAVAILABLE } from "../lib";
import { NotAvailable } from "./primitives";

export type MarkTone = "line" | "a" | "b" | "c";

export interface ChartSeries {
  name: string;
  /** One value per x label. `null` is missing and breaks the line. */
  values: (number | null)[];
  tone: MarkTone;
  dashed?: boolean;
}

const usable = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

/** The drawn pieces of one series: runs of two or more points, and isolated points that have no neighbour to join. */
export function seriesPaths(values: (number | null)[], x: (i: number) => number, y: (v: number) => number): { lines: string[]; dots: string[] } {
  const lines: string[] = [], dots: string[] = [];
  let run: number[] = [];
  const flush = () => {
    const first = run[0];
    if (first === undefined) return;
    const at = (i: number) => `${x(i).toFixed(2)} ${y(values[i] as number).toFixed(2)}`;
    if (run.length === 1) dots.push(`M ${at(first)} h 0`);
    else lines.push(`M ${run.map(at).join(" L ")}`);
    run = [];
  };
  values.forEach((v, i) => { if (usable(v)) run.push(i); else flush(); });
  flush();
  return { lines, dots };
}

const W = 1000;

/** A line chart on one axis, with a value slider. Pointer, touch and keyboard all drive the same always-visible readout;
 * the tooltip repeats it and is never the only route to a value. */
export function ScrubChart({ label, x, series, format, zeroBased, height = 180, missingReason }: {
  label: string; x: string[]; series: ChartSeries[]; format: (v: number) => string; zeroBased?: boolean; height?: number; missingReason: string;
}) {
  const n = x.length;
  const [cursor, setCursor] = useState<number | null>(null);
  const [tip, setTip] = useState(false);
  const scale = useMemo(() => {
    const all = series.flatMap((s) => s.values).filter(usable);
    if (!all.length) return null;
    const lo = zeroBased ? Math.min(0, ...all) : Math.min(...all), hi = zeroBased ? Math.max(0, ...all) : Math.max(...all);
    return { lo, hi, span: hi - lo || 1 };
  }, [series, zeroBased]);
  if (!scale || !n) return <NotAvailable reason={missingReason} />;

  const i = Math.min(cursor ?? n - 1, n - 1);
  const pad = 8, xAt = (k: number) => (n === 1 ? W / 2 : (k / (n - 1)) * W);
  const yAt = (v: number) => pad + ((scale.hi - v) / scale.span) * (height - 2 * pad);
  const pctAt = (k: number) => (xAt(k) / W) * 100;
  const shown = (s: ChartSeries, k: number) => { const v = s.values[k]; return usable(v) ? format(v) : UNAVAILABLE; };
  const when = x[i] ?? "";
  const valueText = `${when}: ${series.map((s) => `${s.name} ${shown(s, i)}`).join(", ")}`;
  const move = (k: number) => setCursor(Math.max(0, Math.min(n - 1, k)));
  const onPointer = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    if (r.width > 0) move(Math.round(((e.clientX - r.left) / r.width) * (n - 1)));
    setTip(true);
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const big = Math.max(5, Math.round(n / 12));
    const to: Record<string, number> = {
      ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1, PageDown: i - big, PageUp: i + big, Home: 0, End: n - 1,
    };
    const k = to[e.key];
    if (k !== undefined) { e.preventDefault(); move(k); setTip(true); }
    if (e.key === "Escape") setTip(false);
  };
  const flip = pctAt(i) > 60;
  return (
    <div>
      {series.length > 1 ? (
        <div className="l-legend">
          {series.map((s) => <span key={s.name} className={`l-k-${s.tone}`}><i className={s.dashed ? "l-line-dash" : undefined} />{s.name}</span>)}
        </div>
      ) : null}
      <div className="l-chart" style={{ height }}>
        <svg viewBox={`0 0 ${W} ${height}`} preserveAspectRatio="none" style={{ height }} aria-hidden="true">
          {series.map((s) => {
            const p = seriesPaths(s.values, xAt, yAt);
            return (
              <g key={s.name} className={`l-k-${s.tone}`}>
                {p.lines.map((d, k) => <path key={k} d={d} className={`l-line${s.dashed ? " l-line-dash" : ""}`} data-mark="line" />)}
                {p.dots.map((d, k) => <path key={k} d={d} className="l-dot" data-mark="dot" />)}
              </g>
            );
          })}
        </svg>
        <span className="l-cross" style={{ left: `${pctAt(i)}%` }} />
        {tip ? (
          <div className="l-tip" style={flip ? { right: `${100 - pctAt(i) + 1}%` } : { left: `${pctAt(i) + 1}%` }}>
            <dl><dt>Date</dt><dd>{when}</dd>{series.map((s) => [<dt key={`t${s.name}`}>{s.name}</dt>, <dd key={`d${s.name}`}>{shown(s, i)}</dd>])}</dl>
          </div>
        ) : null}
        <div className="l-slider" role="slider" tabIndex={0} aria-label={label} aria-orientation="horizontal" aria-valuemin={0}
          aria-valuemax={n - 1} aria-valuenow={i} aria-valuetext={valueText} onKeyDown={onKey} onPointerDown={onPointer}
          onPointerMove={onPointer} onPointerLeave={() => setTip(false)} onBlur={() => setTip(false)} />
      </div>
      <p className="l-readout"><b>{when}</b>{series.map((s) => <span key={s.name}> · {s.name} <b>{shown(s, i)}</b></span>)}</p>
    </div>
  );
}

export interface GaugeSegment { name: string; share: number; tone: MarkTone }

const TONE_COLOUR: Record<MarkTone, string> = { line: "var(--l-c-line)", a: "var(--l-c-a)", b: "var(--l-c-b)", c: "var(--l-c-c)" };

/** For a bounded quantity only: a probability (`value`, with an optional `requirement`) or a composition of shares
 * (`segments`). A value outside 0 to 1 is not drawn, because no tick position could represent it. */
export function TickGauge({ label, ticks = 50, value, requirement, segments, children }: {
  label: string; ticks?: number; value?: number | null; requirement?: number; segments?: GaugeSegment[]; children?: ReactNode;
}) {
  const R = 118, r0 = 94, cx = 130, cy = 130;
  const v = usable(value) && value >= 0 && value <= 1 ? value : null;
  const stops: { to: number; tone: MarkTone }[] = [];
  let sum = 0;
  for (const s of segments ?? []) { sum += s.share; stops.push({ to: sum, tone: s.tone }); }
  const lines = [];
  for (let k = 0; k <= ticks; k++) {
    const f = k / ticks, a = Math.PI * (1 - f), eps = 1e-9;
    const isReq = requirement !== undefined && Math.abs(f - requirement) < 0.5 / ticks;
    const stop = stops.find((q) => f <= q.to + eps);
    const on = v !== null && f <= v + eps;
    const R2 = isReq ? R + 9 : R;
    lines.push(
      <line key={k} x1={(cx + r0 * Math.cos(a)).toFixed(1)} y1={(cy - r0 * Math.sin(a)).toFixed(1)} x2={(cx + R2 * Math.cos(a)).toFixed(1)}
        y2={(cy - R2 * Math.sin(a)).toFixed(1)} className={`l-gauge-tick${on ? " l-gauge-on" : ""}${isReq ? " l-gauge-req" : ""}`}
        data-lit={on || stop ? "true" : undefined} style={stop ? { stroke: TONE_COLOUR[stop.tone] } : undefined} />,
    );
  }
  return (
    <div className="l-gauge" role="img" aria-label={label}>
      <svg viewBox="-4 0 268 142" aria-hidden="true">{lines}</svg>
      {children ? <div className="l-gauge-c">{children}</div> : null}
    </div>
  );
}

export interface PillItem {
  key: string;
  label: string;
  /** Bar height on a shared zero baseline. `null` is missing and draws no bar. */
  value: number | null;
  /** The printed value, already formatted. Ignored when `value` is missing. */
  text: string;
}

export function PillBars({ items, name, height = 132, selected, onSelect }: {
  items: PillItem[]; name: string; height?: number; selected?: string; onSelect?: (key: string) => void;
}) {
  const vals = items.map((t) => t.value).filter(usable);
  const hi = Math.max(0, ...vals), lo = Math.min(0, ...vals), span = hi - lo || 1;
  const y = (v: number) => ((hi - v) / span) * height;
  return (
    <div className="l-tubes" role="group" aria-label={name}>
      {items.map((t) => {
        const has = usable(t.value), text = has ? t.text : UNAVAILABLE;
        const sel = selected === t.key;
        const top = has ? y(Math.max(t.value as number, 0)) : 0, bottom = has ? y(Math.min(t.value as number, 0)) : 0;
        const body = (
          <>
            <span className="l-tube-v">{text}</span>
            <span className="l-plot" style={{ height }}>
              <span className="l-track" />
              <span className="l-zero" style={{ top: y(0) }} />
              {has ? <span className={`l-fill${sel ? " l-fill-sel" : ""}`} data-mark="fill" style={{ top, height: Math.max(2, bottom - top) }} /> : null}
            </span>
            <span>{t.label}</span>
          </>
        );
        const aria = `${t.label}: ${text}`;
        return onSelect
          ? <button key={t.key} type="button" className="l-tube" aria-pressed={sel} aria-label={aria} onClick={() => onSelect(t.key)}>{body}</button>
          : <div key={t.key} className="l-tube" role="img" aria-label={aria}>{body}</div>;
      })}
    </div>
  );
}
