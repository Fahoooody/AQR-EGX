// @vitest-environment jsdom
// T-052: the Finance Bento Overview shows stored figures only, keeps every action, and says why a value is missing.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TCardBrief, TOverview, TReportRef } from "../../schemas";

const report: TReportRef = { report_id: "r2", as_of_session: "2026-10-08", issued_at: "2026-10-08T12:00:00Z",
  origin: "DEMO", profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null,
  clock: "recorded", is_latest: true };
const meta = { context: "REPORT_SNAPSHOT", report, notes: [], demo: true };
let data: TOverview;
const mocks = vi.hoisted(() => ({ overview: vi.fn(), equity: vi.fn(), securities: vi.fn(), library: vi.fn(), prices: vi.fn() }));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});
import { OverviewPage, floorPct, pctLabel } from "../Overview";
import { compact, monotonePath } from "./charts";

const card = (i: number, action: string, label: string, extra: Partial<TCardBrief> = {}): TCardBrief => ({
  security_id: `S${i}`, ticker: `T${i}`, name_en: null, name_ar: null, display_name: `Company ${i}`, action, action_label: label,
  action_explain: "", price: "10", currency: "EGP", price_session: "2026-10-08", price_status: "CURRENT", held_shares: null,
  net_opportunity: null, forecast_available: true, risk_level: null, reasons: [], ...extra });

function mount(go = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  render(<QueryClientProvider client={client}><OverviewPage rid="r2" report={report} go={go} url={{ view: "overview", ui: "simple" }} theme="dark" mode="demo" /></QueryClientProvider>);
  return go;
}

