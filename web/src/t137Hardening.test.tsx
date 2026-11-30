// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { EnrichmentOverviewSection } from "./pages/EnrichmentOverview";
import { MarketDataPage } from "./pages/MarketData";
import type { TMeta } from "./schemas";
import { HydrogenAgent } from "./shell/HydrogenAgent";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

function meta(): TMeta {
  return {
    api_version: "egx-api/1",
    mode: "real",
    demo: false,
    origins: ["REAL"],
    context: "RESEARCH",
    generated_at: "2026-11-29T18:00:00+00:00",
    report: null,
    notes: [],
  };
}

function renderWithQuery(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("T-137 EnrichmentOverview splits, MACRO pill & admission readiness", () => {
  it("renders MACRO pill, Splits (EODHD) tab, and Research Admission Readiness card", async () => {
    const loadAdm = vi.fn().mockResolvedValue({
      meta: meta(),
      data: {
        status: "OK",
        admission: "RESEARCH_ONLY",
        production_eligible: false,
        calendar_verified: false,
        canonical_admitted: false,
        generated_at_utc: "2026-11-29T18:00:00+00:00",
        snapshot_file: "snap.json",
        counts_by_status: { ELIGIBLE_RESEARCH_ONLY: 1, QUARANTINED_CONFLICT: 1 },
        securities: [
          {
            isin: "EGS60121C018",
            symbol: "COMI",
            status: "ELIGIBLE_RESEARCH_ONLY",
            bar_count: 500,
            official_bars: 500,
            earliest_date: "2024-01-01",
            latest_date: "2026-11-26",
            cross_source_status: "CORROBORATED_WITH_EODHD",
            calendar_verified: false,
            reasons: [],
          },
          {
            isin: "EGS48031C016",
            symbol: "ETEL",
            status: "QUARANTINED_CONFLICT",
            bar_count: 480,
            official_bars: 480,
            earliest_date: "2024-01-01",
            latest_date: "2026-11-26",
            cross_source_status: "CONFLICT_OR_SPLIT_BASIS_DIFF",
            calendar_verified: false,
            reasons: ["cross_source_conflict_or_split_basis"],
          },
        ],
      },
    });

    renderWithQuery(
      <EnrichmentOverviewSection
        loadMacro={vi.fn().mockResolvedValue({
          meta: meta(),
          data: {
            status: "OK",
            admission: "RESEARCH_ONLY",
            production_eligible: false,
            observation_count: 0,
            latest_by_indicator: [],
          },
        })}
        loadDisclosures={vi.fn().mockResolvedValue({
          meta: meta(),
          data: {
            status: "OK",
            admission: "RESEARCH_ONLY",
            admits_financial_figures: false,
            total_sightings: 0,
            counts_by_primary_tag: {},
            samples: [],
          },
        })}
        loadReconciliation={vi.fn().mockResolvedValue({
          meta: meta(),
          data: {
            status: "OK",
            admission: "RESEARCH_ONLY",
            infers_exchange_closure: false,
            snapshot_file: null,
            stocks_compared: 0,
            totals_by_status: {},
            stocks: [],
          },
        })}
        loadCorporateActions={vi.fn().mockResolvedValue({
          meta: meta(),
          data: {
            status: "OK",
            admission: "RESEARCH_ONLY",
            production_eligible: false,
            admits_financial_figures: false,
            generated_at_utc: "2026-11-29T18:00:00+00:00",
            sources: {},
            upcoming_events: [
              {
                source: "FOUDALENS",
                section: "upcoming_events",
                event_date: "2026-12-01",
                status_label: "UPCOMING",
                event_type: "MPC",
                action_type: null,
                ticker: null,
                amount_text: null,
                amount_decimal: null,
                currency: null,
                details: "CBE MPC decision",
                title_en: "CBE MPC decision",
                title_ar: null,
                coupon_number: null,
                code: 101,
                egx_news_code: null,
                href: null,
                recorded_at_utc: null,
                content_sha256: null,
              },
            ],
            past_events: [],
            official_actions: [],
            stockanalysis_summary: {
              status: null,
              updated_at_utc: null,
              tickers_tracked: 0,
              tickers_with_history: 0,
              total_dividend_rows: 0,
              dividends: [],
            },
            eodhd_splits: {
              tickers: {
                COMI: { status: "OK", splits: [{ date: "2025-07-01", split: "2/1" }] },
              },
            },
          },
        })}
        loadFundamentals={vi.fn().mockResolvedValue({
          meta: meta(),
          data: {
            status: "OK",
            admission: "RESEARCH_ONLY",
            production_eligible: false,
            admits_financial_figures: false,
            fetched_at_utc: "2026-11-29T18:00:00+00:00",
            row_count: 0,
            filtered_count: 0,
            rows: [],
          },
        })}
        loadAdmissionReadiness={loadAdm}
      />,
    );

    await waitFor(() => expect(screen.getByText("MACRO")).toBeTruthy());
    expect(screen.getByText("Research Admission Readiness")).toBeTruthy();
    expect(screen.getByText("Calendar UNVERIFIED")).toBeTruthy();
    expect(screen.getByText("Not canonically admitted")).toBeTruthy();
    expect(screen.getByText("No blockers (research only)")).toBeTruthy();
    expect(screen.getByText("QUARANTINED_CONFLICT")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Splits (EODHD)" }));
    await waitFor(() => expect(screen.getByText("2025-07-01")).toBeTruthy());
    expect(screen.getByText("2/1")).toBeTruthy();
  });

  it("handles NO_OFFICIAL_SNAPSHOT cleanly in Research Admission Readiness", async () => {
    renderWithQuery(
      <EnrichmentOverviewSection
        loadMacro={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", production_eligible: false, observation_count: 0, latest_by_indicator: [] },
        })}
        loadDisclosures={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", admits_financial_figures: false, total_sightings: 0, counts_by_primary_tag: {}, samples: [] },
        })}
        loadReconciliation={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", infers_exchange_closure: false, snapshot_file: null, stocks_compared: 0, totals_by_status: {}, stocks: [] },
        })}
        loadCorporateActions={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", production_eligible: false, admits_financial_figures: false, generated_at_utc: null, sources: {}, upcoming_events: [], past_events: [], official_actions: [], stockanalysis_summary: { status: null, updated_at_utc: null, tickers_tracked: 0, tickers_with_history: 0, total_dividend_rows: 0, dividends: [] }, eodhd_splits: {} },
        })}
        loadFundamentals={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "UNAVAILABLE", admission: "RESEARCH_ONLY", production_eligible: false, admits_financial_figures: false, fetched_at_utc: null, row_count: 0, filtered_count: 0, rows: [] },
        })}
        loadAdmissionReadiness={vi.fn().mockResolvedValue({
          meta: meta(),
          data: { status: "NO_OFFICIAL_SNAPSHOT", admission: "RESEARCH_ONLY", production_eligible: false, calendar_verified: false, canonical_admitted: false, generated_at_utc: null, snapshot_file: null, counts_by_status: {}, securities: [] },
        })}
      />,
    );
    await waitFor(() => expect(screen.getByText("No official snapshot yet")).toBeTruthy());
  });
});

