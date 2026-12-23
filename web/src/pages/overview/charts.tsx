// Finance Bento presentation pieces for the Overview (T-052). Plain SVG drawn by React: every label is React text, and
// nothing here computes a financial figure. Callers pass stored values; missing stays missing.
import { useId, useState } from "react";
import { day, money } from "../../lib";

const MINUS = "−";

/** Compact label for chart markers, for example "1.25M" or "985K". The full value is always shown elsewhere. */
export function compact(v: number): string {
  const a = Math.abs(v), s = v < 0 ? MINUS : "";
  if (a >= 1e6) return `${s}${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`;
  if (a >= 1e3) return `${s}${(a / 1e3).toFixed(a >= 1e4 ? 0 : 1)}K`;
  return `${s}${a.toFixed(0)}`;
}

/** "7 Oct" from an ISO session. */
export function shortDay(iso: string): string {
  const d = day(iso);
  return d.split(" ").slice(0, 2).join(" ");
}

/* ---------------- dot-matrix figure ---------------- */

const GLYPH: Record<string, string[]> = {
  "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"], "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
  "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"], "3": ["11111", "00010", "00100", "00010", "00001", "10001", "01110"],
  "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"], "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
  "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"], "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
  "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"], "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
  ",": ["00", "00", "00", "00", "01", "01", "10"], ".": ["0", "0", "0", "0", "0", "0", "1"], [MINUS]: ["000", "000", "000", "111", "000", "000", "000"],
  " ": ["00", "00", "00", "00", "00", "00", "00"],
};

/** A figure drawn as a dot matrix, as in the reference. Decorative: the caller supplies the text for assistive tech. */
export function DotFigure({ text, pitch = 7 }: { text: string; pitch?: number }) {
  const on: [number, number][] = [];
  let x = 0;
  for (const ch of text) {
    const g = GLYPH[ch] ?? GLYPH[" "]!;
    const w = g[0]!.length;
    g.forEach((row, r) => { for (let k = 0; k < w; k++) if (row[k] === "1") on.push([x + k, r]); });
    x += w + 1;
  }
  const cols = Math.max(1, x - 1), lit = new Set(on.map(([c, r]) => `${c},${r}`)), dots = [];
  for (let c = 0; c < cols; c++) for (let r = 0; r < 7; r++) {
    const v = lit.has(`${c},${r}`);
    dots.push(<circle key={`${c},${r}`} cx={c * pitch + pitch / 2} cy={r * pitch + pitch / 2} r={pitch * (v ? 0.36 : 0.2)} className={v ? "ob-dot on" : "ob-dot"} />);
  }
  return <svg className="ob-dots" width={cols * pitch} height={7 * pitch} viewBox={`0 0 ${cols * pitch} ${7 * pitch}`} aria-hidden="true">{dots}</svg>;
}

/* ---------------- monotone path (no overshoot past stored values) ---------------- */

export function monotonePath(P: [number, number][], move = true): string {
  const n = P.length;
  if (!n) return "";
  let d = `${move ? "M" : "L"}${P[0]![0].toFixed(2)},${P[0]![1].toFixed(2)}`;
  if (n === 1) return d;
  const dx: number[] = [], m: number[] = [];
  for (let i = 0; i < n - 1; i++) { dx.push(P[i + 1]![0] - P[i]![0]); m.push(dx[i]! === 0 ? 0 : (P[i + 1]![1] - P[i]![1]) / dx[i]!); }
  const t: number[] = [m[0]!];
  for (let i = 1; i < n - 1; i++) t.push(m[i - 1]! * m[i]! <= 0 ? 0 : (m[i - 1]! + m[i]!) / 2);
  t.push(m[n - 2]!);
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) { t[i] = 0; t[i + 1] = 0; continue; }
    const a = t[i]! / m[i]!, b = t[i + 1]! / m[i]!, h = a * a + b * b;
    if (h > 9) { const s = 3 / Math.sqrt(h); t[i] = s * a * m[i]!; t[i + 1] = s * b * m[i]!; }
  }
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = P[i]!, [x1, y1] = P[i + 1]!, h = dx[i]! / 3;
    d += ` C${(x0 + h).toFixed(2)},${(y0 + t[i]! * h).toFixed(2)} ${(x1 - h).toFixed(2)},${(y1 - t[i + 1]! * h).toFixed(2)} ${x1.toFixed(2)},${y1.toFixed(2)}`;
  }
  return d;
}

/* ---------------- hero: recorded value as a stream band ---------------- */

export interface ValuePoint { date: string; value: number }

/**
 * The reference's stream, drawn from one stored series. Band thickness follows the recorded value above a floor below
 * the lowest value, as in the reference, so the markers carry the actual figures. X follows the real session dates.
 */
