// @vitest-environment jsdom
// After the selected report changes, the transaction forms never offer the previous report's securities while the new
// report's securities are loading (integration review finding I1). Only the network reads are replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setJournalStore } from "../pendingJournal";
import type { TReportRef } from "../schemas";
import { MemoryJournal } from "../testing/journalStore";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const BOOK = { equity: "0", available_cash: "0", holdings_value: "0", cash_settled: "0", pending_net: "0",
  receivables: "0", realized_pnl: "0", fees_total: "0", positions: 0, warnings: [] };
const PORTFOLIO = { meta: META, data: { book: BOOK, positions: [], constraints: [], cost_model_label: "", practice: null,
  profile: {}, entries_note: "", conditions: [], proposal: [] } };

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    session: () => Promise.resolve({ meta: META, data: { token: "t", mode: "demo", home_name: "demo", home_id: "home_demo",
      version: "1", write_actions: ["record-cash", "record-fill", "record-correction"] } }),
    portfolio: () => Promise.resolve(PORTFOLIO),
    // rep_1 lists OLDCO; rep_2's securities never arrive, so the page is caught mid-switch
    securities: (rid: string) => rid === "rep_1"
      ? Promise.resolve({ meta: META, data: { total: 1, securities: [{ security_id: "SEC_OLD", ticker: "OLDCO",
        display_name: "Old Company", name_en: "Old Company", name_ar: null }] } })
      : new Promise(() => undefined),
    ledger: () => Promise.resolve({ meta: META, data: { rows: [], correctable: [], account_id: "a", note: "" } }),
    equity: () => Promise.resolve({ meta: META, data: [] }),
    riskProfiles: () => Promise.resolve({ meta: META, data: { profiles: [], change_note: "" } }),
    scannerPortfolio: () => Promise.resolve({ meta: META, data: { positions: {}, cash_egp: 0, excluded_tickers: [], trades: [] } }),
    trackerPerformance: () => Promise.resolve({ meta: META, data: { performance_basis: "EMPTY", rows: [], trades: [], nav_series: [], total_equity_egp: 0, market_value_egp: 0, cash_egp: 0, unrealized_pnl_egp: 0, realized_pnl_egp: 0, total_pnl_egp: 0, total_fees_egp: 0, dividends_received_egp: 0, net_contributions_egp: 0, closed_trades_count: 0, trades_count: 0, methodology_note: "" } }),
  } };
});

import { PortfolioPage } from "./Portfolio";

const report = (id: string, session: string) => ({ report_id: id, as_of_session: session, issued_at: `${session}T18:00:00Z`,
  origin: "DEMO", profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null,
  is_latest: id === "rep_2" }) as TReportRef;

beforeEach(() => { setJournalStore(new MemoryJournal()); });
afterEach(cleanup);

describe("report switch on the Portfolio page", () => {
  it("drops the previous report's securities from the forms when another report is selected", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const page = (id: string, session: string) => <QueryClientProvider client={client}>
      <PortfolioPage rid={id} report={report(id, session)} url={{ view: "portfolio" }} go={() => undefined} theme="light" mode="demo" />
    </QueryClientProvider>;
    const { container, rerender } = render(page("rep_1", "2026-03-05"));
    await vi.waitFor(() => expect(container.querySelector("option[value='SEC_OLD']")).not.toBeNull());
    rerender(page("rep_2", "2026-03-06"));
    await screen.findByText(/Loading the report's securities/);
    expect(container.querySelector("option[value='SEC_OLD']")).toBeNull();
  });

  it("switches to the unified Tracked Book & Journal tab", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <PortfolioPage rid="rep_1" report={report("rep_1", "2026-03-05")} url={{ view: "portfolio" }} go={() => undefined} theme="light" mode="demo" />
      </QueryClientProvider>,
    );
    const tab = await screen.findByRole("tab", { name: /Tracked Book & Journal/ });
    fireEvent.click(tab);
    expect(tab.getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByRole("heading", { name: /Tracked Book Attribution/ })).toBeTruthy();
  });
});
