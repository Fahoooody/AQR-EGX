// @vitest-environment jsdom
// A daily-lane/2 buy that settled cash cannot fund yet is shown as a conditional target with its funding reason, never
// as an executable suggestion (audit of 2423501, F3). Only the network reads are replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const BOOK = { equity: "10000", available_cash: "0", holdings_value: "0", cash_settled: "0", pending_net: "10000",
  receivables: "0", realized_pnl: "0", fees_total: "0", positions: 0, warnings: [] };
const FUNDING = "FUNDING: the target buys need EGP 10000.00 more settled cash than is available now (available EGP 0, "
  + "reserve EGP 0.00); pending proceeds: EGP 10000 settles on 2026-03-08";
const PORTFOLIO = { meta: META, data: { book: BOOK, positions: [], constraints: [], cost_model_label: "", practice: null,
  profile: {}, entries_note: "", conditions: [FUNDING],
  proposal: [{ security_id: "SEC_X", ticker: "X", current_qty: "0", target_qty: "0", est_price: "10", est_cost: "0",
    reason: "BUY value target EGP 5000.00 (about 499 shares): CONDITIONAL target, not executable now",
    funding: "UNFUNDED", target_value: "5000.00", unfunded_value: "5000.00" }] } };

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    portfolio: () => Promise.resolve(PORTFOLIO),
    securities: () => Promise.resolve({ meta: META, data: { total: 0, securities: [] } }),
    ledger: () => Promise.resolve({ meta: META, data: { rows: [], correctable: [], account_id: "a", note: "" } }),
    equity: () => Promise.resolve({ meta: META, data: [] }),
    riskProfiles: () => Promise.resolve({ meta: META, data: { profiles: [], change_note: "" } }),
  } };
});

import { Portfolio } from "../schemas";
import type { TReportRef } from "../schemas";
import { PortfolioPage } from "./Portfolio";

const REPORT = { report_id: "rep_1", as_of_session: "2026-03-05", issued_at: "2026-03-05T18:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true } as TReportRef;

afterEach(cleanup);

describe("funding of suggested buys", () => {
  it("shows an unfunded target as conditional, with the funding and settlement reason", async () => {
    render(<QueryClientProvider client={new QueryClient()}>
      <PortfolioPage rid="rep_1" report={REPORT} url={{ view: "portfolio" }} go={() => undefined} theme="light" mode="demo" />
    </QueryClientProvider>);
    expect(await screen.findByText("Conditional: no settled cash yet")).toBeTruthy();
    expect(screen.getByText(FUNDING)).toBeTruthy();
  });

  it("parses a report written before the funding fields", () => {
    const old = { ...PORTFOLIO.data, conditions: undefined,
      proposal: [{ security_id: "S", ticker: "S", current_qty: "1", target_qty: "2", est_price: "1", est_cost: "2", reason: "r" }] };
    const parsed = Portfolio.parse(old);
    expect(parsed.conditions).toEqual([]);
    expect(parsed.proposal).toHaveLength(1);
    expect(parsed.proposal[0]?.funding).toBeUndefined();
  });
});
