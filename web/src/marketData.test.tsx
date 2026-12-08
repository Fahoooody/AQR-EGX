// @vitest-environment jsdom
// The market-data screen states the five things WP-8 exists to guarantee: the empty state names the command that builds a
// snapshot; a failed collection component is visible while the rest of the page still renders; a rights instrument is
// visibly distinct from an ordinary share; a date the source does not state reads "not stated" rather than blank; and a
// derived close × volume figure is labelled an estimate and kept away from the reported traded value. Only the network
// reads are replaced; the page, its schemas and its rendering are the real ones.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { parseUrl, toSearch, type UrlState } from "./lib";

const META = {
  api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "MARKET_DATA",
  generated_at: "2026-10-25T18:00:00Z", report: null, notes: [],
};

// The mocked reads answer with whatever the current test put here; the payloads are the contract's own shapes
// (CONTRACT.md §3–§4, src/egxlab/api/contracts.py), not invented fields.
const H = vi.hoisted(() => ({
  status: null as unknown, list: null as unknown, card: null as unknown, history: null as unknown,
  pulse: null as unknown,
  calls: { status: 0, list: 0 },
}));
vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  return {
    ...real,
    api: {
      ...real.api,
      marketPulse: () => Promise.resolve(H.pulse),
      marketStatus: () => { H.calls.status += 1; return Promise.resolve(H.status); },
      marketSecurities: () => { H.calls.list += 1; return Promise.resolve(H.list); },
      marketSecurity: () => Promise.resolve(H.card),
      // A rejected read is created only when the query calls it, so react-query handles the rejection it asked for.
      marketHistory: () => (H.history instanceof Error ? Promise.reject(H.history) : Promise.resolve(H.history)),
    },
  };
});

import { ApiError } from "./api";
import { MarketDataPage } from "./pages/MarketData";
import { envelope, MarketPulse, MarketSecurityCard, MarketStatus } from "./schemas";

const row = (over: Record<string, unknown> = {}) => ({
  isin: "EGS60182C010", name_en: "Commercial International Bank", ticker: "COMI.CA", instrument_type: "EQUITY",
  currency: "EGP", display_labels: ["Observed"], last_price: 7.86, session_label: "2026-10-14", age_days: 11,
  volume: 83104, traded_value: 653695.94, traded_value_kind: "ACTUAL_REPORTED", history_available: true,
  states_count: 1, ...over,
});

const component = (over: Record<string, unknown> = {}) => ({
  component: "egx_whole_market", label: "Whole-market snapshot (EGX official)", state: "OK",
  latest_success: { session_date: "2026-10-17", collected_at_utc: "2026-10-17T17:30:18Z", rows: 222, capture: "…_214" },
  latest_attempt: { session_date: "2026-10-17", collected_at_utc: "2026-10-17T17:30:18Z", status: "succeeded", error: null },
  freshness_days: 8, coverage: null, recovered: null, errors: [], notes: [], ...over,
});

const status = (over: Record<string, unknown> = {}) => ({
  meta: META,
  data: {
    available: true, reason: null, built_at_utc: "2026-10-25T18:00:00Z",
    published_at_utc: "2026-10-25T18:00:02Z", snapshot_file: "market_snapshot_20261025T180000Z.json",
    outcome: null, data_status: null,
    collection: [component()], counts: null, notes: [], ...over,
  },
});

// T-071: the state of the SERVED snapshot, from the same recorded values as the saved 10 November build.
const dataStatus = (over: Record<string, unknown> = {}) => ({
  state: "PARTIAL", as_of_utc: "2026-11-10T17:34:08Z", age_days: 1,
  basis: "published_at_utc (when this build became servable)",
  reasons: [
    "yahoo_price_history is BLOCKED — INSTRUMENT_TYPE_MISMATCH: Yahoo identifies these EGX instruments with a different instrument type.",
    "egx_documents is BLOCKED — SOURCE_BOT_CHECK: A document source answered with a bot check, so no documents were collected from it.",
  ],
  calendar_verified: false,
  calendar_note: "The EGX trading calendar is UNVERIFIED. No state here asserts that a recorded date was a trading session.",
  ...over,
});

const list = (rows: unknown[]) => ({ meta: META, data: { total: rows.length, returned: rows.length, rows } });

const card = (over: Record<string, unknown> = {}) => ({
  meta: META,
  data: {
    isin: "EGS60182C010", name_en: "Commercial International Bank", name_ar: null, instrument_type: "EQUITY",
    instrument_type_basis: "MASTER", currency: "EGP", provider_tickers: { egx: "COMI.CA", yahoo: null, mubasher: "COMI" },
    display_labels: ["Observed"], admission: { research_admission: "NOT_ADMITTED", reason: "Collected only." },
    latest_quote: {
      source: "EGX_PUBLIC_BETA", price: 7.86, price_field: "closePrice", session_label: "2026-10-14",
      session_label_state: "UNVERIFIED", write_time: "202610151535", collected_at_utc: "2026-10-17T17:30:18Z",
      age_days: 11, state: "STALE", source_url: "https://example.invalid/watch", raw_sha256: "a".repeat(64),
      capture: "20261017T173010486943Z_214",
    },
    volume: { value: 83104, state: "OBSERVED", source: "EGX_PUBLIC_BETA" },
    traded_value: { amount: 653695.94, currency: "EGP", kind: "ACTUAL_REPORTED", source: "EGX_PUBLIC_BETA", note: null },
    trade_count: { value: 106, state: "OBSERVED", source: "EGX_PUBLIC_BETA" },
    derived: {}, history: null, financials: [], announcements: [], corporate_actions: [], sources: [],
    states: { missing: [], stale: [], conflicts: [], quarantined: [], failed: [] }, warnings: [],
    ...over,
  },
});