describe("T-137 HydrogenAgent retry, markdown formatting & sessionStorage", () => {
  it("clicks Retry after failure, renders bold/code markdown, and restores via sessionStorage", async () => {
    vi.spyOn(api, "agentStatus").mockResolvedValue({
      meta: meta(),
      data: {
        agent_name: "Hydrogen",
        gemini_configured: false,
        key_source: null,
        app_mode: "real",
        private_cloud_tools_enabled: false,
        mode: "local_command",
        model: "gemini-4-hydrogen",
        tools: [],
      },
    });
    vi.spyOn(api, "agentChat")
      .mockRejectedValueOnce(new Error("upstream timeout"))
      .mockResolvedValueOnce({
        meta: meta(),
        data: {
          ok: true,
          session_id: "sess-t137",
          model: "gemini-4-hydrogen",
          mode: "local_command",
          reply: "**Ready**: run `daily_enrichment`.",
          interaction_id: null,
          tool_traces: [],
          ui_actions: [],
        },
      });

    const { unmount } = renderWithQuery(
      <HydrogenAgent open={true} onClose={() => {}} uiContext={{}} onUiAction={() => {}} />,
    );
    const input = await screen.findByLabelText("Command for Hydrogen");
    fireEvent.change(input, { target: { value: "Check admission readiness" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    const retryBtn = await screen.findByRole("button", { name: "Retry" });
    fireEvent.click(retryBtn);

    await waitFor(() => expect(screen.getByText("Ready", { selector: "strong" })).toBeTruthy());
    expect(screen.getByText("daily_enrichment", { selector: "code" })).toBeTruthy();

    unmount();
    renderWithQuery(<HydrogenAgent open={true} onClose={() => {}} uiContext={{}} onUiAction={() => {}} />);
    expect(screen.getByText("Ready", { selector: "strong" })).toBeTruthy();
  });
});

describe("T-137 MarketData SecurityDetail external enrichment", () => {
  it("renders RESEARCH_ONLY fundamentals and corporate action sub-cards on exact ticker match", async () => {
    vi.spyOn(api, "marketStatus").mockResolvedValue({
      meta: meta(),
      data: {
        available: true,
        reason: null,
        built_at_utc: "2026-11-29T17:00:00Z",
        published_at_utc: "2026-11-29T17:00:02Z",
        snapshot_file: "snap.json",
        outcome: null,
        data_status: null,
        collection: [],
        counts: { securities: 1 },
        notes: [],
      },
    } as never);
    vi.spyOn(api, "marketSecurities").mockResolvedValue({
      meta: meta(),
      data: { total: 0, returned: 0, rows: [] },
    } as never);
    vi.spyOn(api, "marketSecurity").mockResolvedValue({
      meta: meta(),
      data: {
        isin: "EGS60182C010",
        name_en: "Commercial International Bank",
        name_ar: null,
        currency: "EGP",
        instrument_type: "EQUITY",
        instrument_type_basis: "MASTER",
        provider_tickers: { egx: "COMI.CA" },
        display_labels: ["Observed"],
        admission: { research_admission: "NOT_ADMITTED", reason: "Collected only." },
        warnings: [],
        latest_quote: null,
        volume: null,
        traded_value: null,
        trade_count: null,
        derived: {},
        history: null,
        financials: [],
        announcements: [],
        corporate_actions: [],
        sources: [],
        states: { missing: [], stale: [], conflicts: [], quarantined: [], failed: [] },
      },
    } as never);
    const fundSpy = vi.spyOn(api, "researchFundamentals").mockResolvedValue({
      meta: meta(),
      data: {
        status: "OK",
        admission: "RESEARCH_ONLY",
        production_eligible: false,
        admits_financial_figures: false,
        fetched_at_utc: "2026-11-29T17:00:00Z",
        row_count: 2,
        filtered_count: 2,
        rows: [
          { symbol: "COMI2", description: "Wrong prefix", close: 1, change_pct: 0, volume: 10, market_cap_basic: 999, dividend_yield_recent: 1, dps_annual_fy: 0.1, earnings_release_date: null, earnings_release_next_date: null, price_earnings_ttm: 99, price_book_fq: 1, return_on_equity: 1, shares_outstanding: 10, sector: "Other", industry: "Other" },
          { symbol: "COMI", description: "CIB", close: 80, change_pct: 1.1, volume: 1000, market_cap_basic: 150000000, dividend_yield_recent: 2.5, dps_annual_fy: 2.0, earnings_release_date: null, earnings_release_next_date: null, price_earnings_ttm: 5.2, price_book_fq: 1.5, return_on_equity: 29.4, shares_outstanding: 3000, sector: "Finance", industry: "Major Banks" },
        ],
      },
    });
    vi.spyOn(api, "researchCorporateActions").mockResolvedValue({
      meta: meta(),
      data: {
        status: "OK",
        admission: "RESEARCH_ONLY",
        production_eligible: false,
        admits_financial_figures: false,
        generated_at_utc: "2026-11-29T17:00:00Z",
        sources: {},
        upcoming_events: [
          { source: "FOUDALENS", section: "upcoming", event_date: "2026-12-05", status_label: "UPCOMING", event_type: "Dividend", action_type: null, ticker: "COMI.CA", amount_text: "2 EGP", amount_decimal: "2.0", currency: "EGP", details: "Cash coupon", title_en: "COMI Coupon", title_ar: null, coupon_number: 1, code: 1, egx_news_code: null, href: null, recorded_at_utc: null, content_sha256: null },
        ],
        past_events: [],
        official_actions: [],
        stockanalysis_summary: {
          status: "OK",
          updated_at_utc: "2026-11-29T17:00:00Z",
          tickers_tracked: 1,
          tickers_with_history: 1,
          total_dividend_rows: 4,
          dividends: [
            { ticker: "COMI", yield: "2.5%", annual: "2.0 EGP", exdiv: "2026-04-10", frequency: "Annual", payout_ratio: "25%", growth: null, history_count: 4, history: [] },
          ],
        },
        eodhd_splits: { tickers: { COMI: { status: "OK", splits: [{ date: "2022-09-14", split: "4/3" }] } } },
      },
    });

    renderWithQuery(
      <MarketDataPage
        mode="real"
        url={{ view: "market", market: "EGS60182C010" }}
        go={() => {}}
        theme="light"
      />,
    );

    await waitFor(() => expect(screen.getByText("External fundamentals enrichment (COMI)")).toBeTruthy());
    expect(fundSpy).toHaveBeenCalledWith({ q: "COMI", limit: 350 });
    expect(screen.getByText("External corporate action enrichment (COMI)")).toBeTruthy();
    expect(screen.getByText("2026-04-10")).toBeTruthy();
    expect(screen.getByText("Finance")).toBeTruthy();
  });
});
