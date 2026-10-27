// @vitest-environment jsdom
// Regressions for the first website-usability milestone:
//  1. Terminal dock and panel controls stay functional in Daily/Market when no daily report exists.
//  2. Candidate histories (Data) and ML workbench (Research) are in starter layouts and reachable from older saved layouts
//     without resetting user layouts.
//  3. Report-independent Portfolio views and Cash entry work without a report or when report securities fail, preserving
//     validation, confirmation, idempotency and unknown-outcome recovery while Trade forms keep security identity gating.
//  4. Simple-view users have a clear route to Quant, ML and Candidate histories, preserving the REAL-mode ML restriction.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DEMO_DATE_NOTE, defaultEntryDate } from "./dates";
import { parseUrl, toSearch } from "./lib";
import { setJournalStore } from "./pendingJournal";
import { starterPanels } from "./terminal/registry";
import { MemoryJournal } from "./testing/journalStore";

const META_REAL = {
  api_version: "egx-api/1",
  mode: "real" as const,
  demo: false,
  origins: ["REAL"],
  context: "LIVE_RECORDS",
  generated_at: "2026-10-18T12:00:00Z",
  report: null,
  notes: [],
};

const h = vi.hoisted(() => ({
  mode: "real" as "real" | "demo",
  reports: [] as {
    report_id: string;
    as_of_session: string;
    issued_at: string;
    origin: string;
    profile_id: string;
    profile_label: string;
    profile_version: string;
    strategy: string | null;
    clock: string | null;
    is_latest: boolean;
  }[],
  savedLayouts: new Map<string, { layout: unknown; saved_at: string | null }>(),
  saveCalls: [] as { name: string; layout: unknown }[],
  actionCalls: [] as { name: string; body: Record<string, unknown> }[],
  actionImpl: null as ((name: string, body: Record<string, unknown>) => Promise<unknown>) | null,
  securitiesError: false,
}));

