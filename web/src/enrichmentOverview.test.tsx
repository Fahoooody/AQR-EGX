// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EnrichmentOverviewSection } from "./pages/EnrichmentOverview";
import { TERMINAL_PANEL_COUNT } from "./terminal/meta";
import { PANELS } from "./terminal/registry";
import { ErrorBoundary } from "./ui";
import type {
  TCorporateActionsOverviewOut,
  TDisclosuresOverviewOut,
  TFundamentalsOverviewOut,
  TMacroOverviewOut,
  TMeta,
  TReconciliationOverviewOut,
} from "./schemas";

const UNAVAILABLE_CORP: TCorporateActionsOverviewOut = {
  status: "UNAVAILABLE",
  admission: "RESEARCH_ONLY",
  production_eligible: false,
  admits_financial_figures: false,
  generated_at_utc: null,
  sources: {},
  upcoming_events: [],
  past_events: [],
  official_actions: [],
  stockanalysis_summary: { status: null, updated_at_utc: null, tickers_tracked: 0, tickers_with_history: 0, total_dividend_rows: 0, dividends: [] },
  eodhd_splits: {},
};

const UNAVAILABLE_FUND: TFundamentalsOverviewOut = {
  status: "UNAVAILABLE",
  admission: "RESEARCH_ONLY",
  production_eligible: false,
  admits_financial_figures: false,
  fetched_at_utc: null,
  row_count: 0,
  filtered_count: 0,
  rows: [],
};

const REAL_META: TMeta = {
  api_version: "egx-api/1",
  mode: "real",
  demo: false,
  origins: ["REAL"],
  context: "RESEARCH",
  generated_at: "2026-11-29T08:30:00Z",
  report: null,
  notes: [],
};

const DEMO_META: TMeta = { ...REAL_META, mode: "demo", demo: true, origins: ["DEMO", "FIXTURE"] };

