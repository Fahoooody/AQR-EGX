// Pure display helpers. They format stored values; they never compute a financial number. Missing stays missing.
import type { TNum } from "./schemas";

export const UNAVAILABLE = "Not available";
const MINUS = "−";

// daily-lane/2 buys: only settled cash makes a suggested quantity executable now; the rest of a target is conditional
export const FUNDING_LABEL: Record<string, string> = {
  FUNDED: "Executable: settled cash covers it",
  PARTLY_FUNDED: "Partly funded: the rest is conditional",
  UNFUNDED: "Conditional: no settled cash yet",
};

export function toNumber(v: TNum | undefined): number | null {
  if (v === null || v === undefined || v === "") return null;
  const n = typeof v === "number" ? v : Number(String(v).replace(/,/g, ""));
  return Number.isFinite(n) ? n : null;
}

const fmt2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmt0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function num(v: TNum | undefined, digits: 0 | 2 = 2): string {
  const n = toNumber(v);
  if (n === null) return UNAVAILABLE;
  return (digits === 0 ? fmt0 : fmt2).format(n).replace("-", MINUS);
}

export function money(v: TNum | undefined, currency = "EGP"): string {
  const s = num(v);
  return s === UNAVAILABLE ? s : `${s} ${currency}`;
}

/** A stored fraction (0.0294) as a signed percentage ("+2.94%"). */
export function pct(v: TNum | undefined, signed = true): string {
  const n = toNumber(v);
  if (n === null) return UNAVAILABLE;
  const s = (Math.abs(n) * 100).toFixed(2) + "%";
  if (!signed) return (n < 0 ? MINUS : "") + s;
  return (n > 0 ? "+" : n < 0 ? MINUS : "") + s;
}

export function qty(v: TNum | undefined): string {
  return num(v, 0);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2025-08-18" -> "18 Aug 2025". Dates are calendar dates as stored (no time-zone shift). */
export function day(iso: string | null | undefined): string {
  if (!iso) return UNAVAILABLE;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]} ${m[1]}`;
}

/** An ISO timestamp as "18 Aug 2025, 14:05 UTC" (shown in UTC so it never silently shifts). */
export function stamp(iso: string | null | undefined): string {
  if (!iso) return UNAVAILABLE;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (x: number) => String(x).padStart(2, "0");
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}, ${p(d.getUTCHours())}:${p(d.getUTCMinutes())} UTC`;
}

export function share(part: number, whole: number): string {
  return whole > 0 ? `${part} of ${whole}` : `${part}`;
}

