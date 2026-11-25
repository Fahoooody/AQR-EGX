// Charts. Prices are a dated line of stored closes (never candles: the data is close-only or not admitted for OHLC).
// Forecasts are shown as ranges per horizon, never as a path into the future. Lightweight Charts (Apache-2.0) keeps its
// required TradingView attribution logo.
import { ColorType, createChart, LineSeries, type IChartApi } from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { THorizon } from "./schemas";
import type { Calibration } from "./schemas";
import type { z } from "zod";
import { day, money, num, pct, toNumber, UNAVAILABLE } from "./lib";
import { ScrollRegion } from "./scrollRegion";

type TCalibration = z.infer<typeof Calibration>;

/** A theme colour as seen by ``el`` (the terminal re-points the variables on its own root, not on <html>). */
function cssVar(name: string, el?: Element | null): string {
  return getComputedStyle(el ?? document.documentElement).getPropertyValue(name).trim() || "#888";
}

export interface LinePoint {
  date: string; // YYYY-MM-DD
  value: number;
}

export function DatedLine({ points, label, theme, valueLabel = "Close (EGP)", height, table = true }: {
  points: LinePoint[]; label: string; theme: string; valueLabel?: string; height?: number | string; table?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current || !points.length) return;
    const el = box.current;
    const c = (n: string) => cssVar(n, el);
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: c("--chart-bg") }, textColor: c("--text-2"),
        fontFamily: c("--font"), attributionLogo: true, fontSize: 11 },
      grid: { vertLines: { color: c("--chart-grid") }, horzLines: { color: c("--chart-grid") } },
      crosshair: {
        vertLine: { color: c("--text-3"), labelBackgroundColor: c("--surface-2") },
        horzLine: { color: c("--text-3"), labelBackgroundColor: c("--surface-2") },
      },
      rightPriceScale: { borderColor: c("--border") },
      timeScale: { borderColor: c("--border"), timeVisible: false, rightOffset: 1 },
      localization: { priceFormatter: (p: number) => p.toFixed(2) },
      handleScroll: { mouseWheel: false, pressedMouseMove: true, horzTouchDrag: true, vertTouchDrag: false },
      handleScale: { mouseWheel: false, pinch: true, axisPressedMouseMove: true },
    });
    const series = chart.addSeries(LineSeries, { color: c("--accent"), lineWidth: 2, priceLineVisible: false });
    series.setData(points.map((p) => ({ time: p.date, value: p.value })));
    chart.timeScale().fitContent();
    if (points.length >= 4) {
      const pad = Math.max(1.5, points.length * 0.03);
      chart.timeScale().setVisibleLogicalRange({ from: -pad, to: points.length - 1 + Math.min(2, pad) });
    }
    return () => chart.remove();
  }, [points, theme]);
  if (!points.length) return <p className="muted small">No stored prices to draw.</p>;
  const first = points[0]!;
  const last = points[points.length - 1]!;
  return (
    <figure style={{ margin: 0, ...(height !== undefined ? { height, display: "flex", flexDirection: "column" } : {}) }}>
      {/* The description is a sibling, not the chart's host: the chart library puts its attribution link inside the host,
          and a link inside an image cannot be reached as a link (T-067; axe nested-interactive). */}
      <span role="img"
        aria-label={`${label}: ${points.length} dated values from ${day(first.date)} (${first.value.toFixed(2)}) to ${day(last.date)} (${last.value.toFixed(2)}).`} />
      <div ref={box} className="chart-box" style={height !== undefined ? { flex: 1, minHeight: 120, height: "auto" } : undefined} />
      {table ? <details style={{ marginTop: 8 }}>
        <summary>Show these values as a table</summary>
        <ScrollRegion className="inner table-wrap" style={{ maxHeight: 280, overflowY: "auto" }} label={`${label}: values`}>
          <table>
            <thead><tr><th scope="col">Date</th><th scope="col" className="num">{valueLabel}</th></tr></thead>
            <tbody>
              {[...points].reverse().map((p) => (
                <tr key={p.date}><td>{day(p.date)}</td><td className="num">{p.value.toFixed(2)}</td></tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
      </details> : null}
    </figure>
  );
}

/** The measured forecasting record, separate from the model-estimated ranges: only matured, scored forecasts count; it
 * names its horizon, its sample sizes and that it is pooled across all followed securities, and it says which of the
 * shown horizons have no measured record at all. Without scored forecasts it says so. */
export function ForecastRecord({ cal, label, explain, horizons }: {
  cal: TCalibration | null; label: string; explain: string; horizons: number[];
}) {
  const others = horizons.filter((h) => !cal || h !== cal.horizon);
  const list = (xs: number[]) => (xs.length > 1 ? `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}` : String(xs[0]));
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div><strong>Measured record: {label}</strong>{explain ? <> <span className="small muted">{explain}</span></> : null}</div>
      {cal ? (
        <p className="small" style={{ margin: 0 }}>
          On matured, scored forecasts for the {cal.horizon}-session horizon only, pooled across all followed securities
          {cal.model ? ` (${cal.model})` : ""}: the central {cal.interval ?? "stored"}% interval contained the outcome{" "}
          <strong>{cal.empirical_coverage === null ? "an unknown share" : pct(cal.empirical_coverage, false)}</strong> of the time
          (nominal {cal.nominal === null ? UNAVAILABLE : pct(cal.nominal, false)}). {cal.n_scored} scored forecasts, about{" "}
          {cal.n_effective === null ? "an unknown number" : num(cal.n_effective, 0)} independent. It is not this security's own
          record{others.length ? `; ${list(others)} sessions have no measured record` : ""}.
        </p>
      ) : (
        <p className="small" style={{ margin: 0 }}>
          No measured record yet: no matured, scored forecasts. The ranges above are model estimates with nominal coverage only.
        </p>
      )}
    </div>
  );
}

/** Stored forecast ranges per horizon on one shared price axis. The dashed line is the last price used. The ranges are
 * model-estimated central intervals with nominal coverage; measured coverage, where any exists, is shown separately. */
export function RangeBars({ forecasts }: { forecasts: THorizon[] }) {
  const usable = forecasts.filter((f) => f.kind === "90" || f.kind === "50" || f.kind === "median");
  const vals = usable.flatMap((f) => [f.low90, f.high90, f.low50, f.high50, f.median, f.anchor].map(toNumber))
    .filter((v): v is number => v !== null);
  if (!usable.length || !vals.length) return null;
  const lo = Math.min(...vals);
  const hi = Math.max(...vals);
  const pad = (hi - lo) * 0.06 || 1;
  const a = lo - pad;
  const span = hi + pad - a;
  const x = (v: number) => `${((v - a) / span) * 100}%`;
  const w = (v1: number, v2: number) => `${((v2 - v1) / span) * 100}%`;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="ranges">
        {forecasts.map((f) => {
          const l90 = toNumber(f.low90), h90 = toNumber(f.high90), l50 = toNumber(f.low50), h50 = toNumber(f.high50);
          const mid = toNumber(f.median), anc = toNumber(f.anchor);
          const text = f.kind === "none" || f.kind === "abstained" ? "No forecast for this horizon"
            : `Middle ${money(f.median)}` + (l90 !== null && h90 !== null ? `; central 90% interval: ${money(f.low90)} to ${money(f.high90)}` : "")
              + (l50 !== null && h50 !== null ? `; central 50% interval: ${money(f.low50)} to ${money(f.high50)}` : "");
          return (
            <div className="range-row" key={f.horizon}>
              <div className="small"><strong>{f.horizon} sessions</strong></div>
              <div>
                <div className="range-track" role="img" aria-label={`${f.horizon} sessions ahead: ${text}`}>
                  {l90 !== null && h90 !== null ? <div className="range-90" style={{ left: x(l90), width: w(l90, h90) }} /> : null}
                  {l50 !== null && h50 !== null ? <div className="range-50" style={{ left: x(l50), width: w(l50, h50) }} /> : null}
                  {mid !== null ? <div className="range-mid" style={{ left: x(mid) }} /> : null}
                  {anc !== null ? <div className="range-anchor" style={{ left: x(anc) }} /> : null}
                </div>
                <div className="tiny" style={{ marginTop: 3 }}>{text}</div>
              </div>
            </div>
          );
        })}
      </div>
      <div className="legend" aria-hidden="true">
        <span><i style={{ background: "var(--accent-soft)", border: "1px solid var(--accent)" }} />Central 90% interval (model-estimated)</span>
        <span><i style={{ background: "var(--accent)", opacity: 0.45 }} />Central 50% interval (model-estimated)</span>
        <span><i style={{ background: "var(--text)", width: 3 }} />Middle estimate</span>
        <span><i style={{ borderLeft: "2px dashed var(--text-3)", width: 0, borderRadius: 0 }} />Last price used</span>
      </div>
    </div>
  );
}