function wrap(ui: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

afterEach(cleanup);

describe("EnrichmentOverviewSection", () => {
  it("renders populated macro, disclosure tag filtering, and reconciliation conflicts with safety labels", async () => {
    const macro: TMacroOverviewOut = {
      status: "OK",
      admission: "RESEARCH_ONLY",
      production_eligible: false,
      observation_count: 482,
      latest_by_indicator: [
        {
          source: "WORLD_BANK_V2",
          source_tier: "OFFICIAL_MULTILATERAL_API",
          indicator: "FR.INR.LEND",
          indicator_name: "Lending interest rate (%)",
          country_or_pair: "EGY",
          source_period: "2024",
          value_decimal: "24.29",
          unit: "%",
          recorded_at_utc: "2026-11-28T14:00:00+00:00",
          available_at_utc: null,
          raw_sha256: "a".repeat(64),
        },
        {
          source: "OPEN_ER_API_V6",
          source_tier: "PUBLIC_FX_AGGREGATOR_UNVERIFIED_PRIMARY",
          indicator: "EGP_USD_MID",
          indicator_name: "EGP per USD mid rate (open.er-api.com)",
          country_or_pair: "USD/EGP",
          source_period: "Sat, 28 Nov 2026 00:02:31 +0000",
          value_decimal: "54.820000",
          unit: "EGP",
          recorded_at_utc: "2026-11-28T17:31:15+00:00",
          available_at_utc: null,
          raw_sha256: "b".repeat(64),
        },
      ],
    };

    const allDisc: TDisclosuresOverviewOut = {
      status: "OK",
      admission: "RESEARCH_ONLY",
      admits_financial_figures: false,
      total_sightings: 220,
      counts_by_primary_tag: { FINANCIAL_RESULTS: 14, DIVIDEND: 5 },
      samples: [
        {
          code: 298645,
          primary_tag: "FINANCIAL_RESULTS",
          tags: ["FINANCIAL_RESULTS"],
          source_time_label: "2026-11-26T11:52:19",
          title_en: "COMI Reports Q3 Financial Results",
          title_ar: "نتائج أعمال البنك التجاري الدولي",
          recorded_at_utc: "2026-11-28T10:00:00Z",
          status: "PROVISIONAL",
          admits_financial_figures: false,
        },
      ],
    };

    const divDisc: TDisclosuresOverviewOut = {
      ...allDisc,
      samples: [
        {
          code: 298700,
          primary_tag: "DIVIDEND",
          tags: ["DIVIDEND"],
          source_time_label: "2026-10-29T10:00:00",
          title_en: "ETEL Cash Coupon Distribution",
          title_ar: "توزيع كوبون نقدي",
          recorded_at_utc: "2026-11-29T08:25:00Z",
          status: "PROVISIONAL",
          admits_financial_figures: false,
        },
      ],
    };

    const recon: TReconciliationOverviewOut = {
      status: "OK",
      admission: "RESEARCH_ONLY",
      infers_exchange_closure: false,
      snapshot_file: "market_snapshot_20261128T173148Z.json",
      stocks_compared: 39,
      totals_by_status: {
        MATCH: 5759,
        ROUNDING_DIFF: 673,
        SPLIT_OR_BASIS_DIFF: 12,
        PRICE_CONFLICT: 21,
        PRIMARY_MISSING_SECONDARY_PRESENT: 2041,
      },
      stocks: [
        {
          isin: "EGS38311C019",
          symbol: "WKOL.CA",
          eodhd_symbol: "WKOL.EGX",
          official_bars: 100,
          eodhd_bars: 242,
          total_dates: 260,
          counts: { MATCH: 88 },
          conflict_count: 12,
          sample_conflicts: [
            {
              session_date: "2026-06-15",
              status: "SPLIT_OR_BASIS_DIFF",
              primary_close: "15.00",
              secondary_close: "10.00",
              ratio: "1.5000",
            },
          ],
          load_errors: [],
        },
        {
          isin: "EGS745L1C014",
          symbol: "LUTS.CA",
          eodhd_symbol: "LUTS.EGX",
          official_bars: 80,
          eodhd_bars: 242,
          total_dates: 250,
          counts: { ROUNDING_DIFF: 60 },
          conflict_count: 17,
          sample_conflicts: [
            {
              session_date: "2026-07-01",
              status: "PRICE_CONFLICT",
              primary_close: "1.20",
              secondary_close: "1.45",
              ratio: "0.8276",
            },
          ],
          load_errors: [],
        },
      ],
    };

    const loadDisclosures = vi.fn(async (params?: { tag?: string }) => ({
      meta: REAL_META,
      data: params?.tag === "DIVIDEND" ? divDisc : allDisc,
    }));

    const corp: TCorporateActionsOverviewOut = {
      ...UNAVAILABLE_CORP,
      status: "OK",
      upcoming_events: [
        {
          source: "FOUDALENS",
          section: "UPCOMING",
          event_date: "2026-11-30",
          status_label: "Pays out",
          event_type: "Cash dividend",
          action_type: null,
          ticker: "MPCI",
          amount_text: "17.5 EGP",
          amount_decimal: "17.5",
          currency: "EGP",
          details: "Coupon 22",
          title_en: null,
          title_ar: null,
          coupon_number: null,
          code: null,
          egx_news_code: null,
          href: "/en/stock/MPCI.CA",
          recorded_at_utc: null,
          content_sha256: null,
        },
      ],
      official_actions: [
        {
          source: "EGX_OFFICIAL",
          section: null,
          event_date: "2026-11-26",
          status_label: null,
          event_type: null,
          action_type: "STOCK_DIVIDEND_BONUS",
          ticker: "MPRC",
          amount_text: null,
          amount_decimal: null,
          currency: null,
          details: null,
          title_en: "MPRC Declares Stock Dividends",
          title_ar: "المصرية لمدينة الانتاج",
          coupon_number: null,
          code: 298648,
          egx_news_code: null,
          href: null,
          recorded_at_utc: "2026-11-26T12:00:00Z",
          content_sha256: "sha_mprc",
        },
      ],
      stockanalysis_summary: {
        status: "OK",
        updated_at_utc: "2026-11-29T12:00:00Z",
        tickers_tracked: 1,
        tickers_with_history: 1,
        total_dividend_rows: 4,
        dividends: [
          {
            ticker: "COMI",
            yield: "4.83%",
            annual: "6.00 EGP",
            exdiv: "Apr 7, 2026",
            frequency: "Annual",
            payout_ratio: "34.89%",
            growth: "164.00%",
            history_count: 1,
            history: [{ ex_date: "2026-04-07", amount_raw: "6.000 EGP", amount_decimal: "6.000", currency: "EGP", declared_date: null, record_date: "2026-04-08", pay_date: "2026-04-09" }],
          },
        ],
      },
    };
    const fund: TFundamentalsOverviewOut = {
      ...UNAVAILABLE_FUND,
      status: "OK",
      row_count: 298,
      filtered_count: 1,
      rows: [
        {
          symbol: "COMI",
          description: "CIB Egypt",
          close: 125.12,
          change_pct: 1.2,
          volume: 875091,
          market_cap_basic: 423088449646,
          dividend_yield_recent: 4.8,
          dps_annual_fy: 6.0,
          earnings_release_date: "2026-11-10",
          earnings_release_next_date: "2027-02-24",
          price_earnings_ttm: 6.34,
          price_book_fq: 1.65,
          return_on_equity: 29.23,
          shares_outstanding: 3405140000,
          sector: "Finance",
          industry: "Regional Banks",
        },
      ],
    };

    wrap(
      <EnrichmentOverviewSection
        loadMacro={async () => ({ meta: REAL_META, data: macro })}
        loadDisclosures={loadDisclosures}
        loadReconciliation={async () => ({ meta: REAL_META, data: recon })}
        loadCorporateActions={async () => ({ meta: REAL_META, data: corp })}
        loadFundamentals={async () => ({ meta: REAL_META, data: fund })}
      />,
    );

    expect(await screen.findByText("FR.INR.LEND")).toBeTruthy();
    expect(screen.getByText("EGP_USD_MID")).toBeTruthy();
    expect(screen.getAllByText("RESEARCH_ONLY").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("PROVISIONAL")).toBeTruthy();
    expect(screen.getByText("Not production eligible")).toBeTruthy();
    expect(screen.getByText("Does not admit financial figures")).toBeTruthy();
    expect(screen.getByText("Does not infer exchange closure")).toBeTruthy();
    expect(screen.getByText("COMI Reports Q3 Financial Results").getAttribute("dir")).toBe("auto");
    const arHeading = screen.getByText("نتائج أعمال البنك التجاري الدولي");
    expect(arHeading.getAttribute("lang")).toBe("ar");
    expect(arHeading.getAttribute("dir")).toBe("rtl");
    expect(screen.getByText("WKOL.CA")).toBeTruthy();
    expect(screen.getByText("LUTS.CA")).toBeTruthy();
    expect(screen.getByText("5759")).toBeTruthy();

    const divBtn = screen.getByRole("button", { name: "DIVIDEND (5)" });
    expect(divBtn.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(divBtn);
    await waitFor(() => {
      expect(screen.getByText("ETEL Cash Coupon Distribution")).toBeTruthy();
    });
    expect(screen.getByRole("button", { name: "DIVIDEND (5)" }).getAttribute("aria-pressed")).toBe("true");
    expect(loadDisclosures).toHaveBeenCalledWith({ tag: "DIVIDEND", limit: 50 });

    expect(screen.getByText("17.5 EGP")).toBeTruthy();
    expect(screen.getByText("CIB Egypt")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Multi-year dividends" }));
    expect(await screen.findByText(/6\.00 EGP/)).toBeTruthy();
  });

  it("degrades cleanly on UNAVAILABLE, NO_OFFICIAL_SNAPSHOT, INVALID, and load_errors", async () => {
    const unavailableMacro: TMacroOverviewOut = {
      status: "UNAVAILABLE",
      admission: "RESEARCH_ONLY",
      production_eligible: false,
      observation_count: 0,
      latest_by_indicator: [],
    };
    const unavailableDisc: TDisclosuresOverviewOut = {
      status: "UNAVAILABLE",
      admission: "RESEARCH_ONLY",
      admits_financial_figures: false,
      total_sightings: 0,
      counts_by_primary_tag: {},
      samples: [],
    };
    const invalidRecon: TReconciliationOverviewOut = {
      status: "INVALID",
      admission: "RESEARCH_ONLY",
      infers_exchange_closure: false,
      snapshot_file: null,
      stocks_compared: 0,
      totals_by_status: {},
      stocks: [],
    };

    wrap(
      <EnrichmentOverviewSection
        loadMacro={async () => ({ meta: DEMO_META, data: unavailableMacro })}
        loadDisclosures={async () => ({ meta: DEMO_META, data: unavailableDisc })}
        loadReconciliation={async () => ({ meta: REAL_META, data: invalidRecon })}
        loadCorporateActions={async () => ({ meta: DEMO_META, data: UNAVAILABLE_CORP })}
        loadFundamentals={async () => ({ meta: DEMO_META, data: UNAVAILABLE_FUND })}
      />,
    );

    expect(await screen.findByText("Macro ledger unavailable in this mode")).toBeTruthy();
    expect(screen.getByText("Disclosure recovery ledger unavailable")).toBeTruthy();
    expect(screen.getByText("Corporate actions summary unavailable")).toBeTruthy();
    expect(screen.getByText("Fundamentals snapshot unavailable")).toBeTruthy();
    expect(screen.getByText(/status: INVALID/)).toBeTruthy();

    cleanup();
    const noSnapRecon: TReconciliationOverviewOut = {
      ...invalidRecon,
      status: "NO_OFFICIAL_SNAPSHOT",
    };
    wrap(
      <EnrichmentOverviewSection
        loadMacro={async () => ({ meta: REAL_META, data: unavailableMacro })}
        loadDisclosures={async () => ({ meta: REAL_META, data: unavailableDisc })}
        loadReconciliation={async () => ({ meta: REAL_META, data: noSnapRecon })}
        loadCorporateActions={async () => ({ meta: REAL_META, data: UNAVAILABLE_CORP })}
        loadFundamentals={async () => ({ meta: REAL_META, data: UNAVAILABLE_FUND })}
        loadAdmissionReadiness={async () => ({
          meta: REAL_META,
          data: {
            status: "UNAVAILABLE",
            admission: "RESEARCH_ONLY",
            production_eligible: false,
            calendar_verified: false,
            canonical_admitted: false,
            generated_at_utc: null,
            snapshot_file: null,
            counts_by_status: {},
            securities: [],
          },
        })}
      />,
    );
    expect(await screen.findByText("No official snapshot available for reconciliation")).toBeTruthy();
    expect(screen.queryByText("Exact MATCH bars")).toBeNull();
  });

  it("renders ErrorBoundary recovery and Retry button on loader error, plus keeps panel count synced", async () => {
    expect(TERMINAL_PANEL_COUNT).toBe(Object.keys(PANELS).length);

    let failed = true;
    const loadMacro = vi.fn(async () => {
      if (failed) throw new Error("network down");
      return {
        meta: REAL_META,
        data: {
          status: "OK",
          admission: "RESEARCH_ONLY",
          production_eligible: false,
          observation_count: 1,
          latest_by_indicator: [],
        },
      };
    });

    wrap(
      <EnrichmentOverviewSection
        loadMacro={loadMacro}
        loadDisclosures={async () => ({
          meta: REAL_META,
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", admits_financial_figures: false, total_sightings: 0, counts_by_primary_tag: {}, samples: [] },
        })}
        loadReconciliation={async () => ({
          meta: REAL_META,
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", infers_exchange_closure: false, snapshot_file: null, stocks_compared: 0, totals_by_status: {}, stocks: [] },
        })}
        loadCorporateActions={async () => ({ meta: REAL_META, data: UNAVAILABLE_CORP })}
        loadFundamentals={async () => ({ meta: REAL_META, data: UNAVAILABLE_FUND })}
        loadAdmissionReadiness={async () => ({
          meta: REAL_META,
          data: {
            status: "UNAVAILABLE",
            admission: "RESEARCH_ONLY",
            production_eligible: false,
            calendar_verified: false,
            canonical_admitted: false,
            generated_at_utc: null,
            snapshot_file: null,
            counts_by_status: {},
            securities: [],
          },
        })}
      />,
    );

    const retryBtn = await screen.findByRole("button", { name: "Retry" });
    failed = false;
    fireEvent.click(retryBtn);
    expect(await screen.findByText("Stored observations")).toBeTruthy();

    function Boom(): React.ReactElement {
      throw new Error("boom");
    }
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    try {
      wrap(<ErrorBoundary><Boom /></ErrorBoundary>);
      expect(screen.getByRole("alert")).toBeTruthy();
      expect(screen.getByText(/unexpected error/i)).toBeTruthy();
    } finally {
      spy.mockRestore();
    }
  });
});