vi.mock("./api", async (orig) => {
  const real = await orig<typeof import("./api")>();
  const meta = () => ({ ...META_REAL, mode: h.mode, demo: h.mode === "demo" });
  return {
    ...real,
    api: {
      ...real.api,
      session: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            token: "tok",
            mode: h.mode,
            home_name: "research_home_v14",
            home_id: "home_v14",
            config_id: "cfg_v14",
            version: "0.1.0",
            write_actions: ["record-cash", "record-fill", "record-correction"],
          },
        }),
      reports: () =>
        Promise.resolve({
          meta: meta(),
          data: { reports: h.reports, profiles: [], excluded_other_origin: 0 },
        }),
      securities: () =>
        h.securitiesError
          ? Promise.reject(new real.ApiError(500, "INTERNAL", "Report securities endpoint failed"))
          : Promise.resolve({ meta: meta(), data: { securities: [], total: 0 } }),
      ledger: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            account_id: "owner",
            note: "Live owner ledger.",
            rows: [
              {
                event_id: "ev_cash_1",
                date: "2026-10-18",
                type: "DEPOSIT",
                what: "Deposit into account",
                amount: 25000,
                fees: 0,
                status: "SETTLED",
                note: "Initial funding",
                corrects: null,
                corrected_by: null,
              },
            ],
            correctable: [{ event_id: "ev_cash_1", label: "2026-10-18 · DEPOSIT · 25,000.00 EGP" }],
          },
        }),
      equity: () =>
        Promise.resolve({
          meta: meta(),
          data: [],
        }),
      riskProfiles: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            change_note: "Risk profile limits apply when a daily report is generated.",
            change_supported: false,
            report_profile: null,
            profiles: [
              {
                profile_id: "conservative",
                version: "1",
                label: "Conservative",
                max_positions: 5,
                max_weight_per_name: "15%",
                cash_reserve_pct: "25%",
                max_days_to_exit: "3",
                min_forecast_confidence: "HIGH",
                allow_new_buys: true,
              },
            ],
          },
        }),
      research: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            current_strategy: null,
            campaigns: [],
            strategies: [],
            packets: [],
            approvals: [],
          },
        }),
      library: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            method_version: "bm25-v1",
            assistant: { available: false, reason: "AI provider is none." },
            documents: [],
            campaigns: [],
            exclusion_text: {},
          },
        }),
      system: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            counts: null,
            blockers: [],
            notes: [],
            sources: [{ Source: "egx_official", Kind: "OFFICIAL", Status: "NOT_VERIFIED", Usable: "no", Reason: "Awaiting live capture." }],
            quarantine_open: 0,
            quarantine: [],
            runs: [],
            backups: [],
            ledger_chain_ok: true,
            ledger_broken_at: null,
            memory_problems: 0,
            latest_backup_age_days: null,
            collector: { configured: false, root_name: null, runs: [], task: null, note: "Collector is read-only." },
            ai: {
              provider: "none",
              model: null,
              enabled: false,
              ceilings_per_run: { calls: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 },
              attempts: { total: 0, by_outcome: {}, mock_or_fixture: 0, input_tokens_known: 0, output_tokens_known: 0 },
              note: "AI is off.",
              recent_usage: [],
            },
          },
        }),
      freshness: () =>
        Promise.resolve({
          meta: meta(),
          data: { window_sessions: 60, start: null, end: null, rows: [], note: "No trading calendar sessions are stored yet." },
        }),
      stagingSummary: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            home_name: "research_home_v11_candidate_20261016",
            adapter: "egx_data_expansion_v1_yahoo",
            series: 4,
            rejected: [],
            first_session: "2023-01-01",
            last_session: "2026-10-01",
            decision: null,
            warnings: ["Staged candidate series are for research inspection only."],
            master: null,
            identity_notes: [],
            unresolved: {},
            uses: [{ use: "inspect", label: "Inspection (labelled, research-only)", decision: "ALLOWED_LABELLED", allowed: 4, not_allowed: 0, not_decided: 0 }],
            context_only: [],
          },
        }),
      stagingSeriesList: () => Promise.resolve({ meta: meta(), data: [] }),
      stagingBridge: () => Promise.resolve({ meta: meta(), data: { available: false, reason: "Not configured", status: null } }),
      candidates: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            imported: true,
            label: "Price candidate histories (research only)",
            package_version: "price_candidate_v4",
            manifest_sha256: "abc123def456",
            histories: [
              {
                series_id: "cand_comi",
                symbol: "COMI",
                isin: "EGS60121C018",
                source: "yahoo_chart_v8",
                current: true,
                derived_from: null,
                label: "COMI Yahoo close",
                first_session: "2023-01-01",
                last_session: "2026-10-01",
                rows: 420,
                fields: ["close"],
                currency: "EGP",
                price_basis: "REPORTED_UNADJUSTED_CLOSE",
                known_at: null,
                capture_id: null,
                raw_sha256: null,
                raw_verified_by_application: true,
                raw_verification: { status: "VERIFIED", verification_id: "v1", evidence: null },
                null_volume: 0,
                zero_volume: 0,
                required_return_masks: [],
                matrix_masks: null,
                package_eligibility: { descriptive: "ALLOWED" },
                application_use: { descriptive: "ALLOWED_LABELLED" },
                application_reasons: {},
                reconciliation: [],
                issues: [],
              },
            ],
            provenance_clarifications: [],
            forbidden: [],
            commands: [],
          },
        }),
      candidate: (id: string) =>
        Promise.resolve({
          meta: meta(),
          data: {
            history: {
              series_id: id,
              symbol: "COMI",
              isin: "EGS60121C018",
              source: "yahoo_chart_v8",
              current: true,
              derived_from: null,
              label: "COMI Yahoo close",
              first_session: "2023-01-01",
              last_session: "2026-10-01",
              rows: 420,
              fields: ["close"],
              currency: "EGP",
              price_basis: "REPORTED_UNADJUSTED_CLOSE",
              known_at: null,
              capture_id: null,
              raw_sha256: null,
              raw_verified_by_application: true,
              raw_verification: { status: "VERIFIED", verification_id: "v1", evidence: null },
              null_volume: 0,
              zero_volume: 0,
              required_return_masks: [],
              matrix_masks: null,
              package_eligibility: { descriptive: "ALLOWED" },
              application_use: { descriptive: "ALLOWED_LABELLED" },
              application_reasons: {},
              reconciliation: [],
              issues: [],
            },
            chart_label: "COMI close (research only)",
            points: [{ session: "2026-10-01", close: 82.5 }],
            volume: [],
            returns: null,
            returns_refused: null,
            uses: [{ use: "descriptive", package_decision: "ALLOWED", application_decision: "ALLOWED_LABELLED", reasons: [] }],
          },
        }),
      quantEngines: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            engines: [
              {
                name: "momentum",
                version: "1.0",
                title: "Cross-sectional momentum",
                summary: "Ranks assets by trailing returns.",
                panel_kinds: ["synthetic"],
                params: [],
                uses_costs: true,
                limitations: ["Synthetic verification only unless real panel is eligible."],
                capability: { implementation: "IMPLEMENTED", validation: "NOT_VALIDATED" },
                min_assets: 2,
                available_panels: ["synthetic"],
              },
            ],
            available_panels: ["synthetic"],
            cost_fields: [],
            capability_columns: ["implementation", "validation"],
            unavailable: [],
          },
        }),
      quantExperiments: () =>
        Promise.resolve({
          meta: meta(),
          data: { experiments: [] },
        }),
      ml: () =>
        Promise.resolve({
          meta: meta(),
          data: {
            pilot: "ml_pilot_v1",
            available: h.mode === "demo",
            refusal: h.mode === "real" ? "The ML workbench runs only in a DEMO home (start the server with --mode demo)." : null,
            datasets: [],
            runs: [],
            tunings: [],
            catalogue: [],
            threshold: 0.5,
            feature_definitions: [],
            limitations: ["DEMO research only."],
          },
        }),
      layout: (name: string) =>
        Promise.resolve({
          meta: meta(),
          data: { name, ...(h.savedLayouts.get(name) ?? { layout: null, saved_at: null }) },
        }),
      saveLayout: (name: string, layout: unknown) => {
        h.saveCalls.push({ name, layout });
        const saved_at = "2026-10-18T12:05:00Z";
        h.savedLayouts.set(name, { layout, saved_at });
        return Promise.resolve({ meta: meta(), data: { name, layout, saved_at } });
      },
      action: (name: string, body: Record<string, unknown>) => {
        h.actionCalls.push({ name, body });
        if (h.actionImpl) return h.actionImpl(name, body);
        return Promise.resolve({
          meta: meta(),
          data: { ok: true, action: name, message: "Recorded in your local ledger.", effect: "Event stored." },
        });
      },
    },
  };
});