function mount(url: UrlState) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MarketDataPage url={url} go={() => undefined} theme="light" mode="real" /></QueryClientProvider>);
}

// jsdom has neither of these; the charting library asks for both. They are environment shims only — nothing about the
// screen's behaviour is changed by them, and the chart's own assertions below are about the values handed to it.
// The draw loop is stopped too: jsdom has no canvas, so letting lightweight-charts paint throws inside a frame callback.
// What is asserted is the series data the page computes and passes in (its aria-label), not the pixels.
beforeEach(() => {
  H.calls.status = 0;
  H.calls.list = 0;
  window.matchMedia = ((q: string) => ({
    matches: false, media: q, onchange: null, addEventListener: () => undefined, removeEventListener: () => undefined,
    addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  globalThis.ResizeObserver = class {
    observe() { /* jsdom shim */ }
    unobserve() { /* jsdom shim */ }
    disconnect() { /* jsdom shim */ }
  } as unknown as typeof ResizeObserver;
  vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 0);
  vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
});

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("the market-data screen", () => {
  // The page's own tests replace the network reads, so they never reach the zod layer. This checks the envelope the
  // service actually sends (contracts.py Context, ATLAS's amendment): MARKET_DATA must be an accepted context, and an
  // unknown one must still be refused — otherwise the enum is not doing any work and this test would pass vacuously.
  it("accepts a MARKET_DATA envelope and still refuses an unknown context", () => {
    expect(envelope(MarketStatus).safeParse({ meta: META, data: { available: true } }).success).toBe(true);
    expect(envelope(MarketStatus).safeParse({
      meta: { ...META, context: "NOT_A_CONTEXT" }, data: { available: true },
    }).success).toBe(false);
  });

  // T-071. The client contract used to have no `outcome` and no `data_status` key, so zod silently stripped the
  // build's PARTIAL verdict and its reasons before the page could show them.
  it("keeps the build verdict and the snapshot data status instead of stripping them", () => {
    const parsed = envelope(MarketStatus).parse({
      meta: META,
      data: {
        available: true,
        outcome: { state: "PARTIAL", exit_code: 2, reasons: ["yahoo_price_history is BLOCKED"] },
        data_status: dataStatus({ state: "PARTIAL" }),
      },
    });
    expect(parsed.data.outcome).toEqual({ state: "PARTIAL", exit_code: 2, reasons: ["yahoo_price_history is BLOCKED"] });
    expect(parsed.data.data_status?.state).toBe("PARTIAL");
    expect(parsed.data.data_status?.reasons.some((r) => r.includes("INSTRUMENT_TYPE_MISMATCH"))).toBe(true);
    // An older service without the new fields still parses.
    expect(envelope(MarketStatus).safeParse({ meta: META, data: { available: true } }).success).toBe(true);
  });

  // The three states the owner must be able to read at a glance, with every reason preserved.
  it("names a legitimate partial result and shows both recorded reasons", async () => {
    H.status = status({
      outcome: { state: "PARTIAL", exit_code: 2 },
      data_status: dataStatus({ state: "PARTIAL" }),
    });
    H.list = list([]);
    H.card = null;
    mount({ view: "market" });
    const block = await screen.findByTestId("market-data-status");
    expect(within(block).getByText("Partial")).toBeTruthy();
    expect(within(block).getByText(/INSTRUMENT_TYPE_MISMATCH/)).toBeTruthy();
    expect(within(block).getByText(/SOURCE_BOT_CHECK/)).toBeTruthy();
    expect(within(block).getByText(/Calendar status: UNVERIFIED/)).toBeTruthy();
    expect(screen.getByText(/Build verdict:/)).toBeTruthy();
    expect(screen.queryByText(/Stale/)).toBeNull();
  });

  it("calls a stale snapshot stale and still keeps the partial reasons", async () => {
    H.status = status({
      outcome: { state: "PARTIAL", exit_code: 2 },
      data_status: dataStatus({
        state: "STALE", age_days: 10,
        reasons: ["No newer market snapshot has been published for 10 elapsed days, beyond the 3-day freshness window.",
          "yahoo_price_history is BLOCKED — INSTRUMENT_TYPE_MISMATCH", "egx_documents is BLOCKED — SOURCE_BOT_CHECK"],
      }),
    });
    H.list = list([]);
    H.card = null;
    mount({ view: "market" });
    const block = await screen.findByTestId("market-data-status");
    expect(within(block).getByText("Stale")).toBeTruthy();
    expect(within(block).getByText(/no newer market snapshot/i)).toBeTruthy();
    expect(within(block).getByText(/INSTRUMENT_TYPE_MISMATCH/)).toBeTruthy();
    expect(within(block).getByText(/SOURCE_BOT_CHECK/)).toBeTruthy();
    expect(screen.queryByText("Recently published")).toBeNull();
  });

  it("says missing when no snapshot is served, without claiming a trading session was missed", async () => {
    H.status = status({
      available: false, reason: "No market snapshot has been built for this home.", built_at_utc: null,
      collection: [], snapshot_file: null,
      data_status: dataStatus({
        state: "MISSING", as_of_utc: null, age_days: null,
        basis: "No servable snapshot in the market home", reasons: ["No market snapshot has been built for this home."],
      }),
    });
    H.list = null;
    H.card = null;
    mount({ view: "market" });
    const block = await screen.findByTestId("market-data-status");
    expect(within(block).getByText("Missing")).toBeTruthy();
    expect(within(block).getByText(/Calendar status: UNVERIFIED/)).toBeTruthy();
    // Both the status block and the empty state say this; the phrase must appear, not vanish behind one of them.
    expect(screen.getAllByText(/No market snapshot is being served/).length).toBeGreaterThanOrEqual(1);
  });

  it("shows the hero chip as the data state, not just 'Served'", async () => {
    H.status = status({ outcome: { state: "PARTIAL", exit_code: 2 }, data_status: dataStatus({ state: "PARTIAL" }) });
    H.list = list([]);
    H.card = null;
    mount({ view: "market" });
    await screen.findByTestId("market-data-status");
    expect(screen.getAllByText("Partial").length).toBeGreaterThanOrEqual(2); // chip + status pill
    expect(screen.queryByText("Served")).toBeNull();
  });

  it("calls a recently published complete build recent, with the calendar caveat still visible", async () => {
    H.status = status({
      outcome: { state: "OK", exit_code: 0 },
      data_status: dataStatus({
        state: "RECENT", age_days: 0,
        reasons: ["A snapshot was published 0 elapsed day(s) ago and its build verdict is OK."],
      }),
    });
    H.list = list([]);
    H.card = null;
    mount({ view: "market" });
    const block = await screen.findByTestId("market-data-status");
    expect(within(block).getByText("Recently published")).toBeTruthy();
    expect(within(block).getByText(/0 elapsed days/)).toBeTruthy();
    expect(within(block).getByText(/Calendar status: UNVERIFIED/)).toBeTruthy();
    expect(screen.getAllByText("Recent").length).toBeGreaterThanOrEqual(1); // short chip word, no overflow
  });

  // FRESHNESS_UNKNOWN is a fourth quote state: the session label is never calendar-verified, so recency cannot be
  // established. The schema must carry it, and a genuinely unknown token must still be refused.
  it("accepts FRESHNESS_UNKNOWN as a quote state and refuses an invented one", () => {
    const quote = (state: string) => ({
      meta: META,
      data: { isin: "EGS60121C018", instrument_type: "EQUITY",
        latest_quote: { source: "EGX_PUBLIC_BETA", price: 1, price_field: "closePrice", state } },
    });
    expect(envelope(MarketSecurityCard).safeParse(quote("FRESHNESS_UNKNOWN")).success).toBe(true);
    expect(envelope(MarketSecurityCard).safeParse(quote("FRESH")).success).toBe(true);
    expect(envelope(MarketSecurityCard).safeParse(quote("PROBABLY_FINE")).success).toBe(false);
  });

  it("with no snapshot, says what to run to build one", async () => {
    H.status = status({ available: false, reason: "No market snapshot has been built for this home.", built_at_utc: null, collection: [], snapshot_file: null });
    H.list = null;
    H.card = null;
    mount({ view: "market" });
    expect(await screen.findByText(/No market snapshot is being served/)).toBeTruthy();
    expect(screen.getByText(/egxlab market build/)).toBeTruthy();
    // the service's own reason is shown too, and the page is not an error page
    expect(screen.getByText(/No market snapshot has been built for this home/)).toBeTruthy();
    expect(screen.queryByText(/This part could not be shown/)).toBeNull();
  });

  it("does not call a damaged snapshot 'not built yet'", async () => {
    // The service distinguishes "nothing was ever built" from "the newest build was damaged and withheld". The heading
    // must not contradict that by claiming nothing exists.
    H.status = status({
      available: false, built_at_utc: null, collection: [], snapshot_file: null,
      reason: "No servable market snapshot: market_snapshot_20261025T222002Z.json appeared damaged and was not served. "
        + "Nothing is displayed rather than a corrupt or unpublished build.",
    });
    H.list = null;
    H.card = null;
    mount({ view: "market" });
    expect(await screen.findByText(/No market snapshot is being served/)).toBeTruthy();
    expect(screen.queryByText(/has been built yet/)).toBeNull();
    expect(screen.getByText(/appeared damaged and was not served/)).toBeTruthy();
  });

  it("does not repeat the build command when the service's own reason already names it", async () => {
    // what the real service sends when there is no snapshot: the reason carries the command with its arguments
    H.status = status({
      available: false, built_at_utc: null, collection: [], snapshot_file: null,
      reason: "No market snapshot has been built yet. Run: egxlab market build --collector-root <collector data folder> --mubasher-export <capture.json>",
    });
    H.list = null;
    H.card = null;
    mount({ view: "market" });
    expect(await screen.findByText(/--mubasher-export/)).toBeTruthy();
    // one instruction, not two that could disagree
    expect(screen.getAllByText(/egxlab market build/)).toHaveLength(1);
  });

  it("keeps the publication time apart from the build time and from each component's collection time", async () => {
    H.status = status({ built_at_utc: "2026-10-25T18:00:00Z", published_at_utc: "2026-10-25T18:02:00Z" });
    H.list = list([row()]);
    H.card = null;
    mount({ view: "market" });
    await screen.findByText(/Showing 1 of 1 instrument/);

    const line = screen.getByText(/Snapshot built/).closest("p")!;
    expect(line.textContent).toContain("built 25 Oct 2026, 18:00 UTC");
    expect(line.textContent).toContain("published 25 Oct 2026, 18:02 UTC");
    expect(screen.getByText(/Publication is when this build became the snapshot served here/)).toBeTruthy();
    // the component still reports its own, older collection time; publication did not replace it
    const card = within(screen.getByText("Whole-market snapshot (EGX official)").closest(".market-component") as HTMLElement);
    expect(card.getByText(/collected 17 Oct 2026, 17:30 UTC/)).toBeTruthy();
  });

  it("says the publication time is not stated instead of showing the build time as one", async () => {
    H.status = status({ published_at_utc: null });
    H.list = list([row()]);
    H.card = null;
    mount({ view: "market" });
    await screen.findByText(/Showing 1 of 1 instrument/);
    const line = screen.getByText(/Snapshot built/).closest("p")!;
    expect(line.textContent).toContain("published not stated");
  });

  it("re-reads the snapshot the service serves when Refresh is pressed, without collecting or building", async () => {
    H.status = status({ published_at_utc: "2026-10-25T18:00:02Z" });
    H.list = list([row()]);
    H.card = null;
    mount({ view: "market" });
    await screen.findByText(/Showing 1 of 1 instrument/);
    expect(H.calls.status).toBe(1);
    expect(H.calls.list).toBe(1);

    // the next build has been published; a refresh must pick it up
    H.status = status({ built_at_utc: "2026-10-25T19:00:00Z", published_at_utc: "2026-10-25T19:00:03Z" });
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));

    expect(await screen.findByText(/published 25 Oct 2026, 19:00 UTC/)).toBeTruthy();
    await waitFor(() => expect(H.calls.status).toBe(2));
    await waitFor(() => expect(H.calls.list).toBe(2));   // re-read after the new status, not before it
    // nothing on this page starts a collection or a build
    expect(screen.getByRole("button", { name: "Refresh" })).toHaveProperty("disabled", false);
  });

  it("shows a failed component as failed while another component's data still renders", async () => {
    H.status = status({
      collection: [
        component({
          component: "egx_whole_market", label: "Whole-market snapshot (EGX official)", state: "FAILED",
          latest_success: { session_date: "2026-10-17", collected_at_utc: "2026-10-17T17:30:18Z", rows: 222 },
          latest_attempt: { session_date: "2026-10-25", collected_at_utc: "2026-10-25T17:30:05Z", status: "failed",
            error: "Invalid market-watch source identifier" },
          freshness_days: 8,
          errors: [{ code: "MARKET_WATCH_SOURCE_INVALID", text: "The market-watch page rejected the request.", action: "Fix the source identifier and re-run." }],
        }),
        component({ component: "egx_history", label: "EGX price history", state: "OK", freshness_days: 3 }),
      ],
    });
    H.list = list([row()]);
    H.card = null;
    mount({ view: "market" });

    // the failure is visible without opening anything
    expect(await screen.findByText("Failed")).toBeTruthy();
    expect(screen.getByText(/Invalid market-watch source identifier/)).toBeTruthy();
    expect(screen.getByText(/The market-watch page rejected the request/)).toBeTruthy();

    // …and the healthy component plus the securities list still render
    expect(screen.getByText("OK")).toBeTruthy();
    expect(screen.getByText("EGX price history")).toBeTruthy();
    expect(await screen.findByText(/Showing 1 of 1 instrument/)).toBeTruthy();
    expect(screen.getByText("Commercial International Bank")).toBeTruthy();
  });

  it("makes a rights instrument visibly distinct from an ordinary share", async () => {
    H.status = status();
    H.list = list([
      row(),
      row({ isin: "EGS60182R012", name_en: "CIB rights issue", ticker: "COMI.R", instrument_type: "RIGHTS", last_price: null,
        history_available: false, display_labels: ["Needs review"], states_count: 2 }),
    ]);
    H.card = null;
    mount({ view: "market" });

    expect(await screen.findByText("Equity")).toBeTruthy();
    expect(screen.getByText("Rights")).toBeTruthy();
    // the words say it, not just the colour: only the non-share carries the note
    expect(screen.getAllByText("not an ordinary share")).toHaveLength(1);
    expect(screen.getByText(/1 of the 2 instruments shown is not an ordinary share/)).toBeTruthy();
  });

  it("shows a payment date the source does not state as 'not stated', never blank", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      corporate_actions: [{
        kind: "DIVIDEND", announced_at: "2026-09-01", ex_date: "2026-09-20", record_date: "2026-09-21",
        payment_date: null, entitlement: "EGP 0.35 per share", ratio: null, amount: 0.35, currency: "EGP",
        source: "MUBASHER", url: null, state: "PROPOSED", note: null,
      }],
    });
    mount({ view: "market", market: "EGS60182C010" });

    // scope to the corporate-actions table by its own header, so the assertion is about that cell and no other
    const table = (await screen.findByText("Payment date")).closest("table")!;
    const heads = Array.from(table.querySelectorAll("thead th")).map((th) => th.textContent);
    const col = heads.indexOf("Payment date");
    expect(col).toBeGreaterThan(-1);
    const actions = Array.from(table.querySelectorAll("tbody tr"));
    expect(actions).toHaveLength(1);
    expect(actions[0]!.querySelectorAll("td")[col]!.textContent).toBe("not stated");
    // a stated date in the same row is still shown as a date, so the rule is about the null only
    expect(actions[0]!.textContent).toContain("20 Sep 2026");
  });

  it("labels a derived close × volume figure as an estimate and keeps it away from the reported traded value", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      derived: { close_times_volume: { amount: 653316.24, currency: "EGP", kind: "ESTIMATE" } },
    });
    mount({ view: "market", market: "EGS60182C010" });

    expect(await screen.findByText(/Close × volume \(estimate\)/)).toBeTruthy();
    expect(screen.getByText("Estimate")).toBeTruthy();
    // the figure itself carries the estimate wording, once
    expect(screen.getByText(/close × volume, not the reported traded value/)).toBeTruthy();
    // the reported figure is a separate, separately-labelled tile
    expect(screen.getByText("Traded value (reported)")).toBeTruthy();
    expect(screen.getByText("653,695.94 EGP")).toBeTruthy();
    // and the estimate is not passed off as it
    expect(screen.getByText(/653,316\.24 EGP/)).toBeTruthy();
  });

  // A security whose history was not built answers 404 on the history route. That is the card's own recorded state, not a
  // failure of the page: the card's reason is shown and nothing else on the screen is disturbed.
  it("renders the statement enums as words, not as stored tokens, and carries the inferred-unit disclosure", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      warnings: ["The Second Quarter block reproduces the annual figures and must not be added to other quarters."],
      financials: [{
        issuer: "COMI", period_label_source: "Second Quarter", period_kind: "NOT_A_DISTINCT_PERIOD",
        period_kind_basis: "SOURCE_LABEL", fiscal_year: 2024, currency_label_source: "Egyptian Pound(EGP)",
        currency: "EGP", units: "EGP_THOUSAND", units_basis: "INFERRED_FROM_CROSS_CATEGORY_RATIO",
        units_evidence: { compared_period: "Fourth Quarter", fiscal_year: 2024, ratio: 1000.0, tolerance: 0.001, consistent: true },
        scope: "NOT_STATED_IN_SOURCE", scope_basis: "DOCUMENT",
        records: [{ section: "Balance Sheet", label: "Total Assets", value: 1214973261.0, value_raw: 1214973261.0 }],
        document_urls: [], collected_at_utc: "2026-10-25T12:00:00Z", state: "NEEDS_REVIEW",
        state_reason: "units inferred from a cross-category ratio of 1000.0, not from a printed unit note.",
      }],
    });
    mount({ view: "market", market: "EGS60182C010" });

    // a block that repeats the annual figures is said plainly, so it is never read as a separate quarter
    expect(await screen.findByText(/not a separate period \(this block repeats the annual figures\)/)).toBeTruthy();
    // a scope the document does not state is a fact about the document, not a third kind of consolidation
    expect(screen.getByText(/not stated by the source/)).toBeTruthy();
    expect(screen.queryByText(/NOT_STATED_IN_SOURCE/)).toBeNull();
    // the unit reads as words, with the stored token kept beside it
    expect(screen.getByText(/EGP thousands/)).toBeTruthy();
    expect(screen.getByText(/stored as EGP_THOUSAND/)).toBeTruthy();
    // the disclosure travels with the inferred unit, exactly once
    expect(screen.getAllByText(/units inferred from a cross-category ratio/)).toHaveLength(1);
    // the card's own warning about the repeated block is shown
    expect(screen.getByText(/Second Quarter block reproduces the annual figures/)).toBeTruthy();
    // and the source's own figures are shown unchanged, not multiplied by the ratio
    expect(screen.getByText("1,214,973,261.00")).toBeTruthy();
  });

  // Recency that cannot be established is not a warning: it must not read as "Stale" (a claim the quote is old) and must
  // not be coloured like an error.
  it("shows an unestablished recency as 'Freshness unknown', not as stale and not as an error", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      latest_quote: {
        source: "EGX_PUBLIC_BETA", price: 122.03, price_field: "closePrice", session_label: "2026-10-22",
        session_label_state: "UNVERIFIED", write_time: "202610221535", collected_at_utc: "2026-10-25T18:45:00Z",
        age_days: 3, state: "FRESHNESS_UNKNOWN", source_url: null, raw_sha256: null, capture: null,
      },
    });
    mount({ view: "market", market: "EGS60121C018" });

    const pill = (await screen.findByText("Freshness unknown")).closest(".pill")!;
    expect(pill).toBeTruthy();
    // neutral, never the warning or error tone used for a quote known to be old
    expect(pill.className).toContain("neutral");
    expect(pill.className).not.toContain("warn");
    expect(pill.className).not.toContain("bad");
    // scoped to the quote block: "Stale" and "Missing" are also labels of the states tiles further down the page
    const quote = within(document.getElementById("md-quote")!.closest("section") as HTMLElement);
    expect(quote.queryByText("Stale")).toBeNull();
    expect(quote.queryByText("Missing")).toBeNull();
    // the absence of the claim is explained
    expect(screen.getByText(/Recency cannot be established/)).toBeTruthy();
  });

  // The observation's age and the provider's label lag are different quantities; an earlier UI showed the second under
  // the first's label, so a quote captured today with a three-day-old label read "3 days old".
  it("shows the observation's age and the provider's label lag as separate quantities", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      latest_quote: {
        source: "EGX_PUBLIC_BETA", price: 122.03, price_field: "closePrice", session_label: "2026-10-22",
        session_label_state: "UNVERIFIED", write_time: "202610221535", collected_at_utc: "2026-10-25T18:45:00Z",
        age_days: 5, session_label_lag_days: 0, state: "STALE", source_url: null, raw_sha256: null, capture: null,
      },
    });
    mount({ view: "market", market: "EGS60121C018" });

    const quote = within((await screen.findByText("Age of the observation")).closest("section") as HTMLElement);
    expect(quote.getByText("5 days old")).toBeTruthy();
    expect(quote.getByText("Session label lag")).toBeTruthy();
    expect(quote.getByText("label matches the capture day")).toBeTruthy();
  });

  it("shows the card's own reason when the history route answers 404, not an error state", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      history: {
        available: true, source: "EGX_PUBLIC_BETA", first_session: "2025-10-01", last_session: "2026-10-22",
        n_rows: 700, price_basis: "UNKNOWN", quality: "PARSED_RESEARCH_ONLY", series_id: "stg:egx:COMI",
        notes: ["The staged series for this security is quarantined, so no admitted history exists."],
      },
    });
    H.history = new ApiError(404, "not_found", "No price history was built for this security.");
    mount({ view: "market", market: "EGS60182C010" });

    expect(await screen.findByText(/No dated prices were found for this security/)).toBeTruthy();
    expect(screen.getByText(/The staged series for this security is quarantined/)).toBeTruthy();
    // the generic failure box is not used for a recorded absence
    expect(screen.queryByText(/This part could not be shown/)).toBeNull();
    // the rest of the record is still there
    expect(screen.getByText("Traded value (reported)")).toBeTruthy();
  });

  it("draws the dated closes with the price basis named, and states which sessions are not drawn", async () => {
    H.status = status();
    H.list = list([row()]);
    H.card = card({
      history: {
        available: true, source: "EGX_PUBLIC_BETA", first_session: "2026-10-20", last_session: "2026-10-22",
        n_rows: 700, price_basis: "UNKNOWN", quality: "PARSED_RESEARCH_ONLY", series_id: "stg:egx:COMI", notes: [],
      },
    });
    H.history = {
      meta: META,
      data: {
        isin: "EGS60182C010", source: "EGX_PUBLIC_BETA", price_basis: "UNKNOWN", built_at_utc: "2026-10-25T18:00:00Z",
        note: "Closing prices only; no open/high/low is admitted, so no candlestick is drawn.",
        points: [
          { session: "2026-10-20", close: "124.00", volume: 1000 },
          { session: "2026-10-21", close: null, volume: 0 },
          { session: "2026-10-22", close: 125.15, volume: 5110068 },
        ],
      },
    };
    mount({ view: "market", market: "EGS60182C010" });

    expect(await screen.findByText(/2 dated closes from 20 Oct 2026 to 22 Oct 2026/)).toBeTruthy();
    // the price basis is named on the chart and in the warning
    expect(screen.getByText(/Price basis: UNKNOWN/)).toBeTruthy();
    // a null close is not plotted as zero, and the gap is disclosed
    expect(screen.getByText(/1 session has no close in this window and is not drawn/)).toBeTruthy();
    // the window is named when the history is longer than what was asked for
    expect(screen.getByText(/most recent 3 of 700 sessions/)).toBeTruthy();
    // closing prices only: the server's own note about no candlestick is carried through, exactly once
    expect(screen.getByText(/no candlestick is drawn/)).toBeTruthy();
    // the values handed to the chart: the string close was read, the null was not plotted as zero
    const chart = screen.getByRole("img", { name: /closing prices/i });
    const label = chart.getAttribute("aria-label") ?? "";
    expect(label).toContain("2 dated values");
    expect(label).toContain("125.15");
    expect(label).not.toContain("0.00)");
    // T-067: the description is not on the chart's host, where the library puts its attribution link (a link inside an
    // image cannot be reached); the host is a plain container
    const host = document.querySelector(".chart-box");
    expect(host).not.toBeNull();
    expect(chart).not.toBe(host);
    expect(chart.contains(host)).toBe(false);
    expect(host?.hasAttribute("role")).toBe(false);
    expect(host?.hasAttribute("aria-label")).toBe(false);
  });

  // T-106 regressions: price date, chart end, scoped feed failure, date disagreement, and restraint
  it("T-106 Case 1: failed whole-market capture surfaces SNAPSHOT_ABORTED and carried-forward price date on COMI", async () => {
    H.status = status({
      built_at_utc: "2026-11-19T17:35:45Z",
      collection: [
        component({
          component: "egx_whole_market",
          state: "FAILED",
          errors: [{ code: "SNAPSHOT_ABORTED", text: "URLError: getaddrinfo failed", action: null }],
        }),
      ],
    });
    H.list = list([row({ isin: "EGS60121C018", ticker: "COMI.CA" })]);
    H.card = card({
      isin: "EGS60121C018",
      name_en: "Commercial International Bank-Egypt (CIB)",
      latest_quote: {
        source: "EGX_PUBLIC_BETA", price: 128.82, price_field: "closePrice", session_label: "2026-11-15",
        session_label_state: "UNVERIFIED", write_time: "202611161535", collected_at_utc: "2026-11-16T17:30:07Z",
        age_days: 3, session_label_lag_days: 1, state: "FRESHNESS_UNKNOWN", source_url: null, raw_sha256: null,
        capture: "20261116T173007344090Z_783",
      },
      history: {
        available: true, source: "EGX_PUBLIC_BETA", first_session: "2023-10-08", last_session: "2026-11-15",
        n_rows: 735, price_basis: "UNKNOWN", quality: "PARSED_RESEARCH_ONLY", series_id: "a".repeat(64), notes: [],
      },
      price_status: {
        snapshot_built_at_utc: "2026-11-19T17:35:45Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: {
          component: "egx_whole_market",
          label: "Whole-market snapshot (EGX official)",
          state: "FAILED",
          code: "SNAPSHOT_ABORTED",
          reason: "The collector discarded the whole-market snapshot: URLError: getaddrinfo failed.",
          attempt_date: "2026-11-19",
          last_success_date: "2026-11-16",
          last_success_collected_at_utc: "2026-11-16T17:30:07Z",
        },
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: 0,
        date_conflict: null,
        absence_reason: "CAPTURE_FAILED",
        absence_reason_note: "Latest Whole-market snapshot capture failed (SNAPSHOT_ABORTED).",
      },
    });
    H.history = {
      meta: META,
      data: {
        isin: "EGS60121C018", source: "EGX_PUBLIC_BETA", price_basis: "UNKNOWN",
        built_at_utc: "2026-11-19T17:35:45Z", note: "Closing prices only.",
        points: [{ session: "2026-11-15", close: 128.82, volume: 3444823 }],
      },
    };
    mount({ view: "market", market: "EGS60121C018" });

    const quoteSection = await screen.findByRole("region", { name: "Latest observed price" });
    expect(within(quoteSection).getByText(/SNAPSHOT_ABORTED/)).toBeTruthy();
    expect(within(quoteSection).getByText(/carried forward from source session label 15 Nov 2026/i)).toBeTruthy();
    expect(within(quoteSection).getAllByText(/Price date \(source label\)/).length).toBeGreaterThan(0);

    const histSection = screen.getByRole("region", { name: "Price history" });
    expect(await within(histSection).findByText(/Chart ends on 15 Nov 2026 — latest Whole-market snapshot/i)).toBeTruthy();
    expect(within(histSection).getByText(/build time is not the last plotted price date/i)).toBeTruthy();
  });

  it("T-106 Case 2: quote newer than chart history explains gap and preserves USD currency warning (CFGH)", async () => {
    H.status = status({ built_at_utc: "2026-11-21T17:32:06Z" });
    H.list = list([row({ isin: "EGS672I2C014", ticker: "CFGH.CA", currency: "USD" })]);
    H.card = card({
      isin: "EGS672I2C014",
      name_en: "Concrete Fashion Group",
      currency: "USD",
      warnings: ["Currency conflict: the exchange route reports this security in USD."],
      latest_quote: {
        source: "EGX_PUBLIC_BETA", price: 0.107, price_field: "closePrice", session_label: "2026-11-17",
        session_label_state: "UNVERIFIED", write_time: "202611191547", collected_at_utc: "2026-11-21T17:30:04Z",
        age_days: 0, session_label_lag_days: 4, state: "FRESHNESS_UNKNOWN", source_url: null, raw_sha256: null,
        capture: "20261121T173004630320Z_855",
      },
      history: {
        available: true, source: "EGX_PUBLIC_BETA", first_session: "2023-10-08", last_session: "2026-10-04",
        n_rows: 666, price_basis: "UNKNOWN", quality: "PARSED_RESEARCH_ONLY", series_id: "b".repeat(64), notes: [],
      },
      price_status: {
        snapshot_built_at_utc: "2026-11-21T17:32:06Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: null,
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: 44,
        date_conflict: null,
        absence_reason: "STALE_HISTORY",
        absence_reason_note: "Plotted price history ends on 2026-10-04.",
      },
    });
    H.history = {
      meta: META,
      data: {
        isin: "EGS672I2C014", source: "EGX_PUBLIC_BETA", price_basis: "UNKNOWN",
        built_at_utc: "2026-11-21T17:32:06Z", note: "Closing prices only.",
        points: [{ session: "2026-10-04", close: 0.112, volume: 5000 }],
      },
    };
    mount({ view: "market", market: "EGS672I2C014" });

    expect(await screen.findByText(/Currency conflict: the exchange route reports this security in USD/)).toBeTruthy();
    const histSection = screen.getByRole("region", { name: "Price history" });
    expect(await within(histSection).findByText(/Chart ends on 4 Oct 2026 — newer quote is outside plotted history/i)).toBeTruthy();
    expect(within(histSection).getByText(/unverified source session label/i)).toBeTruthy();
    expect(within(histSection).getByText(/17 Nov 2026/)).toBeTruthy();
    // Unrelated feed did not fail: no capture-failure alert on quote.
    const quoteSection = screen.getByRole("region", { name: "Latest observed price" });
    expect(within(quoteSection).queryByText(/SNAPSHOT_ABORTED/i)).toBeNull();
  });

  it("T-106 Case 3: sources report different dates — surfaces both readings without re-dating COMI quote", async () => {
    H.status = status({ built_at_utc: "2026-11-21T17:32:06Z" });
    H.list = list([row({ isin: "EGS60121C018", ticker: "COMI.CA" })]);
    H.card = card({
      isin: "EGS60121C018",
      name_en: "Commercial International Bank-Egypt (CIB)",
      latest_quote: {
        source: "EGX_PUBLIC_BETA", price: 127.5, price_field: "closePrice", session_label: "2026-11-18",
        session_label_state: "UNVERIFIED", write_time: "202611191547", collected_at_utc: "2026-11-21T17:30:04Z",
        age_days: 0, session_label_lag_days: 3, state: "FRESHNESS_UNKNOWN", source_url: null, raw_sha256: null,
        capture: "20261121T173004630320Z_855",
      },
      history: {
        available: true, source: "EGX_PUBLIC_BETA", first_session: "2023-10-08", last_session: "2026-11-19",
        n_rows: 739, price_basis: "UNKNOWN", quality: "PARSED_RESEARCH_ONLY", series_id: "c".repeat(64), notes: [],
      },
      price_status: {
        snapshot_built_at_utc: "2026-11-21T17:32:06Z",
        quote_feed_component: "egx_whole_market",
        quote_feed_failure: null,
        history_feed_component: "egx_price_history",
        history_feed_failure: null,
        history_lag_behind_quote_days: -1,
        date_conflict: {
          quote_source: "EGX_PUBLIC_BETA market-watch",
          quote_price: 127.5,
          quote_session_label: "2026-11-18",
          quote_session_label_state: "UNVERIFIED",
          history_source: "EGX_PUBLIC_BETA price history",
          history_last_session: "2026-11-19",
          history_last_close: 127.5,
          history_close_on_quote_date: 128.0,
          note: "Date disagreement preserved.",
        },
        absence_reason: null,
        absence_reason_note: null,
      },
    });
    H.history = {
      meta: META,
      data: {
        isin: "EGS60121C018", source: "EGX_PUBLIC_BETA", price_basis: "UNKNOWN",
        built_at_utc: "2026-11-21T17:32:06Z", note: "Closing prices only.",
        points: [
          { session: "2026-11-18", close: 128.0, volume: 2859469 },
          { session: "2026-11-19", close: 127.5, volume: 2263137 },
        ],
      },
    };
    mount({ view: "market", market: "EGS60121C018" });

    const quoteSection = await screen.findByRole("region", { name: "Latest observed price" });
    expect(within(quoteSection).getByText(/Sources report different dates — both readings preserved/i)).toBeTruthy();
    expect(within(quoteSection).getByText(/EGX_PUBLIC_BETA market-watch/i)).toBeTruthy();
    expect(within(quoteSection).getByText(/EGX_PUBLIC_BETA price history/i)).toBeTruthy();
    expect(within(quoteSection).getByText(/128\.00/)).toBeTruthy();

    const histSection = screen.getByRole("region", { name: "Price history" });
    expect(await within(histSection).findByText(/Source date disagreement — chart ends on 19 Nov 2026 while quote label is 18 Nov 2026/i)).toBeTruthy();
  });

  it("T-106 Case 4 & legacy schema: missing/quarantined history stays explicit and older cards without price_status still parse", async () => {
    const legacyParsed = envelope(MarketSecurityCard).safeParse(card());
    expect(legacyParsed.success).toBe(true);

    H.status = status();
    H.list = list([row({ isin: "EGS3G0Z1C014", ticker: "SWDY.CA", history_available: false })]);
    H.card = card({
      isin: "EGS3G0Z1C014",
      name_en: "ELSWEDY ELECTRIC",
      history: {
        available: false, source: "YAHOO_FINANCE_CHART_API", first_session: null, last_session: null,
        n_rows: 5077, price_basis: "UNKNOWN", quality: "QUARANTINED", series_id: null,
        notes: ["a Yahoo history exists but is quarantined; it is not shown as a price history"],
      },
    });
    mount({ view: "market", market: "EGS3G0Z1C014" });
    const histSection = await screen.findByRole("region", { name: "Price history" });
    expect(within(histSection).getByText(/No usable price history/i)).toBeTruthy();
    expect(within(histSection).getByText(/Yahoo history exists but is quarantined/i)).toBeTruthy();
    expect(within(histSection).queryByText(/suspended/i)).toBeNull();
  });
});