/** The verb form that agrees with a count ("1 has", "3 have"). */
export function agree(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

export function isHttpUrl(url: string | null | undefined): url is string {
  return !!url && /^https?:\/\//i.test(url.trim());
}

// ------------------------------------------------------------------------------------------------ URL state
/** ``home`` is the widget home, the first screen (T-053); ``terminal`` is the dense panel workspace. */
export const VIEWS = ["home", "overview", "stock", "portfolio", "research", "system", "workspace", "market", "terminal"] as const;
export type View = (typeof VIEWS)[number];

/** Terminal workspaces, inside the ``terminal`` view. */
export const WORKSPACES = ["market", "company", "portfolio", "research", "data"] as const;
export type WorkspaceId = (typeof WORKSPACES)[number];

export interface UrlState {
  view: View;
  report?: string;
  stock?: string;
  horizon?: number;
  /** The terminal workspace tab. */
  ws?: WorkspaceId;
  /** Optional terminal panel to focus or open inside the workspace. */
  panel?: string;
  /** A research-only staged series (real mode); kept apart from ``stock``, which is always a report security. */
  series?: string;
  /** The security (ISIN) open on the Market data page. Never a report security: this page is not part of a report. */
  market?: string;
  /** The supplemental feed inside Market Data. An absent value opens the collected snapshot + screener. */
  marketView?: "live" | "pulse" | "dividends" | "news";
  /** The saved-question thread open on the Research page. A record key never fits: ``ID`` excludes ``@``, so
   *  ``t_…@r2`` in this slot is reported invalid instead of quietly selecting another revision. */
  q?: string;
  /** Selections the address named but that are not valid identifiers; shown as unavailable, never replaced by a
   *  default. Never written back to the address bar; a deliberate new choice clears it. */
  invalid?: ("report" | "stock" | "series" | "market" | "q")[];
}

const ID = /^[A-Za-z0-9._:-]{1,80}$/;

/** Only these keys are read from or written to the address bar; nothing secret ever is.
 *
 *  Addresses from before T-053 keep working. ``ui=simple`` chose the plain pages: its ``view`` still names the page
 *  (Overview when none is given), and the flag is not written back. Without that flag the terminal was the first
 *  screen and its addresses carried ``ws`` or ``panel`` with no view or ``view=overview``: those still open the terminal.
 *  An address with nothing usable opens the widget home. */
export function parseUrl(search: string): UrlState {
  const q = new URLSearchParams(search);
  const rawView = q.get("view");
  const v = rawView === "aer" ? "market" : rawView === "advanced" ? "terminal" : rawView;
  const simple = q.get("ui") === "simple";
  const known = (VIEWS as readonly string[]).includes(v ?? "");
  const legacyTerminal = !simple && (!known || v === "overview")
    && ((WORKSPACES as readonly string[]).includes(q.get("ws") ?? "") || ID.test(q.get("panel") ?? ""));
  const st: UrlState = { view: legacyTerminal ? "terminal" : known ? (v as View) : simple ? "overview" : "home" };
  const marketView = rawView === "aer" ? "live" : q.get("marketView");
  if (
    st.view === "market" &&
    (marketView === "live" || marketView === "pulse" || marketView === "dividends" || marketView === "news")
  ) {
    st.marketView = marketView;
  }
  const r = q.get("report");
  const invalid: NonNullable<UrlState["invalid"]> = [];
  if (r && ID.test(r)) st.report = r;
  else if (r) invalid.push("report");
  const s = q.get("stock");
  if (s && ID.test(s)) st.stock = s;
  else if (s) invalid.push("stock");
  const h = Number(q.get("h"));
  if (Number.isInteger(h) && h > 0 && h <= 500) st.horizon = h;
  const ws = q.get("ws");
  if ((WORKSPACES as readonly string[]).includes(ws ?? "")) st.ws = ws as WorkspaceId;
  const panel = q.get("panel");
  if (panel && ID.test(panel)) st.panel = panel;
  const se = q.get("series");
  if (se && ID.test(se)) st.series = se;
  else if (se) invalid.push("series");
  const mk = q.get("market");
  if (mk && ID.test(mk)) st.market = mk;
  else if (mk) invalid.push("market");
  const qq = q.get("q");
  if (qq && ID.test(qq)) st.q = qq;
  else if (qq) invalid.push("q");
  if (invalid.length) st.invalid = invalid;
  return st;
}

export function toSearch(st: UrlState): string {
  const q = new URLSearchParams();
  q.set("view", st.view);
  if (st.report) q.set("report", st.report);
  if (st.stock) q.set("stock", st.stock);
  if (st.horizon) q.set("h", String(st.horizon));
  if (st.ws) q.set("ws", st.ws);
  if (st.panel) q.set("panel", st.panel);
  if (st.series) q.set("series", st.series);
  if (st.market) q.set("market", st.market);
  if (st.view === "market" && st.marketView) q.set("marketView", st.marketView);
  if (st.q) q.set("q", st.q);
  return `?${q.toString()}`;
}

/** Case-insensitive search over ticker, English name, Arabic name and security id; Arabic diacritics are ignored. */
export function matches(text: string, fields: (string | null | undefined)[]): boolean {
  const norm = (s: string) => s.normalize("NFKD").replace(/[ً-ٰٟ̀-ͯ]/g, "").toLowerCase().trim();
  const t = norm(text);
  if (!t) return true;
  return fields.some((f) => !!f && norm(f).includes(t));
}
