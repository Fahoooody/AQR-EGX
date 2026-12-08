// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const M = vi.hoisted(() => ({
  overview: vi.fn(),
  sync: vi.fn(),
}));

vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return {
    ...real,
    api: {
      ...real.api,
      aerOverview: () => M.overview(),
      aerSync: (body?: { quotes_only?: boolean; news_only?: boolean; disclosures_only?: boolean }) => M.sync(body),
    },
  };
});

import { MarketDataPage } from "./MarketData";
import { parseUrl, toSearch } from "../lib";

const META = {
  api_version: "egx-api/1",
  mode: "real",
  demo: false,
  origins: [],
  context: "RESEARCH",
  generated_at: "2026-11-30T18:00:00Z",
  report: null,
  notes: [],
};

const SAMPLE_PAYLOAD = {
  meta: META,
  data: {
    status: "AVAILABLE",
    admission: "RESEARCH_ONLY",
    production_eligible: false,
    db_path: "aer/data/aer.duckdb",
    updated_at: "2026-11-30T18:00:00+02:00",
    vault_name: "AER",
    uri_scheme: "obsidian",
    holdings: {
      portfolio: ["COMI", "CSAG"],
      watchlist: ["EFIH"],
      portfolio_source: "aqr_portfolio",
    },
    quotes: [
      {
        ticker: "COMI",
        name: "Commercial International Bank",
        sector: "Finance",
        close: 124.0,
        change_pct: 1.5,
        volume: 1000000,
        market_cap: 380_000_000_000,
        pe_ttm: 6.4,
        div_yield: 4.8,
        updated_at: "2026-11-30T18:00:00+02:00",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/COMI",
      },
      {
        ticker: "CSAG",
        name: "Canal Shipping Agencies",
        sector: "Transportation",
        close: 37.55,
        change_pct: -0.4,
        volume: 250000,
        market_cap: 15_000_000_000,
        pe_ttm: 12.1,
        div_yield: 8.4,
        updated_at: "2026-11-30T18:00:00+02:00",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/CSAG",
      },
      {
        ticker: "EFIH",
        name: "e-finance",
        sector: "Technology Services",
        close: 24.8,
        change_pct: 0.81,
        volume: 500000,
        market_cap: 57_000_000_000,
        pe_ttm: 22.3,
        div_yield: 1.19,
        updated_at: "2026-11-30T18:00:00+02:00",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/EFIH",
      },
    ],
    events: [
      {
        event_id: "ev_csag_dist",
        ticker: "CSAG",
        company_name: "Canal Shipping Agencies",
        event_type: "Distribution",
        event_date: "2099-12-06",
        amount_egp: "3.1644",
        notes: "Deterministic TradingView EGX dividend schedule.",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/CSAG",
      },
      {
        event_id: "ev_efih_rec",
        ticker: "EFIH",
        company_name: "e-finance",
        event_type: "Record",
        event_date: "2099-12-10",
        amount_egp: "0.2500",
        notes: "Official EGX cash dividend notice.",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/EFIH",
      },
    ],
    news: [
      {
        article_hash: "h_efih",
        published_at: "2026-11-30T15:28:00+02:00",
        source: "Mubasher EGX",
        ticker: "EFIH",
        headline: "e-finance records higher profits",
        sentiment: "Bullish",
        is_material: true,
        takeaway: "Strong digital payment transaction growth. Operating margins remained resilient.",
        url: "https://english.mubasher.info/news/21550988/test",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/EFIH",
      },
      {
        article_hash: "h_comi",
        published_at: "2026-11-30T12:00:00+02:00",
        source: "EGX Disclosure",
        ticker: "COMI",
        headline: "CIB board governance update",
        sentiment: "Neutral",
        is_material: false,
        takeaway: "Routine administrative filing.",
        url: "https://beta.egx.com.eg/en/news/123",
        obsidian_uri: "obsidian://open?vault=AER&file=tickers/COMI",
      },
    ],
  },
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function renderAer(mode: "real" | "demo" = "real") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const go = vi.fn();
  render(
    <QueryClientProvider client={qc}>
      <MarketDataPage mode={mode} url={parseUrl("?view=aer")} go={go} theme="dark" />
    </QueryClientProvider>,
  );
  return go;
}