export function StreamChart({ points, label, currency = "EGP" }: { points: ValuePoint[]; label: string; currency?: string }) {
  const id = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  if (!points.length) return <div className="ob-empty-chart"><span>No recorded history yet</span><span className="ob-muted">The chart starts with the first daily report that records a portfolio value.</span></div>;
  const W = 1000, H = 230, top = 30, bot = 30, mid = top + (H - top - bot) / 2, half = (H - top - bot) / 2;
  const vals = points.map((p) => p.value), mx = Math.max(...vals), mn = Math.min(...vals);
  const floor = mn - (mx - mn) * 0.9;
  const thick = (v: number) => (mx === floor ? half * 0.45 : half * (0.16 + 0.5 * (v - floor) / (mx - floor)));
  const times = points.map((p) => Date.parse(p.date)), t0 = times[0]!, t1 = times[times.length - 1]!;
  // Every point, the last included, sits inside the drawing at its true date position.
  const X = (i: number) => (t1 === t0 ? W / 2 : 24 + ((times[i]! - t0) / (t1 - t0)) * (W - 48));
  const upper: [number, number][] = points.map((p, i) => [X(i), mid - thick(p.value)]);
  const lower: [number, number][] = points.map((p, i) => [X(i), mid + thick(p.value)]);
  const band = points.length > 1 ? `${monotonePath(upper)} ${monotonePath([...lower].reverse(), false)} Z` : "";
  const n = points.length;
  const marks = [...new Set([Math.round((n - 1) * 0.18), Math.round((n - 1) * 0.55), n - 1])];
  const selectedIndex = points.findIndex((p) => p.date === selected);
  const active = hover !== null && hover < n ? hover : selectedIndex >= 0 ? selectedIndex : n - 1;
  const point = points[active]!;
  const choose = (i: number) => { setHover(null); setSelected(points[i]!.date); };
  return <figure className="ob-stream">
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img"
      aria-label={`${label}: ${n} recorded values, ${day(points[0]!.date)} to ${day(points[n - 1]!.date)}. First ${money(points[0]!.value, currency)}, last ${money(points[n - 1]!.value, currency)}.`}
      onPointerLeave={() => setHover(null)}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W;
        let c = 0;
        points.forEach((_, i) => { if (Math.abs(X(i) - x) < Math.abs(X(c) - x)) c = i; });
        setHover(c);
      }}>
      <defs>
        <linearGradient id={`${id}-f`} x1="0" x2="1"><stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset=".22" stopColor="#fff" stopOpacity="1" /></linearGradient>
        <mask id={`${id}-m`}><rect width={W} height={H} fill={`url(#${id}-f)`} /></mask>
        {/* bands fixed around the centre line, kept from the reference's layered look but in white only (T-054): the
            Allocation legend beside this chart gives lavender and peach meanings, so hues here would read as a breakdown */}
        <linearGradient id={`${id}-b`} gradientUnits="userSpaceOnUse" x1="0" x2="0" y1={mid - half} y2={mid + half}><stop offset=".2" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".32" /><stop offset=".33" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".32" /><stop offset=".335" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".6" /><stop offset=".43" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".6" /><stop offset=".435" stopColor="var(--ob-stream-ink, #fff)" /><stop offset=".565" stopColor="var(--ob-stream-ink, #fff)" /><stop offset=".57" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".6" /><stop offset=".665" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".6" /><stop offset=".67" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".32" /><stop offset=".8" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".32" /></linearGradient>
      </defs>
      {band ? <path d={band} fill={`url(#${id}-b)`} mask={`url(#${id}-m)`} /> : <circle cx={W / 2} cy={mid} r={10} fill="var(--ob-stream-ink, #fff)" />}
      {marks.map((i) => <line key={i} className="ob-mark-line" x1={X(i)} x2={X(i)} y1={top - 4} y2={H - bot + 4} />)}
      {n > 1 ? <line x1={X(active)} x2={X(active)} y1={top} y2={H - bot} className="ob-cursor" /> : null}
    </svg>
    {/* marker labels are HTML over the drawing, so the stretched drawing never distorts their text */}
    <div className="ob-marks" aria-hidden="true">{marks.map((i) => {
      // centred on its point, except near an edge, where the label is anchored to that edge so it never overhangs
      const f = X(i) / W;
      const style = f > 0.88 ? { right: 8, alignItems: "flex-end", transform: "none" } : f < 0.12 ? { left: 8, alignItems: "flex-start", transform: "none" } : { left: `${f * 100}%` };
      return <span key={i} style={style}><b className="ob-mark-v">{compact(points[i]!.value)}</b><b className="ob-mark-d">{shortDay(points[i]!.date)}</b></span>;
    })}</div>
    <figcaption className="ob-stream-foot">
      <span className="ob-stream-caption">{day(point.date)} <strong>{money(point.value, currency)}</strong></span>
      {n > 1 ? <span className="ob-scrub">
        <button type="button" aria-label="Previous recorded value" disabled={active === 0} onClick={() => choose(active - 1)}>‹</button>
        <label><span className="sr-only">Browse recorded portfolio values</span><input type="range" min={0} max={n - 1} step={1} value={active}
          aria-valuetext={`${day(point.date)}, ${money(point.value, currency)}`} onChange={(e) => choose(Number(e.target.value))} /></label>
        <button type="button" aria-label="Next recorded value" disabled={active === n - 1} onClick={() => choose(active + 1)}>›</button>
      </span> : null}
      {n > 1 ? <span className="ob-stream-note">One series: the band's height shows the value above a baseline near the lowest recorded value, not from zero, so small changes look larger. The labels carry the figures.</span> : null}
    </figcaption>
  </figure>;
}