import { App } from "./App";
import { resetEntryStateForTests } from "./entryForms";

let isNarrowViewport = false;
const mediaListeners = new Set<() => void>();

function setViewport(narrow: boolean) {
  isNarrowViewport = narrow;
  window.matchMedia = ((q: string) => ({
    get matches() {
      return q.includes("max-width") ? isNarrowViewport : false;
    },
    media: q,
    onchange: null,
    addEventListener: (_ev: string, fn: () => void) => {
      mediaListeners.add(fn);
    },
    removeEventListener: (_ev: string, fn: () => void) => {
      mediaListeners.delete(fn);
    },
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  mediaListeners.forEach((fn) => fn());
}

function openApp(search: string) {
  window.history.replaceState(null, "", `/${search}`);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <StrictMode>
      <QueryClientProvider client={qc}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
}

beforeEach(() => {
  h.mode = "real";
  h.reports = [];
  h.savedLayouts.clear();
  h.saveCalls = [];
  h.actionCalls = [];
  h.actionImpl = null;
  h.securitiesError = false;
  setJournalStore(new MemoryJournal());
  resetEntryStateForTests();
  vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
  if (typeof ResizeObserver === "undefined") {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      },
    );
  }
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => (isNarrowViewport ? 390 : 1280));
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(() => 800);
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(() => (isNarrowViewport ? 390 : 1280));
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(() => 800);
  setViewport(false);
});
// These tests mount the full App several times under StrictMode: 0.8-2.5 s alone, up to 4.7 s under full-suite CPU
// contention, with failures seen at 5.2-5.7 s. Every findBy/waitFor keeps its own 1 s wait, so a broken step still fails
// fast. Evidence: docs/evidence/ui_2026-10-19/test_reliability/.
const FULL_APP_TIMEOUT_MS = 15_000;


afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("1. No-report Terminal workspace dock and panel controls", () => {
  it("keeps Daily/Market dock, Add panel and Reset layout active when zero daily reports exist", async () => {
    openApp("?ws=market");
    // Report-dependent panels explain their own missing report input rather than replacing the dock
    expect(await screen.findByText(/The watchlist shows the securities of an issued daily report/i)).toBeTruthy();
    expect(screen.getByText(/The daily brief summarises an issued daily report/i)).toBeTruthy();

    // Add panel and Reset layout controls remain present and functional without a report
    const addBtn = screen.getByRole("button", { name: /Add panel/i });
    const resetBtn = screen.getByRole("button", { name: /Reset layout/i });
    expect(addBtn).toBeTruthy();
    expect(resetBtn).toBeTruthy();

    fireEvent.click(addBtn);
    const menu = screen.getByRole("menu");
    fireEvent.click(within(menu).getByRole("menuitem", { name: /Your records/i }));
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();

    fireEvent.click(resetBtn);
    expect(await screen.findByText(/Starter layout restored/i)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
  }, FULL_APP_TIMEOUT_MS);
});

describe("2. Panel discoverability and saved-layout compatibility", () => {
  it("includes candidates in Data starter panels and ml + quant in Research starter panels", () => {
    expect(starterPanels("data")).toContain("candidates");
    expect(starterPanels("research")).toContain("quant");
    expect(starterPanels("research")).toContain("ml");
    expect(parseUrl(toSearch({ view: "research", ws: "research", panel: "ml" }))).toEqual({
      view: "research",
      ws: "research",
      panel: "ml",
    });
  });

  it("opens Candidate histories in one click on a narrow viewport without writing a desktop layout", async () => {
    setViewport(true);
    openApp("?ws=data");
    const statusPane = await screen.findByRole("region", { name: "Daily status" });
    fireEvent.click(within(statusPane).getByRole("button", { name: "Candidate histories" }));
    expect(await screen.findByText(/price_candidate_v4/i)).toBeTruthy();
    expect(h.saveCalls.length).toBe(0);
  });

  it("restores a customized desktop Data layout missing Candidate histories without saving, then adds Candidate histories on quick-open while preserving custom panels", async () => {
    // 1. Create a genuine customized desktop layout for term-data: close Candidate histories and add Your records (ledger)
    openApp("?ws=data&panel=candidates");
    await screen.findByText(/price_candidate_v4/i);
    fireEvent.click(screen.getAllByRole("button", { name: "Close Candidate histories" })[0]!);
    fireEvent.click(screen.getByRole("button", { name: /Add panel/i }));
    fireEvent.click(within(screen.getByRole("menu")).getByRole("menuitem", { name: /Your records/i }));
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
    cleanup(); // flushes pending layout save for term-data

    const customDataLayout = h.savedLayouts.get("term-data")?.layout as {
      panels?: Record<string, unknown>;
      grid?: unknown;
    };
    expect(customDataLayout?.panels).toBeTruthy();
    expect(Object.keys(customDataLayout.panels!)).toContain("ledger");
    expect(Object.keys(customDataLayout.panels!)).not.toContain("candidates");
    const customPanelCount = Object.keys(customDataLayout.panels!).length;
    expect(customPanelCount).toBeGreaterThanOrEqual(4);

    // 2. Reopen ?ws=data on desktop: restores the customized layout with 0 saves and does not auto-reset
    h.saveCalls = [];
    openApp("?ws=data");
    expect(await screen.findByText(/Layout restored/i)).toBeTruthy();
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
    expect(screen.queryByText(/price_candidate_v4/i)).toBeNull();
    expect(h.saveCalls.length).toBe(0);

    // 3. Click Candidate histories quick-open inside Daily status: opens candidates without losing custom ledger panel
    const statusPane = (await screen.findAllByRole("region", { name: "Daily status" }))[0]!;
    fireEvent.click(within(statusPane).getAllByRole("button", { name: "Candidate histories" })[0]!);
    expect(await screen.findByText(/price_candidate_v4/i)).toBeTruthy();
    expect(screen.getByText(/Initial funding/i)).toBeTruthy();

    // 4. Switch to Daily / Market and back to Data: customized layout + opened panel both survive round-trip navigation
    fireEvent.click(screen.getByRole("link", { name: "Daily / Market" }));
    expect(await screen.findByText(/The watchlist shows the securities of an issued daily report/i)).toBeTruthy();
    const updatedDataLayout = h.savedLayouts.get("term-data")?.layout as { panels?: Record<string, unknown> };
    expect(Object.keys(updatedDataLayout?.panels ?? {})).toEqual(
      expect.arrayContaining(["status", "staged", "ledger", "candidates"]),
    );

    fireEvent.click(screen.getByRole("link", { name: "Data" }));
    expect(await screen.findByText(/price_candidate_v4/i)).toBeTruthy();
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
  }, FULL_APP_TIMEOUT_MS);

  it("restores a customized desktop Research layout missing ML workbench without saving, then opens ML workbench on quick-open while keeping custom panels", async () => {
    openApp("?ws=research&panel=ml");
    await screen.findAllByRole("region", { name: "ML workbench" });
    fireEvent.click(screen.getAllByRole("button", { name: "Close ML workbench" })[0]!);
    fireEvent.click(screen.getByRole("button", { name: /Add panel/i }));
    fireEvent.click(within(screen.getByRole("menu")).getByRole("menuitem", { name: /Your records/i }));
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
    cleanup();

    const customResearchLayout = h.savedLayouts.get("term-research")?.layout as { panels?: Record<string, unknown> };
    expect(Object.keys(customResearchLayout?.panels ?? {})).toContain("ledger");
    expect(Object.keys(customResearchLayout?.panels ?? {})).not.toContain("ml");

    h.saveCalls = [];
    openApp("?ws=research");
    expect(await screen.findByText(/Layout restored/i)).toBeTruthy();
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
    expect(h.saveCalls.length).toBe(0);

    const strategiesPane = (await screen.findAllByRole("region", { name: "Strategies" }))[0]!;
    fireEvent.click(within(strategiesPane).getAllByRole("button", { name: "ML workbench" })[0]!);
    expect((await screen.findAllByRole("region", { name: "ML workbench" })).length).toBeGreaterThan(0);
    expect(screen.getByText(/Initial funding/i)).toBeTruthy();
  }, FULL_APP_TIMEOUT_MS);

  it("navigates across desktop workspaces via panel deep-links, browser popstate, and viewport transitions without calling the outgoing dock", async () => {
    openApp("?ws=market");
    await screen.findByText(/The watchlist shows the securities of an issued daily report/i);
    expect(h.saveCalls.length).toBe(0);

    // 1. Market -> Research / Quant workbench
    fireEvent.click(screen.getAllByRole("button", { name: "Quant workbench" })[0]!);
    expect(await screen.findByRole("region", { name: "Quant workbench" })).toBeTruthy();
    expect(window.location.search).toContain("ws=research");
    expect(window.location.search).toContain("panel=quant");
    expect(h.savedLayouts.has("term-market")).toBe(false);

    // 2. Browser Back (popstate) to Market, then Market -> Data / Candidate histories
    window.history.pushState(null, "", "/?ws=market");
    fireEvent(window, new PopStateEvent("popstate"));
    await screen.findByText(/The watchlist shows the securities of an issued daily report/i);

    fireEvent.click(screen.getAllByRole("button", { name: "Candidate histories" })[0]!);
    expect(await screen.findByText(/price_candidate_v4/i)).toBeTruthy();
    expect(window.location.search).toContain("ws=data");
    expect(window.location.search).toContain("panel=candidates");
    expect(h.savedLayouts.has("term-market")).toBe(false);

    // 3. Return to Market, then Market -> Portfolio / Record cash / ledger
    fireEvent.click(screen.getByRole("link", { name: "Daily / Market" }));
    await screen.findByText(/The watchlist shows the securities of an issued daily report/i);

    fireEvent.click(screen.getAllByRole("button", { name: "Record cash / ledger" })[0]!);
    expect(await screen.findByRole("region", { name: "Record your own trades and cash" })).toBeTruthy();
    expect(window.location.search).toContain("ws=portfolio");
    expect(window.location.search).toContain("panel=entry");
    expect(h.savedLayouts.has("term-market")).toBe(false);

    // 4. Direct desktop URL entry and desktop <-> narrow transition while a panel parameter is active
    cleanup();
    openApp("?ws=research&panel=ml");
    expect(await screen.findByRole("region", { name: "ML workbench" })).toBeTruthy();

    setViewport(true);
    expect(await screen.findByRole("region", { name: "ML workbench" })).toBeTruthy();

    setViewport(false);
    expect(await screen.findByRole("region", { name: "ML workbench" })).toBeTruthy();
  }, FULL_APP_TIMEOUT_MS);
});

describe("3. Report-independent Portfolio and Cash entry", () => {
  it("falls back to Cairo today when defaultEntryDate is called without a report session", () => {
    const fixed = new Date("2026-10-18T12:00:00Z");
    expect(defaultEntryDate("real", undefined, fixed)).toBe("2026-10-18");
    expect(defaultEntryDate("demo", undefined, fixed)).toBe("2026-10-18");
    expect(defaultEntryDate("demo", "2025-08-18", fixed)).toBe("2025-08-18");
    expect(DEMO_DATE_NOTE).toContain("Demo");
  });

  it("renders Simple-view Portfolio without a report and submits Cash entry with idempotency and unknown-outcome recovery", async () => {
    openApp("?ui=simple&view=portfolio");
    expect(await screen.findByRole("heading", { name: "Portfolio" })).toBeTruthy();
    // Live ledger and risk profiles render without a daily report
    expect(await screen.findByText(/Initial funding/i)).toBeTruthy();
    expect(await screen.findByText(/Conservative \(v1\)/i)).toBeTruthy();

    // Cash form is active by default when no report exists and does not wait on report securities
    const cashForm = await screen.findByRole("form", { name: "Record a cash movement" });
    const amountInput = within(cashForm).getByLabelText(/Amount \(EGP\)/i);
    fireEvent.change(amountInput, { target: { value: "5000" } });

    // Simulate network drop (unknown outcome) on first attempt, then clean recovery on retry with same submission_id
    let attempts = 0;
    h.actionImpl = async () => {
      attempts += 1;
      if (attempts === 1) throw new TypeError("Failed to fetch");
      return { meta: META_REAL, data: { ok: true, action: "record-cash", message: "Cash deposit recorded.", effect: "Saved." } };
    };

    fireEvent.click(within(cashForm).getByRole("button", { name: "Record cash movement" }));
    await within(cashForm).findByRole("button", { name: /Send again \(safe\)/i });
    expect(h.actionCalls.length).toBe(1);
    const firstSubId = h.actionCalls[0]!.body.submission_id;
    expect(typeof firstSubId).toBe("string");

    // Verify discard confirmation safety gate ("Keep it" preserves the unresolved entry)
    fireEvent.click(within(cashForm).getByRole("button", { name: /Discard it/i }));
    expect(within(cashForm).getByText(/Discard this unresolved entry\?/i)).toBeTruthy();
    fireEvent.click(within(cashForm).getByRole("button", { name: "Keep it" }));

    // Resend uses the exact same submission_id
    fireEvent.click(within(cashForm).getByRole("button", { name: /Send again \(safe\)/i }));
    await waitFor(() => expect(h.actionCalls.length).toBe(2));
    expect(h.actionCalls[1]!.body.submission_id).toBe(firstSubId);
    expect(await within(cashForm).findByText(/Cash deposit recorded/i)).toBeTruthy();

    // Trade tab still enforces report security identity requirement
    fireEvent.click(screen.getByRole("button", { name: "Purchase or sale" }));
    expect(screen.getByText(/No securities in this report to record against/i)).toBeTruthy();
  }, FULL_APP_TIMEOUT_MS);

  it("keeps Cash entry unblocked in Terminal EntryPanel even when report securities fail to load", async () => {
    h.reports = [
      {
        report_id: "rep_1",
        as_of_session: "2026-10-18",
        issued_at: "2026-10-18T14:00:00Z",
        origin: "REAL",
        profile_id: "conservative",
        profile_label: "Conservative",
        profile_version: "1",
        strategy: null,
        clock: null,
        is_latest: true,
      },
    ];
    h.securitiesError = true;
    setViewport(true);
    openApp("?ws=portfolio&panel=entry");
    const pane = await screen.findByRole("region", { name: "Record your own trades and cash" });
    fireEvent.click(within(pane).getByRole("button", { name: "Cash" }));
    const cashForm = await within(pane).findByRole("form", { name: "Record a cash movement" });
    expect(within(cashForm).getByLabelText(/Amount \(EGP\)/i)).toBeTruthy();
  });
});

describe("4. Simple-view routes to Quant, ML and Candidate histories", () => {
  it("exposes Quant and ML workbenches in Simple-view Research with backend-accurate engine descriptions while preserving the REAL-mode ML restriction", async () => {
    h.mode = "real";
    openApp("?ui=simple&view=research");
    expect(await screen.findByRole("heading", { name: "Quant and ML workbenches" })).toBeTruthy();
    expect(screen.getByText(/DEMO research only \(restricted in REAL mode\)/i)).toBeTruthy();

    // Introductory copy matches the actual backend quant catalogue and never claims unsupported Heston/Merton jump-diffusion/GBM models
    expect(screen.getByText(/historical block bootstrap, parametric normal and Student-t/i)).toBeTruthy();
    expect(screen.getByText(/Black-Scholes-Merton European\/American vanilla options and Greeks/i)).toBeTruthy();
    expect(screen.queryByText(/Heston/i)).toBeNull();
    expect(screen.queryByText(/GBM/i)).toBeNull();

    // Open ML workbench inline in REAL mode -> shows the REAL-mode restriction, never simulates ML execution
    fireEvent.click(screen.getByRole("button", { name: "Open ML workbench here" }));
    expect(await screen.findByText(/The ML workbench is not available/i)).toBeTruthy();
    expect(screen.getByText(/start the server with --mode demo/i)).toBeTruthy();

    // Open Quant workbench inline -> loads interactive Quant workbench
    fireEvent.click(screen.getByRole("button", { name: "Open Quant workbench here" }));
    expect(await screen.findByRole("region", { name: "Quant workbench" })).toBeTruthy();
  });

  it("exposes Candidate histories in Simple-view Data & system", async () => {
    h.mode = "real";
    openApp("?ui=simple&view=system");
    expect(await screen.findByRole("heading", { name: "Candidate histories (research-only)" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Open Candidate histories here" }));
    expect(await screen.findByText(/price_candidate_v4/i)).toBeTruthy();
  });
});