describe("official market notices", () => {
  const makeNotice = (id: string, isin: string | null, kind: string, title: string) => ({
    publisher: "EGX", notice_id: id, isin, kind, title,
    source_url: "https://www.egx.com.eg/en/notice.aspx?id=100", published_on: "2026-11-19",
    effective_on: "2026-11-24", effective_at: null, ends_at: null,
    checked_at: "2026-11-20T17:00:00Z", recorded_at: "2026-11-20T17:01:00Z", revision: 2, replaces: null,
  });
  const noticeFeed = {
    sources: [{ publisher: "EGX", index_url: "https://beta.egx.com.eg/en/media-center", state: "REFUSED",
      detail: "Source returned a refusal", checked_at: "2026-11-21T17:00:00Z", last_notice_check: "2026-11-20T17:00:00Z" }],
    notices: [
      makeNotice("market", null, "CLOSURE", "Market calendar item"),
      makeNotice("comi", "EGS60182C010", "SUSPENSION", "Applicable notice"),
      makeNotice("other", "EGS65511C015", "RESUMPTION", "Unrelated security notice"),
    ],
    unreadable_batches: 0,
    conflicting_notices: 0,
  };

  it("shows dated notices and refusals even with no price snapshot", async () => {
    H.status = envelope(MarketStatus).parse(status({ available: false, official_notices: noticeFeed }));
    H.list = list([]);
    mount({ view: "market" });
    expect(await screen.findByText(/Market calendar item/)).toBeTruthy();
    expect(screen.getByText(/Source returned a refusal/)).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "EGX source" })[0]?.getAttribute("href")).toMatch(/egx\.com\.eg/);
    expect(screen.getAllByText(/revision 2/)).toHaveLength(3);
  });

  it("shows only matching stock notices on the live security page", async () => {
    H.status = envelope(MarketStatus).parse(status({ official_notices: noticeFeed }));
    H.list = list([row()]);
    H.card = card();
    H.history = new ApiError(404, "not_found", "No price history");
    mount({ view: "market", market: "EGS60182C010" });

    const selected = await screen.findByRole("region", { name: "Official notices for this security" });
    await within(selected).findByText(/Applicable notice/);
    expect(within(selected).queryByText(/Unrelated security notice|Market calendar item/)).toBeNull();
  });

  it("retains the selected security notices when the price snapshot is missing", async () => {
    H.status = envelope(MarketStatus).parse(status({ available: false, official_notices: noticeFeed }));
    H.list = list([]);
    mount({ view: "market", market: "EGS60182C010" });

    const selected = await screen.findByRole("region", { name: "Official notices for this security" });
    await within(selected).findByText(/Applicable notice/);
    expect(within(selected).queryByText(/Unrelated security notice|Market calendar item/)).toBeNull();
  });
});

