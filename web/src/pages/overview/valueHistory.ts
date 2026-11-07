// The recorded portfolio value over time, and its change, computed once for every screen that shows it (T-054): the
// widget home, the Overview and the Portfolio page must state the same change for the same window, with its dates.
import { day, money, pct } from "../../lib";
import type { ValuePoint } from "./charts";

export type ValueRange = "30" | "all";
/** The default window: the last 30 recorded values, the selected report's own total included. */
export const DEFAULT_RANGE: ValueRange = "30";

/**
 * The value series ending at the selected report. The history read keeps the newest report per session, so only values
 * from sessions before the selected report's are taken, then the selected report's own stored total is appended. A later
 * report can therefore never appear in an earlier report's series. With no stored total the series is empty: a line
 * ending at an earlier report would misstate the selected one.
 */
export function valueSeries(rows: readonly { session: string; equity: number }[] | undefined, asOfSession: string,
  selectedTotal: number | null, range: ValueRange = DEFAULT_RANGE): ValuePoint[] {
  if (selectedTotal === null) return [];
  const pts = (rows ?? []).filter((p) => p.session < asOfSession).map((p) => ({ date: p.session, value: p.equity }));
  pts.push({ date: asOfSession, value: selectedTotal });
  return range === "30" ? pts.slice(-30) : pts;
}

export interface ValueChange { first: ValuePoint; last: ValuePoint; change: number; pct: number | null; count: number }

/** The change from the first to the last point; null with fewer than two points. */
export function valueChange(points: readonly ValuePoint[]): ValueChange | null {
  if (points.length < 2) return null;
  const first = points[0]!, last = points[points.length - 1]!;
  const change = last.value - first.value;
  return { first, last, change, pct: first.value > 0 ? change / first.value : null, count: points.length };
}

/** "↑ 26,520.00 EGP (+2.42%)": the figure, the same on every screen. */
export function changeFigure(c: ValueChange): string {
  return `${c.change >= 0 ? "↑" : "↓"} ${money(Math.abs(c.change))}${c.pct !== null ? ` (${pct(c.pct)})` : ""}`;
}

/** "8 Jul 2025 to 18 Aug 2025, 30 recorded values": the window the figure covers. */
export function changePeriod(c: ValueChange): string {
  return `${day(c.first.date)} to ${day(c.last.date)}, ${c.count} recorded values`;
}

/** The sentence under the figure, the same on every screen. */
export function changeSentence(c: ValueChange): string {
  return `Change in recorded value, ${changePeriod(c)}. Includes deposits and withdrawals, so it is not an investment return.`;
}