/* ---------------- half gauge of ticks ---------------- */

export interface GaugeSegment { share: number; tone: "a" | "b" | "c" }

/** Ticks along a half circle. Segments are shares of the whole, in order; the remainder stays dim. */
export function TickGauge({ segments, ticks = 56, children }: { segments: GaugeSegment[]; ticks?: number; children?: React.ReactNode }) {
  const lines = [];
  for (let i = 0; i <= ticks; i++) {
    const f = i / ticks, a = Math.PI + f * Math.PI;
    let acc = 0, tone = "dim";
    for (const s of segments) { acc += s.share; if (f <= acc + 1e-9 && s.share > 0) { tone = s.tone; break; } }
    const r0 = 136, r1 = i % 7 === 0 ? 110 : 117;
    lines.push(<line key={i} x1={(r0 * Math.cos(a)).toFixed(1)} y1={(r0 * Math.sin(a)).toFixed(1)} x2={(r1 * Math.cos(a)).toFixed(1)} y2={(r1 * Math.sin(a)).toFixed(1)} className={`ob-tick ob-t-${tone}`} />);
  }
  return <div className="ob-gauge"><svg viewBox="-150 -150 300 162" aria-hidden="true">{lines}</svg><div className="ob-gauge-centre">{children}</div></div>;
}

/** A strip of ticks, the first `share` lit. Decorative; the caller states the value in text. */
export function TickStrip({ share, ticks = 36, tall = 6 }: { share: number; ticks?: number; tall?: number }) {
  const lines = [];
  for (let i = 0; i < ticks; i++) {
    const x = 1 + (i * 98) / (ticks - 1);
    // a tick lights only when its whole position is covered, so a share below 100% never lights the last tick
    const on = share > 0 && (i + 1) / ticks <= share + 1e-9;
    lines.push(<line key={i} x1={`${x}%`} x2={`${x}%`} y1={i % tall === 0 ? 2 : 8} y2={20} className={on ? "ob-strip on" : "ob-strip"} />);
  }
  return <svg className="ob-strip-svg" width="100%" height="22" aria-hidden="true">{lines}</svg>;
}

/* ---------------- sparkline for asset rows ---------------- */

export function Sparkline({ values, w = 96, h = 30 }: { values: number[]; w?: number; h?: number }) {
  const id = useId().replace(/:/g, "");
  if (values.length < 2) return <span className="ob-muted ob-spark-empty">{values.length ? "1 close" : "No closes"}</span>;
  const lo = Math.min(...values), hi = Math.max(...values), pad = (hi - lo) * 0.15 || 1;
  const Y = (v: number) => h - 3 - ((v - lo + pad) / (hi - lo + 2 * pad)) * (h - 6);
  const P: [number, number][] = values.map((v, i) => [2 + (i / (values.length - 1)) * (w - 6), Y(v)]);
  const e = P[P.length - 1]!, up = values[values.length - 1]! >= values[0]!, line = monotonePath(P);
  return <svg className="ob-spark" width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
    <defs><linearGradient id={`${id}-w`} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="var(--ob-stream-ink, #fff)" stopOpacity=".18" /><stop offset="1" stopColor="var(--ob-stream-ink, #fff)" stopOpacity="0" /></linearGradient></defs>
    <path d={`${line} L${e[0]},${h} L${P[0]![0]},${h} Z`} fill={`url(#${id}-w)`} />
    <path d={line} fill="none" stroke="var(--ob-stream-ink, #fff)" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx={e[0]} cy={e[1]} r={3} className={up ? "ob-spark-end up" : "ob-spark-end"} />
  </svg>;
}

/* ---------------- capsule columns ---------------- */

export interface Capsule { key: string; label: string; count: number; accent?: boolean }

export function Capsules({ items, height = 128 }: { items: Capsule[]; height?: number }) {
  const max = Math.max(1, ...items.map((c) => c.count)), pb = 18, plot = height - pb;
  return <div className="ob-capsules" style={{ height }} aria-hidden="true">
    {items.map((c) => <div key={c.key} className="ob-capsule">
      <span className="ob-capsule-track" style={{ height: plot }}><span className={c.accent ? "ob-capsule-fill accent" : "ob-capsule-fill"} style={{ height: c.count ? Math.max(22, (c.count / max) * plot) : 0 }} /></span>
      <span className="ob-capsule-n">{c.count}</span>
    </div>)}
  </div>;
}

/** The capsules' labels in full, in the same order, so stored labels are never cut. */
export function CapsuleLegend({ items }: { items: Capsule[] }) {
  return <ul className="ob-capsule-legend">{items.map((c) => <li key={c.key}><i className={c.accent ? "accent" : ""} />{c.label} <b className="ob-mono">{c.count}</b></li>)}</ul>;
}
