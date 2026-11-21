// @vitest-environment jsdom
// The simple Stock page never shows another security in place of the one the address named (review of the F4 repair): a
// security that is not in the report, or a value that is not a valid identifier, is shown as unavailable and nothing is
// loaded for another security; only an address with no security falls back to the first one. Network layer mocked.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UrlState } from "../lib";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: [], context: "REPORT_SNAPSHOT",
  generated_at: "2026-10-08T00:00:00Z", report: null, notes: [] };
const card = (security_id: string, ticker: string) => ({ security_id, ticker, name_en: `${ticker} Co`, name_ar: null,
  display_name: `${ticker} Co`, action: "HOLD", action_label: "Hold", action_explain: "", price: "10", currency: "EGP",
  price_session: "2025-08-18", price_status: "CURRENT", held_shares: null, net_opportunity: null, forecast_available: false,
  risk_level: null, reasons: [] });
const CARDS = [card("SEC_A", "AAA"), card("SEC_B", "BBB")];
const detailCalls: string[] = [];
let numericFactsHandler: (params?: { security_id?: string }) => Promise<{ meta: typeof META; data: Record<string, unknown> }> = () =>
  Promise.resolve({ meta: META, data: { as_of: null, excluded_other_origin: 0, notes: [], confirmed: [], proposals: [], events: [] } });

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api,
    securities: () => Promise.resolve({ meta: META, data: { securities: CARDS, total: 2 } }),
    security: (_rid: string, sid: string) => { detailCalls.push(sid); return new Promise(() => undefined); },   // stays loading
    prices: () => new Promise(() => undefined),
    numericFacts: (params?: { security_id?: string }) => numericFactsHandler(params),
  } };
});

import { SecurityPanel, StockPage } from "./Stock";

const REPORT = { report_id: "rep_1", as_of_session: "2025-08-18", issued_at: "2025-08-18T14:00:00Z", origin: "DEMO",
  profile_id: "balanced", profile_label: "Balanced", profile_version: "1", strategy: null, clock: null, is_latest: true };

function Harness({ initial }: { initial: UrlState }) {
  const [url, setUrl] = useState<UrlState>(initial);
  return <StockPage rid="rep_1" report={REPORT} url={url} go={(p) => setUrl((u) => ({ ...u, ...p }))} theme="light" mode="demo" />;
}

function mount(initial: UrlState) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><Harness initial={initial} /></QueryClientProvider>);
}

beforeEach(() => { detailCalls.length = 0; });
afterEach(cleanup);

describe("simple Stock page: the named security or an explicit 'not available'", () => {
  it("a security that is not in this report is shown as unavailable, and no other security is loaded", async () => {
    mount({ view: "stock", stock: "NOT_IN_REPORT" });
    expect(await screen.findByText(/NOT_IN_REPORT is not in this report/)).toBeTruthy();
    expect(detailCalls).toEqual([]);
  });

  it("a value that is not a valid identifier is shown as unavailable, and no other security is loaded", async () => {
    mount({ view: "stock", invalid: ["stock"] });
    expect(await screen.findByText(/not a valid identifier/)).toBeTruthy();
    expect(detailCalls).toEqual([]);
  });

  it("without a security in the address the first one is shown (positive control)", async () => {
    mount({ view: "stock" });
    await screen.findByRole("heading", { name: "Stock details" });
    expect(detailCalls).toEqual(["SEC_A"]);
  });

  it("picking a security from the finder replaces the unavailable one", async () => {
    const u = userEvent.setup();
    mount({ view: "stock", stock: "NOT_IN_REPORT" });
    await screen.findByText(/NOT_IN_REPORT is not in this report/);
    await u.click(screen.getByText("BBB"));
    expect(detailCalls).toEqual(["SEC_B"]);
    expect(screen.queryByText(/is not in this report/)).toBeNull();
  });
});

const DETAIL_STUB = {
  card: card("sec_cib_comi_synth", "COMI"),
  recommendation_reasons: [],
  proposed_qty_change: null,
  cost_model_label: "Modeled",
  modeled_round_trip: null,
  primary_horizon: 20,
  forecasts: [],
  forecast_note: "",
  calibration: null,
  confidence_label: "Unverified",
  confidence_explain: "",
  risk: { label: "Moderate", explain: "", volatility_ann: null, downside_q05_20d: null, concentration: null, days_to_exit: null, vetoes: [] },
  exit_conditions: [],
  news: [],
  technical: {},
} as unknown as import("../schemas").TSecurityDetail;

function mountPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><SecurityPanel d={DETAIL_STUB} rid="rep_1" theme="light" /></QueryClientProvider>);
}

describe("Stock Detail earnings evidence & provenance (T-105)", () => {
  it("verified state: keyboard opens provenance with filing link, page, period, basis, unit, and status", async () => {
    const u = userEvent.setup();
    numericFactsHandler = () => Promise.resolve({
      meta: META,
      data: {
        as_of: "2026-05-15T12:00:00Z",
        excluded_other_origin: 0,
        notes: [],
        confirmed: [{
          fact_id: "fact_synth_cib_2026q1_np_v1",
          issuer_id: "iss_cib_egx_synth",
          security_id: "sec_cib_comi_synth",
          metric_name: "net_profit_for_the_period",
          period_start: "2026-01-01",
          period_end: "2026-03-31",
          fiscal_period_label: "2026Q1",
          reporting_basis: "CONSOLIDATED",
          currency: "EGP",
          unit_multiplier: 1000,
          raw_numeric_value: 17822042,
          sign: 1,
          signed_value: 17822042,
          scaled_value: 17822042000,
          extraction_method: "OCR_PROPOSAL",
          document_id: "doc_synth_cib_2026q1_consolidated_r1",
          document_revision: 1,
          page_number: 4,
          table_or_section_id: "condensed_consolidated_interim_income_statement",
          row_label: "Net profit for the period",
          column_label: "Mar. 31, 2026 (EGP Thousands)",
          raw_cell_text: "17,822,042",
          release_ts: "2026-05-12T08:00:00Z",
          observed_ts: "2026-05-12T09:00:00Z",
          verified_at: "2026-05-12T10:00:00Z",
          source_url: "https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf#page=4",
          document_sha256: null,
          revision_number: 1,
          supersedes_fact_id: null,
          second_checker_id: "independent_reviewer_a",
          evidence_sha256: "abcdef0123456789abcdef0123456789",
          origin: "FIXTURE",
          recorded_at: "2026-05-12T10:00:00Z",
        }],
        proposals: [],
        events: [],
      },
    });
    mountPanel();
    const btn = await screen.findByRole("button", { name: /Net profit for the period/i });
    expect(btn.getAttribute("aria-expanded")).toBe("false");
    btn.focus();
    await u.keyboard("{Enter}");
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    const region = screen.getByRole("region", { name: /Provenance for Net profit for the period/i });
    const link = region.querySelector("a");
    expect(link?.getAttribute("href")).toBe("https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf#page=4");
    expect(region.textContent).toContain("Page 4");
    expect(region.textContent).toContain("2026Q1");
    expect(region.textContent).toContain("CONSOLIDATED");
    expect(region.textContent).toContain("EGP thousands");
    expect(region.textContent).toContain("Verified");
    await u.keyboard("{Escape}");
    expect(btn.getAttribute("aria-expanded")).toBe("false");
  });

  it("pending state: shows pending status and provenance without promoting to confirmed", async () => {
    const u = userEvent.setup();
    numericFactsHandler = () => Promise.resolve({
      meta: META,
      data: {
        as_of: null,
        excluded_other_origin: 0,
        notes: [],
        confirmed: [],
        proposals: [{
          fact_id: "fact_synth_cib_2026q1_np_v2_pending",
          issuer_id: "iss_cib_egx_synth",
          security_id: "sec_cib_comi_synth",
          metric_name: "net_profit_for_the_period",
          period_start: "2026-01-01",
          period_end: "2026-03-31",
          fiscal_period_label: "2026Q1",
          reporting_basis: "CONSOLIDATED",
          currency: "EGP",
          unit_multiplier: 1000,
          raw_numeric_value: 17910000,
          sign: 1,
          extraction_method: "OCR_PROPOSAL",
          document_id: "doc_synth_cib_2026q1_r2",
          document_revision: 2,
          page_number: 4,
          table_or_section_id: "income_statement",
          row_label: "Net profit for the period",
          column_label: "Mar. 31, 2026",
          raw_cell_text: "17,910,000",
          release_ts: "2026-05-18T08:00:00Z",
          observed_ts: "2026-05-18T09:00:00Z",
          source_url: "https://example.invalid/synthetic/cib-2026q1-restatement-v2.pdf#page=4",
          document_sha256: null,
          revision_number: 2,
          supersedes_fact_id: "fact_synth_cib_2026q1_np_v1",
          status: "CANDIDATE",
          reasons: ["SECOND_CHECK_REQUIRED"],
          origin: "FIXTURE",
          recorded_at: "2026-05-18T09:05:00Z",
          benchmark_raw_cell_text: "17,910,000",
          benchmark_expected_signed_value: 17910000,
          second_checker_id: null,
        }],
        events: [],
      },
    });
    mountPanel();
    expect(await screen.findByText(/Pending independent second check/i)).toBeTruthy();
    const btn = screen.getByRole("button", { name: /Net profit for the period/i });
    await u.click(btn);
    const region = screen.getByRole("region", { name: /Provenance for Net profit for the period/i });
    expect(region.textContent).toContain("Pending verification");
    expect(region.textContent).toContain("SECOND_CHECK_REQUIRED");
  });

  it("pending loss state: negative raw value with sign=-1 stays negative and applies unit_multiplier once", async () => {
    numericFactsHandler = () => Promise.resolve({
      meta: META,
      data: {
        as_of: null,
        excluded_other_origin: 0,
        notes: [],
        confirmed: [],
        proposals: [{
          fact_id: "fact_synth_cib_2026q1_nci_loss_pending",
          issuer_id: "iss_cib_egx_synth",
          security_id: "sec_cib_comi_synth",
          metric_name: "non_controlling_interest",
          period_start: "2026-01-01",
          period_end: "2026-03-31",
          fiscal_period_label: "2026Q1",
          reporting_basis: "CONSOLIDATED",
          currency: "EGP",
          unit_multiplier: 1000,
          raw_numeric_value: -43,
          sign: -1,
          extraction_method: "OCR_PROPOSAL",
          document_id: "doc_synth_cib_2026q1_consolidated_r1",
          document_revision: 1,
          page_number: 4,
          table_or_section_id: "condensed_consolidated_interim_income_statement",
          row_label: "Non-Controlling Interest",
          column_label: "Mar. 31, 2026 (EGP Thousands)",
          raw_cell_text: "(43)",
          release_ts: "2026-05-12T08:00:00Z",
          observed_ts: "2026-05-12T09:00:00Z",
          source_url: "https://www.rns-pdf.londonstockexchange.com/rns/9499D_1-2026-5-12.pdf#page=4",
          document_sha256: null,
          revision_number: 1,
          supersedes_fact_id: null,
          status: "CANDIDATE",
          reasons: ["SECOND_CHECK_REQUIRED"],
          origin: "FIXTURE",
          recorded_at: "2026-05-12T09:05:00Z",
          benchmark_raw_cell_text: "(43)",
          benchmark_expected_signed_value: -43,
          second_checker_id: null,
        }],
        events: [],
      },
    });
    mountPanel();
    const btn = await screen.findByRole("button", { name: /Non-Controlling Interest/i });
    expect(btn.textContent).toContain("-43,000 EGP");
    expect(btn.textContent).not.toContain("-43,000,000");
  });

  it("unavailable state: explicitly shows unavailable when no figures exist", async () => {
    numericFactsHandler = () => Promise.resolve({
      meta: META,
      data: { as_of: null, excluded_other_origin: 0, notes: [], confirmed: [], proposals: [], events: [] },
    });
    mountPanel();
    expect(await screen.findByText(/No source-verified or pending earnings figures are stored/i)).toBeTruthy();
  });

  it("T-106 report-backed Stock Detail: stale price states date and unresolved reason without claiming no-trade or suspension", async () => {
    const staleDetail = {
      ...DETAIL_STUB,
      card: { ...DETAIL_STUB.card, price_session: "2025-08-10", price_status: "STALE" },
    } as unknown as import("../schemas").TSecurityDetail;
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SecurityPanel d={staleDetail} rid="rep_1" theme="light" /></QueryClientProvider>);
    expect(await screen.findByText(/closing price on 10 Aug 2025/i)).toBeTruthy();
    expect(screen.getByText(/without affirmative dated exchange evidence, the reason \(no trades, suspension, or missing capture\) is unresolved/i)).toBeTruthy();
  });
});
