// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { EnrichmentOverviewSection } from "./pages/EnrichmentOverview";
import type { TMeta } from "./schemas";
import { HydrogenAgent } from "./shell/HydrogenAgent";

function meta(): TMeta {
  return {
    api_version: "1.0",
    mode: "real",
    demo: false,
    origins: [],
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
    expect(screen.getByText("QUARANTINED_CONFLICT")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Splits (EODHD)" }));
    await waitFor(() => expect(screen.getByText("2025-07-01")).toBeTruthy());
    expect(screen.getByText("2/1")).toBeTruthy();
  });
});

describe("T-137 HydrogenAgent retry button and markdown formatting", () => {
  it("shows a Retry button on failed prompts", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (url: string) => {
        if (url.includes("/agent/status")) {
          return new Response(
            JSON.stringify({
              meta: meta(),
              data: {
                agent_name: "Hydrogen",
                configured: false,
                gemini_configured: false,
                app_mode: "real",
                mode: "local_command",
                model: "gemini-4-hydrogen",
                tools: [],
              },
            }),
            { status: 200, headers: { "content-type": "application/json" } },
          );
        }
        return new Response(JSON.stringify({ detail: "upstream timeout" }), {
          status: 500,
          headers: { "content-type": "application/json" },
        });
      }),
    );

    renderWithQuery(
      <HydrogenAgent open={true} onClose={() => {}} uiContext={{}} onUiAction={() => {}} />,
    );
    const input = await screen.findByLabelText("Command for Hydrogen");
    fireEvent.change(input, { target: { value: "Check admission readiness" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(screen.getByRole("button", { name: "Retry" })).toBeTruthy());
    vi.unstubAllGlobals();
  });
});