describe("unified live market feed inside Market data", () => {
  it("preserves legacy links and maps 4 unified Market Data tabs cleanly", () => {
    const current = parseUrl("?view=aer");
    expect(current).toEqual({ view: "market", marketView: "live" });
    expect(toSearch(current)).toBe("?view=market&marketView=live");
    expect(parseUrl(toSearch(current))).toEqual(current);
    expect(parseUrl("?view=market")).toEqual({ view: "market" });
    expect(parseUrl("?view=advanced")).toEqual({ view: "terminal" });
  });

  it("renders unified 4 tabs with zero AER/DuckDB/obsidian seams, filters Watchlist, validates URLs, and syncs live data", async () => {
    M.overview.mockResolvedValue(SAMPLE_PAYLOAD);
    M.sync.mockResolvedValue({
      meta: META,
      data: { ok: true, message: "Sync complete -> quotes=298 news=25 events=37", quotes: 298, news: 25, events: 37 },
    });

    const go = renderAer("real");

    expect(screen.getByRole("heading", { level: 1, name: "Market data" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Screener & quotes" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("tab", { name: "Dividends & actions" }));
    expect(go).toHaveBeenCalledWith({ marketView: "dividends" }, true);

    expect(await screen.findByText(/Linked to recorded portfolio/)).toBeTruthy();
    // Zero AER branding, DuckDB path exposure, or obsidian:// URI links anywhere in DOM
    expect(document.body.textContent).not.toMatch(/\bAER\b|DuckDB|aer\/config\/holdings\.json|obsidian:\/\//i);
    expect(document.querySelectorAll('a[href^="obsidian:"]')).toHaveLength(0);

    // Switch to Watchlist -> only EFIH stays in live quotes screener
    fireEvent.click(screen.getByRole("button", { name: "Watchlist (1)" }));
    expect(screen.getByText("e-finance")).toBeTruthy();
    expect(screen.queryByText("Commercial International Bank")).toBeNull();

    // Trigger unified sync
    fireEvent.click(screen.getByRole("button", { name: "Sync live data" }));
    await waitFor(() => expect(M.sync).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Sync complete/)).toBeTruthy();
  });

  it("renders Dividends & News tabs and rejects non-HTTP external links", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    M.overview.mockResolvedValue({
      ...SAMPLE_PAYLOAD,
      data: {
        ...SAMPLE_PAYLOAD.data,
        news: [
          ...SAMPLE_PAYLOAD.data.news,
          {
            article_hash: "h_bad",
            published_at: "2026-11-30T10:00:00+02:00",
            source: "Unknown",
            ticker: "EFIH",
            headline: "Unsafe URI headline",
            sentiment: "Neutral",
            is_material: false,
            takeaway: null,
            url: "javascript:alert(1)",
            obsidian_uri: "obsidian://open?vault=AER",
          },
        ],
      },
    });
    render(
      <QueryClientProvider client={qc}>
        <MarketDataPage mode="real" url={parseUrl("?view=market&marketView=dividends")} go={vi.fn()} theme="dark" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("tab", { name: "Dividends & actions" }).getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByText("EGP 3.1644")).toBeTruthy();

    cleanup();
    render(
      <QueryClientProvider client={qc}>
        <MarketDataPage mode="real" url={parseUrl("?view=market&marketView=news")} go={vi.fn()} theme="dark" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("tab", { name: "News & disclosures" }).getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByText("e-finance records higher profits")).toBeTruthy();
    expect(screen.getByRole("link", { name: "e-finance records higher profits" }).getAttribute("href")).toBe(
      "https://english.mubasher.info/news/21550988/test",
    );
    expect(screen.getByText("Unsafe URI headline").closest("a")).toBeNull();
  });

  it("disables sync in demo mode and renders unavailable empty state", async () => {
    M.overview.mockResolvedValue({
      meta: { ...META, mode: "demo", demo: true },
      data: { ...SAMPLE_PAYLOAD.data, status: "UNAVAILABLE", quotes: [], events: [], news: [] },
    });

    renderAer("demo");

    expect(await screen.findByText("Live feed unavailable in demo mode")).toBeTruthy();
    const syncBtn = screen.getByRole("button", { name: "Sync live data" }) as HTMLButtonElement;
    expect(syncBtn.disabled).toBe(true);
  });
});
