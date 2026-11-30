// @vitest-environment jsdom
// T-054: fixes from the design review of build 74dfbb5. (1) Home, Overview and Portfolio state the same dated change for
// the same window. (2) The hero chart says its height is not drawn from zero. (3) Stock details leads with the chart: the
// finder is closed while a security is shown. (4) A recommendation names its report's strategy and links to that
// strategy's research records, or says there are none; demo approvals never read as owner approvals. (5) Stock details and
// Research come right after the portfolio on the home. Only the network reads are replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TReportRef } from "../schemas";

// the fixtures the mocked reads return are hoisted with the mock itself
const { META, BOOK, card, HISTORY, never, mocks } = vi.hoisted(() => ({
  META: { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
    generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] },
  BOOK: { equity: "10000", available_cash: "2500", holdings_value: "7000", cash_settled: "2500", pending_net: "500",
    receivables: "0", realized_pnl: "0", fees_total: "8", positions: 2, warnings: [] },
  card: (i: number) => ({ security_id: `S${i}`, ticker: `T${i}`, name_en: `Company ${i}`, name_ar: null, display_name: `Company ${i}`,
    action: "HOLD", action_label: "Hold", action_explain: "", price: "10", currency: "EGP", price_session: "2026-10-08",
    price_status: "CURRENT", held_shares: null, net_opportunity: null, forecast_available: false, risk_level: null, reasons: [] }),
  // 40 stored values on distinct sessions before the report, rising by 10 a session; the report's own total is 10,000
  HISTORY: Array.from({ length: 40 }, (_, i) => {
    const d = new Date(Date.UTC(2026, 7, 1 + i));
    return { session: d.toISOString().slice(0, 10), equity: 8000 + i * 10, report_id: `h${i}` };
  }),
  never: () => new Promise(() => undefined),
  mocks: { research: vi.fn() },
}));
const STRATEGY = "DEMO-unvalidated momentum v1";
const REPORT: TReportRef = { report_id: "r2", as_of_session: "2026-10-08", issued_at: "2026-10-08T12:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: STRATEGY, clock: "recorded", is_latest: true };
const DEMO_APPROVAL = { Approval: "apr_demo", Strategy: STRATEGY, Origin: "DEMO (not evidence)", "Approved by": "DEMO (no owner approval)",
  At: "2024-01-01T00:00:00+00:00", Packet: "demo-unvalidated", Retired: "", Statement: "DEMO ONLY: interface demonstration; gates not passed" };
const GATE = { name: "g", title: "A check", explain: "", passed: true, value: 1, threshold: 1, note: "" };
let research: { strategies: unknown[]; packets: unknown[]; approvals: unknown[]; campaigns: unknown[]; current_strategy: string | null };

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    research: mocks.research,
    overview: () => Promise.resolve({ meta: META, data: { counts: { in_report: 2, universe: 2, fresh: 2, stale: 0, no_price: 0,
      abstentions: 0, recommendations: 2, forecast_supported: 0, quarantine_open: 0 }, all_blocked: false, notes: [], opportunities: [],
      book: BOOK, holdings_need_attention: [], news: [], cost_model_label: "", narrative: null, narrative_source: null, primary_horizon: 20 } }),
    equity: () => Promise.resolve({ meta: META, data: HISTORY }),
    securities: () => Promise.resolve({ meta: META, data: { securities: [card(1), card(2)], total: 2 } }),
    portfolio: () => Promise.resolve({ meta: META, data: { book: BOOK, positions: [], constraints: [], cost_model_label: "", practice: null,
      profile: {}, entries_note: "", conditions: [], proposal: [] } }),
    ledger: () => Promise.resolve({ meta: META, data: { rows: [], correctable: [], account_id: "a", note: "" } }),
    riskProfiles: () => Promise.resolve({ meta: META, data: { profiles: [], change_note: "" } }),
    security: never, prices: never, questions: never, library: never, marketStatus: never, system: never, layout: never,
  } };
});

import { Home } from "../shell/Home";
import { OverviewPage } from "./Overview";
import { PortfolioPage } from "./Portfolio";
import { StockPage } from "./Stock";
import { ResearchPage } from "./Research";
import { StrategyEvidence, evidenceFor, isDemoApproval, packetAnchor } from "./strategyEvidence";
import { changeSentence, valueChange, valueSeries } from "./overview/valueHistory";

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>{ui}</QueryClientProvider>);
const go = () => undefined;