describe("What changed inside Market data", () => {
  it("shows dated coverage and links unusual volume to the security snapshot", async () => {
    H.pulse = envelope(MarketPulse).parse({
      meta: META,
      data: {
        snapshot_file: "market_snapshot.json", observed_date: "2026-10-25", previous_observed_date: "2026-10-22",
        equities: 5, with_history: 4, breadth_coverage: 3, advancing: 2, declining: 1, unchanged: 0,
        volume_coverage: 2, baseline_count: 20, volume_threshold: "2", unusual_count: 1,
        unusual: [{ isin: "EGS60182C010", ticker: "COMI.CA", volume: "250", median_volume: "100", multiple: "2.5" }],
      },
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const go = vi.fn();
    const url = parseUrl("?view=market&marketView=pulse");
    expect(toSearch(url)).toBe("?view=market&marketView=pulse");
    render(<QueryClientProvider client={qc}><MarketDataPage url={url} go={go} theme="light" mode="real" /></QueryClientProvider>);
    expect(screen.getByRole("tab", { name: "Movers & breadth" }).getAttribute("aria-selected")).toBe("true");
    expect(await screen.findByText(/covers 3 of 5 equities/)).toBeTruthy();
    expect(screen.getByText(/2 of 5 equities had enough volume data/)).toBeTruthy();
    expect(screen.getByText(/corporate-action adjustments are unverified/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "COMI.CA" }));
    expect(go).toHaveBeenCalledWith({ market: "EGS60182C010", marketView: undefined, invalid: undefined }, true);
  });
});
