// @vitest-environment jsdom
// These checks protect report selection and missing-data boundaries introduced by the new dashboard reads.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TOverview, TReportRef } from "../schemas";

const report: TReportRef = { report_id: "chosen", as_of_session: "2026-10-08", issued_at: "2026-10-08T12:00:00Z",
  origin: "PUBLIC", profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null,
  clock: "recorded", is_latest: false };
const meta = { context: "REPORT_SNAPSHOT", report, notes: [] };
let data: TOverview;
const mocks = vi.hoisted(() => ({ overview: vi.fn(), equity: vi.fn(), securities: vi.fn(), library: vi.fn(), prices: vi.fn(), libraryAsk: vi.fn() }));
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});
import { OverviewPage } from "../pages/Overview";
import { SimpleSearch } from "./SimpleSearch";
import { SimpleChart } from "./SimpleChart";
import { SimpleAssistant } from "./SimpleAssistant";
import { StockFinder } from "../pages/Stock";
import type { TCardBrief } from "../schemas";

function mount(element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={client}>{element}</QueryClientProvider>);
}
beforeEach(() => {
  data = { counts: { in_report: 2, universe: 2, fresh: 0, stale: 1, no_price: 1, abstentions: 2,
    recommendations: 0, forecast_supported: 0, quarantine_open: 0 }, all_blocked: true, notes: [], opportunities: [],
    book: { equity: "1000", available_cash: "500", holdings_value: "500", cash_settled: "500", pending_net: null,
      receivables: null, realized_pnl: null, fees_total: null, positions: 1, warnings: [] },
    holdings_need_attention: [], news: [], cost_model_label: "Modeled fees", narrative: null,
    narrative_source: null, primary_horizon: 20 };
  mocks.overview.mockImplementation(async () => ({ meta, data }));
  mocks.equity.mockResolvedValue({ data: [
    { session: "2026-10-07", equity: 900, report_id: "previous" },
    { session: "2026-10-08", equity: 999999, report_id: "same-day-later" },
    { session: "2026-10-09", equity: 888888, report_id: "future" },
  ] });
  mocks.securities.mockResolvedValue({ data: { securities: [] } });
  mocks.library.mockImplementation(() => new Promise(() => undefined));
  mocks.prices.mockResolvedValue({ data: { points: [] } });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("Simple View report boundaries", () => {
  it("ends history at the chosen snapshot, excluding later sessions and a later report on the same day", async () => {
    mount(<OverviewPage rid="chosen" report={report} go={vi.fn()} url={{ view: "overview" }} theme="dark" mode="real" />);
    const chart = await screen.findByRole("img", { name: /Recorded portfolio value: 2 recorded values/ });
    expect(chart.getAttribute("aria-label")).toContain("last 1,000.00 EGP");
    expect(chart.getAttribute("aria-label")).not.toMatch(/999,999|888,888|9 Oct/);
  });
  it("keeps no-recommendation status visible even while detailed checks are collapsed", async () => {
    mount(<OverviewPage rid="chosen" report={report} go={vi.fn()} url={{ view: "overview" }} theme="dark" mode="real" />);
    const warnings = await screen.findAllByText("No recommendations in this report.");
    expect(warnings.some((w) => !w.closest("details"))).toBe(true);
    expect(screen.getByRole("meter").getAttribute("aria-valuenow")).toBe("0");
  });
  it("never rounds incomplete price coverage up to 100%", async () => {
    data.counts = { ...data.counts, in_report: 200, fresh: 199, stale: 1, no_price: 0 };
    mount(<OverviewPage rid="chosen" report={report} go={vi.fn()} url={{ view: "overview" }} theme="dark" mode="real" />);
    expect(await screen.findByRole("img", { name: "99% of securities have a current price" })).toBeTruthy();
    expect(screen.queryByText("100%")).toBeNull();
  });
  it("shows no currency unit when the stored total value cannot be read", async () => {
    data.book.equity = "not-a-number";
    const { container } = mount(<OverviewPage rid="chosen" report={report} go={vi.fn()} url={{ view: "overview" }} theme="dark" mode="real" />);
    await screen.findByRole("heading", { name: "Overview" });
    expect(container.querySelector(".ob-total")?.textContent).toBe("Not available");
  });
  it("does not substitute a later same-day value when the chosen snapshot has no value", async () => {
    data.book.equity = null;
    mocks.equity.mockResolvedValue({ data: [{ session: "2026-10-08", equity: 999999, report_id: "same-day-later" }] });
    mount(<OverviewPage rid="chosen" report={report} go={vi.fn()} url={{ view: "overview" }} theme="dark" mode="real" />);
    await screen.findByText("No recorded history yet");
    expect(screen.queryByRole("img", { name: /Recorded portfolio value:/ })).toBeNull();
    expect(screen.getAllByText("Not available").length).toBeGreaterThan(0);
  });
});

describe("Simple View asset search", () => {
  it("opens the explicitly chosen security, preserving report routing through go", async () => {
    mocks.securities.mockResolvedValue({ data: { securities: [
      { security_id: "SEC-1", ticker: "ABC", display_name: "Alpha Company", name_en: "Alpha Company", name_ar: null },
    ] } });
    const go = vi.fn();
    mount(<SimpleSearch rid="chosen" go={go} />);
    const search = screen.getByRole("combobox");
    fireEvent.focus(search);
    fireEvent.change(search, { target: { value: "alpha" } });
    fireEvent.click(await screen.findByRole("option", { name: /ABC.*Alpha Company/ }));
    expect(go).toHaveBeenCalledWith({ view: "stock", stock: "SEC-1" }, true);
    expect((search as HTMLInputElement).value).toBe("");
  });
  it("makes an unmatched search explicit without silently selecting another asset", async () => {
    const go = vi.fn();
    mount(<SimpleSearch rid="chosen" go={go} />);
    const search = screen.getByRole("combobox");
    fireEvent.focus(search);
    fireEvent.change(search, { target: { value: "missing" } });
    await screen.findByText("No matching assets in this report.");
    expect(go).not.toHaveBeenCalled();
    fireEvent.keyDown(search, { key: "Escape" });
    expect(screen.queryByText("No matching assets in this report.")).toBeNull();
  });
  it("supports arrow selection and Enter, and never opens an unmatched result", async () => {
    mocks.securities.mockResolvedValue({ data: { securities: [
      { security_id: "SEC-1", ticker: "ABC", display_name: "Alpha One", name_en: "Alpha One", name_ar: null },
      { security_id: "SEC-2", ticker: "DEF", display_name: "Alpha Two", name_en: "Alpha Two", name_ar: null },
    ] } });
    const go = vi.fn();
    mount(<SimpleSearch rid="chosen" go={go} />);
    const search = screen.getByRole("combobox");
    fireEvent.focus(search);
    fireEvent.change(search, { target: { value: "alpha" } });
    await screen.findByRole("option", { name: /Alpha Two/ });
    fireEvent.keyDown(search, { key: "ArrowDown" });
    expect(screen.getByRole("option", { name: /Alpha Two/ }).getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(search, { key: "Enter" });
    expect(go).toHaveBeenCalledWith({ view: "stock", stock: "SEC-2" }, true);
    go.mockClear();
    fireEvent.change(search, { target: { value: "unknown" } });
    fireEvent.keyDown(search, { key: "Enter" });
    expect(go).not.toHaveBeenCalled();
  });
  it("focuses search with Ctrl+K", () => {
    mount(<SimpleSearch rid="chosen" go={vi.fn()} />);
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(document.activeElement).toBe(screen.getByRole("combobox"));
  });
  it("matches Arabic tashkeel and security_id and renders ArabicName beside name_en (F-06)", async () => {
    mocks.securities.mockResolvedValue({ data: { securities: [
      { security_id: "DEMO-FXA", ticker: "FXA", display_name: "Fixture Alpha Bank", name_en: "Fixture Alpha Bank", name_ar: "بنك ألفا التجريبي" },
    ] } });
    mount(<SimpleSearch rid="chosen" go={vi.fn()} />);
    const search = screen.getByRole("combobox");
    fireEvent.focus(search);
    fireEvent.change(search, { target: { value: "بَنك أَلفا" } });
    const opt = await screen.findByRole("option", { name: /FXA.*Fixture Alpha Bank.*بنك ألفا التجريبي/ });
    expect(opt.querySelector('.ar[lang="ar"][dir="rtl"]')?.textContent).toBe("بنك ألفا التجريبي");

    fireEvent.change(search, { target: { value: "DEMO-FXA" } });
    expect(await screen.findByRole("option", { name: /FXA.*Fixture Alpha Bank/ })).toBeTruthy();
  });
  it("stays enabled without a daily report and searches market securities", () => {
    mount(<SimpleSearch go={vi.fn()} />);
    const search = screen.getByRole("combobox") as HTMLInputElement;
    expect(search.disabled).toBe(false);
    expect(search.placeholder).toContain("Search EGX tickers");
  });
});

describe("Simple View history controls", () => {
  const points = [{ date: "2026-10-06", value: 900 }, { date: "2026-10-07", value: 950 }, { date: "2026-10-08", value: 1000 }];
  it("changes the displayed date and value through the slider and previous/next buttons", () => {
    const view = render(<SimpleChart points={points} label="Portfolio" />);
    const slider = screen.getByRole("slider");
    fireEvent.change(slider, { target: { value: "0" } });
    expect(slider.getAttribute("aria-valuetext")).toBe("6 Oct 2026, 900.00 EGP");
    expect(view.container.querySelector("figcaption")?.textContent).toContain("900.00 EGP");
    expect((screen.getByRole("button", { name: "Previous recorded value" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Next recorded value" }));
    expect(slider.getAttribute("aria-valuetext")).toBe("7 Oct 2026, 950.00 EGP");
    // Removing an earlier date from a range keeps the selected observation, rather than its old array index.
    view.rerender(<SimpleChart points={points.slice(1)} label="Portfolio" />);
    expect(slider.getAttribute("aria-valuetext")).toBe("7 Oct 2026, 950.00 EGP");
    fireEvent.click(screen.getByRole("button", { name: "Next recorded value" }));
    expect(slider.getAttribute("aria-valuetext")).toBe("8 Oct 2026, 1,000.00 EGP");
  });
  it("offers no slider for a single observation or missing history", () => {
    const view = render(<SimpleChart points={points.slice(0, 1)} label="Portfolio" />);
    expect(screen.queryByRole("slider")).toBeNull();
    view.rerender(<SimpleChart points={[]} label="Portfolio" />);
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.getByText("No recorded history yet")).toBeTruthy();
  });
});

describe("Simple View asset browsing", () => {
  it("reaches every asset and opens the complete finder even after a security was selected", async () => {
    const cards = Array.from({ length: 8 }, (_, i) => ({ security_id: `SEC-${i}`, ticker: `AS${i}`, display_name: `Asset ${i}`,
      currency: "EGP", price: "12", price_status: "CURRENT", price_session: "2026-10-08" }));
    mocks.securities.mockResolvedValue({ data: { securities: cards } });
    const go = vi.fn();
    mount(<OverviewPage rid="chosen" report={report} go={go} url={{ view: "overview", stock: "SEC-5" }} theme="dark" mode="real" />);
    const assets = await screen.findByRole("region", { name: "Followed assets" });
    await within(assets).findByText("Asset 0");
    fireEvent.click(within(assets).getByRole("button", { name: "Next assets" }));
    expect(within(assets).getByText("Asset 3")).toBeTruthy();
    fireEvent.click(within(assets).getByRole("button", { name: "Next assets" }));
    expect(within(assets).getByText("Asset 7")).toBeTruthy();
    expect((within(assets).getByRole("button", { name: "Next assets" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(within(assets).getByRole("button", { name: "View all" }));
    expect(go).toHaveBeenCalledWith({ view: "stock", stock: undefined }, true);
  });
  it("clears stock finder filters together", () => {
    const cards = [{ security_id: "SEC-1", ticker: "ABC", name_en: "Alpha", name_ar: null, action: "BUY", action_label: "Buy",
      price: "12", price_status: "CURRENT", price_session: "2026-10-08", held_shares: null }] as TCardBrief[];
    render(<StockFinder cards={cards} onPick={vi.fn()} />);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "unknown" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Only held" }));
    expect(screen.queryByText("Alpha")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("Alpha")).toBeTruthy();
    expect((screen.getByRole("checkbox", { name: "Only held" }) as HTMLInputElement).checked).toBe(false);
  });
});

describe("Simple View library search", () => {
  it("suggests saved searchable documents and prevents another submit while a search is pending", async () => {
    mocks.library.mockResolvedValue({ data: { documents: [
      { doc_key: "normal", title: "Interest rates", sensitivity: "normal", uses: ["search"] },
      { doc_key: "restricted", title: "Private digest", sensitivity: "restricted", uses: ["search"] },
      { doc_key: "holdout", title: "Final test results", sensitivity: "holdout", uses: ["search"] },
    ], assistant: { available: false } } });
    mocks.libraryAsk.mockImplementation(() => new Promise(() => undefined));
    mount(<SimpleAssistant onOpenLibrary={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Interest rates" }));
    await waitFor(() => expect(mocks.libraryAsk).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("button", { name: "Private digest" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Final test results" })).toBeNull();
    const input = screen.getByRole("textbox");
    fireEvent.submit(input.closest("form")!);
    expect(mocks.libraryAsk).toHaveBeenCalledTimes(1);
  });
});