beforeEach(() => {
  research = { strategies: [], packets: [], approvals: [DEMO_APPROVAL], campaigns: [], current_strategy: STRATEGY };
  mocks.research.mockImplementation(async () => ({ meta: META, data: research }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("1. one dated change on every screen", () => {
  it("builds the series up to the selected report, ignoring later sessions, and states its dates", () => {
    const later = [...HISTORY, { session: "2026-12-01", equity: 99999, report_id: "later" }];
    const pts = valueSeries(later, "2026-10-08", 10000);
    expect(pts).toHaveLength(30);
    expect(pts[pts.length - 1]).toEqual({ date: "2026-10-08", value: 10000 });
    expect(pts.some((p) => p.value === 99999)).toBe(false);
    const c = valueChange(pts)!;
    expect(c.first).toEqual({ date: "2026-08-12", value: 8110 });   // the last 29 of 40 stored values (from the 12th), plus the report's own
    expect(changeSentence(c)).toBe("Change in recorded value, 12 Aug 2026 to 8 Oct 2026, 30 recorded values. Includes deposits and withdrawals, so it is not an investment return.");
    expect(valueSeries(later, "2026-10-08", null)).toEqual([]);   // no stored total: no series, so no change
  });

  it("Home, Overview and Portfolio show the same figure and sentence", async () => {
    const sentence = "Change in recorded value, 12 Aug 2026 to 8 Oct 2026, 30 recorded values. Includes deposits and withdrawals, so it is not an investment return.";
    const figure = "↑ 1,890.00 EGP (+23.30%)";   // 10,000 − 8,110, over 8,110
    wrap(<Home report={REPORT} reportsReady mode="demo" url={{ view: "home" }} go={go} />);
    const w = await screen.findByRole("link", { name: "Overview" });
    expect(await within(w).findByText(figure)).toBeTruthy();
    expect(within(w).getByText(sentence)).toBeTruthy();
    cleanup();
    wrap(<OverviewPage rid="r2" report={REPORT} url={{ view: "overview" }} go={go} theme="dark" mode="demo" />);
    const hero = await screen.findByRole("region", { name: "Portfolio value" });
    expect(await within(hero).findByText(figure)).toBeTruthy();
    expect(within(hero).getByText(sentence)).toBeTruthy();
    cleanup();
    wrap(<PortfolioPage rid="r2" report={REPORT} url={{ view: "portfolio" }} go={go} theme="dark" mode="demo" />);
    const tv = await screen.findByRole("region", { name: "Total value" });
    expect(await within(tv).findByText(figure)).toBeTruthy();
    expect(within(tv).getByText((t) => t.includes(sentence))).toBeTruthy();
    expect(screen.getByRole("group", { name: "Portfolio history range" })).toBeTruthy();
  });

  it("the Overview's large figure is the exact stored value, decimals included", async () => {
    wrap(<OverviewPage rid="r2" report={REPORT} url={{ view: "overview" }} go={go} theme="dark" mode="demo" />);
    const hero = await screen.findByRole("region", { name: "Portfolio value" });
    expect(hero.querySelector(".ob-total .sr-only")?.textContent).toBe("10,000.00 EGP");
    // "10,000" alone is 6 glyphs wide; with ".00" the dot matrix is wider than a rounded figure would be
    const w = Number(hero.querySelector(".ob-total svg.ob-dots")?.getAttribute("width"));
    expect(w).toBeGreaterThan(7 * 35);
  });
});

describe("2. the hero chart says it is not drawn from zero", () => {
  it("captions the band height and uses no Allocation legend colour", async () => {
    wrap(<OverviewPage rid="r2" report={REPORT} url={{ view: "overview" }} go={go} theme="dark" mode="demo" />);
    const hero = await screen.findByRole("region", { name: "Portfolio value" });
    expect(await within(hero).findByText(/not from zero/)).toBeTruthy();
    const stops = [...hero.querySelectorAll("linearGradient stop")].map((s) => (s.getAttribute("stop-color") ?? "").toLowerCase());
    expect(stops).not.toContain("#ffb37a");
    expect(stops).not.toContain("#a9b2ff");
  });
});

describe("3. Stock details leads with the price chart", () => {
  it("keeps the finder closed while a security is shown and names it", async () => {
    wrap(<StockPage rid="r2" report={REPORT} url={{ view: "stock" }} go={go} theme="dark" mode="demo" />);
    const summary = (await screen.findByText(/Find another security/)).closest("summary")!;
    expect(summary.textContent).toContain("Showing T1");
    expect((summary.closest("details") as HTMLDetailsElement).open).toBe(false);
  });
  it("opens the finder when the named security is not in the report", async () => {
    wrap(<StockPage rid="r2" report={REPORT} url={{ view: "stock", stock: "GONE" }} go={go} theme="dark" mode="demo" />);
    const summary = await screen.findByText(/Find a security \(2 in this report\)/);
    expect((summary.closest("details") as HTMLDetailsElement).open).toBe(true);
  });
});

describe("4. the strategy behind a suggestion and its evidence", () => {
  it("labels a demo approval as a demo record and links to the approval record", async () => {
    wrap(<StrategyEvidence report={REPORT} url={{ view: "stock", stock: "S1" }} go={go} />);
    const box = await screen.findByRole("group", { name: "Strategy behind this suggestion" });
    expect(within(box).getByText(STRATEGY)).toBeTruthy();
    expect(await within(box).findByText("Demo approval only.")).toBeTruthy();
    expect(within(box).getByText(/not an owner approval, and no passed gates are recorded for it/)).toBeTruthy();
    expect(within(box).getByText("No recorded test result")).toBeTruthy();
    const link = within(box).getByRole("link", { name: /See the approval record/ });
    expect(link.getAttribute("href")).toBe("?view=research#rs-approvals");
    expect(within(box).queryByRole("link", { name: /result checks/ })).toBeNull();
  });
  it("links to the matching result checks and names the owner's approval", async () => {
    research.packets = [{ packet_id: "pk/1", hypothesis_id: "h", strategy_version: STRATEGY, origin: "REAL", all_passed: true,
      gates: [GATE], approved: true, approvable: false, approvable_reason: "" },
    { packet_id: "other", hypothesis_id: "h", strategy_version: "another", origin: "REAL", all_passed: false, gates: [GATE],
      approved: false, approvable: false, approvable_reason: "" }];
    research.approvals = [{ ...DEMO_APPROVAL, Approval: "apr_1", Origin: "REAL", "Approved by": "Fahd", At: "2026-09-01T10:00:00+00:00", Packet: "pk/1" }];
    wrap(<StrategyEvidence report={REPORT} url={{ view: "stock" }} go={go} />);
    const box = await screen.findByRole("group", { name: "Strategy behind this suggestion" });
    expect(await within(box).findByText("1 of 1")).toBeTruthy();   // only this strategy's result is counted
    expect(within(box).getByText("Approved by Fahd on 1 Sep 2026.")).toBeTruthy();
    expect(within(box).getByRole("link", { name: /See its result checks/ }).getAttribute("href")).toBe(`?view=research#${packetAnchor("pk/1")}`);
  });
  it("says so when the report has no strategy, without reading research", async () => {
    wrap(<StrategyEvidence report={{ ...REPORT, strategy: null }} url={{ view: "stock" }} go={go} />);
    expect(await screen.findByText(/No strategy is attached to this report/)).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });
  it("says so when the research records cannot be read", async () => {
    mocks.research.mockRejectedValue(new Error("offline"));
    wrap(<StrategyEvidence report={REPORT} url={{ view: "stock" }} go={go} />);
    expect(await screen.findByText(/research records could not be read/)).toBeTruthy();
  });
  it("tells demo approvals apart by their stored origin", () => {
    expect(isDemoApproval(DEMO_APPROVAL)).toBe(true);
    expect(isDemoApproval({ ...DEMO_APPROVAL, Origin: "FIXTURE (not evidence)" })).toBe(true);
    expect(isDemoApproval({ ...DEMO_APPROVAL, Origin: "REAL" })).toBe(false);
    const ev = evidenceFor(STRATEGY, { packets: [], approvals: [DEMO_APPROVAL, { ...DEMO_APPROVAL, Strategy: "x" }] });
    expect(ev.approvals).toHaveLength(1);
    expect(ev.ownerApproval).toBeNull();
    expect(ev.demoApproval).not.toBeNull();
  });
  it("Research lands on an anchor announced after its records are already shown (a second visit)", async () => {
    window.history.replaceState(null, "", "/?view=research");
    wrap(<ResearchPage mode="demo" url={{ view: "research" }} go={go} />);
    await screen.findByRole("region", { name: "Strategy used by the daily report" });
    expect(document.activeElement?.id).not.toBe("rs-approvals");
    window.history.replaceState(null, "", "/?view=research#rs-approvals");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(document.activeElement?.id).toBe("rs-approvals");
    window.history.replaceState(null, "", "/");
  });
  it("Research counts owner approvals only and marks the demo record", async () => {
    wrap(<ResearchPage mode="demo" url={{ view: "research" }} go={go} />);
    const hero = await screen.findByRole("region", { name: "Strategy used by the daily report" });
    expect(within(hero).getByText("Owner approvals").previousSibling?.textContent).toBe("0");
    expect(within(hero).getByText(/Not counted: 1 demo approval/)).toBeTruthy();
    expect(within(hero).getByText(/Its approval is a demo record/)).toBeTruthy();
    expect(within(hero).queryByText("Approvals")).toBeNull();
    expect(screen.getByText("Demo record")).toBeTruthy();
  });
});

describe("5. the home puts Stock details and Research right after the portfolio", () => {
  it("orders the widgets for reading, keyboard and phone alike", async () => {
    wrap(<Home report={REPORT} reportsReady mode="demo" url={{ view: "home" }} go={go} />);
    await screen.findByRole("link", { name: "Overview" });
    const names = [...document.querySelectorAll("a.aq-widget h2")].map((h) => h.textContent?.trim());
    expect(names).toEqual(["Overview", "Portfolio", "Stock details", "Research", "Market data", "Collection", "Data & system", "Advanced workspace", "Terminal", "AER Live"]);
  });
  it("calls a strategy used through a demo approval what it is", async () => {
    wrap(<Home report={REPORT} reportsReady mode="demo" url={{ view: "home" }} go={go} />);
    const w = await screen.findByRole("link", { name: "Research" });
    expect(await within(w).findByText(`${STRATEGY} · demo approval, no gate evidence`)).toBeTruthy();
    expect(within(w).queryByText("Approved strategy")).toBeNull();
  });
});