beforeEach(() => {
  data = { counts: { in_report: 4, universe: 4, fresh: 3, stale: 1, no_price: 0, abstentions: 1, recommendations: 3,
    forecast_supported: 2, quarantine_open: 0 }, all_blocked: false, notes: [],
    opportunities: [card(1, "BUY", "Buy", { net_opportunity: "0.0123" })],
    book: { equity: "10000", available_cash: "2500", holdings_value: "7000", cash_settled: "2500", pending_net: "500",
      receivables: "0", realized_pnl: "-120.5", fees_total: "8", positions: 2, warnings: [] },
    holdings_need_attention: [], news: [], cost_model_label: "Modeled fees: EGP 2 per order", narrative: null,
    narrative_source: null, primary_horizon: 20 };
  mocks.overview.mockImplementation(async () => ({ meta, data }));
  mocks.equity.mockResolvedValue({ data: Array.from({ length: 40 }, (_, i) => ({
    session: `2026-08-${String(i + 1).padStart(2, "0")}`.replace(/-08-(3[2-9]|4\d)$/, (_m, d) => `-09-${String(Number(d) - 31).padStart(2, "0")}`),
    equity: 8000 + i * 10, report_id: `h${i}` })) });
  mocks.securities.mockResolvedValue({ data: { securities: [card(1, "BUY", "Buy"), card(2, "HOLD", "Hold"), card(3, "HOLD", "Hold"), card(4, "ABSTAIN", "No call")] } });
  mocks.library.mockImplementation(() => new Promise(() => undefined));
  mocks.prices.mockResolvedValue({ data: { points: [{ session: "2026-10-07", close: 9 }, { session: "2026-10-08", close: 10 }] } });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("bento Overview figures", () => {
  it("shows the stored total, the change over the shown reports with its caveat, and the DEMO label", async () => {
    mount();
    const hero = await screen.findByRole("region", { name: "Portfolio value" });
    expect(hero.querySelector(".ob-total .sr-only")?.textContent).toBe("10,000.00 EGP");   // screen-reader text of the dot figure
    expect(screen.getByText(/Report 8 Oct 2026 · DEMO data, fictional companies/)).toBeTruthy();
    // 30 reports: the last 29 of 40 stored values plus the report's own; the first shown is 8000 + 11 * 10 = 8110
    expect(within(hero).getByText(/Includes deposits and withdrawals/)).toBeTruthy();
    expect(within(hero).getByText("↑ 1,890.00 EGP (+23.30%)")).toBeTruthy();
    const chart = screen.getByRole("img", { name: /Recorded portfolio value: 30 recorded values/ });
    expect(chart.getAttribute("aria-label")).toContain("last 10,000.00 EGP");
  });
  it("switches the history range with the segmented control and keeps it pressed", async () => {
    mount();
    const range = await screen.findByRole("group", { name: "Portfolio history range" });
    fireEvent.click(within(range).getByRole("button", { name: "All" }));
    expect(within(range).getByRole("button", { name: "All" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("img", { name: /Recorded portfolio value: 41 recorded values/ })).toBeTruthy();
  });
  it("splits the stored total into its stored parts, rounding shares down", async () => {
    mount();
    const alloc = await screen.findByRole("region", { name: "Allocation" });
    expect(within(alloc).getByText("in holdings").previousSibling?.textContent).toBe("70%");
    expect(within(alloc).getByText("7,000.00 EGP")).toBeTruthy();
    expect(within(alloc).getByText("500.00 EGP")).toBeTruthy();
    expect(within(alloc).getByText("2 positions")).toBeTruthy();
  });
  it("states no change when the chosen report stores no total, even with older history", async () => {
    data.book.equity = null;
    mount();
    const hero = await screen.findByRole("region", { name: "Portfolio value" });
    expect(within(hero).getByText("No total value is stored in this report.")).toBeTruthy();
    expect(within(hero).queryByText(/Includes deposits and withdrawals/)).toBeNull();
  });
  it("names missing settled cash, not holdings, as the reason the split is unavailable", async () => {
    data.book.cash_settled = null;
    mount();
    const alloc = await screen.findByRole("region", { name: "Allocation" });
    expect(within(alloc).getByText("Settled cash is not stored in this report.")).toBeTruthy();
  });
  it("says why the allocation is missing when holdings could not be valued", async () => {
    data.book.holdings_value = null;
    mount();
    const alloc = await screen.findByRole("region", { name: "Allocation" });
    expect(within(alloc).getByText(/a held security has no stored price/)).toBeTruthy();
    expect(within(alloc).queryByText("in holdings")).toBeNull();
  });
  it("counts securities by stored action, with the stored labels", async () => {
    mount();
    const card3 = await screen.findByRole("region", { name: "Recommendations" });
    expect(await within(card3).findByText("Buy: 1, Hold: 2, No call: 1")).toBeTruthy();
    expect(within(card3).getByText("3 of 4")).toBeTruthy();
  });
  it("renders stored names as text, never as markup", async () => {
    data.opportunities = [card(9, "BUY", "Buy", { display_name: "<img src=x onerror=alert(1)>" })];
    mount();
    const opps = await screen.findByRole("region", { name: "Opportunities" });
    expect(within(opps).getByText("<img src=x onerror=alert(1)>")).toBeTruthy();
    expect(opps.querySelector("img")).toBeNull();
  });
});

describe("bento Overview actions", () => {
  it("keeps the portfolio, coverage, research, opportunity and asset actions", async () => {
    const go = mount();
    fireEvent.click(await screen.findByRole("button", { name: "View my portfolio" }));
    expect(go).toHaveBeenLastCalledWith({ view: "portfolio" }, true);
    fireEvent.click(screen.getByRole("button", { name: "Review price coverage" }));
    expect(go).toHaveBeenLastCalledWith({ view: "system" }, true);
    fireEvent.click(screen.getByRole("button", { name: "Explore research" }));
    expect(go).toHaveBeenLastCalledWith({ view: "research" }, true);
    fireEvent.click(screen.getByRole("button", { name: "View T1 recommendation" }));
    expect(go).toHaveBeenLastCalledWith({ view: "stock", stock: "S1" }, true);
    fireEvent.click(await screen.findByRole("button", { name: "View T2 details" }));
    expect(go).toHaveBeenLastCalledWith({ view: "stock", stock: "S2" }, true);
  });
});

describe("bento helpers", () => {
  it("rounds shares down, never up to 100%, and prints a small non-zero share as <1%", () => {
    expect(floorPct(199, 200)).toBe(99);
    expect(floorPct(1, 1000)).toBe(0);
    expect(floorPct(5, 0)).toBe(0);
    expect(pctLabel(5000, 1124321.83)).toBe("<1%");
    expect(pctLabel(0, 10)).toBe("0%");
    expect(pctLabel(695690, 1124321.83)).toBe("61%");
  });
  it("draws curves that stay within the stored values", () => {
    const P: [number, number][] = [[0, 10], [10, 0], [20, 0], [30, 20]];
    const ys = monotonePath(P).match(/-?\d+\.\d+/g)!.map(Number).filter((_, i) => i % 2 === 1);
    expect(Math.min(...ys)).toBeGreaterThanOrEqual(0);
    expect(Math.max(...ys)).toBeLessThanOrEqual(20);
  });
  it("labels chart markers compactly", () => {
    expect(compact(1_254_000)).toBe("1.25M");
    expect(compact(98_500)).toBe("99K");
    expect(compact(-2_500)).toBe("−2.5K");
  });
});
