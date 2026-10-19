// @vitest-environment jsdom
// The readiness view's states: empty, loading, error, a search and a filter that change nothing else, keyboard selection,
// long identifiers, and statuses that read as words (the colour only reinforces them). Synthetic fixtures shaped like the
// API's answers; only the network layer and the chart canvas are replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "real", demo: false, origins: [], context: "STAGING_DESCRIPTIVE",
  generated_at: "2026-10-16T00:00:00Z", report: null, notes: [] };
const NO_CANDLES = "Reported closes only - price basis UNKNOWN - no open/high/low, no candlesticks";

const mocks = vi.hoisted(() => ({ candidates: vi.fn(), candidate: vi.fn(), candidateAction: vi.fn(), line: vi.fn() }));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, candidates: mocks.candidates, candidate: mocks.candidate, candidateAction: mocks.candidateAction } };
});
vi.mock("../../charts", () => ({
  DatedLine: (p: { points: { date: string; value: number }[]; label: string }) => {
    mocks.line(p);
    return <div data-testid="dated-line" aria-label={p.label} />;
  },
}));

import { TermCtx, type TermValue } from "../context";
import { CandidatesPanel } from "./candidates";

// Fix 1 is a claim about the text of the rules, so the stylesheet and the Simple page are read as files rather than
// imported: this project runs Vitest with `css: false`, which answers a `.css?raw` import with an empty module. The
// specifier is computed because no Node type definitions are installed here.
const disk = await import("node:" + "fs");
const asText = (relative: string) => String(disk.readFileSync(new URL(relative, import.meta.url), "utf8"));
const readinessCss = asText("../readiness.css");
const systemPage = asText("../../pages/System.tsx");

const history = (over: Record<string, unknown> = {}) => ({
  series_id: "ser_comi", symbol: "COMI.CA", isin: "EGS60121C018", source: "EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE", current: true,
  derived_from: null, label: "RESEARCH_ONLY historical download", first_session: "2026-01-04", last_session: "2026-01-13", rows: 8,
  fields: ["close", "volume"], currency: "EGP", price_basis: "UNKNOWN", known_at: "2026-01-14T17:30:01.000000+00:00",
  capture_id: "20260114T173000000000Z_COMI", raw_sha256: "d".repeat(64), raw_verified_by_application: false, raw_verification: null,
  null_volume: 1, zero_volume: 1, required_return_masks: [], matrix_masks: null,
  package_eligibility: { close_only_research: "ALLOWED", recommendations: "DENIED" },
  application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "NOT_ADMITTED" },
  application_reasons: { research_close_only: [], recommendation: ["RAW_UNVERIFIED:raw payload not re-hashed"] },
  reconciliation: [], issues: [], ...over,
});

const LIST = (histories: Record<string, unknown>[], over: Record<string, unknown> = {}) => ({ meta: META, data: {
  imported: histories.length > 0, label: "RESEARCH_ONLY historical download (not point-in-time; price basis UNKNOWN; close and volume only)",
  package_version: "egx_price_integration_candidate_v4_20261016", manifest_sha256: "m".repeat(64),
  histories,
  provenance_clarifications: [{ reviewed_service_checkpoint: "7c2f830", statement: "The manifest field names the historical base, not the reviewed checkpoint." }],
  forbidden: ["ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"],
  commands: ["egxlab staging price-candidate import --review-home R"], ...over,
} });

const DETAIL = (over: Record<string, unknown> = {}) => ({ meta: META, data: {
  history: history(), chart_label: NO_CANDLES,
  points: [{ session: "2026-01-04", close: 10.5 }],
  volume: [{ session: "2026-01-04", volume: 1000 }, { session: "2026-01-05", volume: null }],
  returns: null, returns_refused: null,
  uses: [
    { use: "descriptive_charts", package_decision: "ALLOWED", application_decision: "ALLOWED_LABELLED", reasons: [NO_CANDLES] },
    { use: "close_only_research", package_decision: "ALLOWED", application_decision: "SUITABLE_LIMITED", reasons: [] },
    { use: "recommendations", package_decision: "DENIED", application_decision: "NOT_ADMITTED", reasons: ["raw payload not re-hashed"] },
    { use: "orders", package_decision: "DENIED", application_decision: "NEVER", reasons: ["This program never places orders."] }],
  ...over,
} });

function mount(staging = true) {
  const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview" }, go: () => undefined, report: undefined,
    rid: undefined, staging, openPanel: () => undefined };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { ...render(<QueryClientProvider client={qc}><TermCtx.Provider value={value}><CandidatesPanel /></TermCtx.Provider></QueryClientProvider>), qc };
}

/** The panel under StrictMode — the configuration `src/main.tsx` actually renders, where React renders every component
 *  twice and a component that only survives its first render is caught. `again()` re-renders the same element with the
 *  same props, which a component that recorded anything while rendering also fails. */
function mountStrict(staging = true) {
  const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview" }, go: () => undefined, report: undefined,
    rid: undefined, staging, openPanel: () => undefined };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const tree = (
    <StrictMode>
      <QueryClientProvider client={qc}>
        <TermCtx.Provider value={value}><CandidatesPanel /></TermCtx.Provider>
      </QueryClientProvider>
    </StrictMode>
  );
  const view = render(tree);
  return { ...view, again: () => view.rerender(tree) };
}

beforeEach(() => { for (const m of Object.values(mocks)) m.mockReset(); });
afterEach(cleanup);

describe("readiness view states", () => {
  it("shows a loading line while the answer is on its way", async () => {
    mocks.candidates.mockReturnValue(new Promise(() => undefined));
    mount();
    expect(await screen.findByRole("status")).toHaveProperty("textContent", "Loading data readiness…");
  });

  it("shows the service's message when it answers 404, not an empty readiness table", async () => {
    mocks.candidates.mockRejectedValue(Object.assign(new Error("No review home is configured (start the app with --staging-home)."),
      { status: 404 }));
    mount();
    expect(await screen.findByText("No staged data configured")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows an error without pretending the data is empty", async () => {
    mocks.candidates.mockRejectedValue(new Error("The local EGX Quant Lab service is not reachable."));
    mount();
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/could not be shown/i);
    expect(alert.textContent).toMatch(/not reachable/);
  });

  it("says nothing is staged and offers only the import step", async () => {
    mocks.candidates.mockResolvedValue(LIST([]));
    mount();
    expect(await screen.findByText("No candidate histories are staged yet")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("button", { name: "Import candidate histories" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Verify raw evidence" })).toBeNull();
  });
});

describe("readiness rows", () => {
  const rows = [
    history(),
    history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010",
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: ["40 sessions < 120"], recommendation: ["STALE:4 sessions behind expected 2026-01-14"] } }),
    history({ series_id: "ser_east", symbol: "EAST.CA", isin: null,
      application_use: { research_close_only: null, recommendation: null }, application_reasons: {} }),
  ];

  it("writes each status as words, with the mark hidden from assistive technology", async () => {
    mocks.candidates.mockResolvedValue(LIST(rows));
    const { container } = mount();
    await screen.findByRole("table", { name: "Data readiness by security" });
    const tags = Array.from(container.querySelectorAll(".rd-status"));
    expect(tags.map((t) => t.textContent)).toEqual([
      "✓Allowed, with limits", "×Blocked",
      "×Not allowed", "×Blocked",
      "?Not recorded", "?Not recorded",
    ]);
    for (const t of tags) expect(t.querySelector("i")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("reports an absent decision as not recorded and keeps it out of both filters", async () => {
    mocks.candidates.mockResolvedValue(LIST(rows));
    mount();
    await screen.findByRole("table", { name: "Data readiness by security" });
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "research" } });
    await waitFor(() => expect(screen.getByText("1 of 3 histories shown.")).toBeTruthy());
    const table = screen.getByRole("table", { name: "Data readiness by security" });
    expect(within(table).queryByText("EAST.CA")).toBeNull();
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "blocked" } });
    await waitFor(() => expect(screen.getByText("2 of 3 histories shown.")).toBeTruthy());
  });

  it("finds a history by symbol, ISIN or capture id, and says when nothing matches", async () => {
    mocks.candidates.mockResolvedValue(LIST(rows));
    mount();
    await screen.findByRole("table", { name: "Data readiness by security" });
    const find = screen.getByLabelText("Find");
    fireEvent.change(find, { target: { value: "EGS01041C010" } });
    await waitFor(() => expect(screen.getByText("1 of 3 histories shown.")).toBeTruthy());
    expect(screen.getByText("INFI.CA")).toBeTruthy();
    fireEvent.change(find, { target: { value: "nothing-here" } });
    expect(await screen.findByText("No history matches this search and filter.")).toBeTruthy();
  });

  it("keeps a long symbol and identifier whole instead of shortening them", async () => {
    const long = "EGS" + "9".repeat(40);
    mocks.candidates.mockResolvedValue(LIST([history({ symbol: "A-VERY-LONG-SYMBOL-FOR-ONE-SECURITY-CA", isin: long })]));
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    expect(within(table).getByText("A-VERY-LONG-SYMBOL-FOR-ONE-SECURITY-CA")).toBeTruthy();
    expect(within(table).getByText(long)).toBeTruthy();
  });

  it("opens a history with the keyboard and answers the five questions", async () => {
    mocks.candidates.mockResolvedValue(LIST([history()]));
    mocks.candidate.mockResolvedValue(DETAIL());
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    const row = table.querySelector("tbody tr")!;
    expect(row.getAttribute("tabindex")).toBe("0");
    fireEvent.keyDown(row, { key: "Enter" });
    expect(await screen.findByRole("region", { name: "COMI.CA data readiness" })).toBeTruthy();
    expect(mocks.candidate).toHaveBeenCalledWith("ser_comi");
    expect(screen.getByText("What data this is")).toBeTruthy();
    expect(screen.getByText("What you can use it for")).toBeTruthy();
    expect(screen.getByText("What blocks the other uses")).toBeTruthy();
    expect(screen.getByText(/Where this came from \(provenance and capture\)/)).toBeTruthy();
  });
});

describe("the detail answers in plain words", () => {
  beforeEach(() => {
    mocks.candidates.mockResolvedValue(LIST([history()]));
    mocks.candidate.mockResolvedValue(DETAIL());
  });

  it("separates capture time from the market dates covered and marks the name as absent", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const labels = Array.from(region.querySelectorAll(".t-metrics dt")).map((x) => x.textContent);
    expect(labels).toEqual(["Covered", "Fields", "Currency", "Price basis", "Capture time", "Name"]);
    expect(within(region).getByText("4 Jan 2026 – 13 Jan 2026")).toBeTruthy();
    expect(within(region).getAllByText("14 Jan 2026, 17:30 UTC").length).toBeGreaterThan(0);
    expect(within(region).getByText("not the session dates")).toBeTruthy();
    expect(within(region).getByText("not in this answer")).toBeTruthy();
    expect(within(region).getByText(/The capture time is when this copy was taken/)).toBeTruthy();
  });

  it("shows the two statuses side by side and explains the recommendation blocker with its evidence", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(within(region).getByText("Close-only research")).toBeTruthy();
    expect(within(region).getByText("Recommendation admission")).toBeTruthy();
    const block = within(region).getAllByRole("listitem").find((li) => li.className === "rd-block")!;
    expect(block.textContent).toMatch(/The raw payload has not been re-hashed/);
    expect(block.textContent).toMatch(/Evidence that would resolve it:/);
    expect(block.textContent).toMatch(/Verify raw evidence re-hashes and re-parses/);
    expect(block.textContent).toMatch(/RAW_UNVERIFIED/);            // the code stays available
  });

  it("does not offer a control for a use that is never served", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const names = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    expect(names.join(" ")).not.toMatch(/\b(orders?|recommend\w*|backtests?|portfolio)\b/i);
    expect(screen.getByText(/Never served from staged histories/)).toBeTruthy();
    expect(screen.getByText(/not validated/i)).toBeTruthy();
  });

  it("still shows the application's raw check state in the detail, now that the list has no such column", async () => {
    const h = history({ raw_verified_by_application: true });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const dt = Array.from(region.querySelectorAll("dl.kv-t dt")).find((t) => t.textContent === "Raw check");
    expect(dt?.nextElementSibling?.textContent).toBe("Verified by this application");
  });

  it("keeps the technical provenance expandable and complete", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const details = Array.from(document.querySelectorAll("details"));
    expect(details.length).toBeGreaterThanOrEqual(2);
    expect(details.some((d) => d.open)).toBe(false);               // closed until asked for
    expect(screen.getByText("20260114T173000000000Z_COMI")).toBeTruthy();
    expect(screen.getByText("d".repeat(64))).toBeTruthy();
    expect(screen.getByText("EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE")).toBeTruthy();
    expect(screen.getByText(/No cross-source reconciliation is recorded yet/)).toBeTruthy();
  });
});

// ------------------------------------------------------------------------------------ correction pass, rendered regressions

/** Make the narrow-screen branch of the view active (jsdom has no matchMedia of its own). */
function installNarrow() {
  const original = window.matchMedia;
  window.matchMedia = ((query: string) => ({
    matches: true, media: query, onchange: null,
    addEventListener: () => undefined, removeEventListener: () => undefined,
    addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  return () => { window.matchMedia = original; };
}

/** The blocker block whose text contains `title`. */
function blockWith(title: string): HTMLElement {
  const hit = screen.getAllByRole("listitem")
    .find((li) => li.className === "rd-block" && (li.textContent ?? "").includes(title));
  if (!hit) throw new Error(`no blocker block for: ${title}`);
  return hit;
}

const PARTIAL = history({
  series_id: "ser_part", symbol: "PART.CA", isin: "ZZPART0001", fields: ["close", "volume", "open"],
  application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
  application_reasons: { research_close_only: ["40 sessions < 120"], recommendation: ["FIELDS:close-only (no OHLC)"] },
});

describe("partial open/high/low reads the same in every layout", () => {
  it("names the missing fields in the desktop row", async () => {
    mocks.candidates.mockResolvedValue(LIST([PARTIAL]));
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    const cells = Array.from(table.querySelectorAll("tbody tr")[0]!.querySelectorAll("td")).map((c) => c.textContent);
    expect(cells[3]).toContain("close, volume, open");
    expect(cells[3]).toContain("OHLC incomplete (missing high, low)");
    expect(cells[3]).not.toContain("no open/high/low");
  });

  it("names them in the detail, and never says all three are absent", async () => {
    mocks.candidates.mockResolvedValue(LIST([PARTIAL]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: PARTIAL }));
    mount();
    fireEvent.click(await screen.findByText("PART.CA"));
    const region = await screen.findByRole("region", { name: "PART.CA data readiness" });
    expect(within(region).getByText("OHLC incomplete (missing high, low)")).toBeTruthy();
    expect(within(region).queryByText("no open/high/low")).toBeNull();
  });

  it("names them in the mobile card", async () => {
    const restore = installNarrow();
    try {
      mocks.candidates.mockResolvedValue(LIST([PARTIAL]));
      mount();
      const card = await screen.findByRole("button", { name: /PART\.CA/ });
      expect(card.textContent).toContain("close, volume, open");
      expect(card.textContent).toContain("OHLC incomplete (missing high, low)");
      expect(card.textContent).not.toContain("no open/high/low");
    } finally {
      restore();
    }
  });

  it("still says no open/high/low when the source has none of the three", async () => {
    const bare = history({ series_id: "ser_bare", symbol: "BARE.CA", fields: ["close", "volume"] });
    mocks.candidates.mockResolvedValue(LIST([bare]));
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    const cells = Array.from(table.querySelectorAll("tbody tr")[0]!.querySelectorAll("td")).map((c) => c.textContent);
    expect(cells[3]).toContain("no open/high/low");
  });
});

describe("the corrected blocker wording, rendered", () => {
  const UNRESOLVED = "basis not event-consistent on this series' own data (UNRESOLVED; event-source selection "
    + "NO_ACCEPTABLE_SOURCE); provider event lists are unverified, so an absent event proves nothing";

  it("shows an unresolved corporate-action check neutrally and keeps the whole reason", async () => {
    const h = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: [UNRESOLVED], recommendation: [] },
    });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const block = blockWith("Corporate-action consistency is not established");
    expect(block.textContent).toContain(UNRESOLVED);                        // complete reason, verbatim
    expect(block.textContent).not.toMatch(/not consistent with its own corporate actions/i);
    expect(block.textContent).toContain("No control in this panel changes this.");
    expect(block.textContent).not.toMatch(/Import candidate histories re-runs/);
    expect(block.textContent).not.toMatch(/unreliable/);
  });

  it("shows the configured minimum as a condition, not a verdict", async () => {
    const h = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: ["40 sessions < 120"], recommendation: [] },
    });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const block = blockWith("Below the configured minimum for this research use");
    expect(block.textContent).toContain("Below the configured minimum for this research use (40 of 120 sessions)");
    expect(block.textContent).not.toMatch(/unreliable|too few/i);
  });

  it("shows the raw basis and the outcome the service names as two separate facts", async () => {
    const h = history({
      price_basis: "UNKNOWN",
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: [UNRESOLVED], recommendation: [] },
    });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(screen.getByText("Raw price basis")).toBeTruthy();
    expect(screen.getByText("Basis outcome")).toBeTruthy();
    expect(screen.getByText(/says nothing about whether a separate basis assessment exists/)).toBeTruthy();
    expect(screen.getByText(/the service's own word, echoed here; not a verified basis/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/no determination is recorded/i);
    // the raw basis stays UNKNOWN in its own metric even though an outcome is named
    const region = screen.getByRole("region", { name: "COMI.CA data readiness" });
    const metric = Array.from(region.querySelectorAll(".t-metrics > div"))
      .find((d) => d.querySelector("dt")?.textContent === "Price basis");
    expect(metric?.querySelector("dd")?.textContent).toBe("UNKNOWN");
  });
});

// --------------------------------------------------------------------------------------------------- polish pass regressions

/** A matchMedia stub whose answer can be flipped after mount, firing its listeners like a real resize would. */
function installSwitchableNarrow(start = false) {
  const original = window.matchMedia;
  let matches = start;
  const listeners = new Set<() => void>();
  window.matchMedia = ((query: string) => ({
    get matches() { return matches; },
    media: query, onchange: null,
    addEventListener: (_: string, fn: () => void) => { listeners.add(fn); },
    removeEventListener: (_: string, fn: () => void) => { listeners.delete(fn); },
    addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
  return {
    set(value: boolean) { matches = value; listeners.forEach((fn) => fn()); },
    restore() { window.matchMedia = original; },
  };
}

function installScrollSpy() {
  const original = window.HTMLElement.prototype.scrollIntoView;
  const spy = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = spy;
  return { spy, restore() { window.HTMLElement.prototype.scrollIntoView = original; } };
}

/** The same, but keeping the element that was scrolled, so a test can say where the view landed and not only how. */
function installScrollRecorder() {
  const original = window.HTMLElement.prototype.scrollIntoView;
  const calls: { el: HTMLElement; arg: unknown }[] = [];
  window.HTMLElement.prototype.scrollIntoView = function (this: HTMLElement, arg?: unknown) { calls.push({ el: this, arg }); };
  return { calls, restore() { window.HTMLElement.prototype.scrollIntoView = original; } };
}

describe("the polish pass: the answers first, each reason once", () => {
  beforeEach(() => {
    mocks.candidates.mockResolvedValue(LIST([history()]));
    mocks.candidate.mockResolvedValue(DETAIL());
  });

  it("names the first recorded reason in each use answer, without ranking anything", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(within(region).getByText(/First reason as recorded: The raw payload has not been re-hashed/)).toBeTruthy();
    expect(within(region).getByText("No blocker is recorded for this use.")).toBeTruthy();
    expect(region.textContent).not.toMatch(/most important|severity|readiness score/i);
  });

  it("keeps the service's reason inside the blocker block, folded until asked for", async () => {
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const raw = document.querySelector("details.rd-raw") as HTMLDetailsElement;
    expect(raw).toBeTruthy();
    expect(raw.open).toBe(false);
    expect(raw.textContent).toContain("RAW_UNVERIFIED");
    fireEvent.click(within(raw).getByText("Service reason (verbatim)"));
    expect(raw.open).toBe(true);
  });

  it("writes a reason that blocks both uses once, and points at it from the other use", async () => {
    const both = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: ["ISSUE:CROSS_SOURCE_CONFLICT"], recommendation: ["ISSUE:CROSS_SOURCE_CONFLICT"] },
    });
    mocks.candidates.mockResolvedValue(LIST([both]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: both }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const full = screen.getAllByRole("listitem").filter((li) => li.className === "rd-block"
      && (li.textContent ?? "").includes("Open blocking issue: cross source conflict"));
    expect(full).toHaveLength(1);
    const refs = within(region).getAllByRole("listitem").filter((li) => li.className === "rd-ref");
    expect(refs).toHaveLength(1);
    const ref = refs[0];
    expect(ref?.textContent).toContain("the same reason as under Recommendation admission");
    expect(ref?.textContent).not.toContain("ISSUE:CROSS_SOURCE_CONFLICT");   // the code stays with the full block
  });

  it("folds the per-session volume and return tables behind labelled summaries, still complete", async () => {
    mocks.candidate.mockResolvedValue(DETAIL({
      returns: { series_id: "ser_comi", use: "close_only_research", label: "ISOLATED_DIAGNOSTIC; synthetic",
        app_research_gate: "x", known_at: "2026-01-14T17:30:01+00:00", masked: 1, mask_policy: "package required masks",
        dividend_ex_dates_info: [], returns: [
          { anchor: "2026-01-04", end: "2026-01-05", gap_sessions: 0, masked: false, mask_reasons: [], return: "0.0095238" },
          { anchor: "2026-01-12", end: "2026-01-13", gap_sessions: 0, masked: true, mask_reasons: ["package_mask"], return: null }] },
    }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    await screen.findByRole("region", { name: "COMI.CA data readiness" });
    const summaries = Array.from(document.querySelectorAll("details > summary")).map((s) => s.textContent ?? "");
    expect(summaries.some((t) => /Volume by session \(2 stored\)/.test(t))).toBe(true);
    expect(summaries.some((t) => /Close-to-close return windows \(2, 1 withheld\)/.test(t))).toBe(true);
    expect(screen.getByRole("table", { name: "Reported volume" })).toBeTruthy();
  });
});

describe("the polish pass: keyboard, selection and narrow screens", () => {
  it("moves row focus with the arrow keys and opens the focused row", async () => {
    mocks.candidates.mockResolvedValue(LIST([history(), history({ series_id: "ser_infi", symbol: "INFI.CA" })]));
    mocks.candidate.mockImplementation((id: string) => Promise.resolve(DETAIL({
      history: history({ series_id: id, symbol: id === "ser_infi" ? "INFI.CA" : "COMI.CA" }),
    })));
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    const [first, second] = Array.from(table.querySelectorAll("tbody tr")) as HTMLElement[];
    first!.focus();
    fireEvent.keyDown(first!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(second);
    fireEvent.keyDown(second!, { key: "Enter" });
    expect(await screen.findByRole("region", { name: "INFI.CA data readiness" })).toBeTruthy();
  });

  it("brings the selected detail into view on a narrow screen, and offers a way back to the list", async () => {
    const width = installSwitchableNarrow(true);
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      mount();
      fireEvent.click(await screen.findByRole("button", { name: /COMI\.CA/ }));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      expect(scroll.spy).toHaveBeenCalledWith({ block: "start" });
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });
    } finally {
      scroll.restore();
      width.restore();
    }
  });

  it("brings the detail's heading to the top on a wide screen too, where the list sits above it", async () => {
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      expect(scroll.spy).toHaveBeenCalledWith({ block: "start" });
    } finally {
      scroll.restore();
    }
  });

  it("keeps the selection when the screen width changes", async () => {
    const width = installSwitchableNarrow(false);
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      width.set(true);
      const card = await screen.findByRole("button", { name: /COMI\.CA/ });
      expect(card.getAttribute("aria-pressed")).toBe("true");
      expect(card.textContent).toContain("8 sessions");                 // the count keeps its unit in the card layout
      expect(card.textContent).toContain("basis UNKNOWN");              // the basis moved onto this line, it was not dropped
      width.set(false);
      const table = await screen.findByRole("table", { name: "Data readiness by security" });
      expect(table.querySelector("tbody tr[aria-selected=\"true\"]")).toBeTruthy();
    } finally {
      scroll.restore();
      width.restore();
    }
  });

  it("keeps the selected detail when a filter hides its row", async () => {
    mocks.candidates.mockResolvedValue(LIST([history(),
      history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010", current: false })]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: history({ series_id: "ser_infi", symbol: "INFI.CA" }) }));
    mount();
    fireEvent.click(await screen.findByText("INFI.CA"));
    await screen.findByRole("region", { name: "INFI.CA data readiness" });
    fireEvent.change(screen.getByLabelText("Show"), { target: { value: "current" } });
    await waitFor(() => expect(screen.getByText("1 of 2 histories shown.")).toBeTruthy());
    expect(screen.getByRole("region", { name: "INFI.CA data readiness" })).toBeTruthy();
  });

  it("shows an unrecognised decision as it arrived, without inventing a meaning for it", async () => {
    const odd = history({ application_use: { research_close_only: "SOMETHING_NEW", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: [], recommendation: [] } });
    mocks.candidates.mockResolvedValue(LIST([odd]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: odd }));
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    expect(table.textContent).toContain("SOMETHING_NEW");
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(within(region).getByText(/The service reported a decision this interface has no wording for/)).toBeTruthy();
  });
});

// --------------------------------------------------------------------------------------------------- repair pass regressions

describe("the repair pass: every reason keeps its explanation under StrictMode", () => {
  beforeEach(() => {
    mocks.candidates.mockResolvedValue(LIST([history()]));
    mocks.candidate.mockResolvedValue(DETAIL());
  });

  it("keeps the only explanation of a recommendation reason when React renders it twice", async () => {
    const view = mountStrict();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(region.querySelectorAll("li.rd-ref")).toHaveLength(0);           // nothing was replaced by a cross-reference
    const full = Array.from(region.querySelectorAll("li.rd-block"));
    expect(full).toHaveLength(1);
    const block = full[0]!;
    expect(block.textContent).toContain("The raw payload has not been re-hashed");
    expect(block.textContent).toContain(
      "Evidence that would resolve it: This application's own re-hash of the raw payload");
    expect(block.textContent).toContain("Existing step: Verify raw evidence");
    const raw = block.querySelector("details.rd-raw") as HTMLDetailsElement;
    expect(raw).toBeTruthy();
    expect(raw.open).toBe(false);                                          // folded, but present and reachable
    expect(raw.querySelector("summary")?.textContent).toBe("Service reason (verbatim)");
    expect(raw.textContent).toContain("RAW_UNVERIFIED:raw payload not re-hashed");
    fireEvent.click(within(raw).getByText("Service reason (verbatim)"));
    expect(raw.open).toBe(true);
    view.again();                                                          // a second render of the same props
    const again = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(again.querySelectorAll("li.rd-block")).toHaveLength(1);
    expect(again.querySelectorAll("li.rd-ref")).toHaveLength(0);
  });

  it("keeps one full explanation of a reason both uses share, and a reference that names where it is", async () => {
    const both = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: ["ISSUE:CROSS_SOURCE_CONFLICT"],
        recommendation: ["ISSUE:CROSS_SOURCE_CONFLICT"] },
    });
    mocks.candidates.mockResolvedValue(LIST([both]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: both }));
    const view = mountStrict();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    // both group headings keep their real counts: referencing a reason never hides that it applies to this use too
    expect(Array.from(region.querySelectorAll("p.rd-group")).map((p) => p.textContent).slice(0, 2)).toEqual(
      ["Recommendation admission · 1 reason", "Close-only research · 1 reason"]);
    const lists = Array.from(region.querySelectorAll("ul.rd-blockers"));
    expect(lists).toHaveLength(2);
    const written = Array.from(lists[0]!.querySelectorAll("li.rd-block"));
    expect(written).toHaveLength(1);                                       // the explanation survives both renders
    expect(written[0]!.textContent).toContain("Open blocking issue: cross source conflict");
    expect(written[0]!.textContent).toContain(
      "Evidence that would resolve it: The conflicting copies resolved at source");
    expect((written[0]!.querySelector("details.rd-raw") as HTMLDetailsElement).textContent)
      .toContain("ISSUE:CROSS_SOURCE_CONFLICT");
    const refs = Array.from(lists[1]!.querySelectorAll("li.rd-ref"));
    expect(refs).toHaveLength(1);
    expect(refs[0]!.textContent).toContain("the same reason as under Recommendation admission");
    expect(refs[0]!.textContent).not.toContain("under ;");                 // never a reference to nothing
    expect(refs[0]!.textContent).not.toContain("ISSUE:CROSS_SOURCE_CONFLICT");
    view.again();
    const again = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(again.querySelectorAll("li.rd-block")).toHaveLength(1);
    expect(again.querySelectorAll("li.rd-ref")).toHaveLength(1);
  });

  it("repeats a reason the service listed twice in one use without repeating its explanation", async () => {
    const twice = history({ application_reasons: { research_close_only: [],
      recommendation: ["RAW_UNVERIFIED:raw payload not re-hashed", "RAW_UNVERIFIED:raw payload not re-hashed"] } });
    mocks.candidates.mockResolvedValue(LIST([twice]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: twice }));
    const view = mountStrict();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
    expect(region.querySelectorAll("li.rd-block")).toHaveLength(1);
    const ref = region.querySelector("li.rd-ref");
    expect(ref?.textContent).toContain("the same reason as the first one above");
    view.again();
    expect((await screen.findByRole("region", { name: "COMI.CA data readiness" }))
      .querySelectorAll("li.rd-block")).toHaveLength(1);
  });
});

describe("the repair pass: picking a history again still reaches its answers", () => {
  it("scrolls to the detail a second time when the same history is picked after going back", async () => {
    const width = installSwitchableNarrow(true);                           // narrow: the detail starts below the list
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      mount();
      fireEvent.click(await screen.findByRole("button", { name: /COMI\.CA/ }));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(1));
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(scroll.spy).toHaveBeenCalledTimes(2);
      expect(screen.getByRole("region", { name: "COMI.CA data readiness" })).toBeTruthy();   // the selection is kept
      fireEvent.click(await screen.findByRole("button", { name: /COMI\.CA/ }));
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(3));    // the same id, picked again
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });
      expect(mocks.candidate).toHaveBeenCalledTimes(1);                    // cached: no extra read for the same id
      expect(mocks.candidateAction).not.toHaveBeenCalled();                // and no write of any kind
    } finally {
      scroll.restore();
      width.restore();
    }
  });

  it("does not scroll again when the open detail is refetched with changed data", async () => {
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      const { qc } = mount();
      await openDetail();
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(1));
      mocks.candidate.mockResolvedValue(DETAIL({ points: [{ session: "2026-01-05", close: 11 }] }));   // what an Action's invalidation brings
      await act(async () => { await qc.invalidateQueries({ queryKey: ["candidate", "ser_comi"] }); });
      await waitFor(() => expect(mocks.candidate).toHaveBeenCalledTimes(2));
      await waitFor(() => expect(mocks.line.mock.lastCall?.[0].points).toEqual([{ date: "2026-01-05", value: 11 }]));   // the new data is on screen
      expect(scroll.spy).toHaveBeenCalledTimes(1);                          // the view stays where the reader left it
    } finally {
      scroll.restore();
    }
  });

  it("scrolls to each detail in turn when a different history is picked", async () => {
    const scroll = installScrollSpy();
    try {
      mocks.candidates.mockResolvedValue(LIST([history(),
        history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010" })]));
      mocks.candidate.mockImplementation((id: string) => Promise.resolve(DETAIL({
        history: history({ series_id: id, symbol: id === "ser_infi" ? "INFI.CA" : "COMI.CA" }),
      })));
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(1));
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });   // the heading of the detail, not its end
      fireEvent.click(await screen.findByText("INFI.CA"));
      await screen.findByRole("region", { name: "INFI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(2));
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });
    } finally {
      scroll.restore();
    }
  });
});

// ------------------------------------------------------------------------------------- integration claims (a) to (f)
// One synthetic, rendered test group per claim made for the readiness UI, run against the integrated tree.

async function openDetail(symbol = "COMI.CA") {
  fireEvent.click(await screen.findByText(symbol));
  return screen.findByRole("region", { name: `${symbol} data readiness` });
}

/** The detail's text with every folded verbatim block removed: what a reader sees before opening anything. */
function unfoldedText(region: HTMLElement): string {
  const copy = region.cloneNode(true) as HTMLElement;
  copy.querySelectorAll("details").forEach((d) => d.remove());
  return copy.textContent ?? "";
}

describe("integration claim a: shared blocker explanations survive StrictMode and re-renders", () => {
  it("gives every distinct reason across both uses exactly one full explanation, and no dangling reference", async () => {
    const h = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: {
        research_close_only: ["ISSUE:CROSS_SOURCE_CONFLICT", "40 sessions < 120"],
        recommendation: ["ISSUE:CROSS_SOURCE_CONFLICT", "STALE:4 sessions behind expected 2026-01-14"],
      },
    });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    const view = mountStrict();
    const check = (region: HTMLElement) => {
      const titles = Array.from(region.querySelectorAll("li.rd-block .rd-t")).map((t) => t.textContent ?? "");
      expect(titles).toHaveLength(3);                                      // conflict (shared) + stale + minimum, each once
      expect(new Set(titles).size).toBe(3);
      expect(titles.filter((t) => /cross source conflict/.test(t))).toHaveLength(1);
      expect(titles.some((t) => /behind the expected session/.test(t))).toBe(true);
      expect(titles.some((t) => /configured minimum/.test(t))).toBe(true);
      const refs = Array.from(region.querySelectorAll("li.rd-ref"));
      expect(refs).toHaveLength(1);
      expect(refs[0]!.textContent).toContain("the same reason as under Recommendation admission");
      expect(region.textContent).not.toMatch(/as under\s*;/);
      for (const li of region.querySelectorAll("li.rd-block")) {
        expect(li.textContent).toContain("Evidence that would resolve it:");
      }
    };
    check(await openDetail());
    view.again();
    check(await screen.findByRole("region", { name: "COMI.CA data readiness" }));
    view.again();
    check(await screen.findByRole("region", { name: "COMI.CA data readiness" }));
  });
});

describe("integration claim b: picking a history scrolls to its detail every time", () => {
  const two = () => {
    mocks.candidates.mockResolvedValue(LIST([history(), history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010" })]));
    mocks.candidate.mockImplementation((id: string) => Promise.resolve(DETAIL({
      history: history({ series_id: id, symbol: id === "ser_infi" ? "INFI.CA" : "COMI.CA" }),
    })));
  };

  it("scrolls on A, back, A again, then B, back and B again, narrow, under StrictMode", async () => {
    const width = installSwitchableNarrow(true);
    const scroll = installScrollSpy();
    try {
      two();
      mountStrict();
      fireEvent.click(await screen.findByRole("button", { name: /COMI\.CA/ }));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(1));
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(scroll.spy).toHaveBeenCalledTimes(2);
      fireEvent.click(await screen.findByRole("button", { name: /COMI\.CA/ }));
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(3));
      fireEvent.click(await screen.findByRole("button", { name: /INFI\.CA/ }));
      await screen.findByRole("region", { name: "INFI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(4));
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      fireEvent.click(await screen.findByRole("button", { name: /INFI\.CA/ }));
      await waitFor(() => expect(scroll.spy).toHaveBeenCalledTimes(6));
      for (const call of scroll.spy.mock.calls) expect(call[0]).toEqual({ block: "start" });
    } finally {
      scroll.restore();
      width.restore();
    }
  });

  it("scrolls again for each pick after a viewport change, always to the detail's heading", async () => {
    const width = installSwitchableNarrow(false);
    const scroll = installScrollSpy();
    try {
      two();
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" }));
      width.set(true);                                                   // a resize alone moves nothing
      expect(scroll.spy).toHaveBeenCalledTimes(1);
      fireEvent.click(await screen.findByRole("button", { name: /INFI\.CA/ }));
      await screen.findByRole("region", { name: "INFI.CA data readiness" });
      await waitFor(() => expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" }));
      const narrowCalls = scroll.spy.mock.calls.length;
      width.set(false);
      const table = await screen.findByRole("table", { name: "Data readiness by security" });
      fireEvent.click(within(table).getByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.spy.mock.calls.length).toBeGreaterThan(narrowCalls));
      expect(scroll.spy).toHaveBeenLastCalledWith({ block: "start" });
    } finally {
      scroll.restore();
      width.restore();
    }
  });
});

describe("integration claim c: research suitability and recommendation admission are separate answers", () => {
  const CASES: [string, string, string, string][] = [
    ["SUITABLE_LIMITED", "NOT_ADMITTED", "Allowed, with limits", "Blocked"],
    ["NOT_SUITABLE", "ADMITTED", "Not allowed", "Admitted"],
    ["SUITABLE_LIMITED", "NOT_CANDIDATE", "Allowed, with limits", "Not decided on this copy"],
    ["SUITABLE_LIMITED", "ADMITTED", "Allowed, with limits", "Admitted"],
  ];
  for (const [closeState, recState, closeLabel, recLabel] of CASES) {
    it(`renders ${closeState} with ${recState} as two independent cards`, async () => {
      const h = history({ application_use: { research_close_only: closeState, recommendation: recState },
        application_reasons: { research_close_only: [], recommendation: [] } });
      mocks.candidates.mockResolvedValue(LIST([h]));
      mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
      mount();
      const region = await openDetail();
      const cards = Array.from(region.querySelectorAll(".rd-answer"));
      expect(cards).toHaveLength(2);
      expect(cards[0]!.querySelector(".rd-k")?.textContent).toBe("Close-only research");
      expect(cards[1]!.querySelector(".rd-k")?.textContent).toBe("Recommendation admission");
      expect(cards[0]!.querySelector(".rd-status")?.textContent).toContain(closeLabel);
      expect(cards[1]!.querySelector(".rd-status")?.textContent).toContain(recLabel);
      expect(cards[0]!.textContent).not.toContain(recLabel);               // neither answer carries the other's verdict
      expect(cards[1]!.textContent).not.toContain(closeLabel);
      if (closeState === "SUITABLE_LIMITED") expect(cards[0]!.textContent).toMatch(/not an admission for recommendations/);
    });
  }
});

describe("integration claim d: missing evidence is not presented as conflicting evidence", () => {
  const SAYS_CONFLICT = /contradict|conflict|mismatch/i;
  const rendered = async (h: ReturnType<typeof history>) => {
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    return openDetail();
  };

  for (const outcome of ["no determination", "UNRESOLVED; event-source selection NO_ACCEPTABLE_SOURCE", "NO_DETERMINATION",
    "ROUTE_INFERRED", "EVENT_EVIDENCE_UNRESOLVED"]) {
    it(`reads (${outcome}) as an unestablished check, never as a contradiction`, async () => {
      const reason = `basis not event-consistent on this series' own data (${outcome}); provider event lists are unverified, so an absent event proves nothing`;
      const region = await rendered(history({
        application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
        application_reasons: { research_close_only: [reason], recommendation: [] } }));
      const block = blockWith("Corporate-action consistency is not established");
      expect(block.textContent).toContain("not a demonstrated inconsistency");
      expect(unfoldedText(region)).not.toMatch(SAYS_CONFLICT);
    });
  }

  it("shows absent decisions and absent reasons as not recorded, with no conflict wording", async () => {
    const region = await rendered(history({ application_use: { research_close_only: null, recommendation: null },
      application_reasons: {}, fields: ["close"] }));
    expect(within(region).getAllByText("Not recorded").length).toBeGreaterThanOrEqual(2);
    expect(unfoldedText(region)).not.toMatch(SAYS_CONFLICT);
  });

  it("does discriminate: a recorded CONTRADICTED outcome is what reads as a contradiction", async () => {
    const region = await rendered(history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: [
        "basis not event-consistent on this series' own data (CONTRADICTED; event-source selection ACCEPTED); provider event lists are unverified"],
      recommendation: [] } }));
    expect(blockWith("contradicts the recorded corporate actions").textContent).toMatch(/recorded inconsistency/);
    expect(unfoldedText(region)).toMatch(SAYS_CONFLICT);
  });
});

describe("integration claim e: an UNKNOWN price basis stays apart from any recorded assessment", () => {
  for (const named of ["none", "CONTRADICTED", "UNRESOLVED"]) {
    it(`keeps the raw basis UNKNOWN when the answer names ${named === "none" ? "no outcome" : named}`, async () => {
      const reasons = named === "none" ? [] : [
        `basis not event-consistent on this series' own data (${named}; event-source selection X); provider event lists are unverified`];
      const h = history({ price_basis: "UNKNOWN",
        application_use: { research_close_only: reasons.length ? "NOT_SUITABLE" : "SUITABLE_LIMITED", recommendation: "NOT_ADMITTED" },
        application_reasons: { research_close_only: reasons, recommendation: [] } });
      mocks.candidates.mockResolvedValue(LIST([h]));
      mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
      mount();
      const region = await openDetail();
      const metric = Array.from(region.querySelectorAll(".t-metrics > div"))
        .find((d) => d.querySelector("dt")?.textContent === "Price basis");
      expect(metric?.querySelector("dd")?.textContent).toBe("UNKNOWN");
      const dts = Array.from(region.querySelectorAll("dl.kv-t dt"));
      const dd = (label: string) => dts.find((t) => t.textContent === label)!.nextElementSibling!.textContent ?? "";
      expect(dd("Raw price basis")).toMatch(/^Unknown:/);
      expect(dd("Raw price basis")).not.toMatch(/CONTRADICTED|UNRESOLVED|CONSISTENT/);   // an assessment never replaces or upgrades it
      if (reasons.length) expect(dd("Basis outcome")).toContain(named);
      else expect(dd("Basis outcome")).toContain("Not named in this answer's reasons.");
    });
  }

  it("keeps basis UNKNOWN in the narrow card too", async () => {
    const restore = installNarrow();
    try {
      mocks.candidates.mockResolvedValue(LIST([history({ price_basis: "UNKNOWN" })]));
      mount();
      expect((await screen.findByRole("button", { name: /COMI\.CA/ })).textContent).toContain("basis UNKNOWN");
    } finally {
      restore();
    }
  });
});

describe("integration claim f: a reason code this interface does not know stays visible, verbatim, unexplained", () => {
  const NEW_REC = "NEW_GATE:Needs Review 42 (x=1)";
  const NEW_RESEARCH = "some future check said no (n=3)";

  it("shows an unknown recommendation code and an unknown research sentence whole, before anything is unfolded", async () => {
    const h = history({
      application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: [NEW_RESEARCH], recommendation: [NEW_REC] } });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    const region = await openDetail();
    const seen = unfoldedText(region);
    expect(seen).toContain(NEW_REC);
    expect(seen).toContain(NEW_RESEARCH);
    for (const code of [NEW_REC, NEW_RESEARCH]) {
      const block = blockWith(code);
      expect(block.querySelector("details.rd-raw")?.textContent).toContain(code);
      expect(block.textContent).toContain("No plainer wording is defined for it here.");
      expect(block.textContent).not.toContain("Existing step:");
      expect(block.querySelectorAll("p.small").length).toBe(2);            // evidence + "no control" line only: no invented detail
    }
  });

  it("does not map an unknown code onto a known one by prefix", async () => {
    const h = history({ application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_ADMITTED" },
      application_reasons: { research_close_only: ["currency-like but not a currency check"],
        recommendation: ["STALE_MAYBE:x", "RAW_UNVERIFIED2:y"] } });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    const region = await openDetail();
    const seen = unfoldedText(region);
    expect(seen).toContain("STALE_MAYBE:x");
    expect(seen).toContain("RAW_UNVERIFIED2:y");
    expect(seen).toContain("currency-like but not a currency check");
    expect(region.textContent).not.toMatch(/Priced in|behind the expected session|not been re-hashed/);
  });
});

// ------------------------------------------------------------------------------ the live-deployment fixes, 2026-10-19

/** Every `--t-*` a rule in `css` reads through `var()`, without repeats. */
function tokensRead(css: string): string[] {
  return [...new Set([...css.matchAll(/var\(\s*(--t-[a-z0-9-]+)/g)].map((m) => m[1]!))];
}

/** The custom properties declared by the first rule whose selector contains `selector` (empty when absent). */
function propertiesOf(css: string, selector: string): { name: string; value: string }[] {
  const at = css.indexOf(selector);
  if (at < 0) return [];
  const open = css.indexOf("{", at);
  const close = css.indexOf("}", open);
  if (open < 0 || close < 0) return [];
  return [...css.slice(open, close).matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)]
    .map((m) => ({ name: m[1]!, value: m[2]!.trim() }));
}

describe("fix 1: the readiness colours and focus rings resolve outside the terminal", () => {
  it("the two rules the report named really do read a terminal token", () => {
    // Without this the coverage check below could pass on a stylesheet that asked for nothing.
    expect(readinessCss).toMatch(/table\.dt tbody tr:focus-visible\s*\{[^}]*var\(--t-focus\)/);
    expect(readinessCss).toMatch(/\.rd-answer\s*\{[^}]*var\(--t-border-strong\)/);
    expect(readinessCss).toMatch(/\.rd-card-btn:focus-visible\s*\{[^}]*var\(--t-focus\)/);
  });

  it("every terminal token a readiness rule reads is handed to it by the container used outside .term", () => {
    const given = propertiesOf(readinessCss, ".rd-context {");
    expect(given.length).toBeGreaterThan(0);
    const missing = tokensRead(readinessCss).filter((t) => !given.some((d) => d.name === t));
    expect(missing).toEqual([]);
  });

  it("the container re-points the tokens at the application's own, so no new colour is invented", () => {
    const given = propertiesOf(readinessCss, ".rd-context {");
    expect(given.length).toBeGreaterThan(0);
    for (const d of given) {
      expect(d.value.startsWith("var(--") || d.value.startsWith("color-mix(in srgb, var(--")).toBe(true);
    }
  });

  it("the Simple view mounts Candidate histories inside that container", () => {
    const at = systemPage.indexOf("<CandidatesPanel />");
    expect(at).toBeGreaterThan(-1);
    expect(systemPage.slice(Math.max(0, at - 500), at)).toMatch(/className="rd-context"/);
  });

  it("keeps the terminal's own rules out of the way: no shared table or global selector was re-pointed", () => {
    expect(readinessCss).not.toMatch(/^\.term\b/m);
    expect(readinessCss).not.toMatch(/:root\s*\{/);
  });
});

describe("fix 2: picking a history lands on its heading once its answers are on screen", () => {
  it("waits for the detail instead of scrolling while it still says the history is loading", async () => {
    const scroll = installScrollRecorder();
    try {
      let settle!: (v: unknown) => void;
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockImplementation(() => new Promise((r) => { settle = r; }));
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      expect(await screen.findByRole("status")).toHaveProperty("textContent", "Loading the history…");
      expect(scroll.calls).toHaveLength(0);                       // the defect: one scroll fired before any answer existed
      settle(DETAIL());
      const region = await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.calls).toHaveLength(1));
      expect(scroll.calls[0]!.arg).toEqual({ block: "start" });
      expect(scroll.calls[0]!.el).toBe(region.querySelector("h4"));   // the heading, so the answers start at the top
      expect(scroll.calls[0]!.el.textContent).toContain("COMI.CA");
    } finally {
      scroll.restore();
    }
  });

  it("does not move the view again for a search, a filter or a re-render that picked nothing", async () => {
    const scroll = installScrollRecorder();
    try {
      mocks.candidates.mockResolvedValue(LIST([history(), history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010" })]));
      mocks.candidate.mockImplementation((id: string) => Promise.resolve(DETAIL({
        history: history({ series_id: id, symbol: id === "ser_infi" ? "INFI.CA" : "COMI.CA" }),
      })));
      mount();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.calls).toHaveLength(1));
      const list = screen.getByRole("table", { name: "Data readiness by security" });
      fireEvent.change(screen.getByLabelText("Find"), { target: { value: "COMI" } });
      fireEvent.change(screen.getByLabelText("Find"), { target: { value: "" } });
      fireEvent.change(screen.getByLabelText("Show"), { target: { value: "research" } });
      fireEvent.change(screen.getByLabelText("Show"), { target: { value: "all" } });
      await waitFor(() => expect(within(list).getByText("COMI.CA")).toBeTruthy());
      expect(scroll.calls).toHaveLength(1);
    } finally {
      scroll.restore();
    }
  });

  it("scrolls exactly once per pick under StrictMode, and none for a re-render", async () => {
    const scroll = installScrollRecorder();
    try {
      mocks.candidates.mockResolvedValue(LIST([history()]));
      mocks.candidate.mockResolvedValue(DETAIL());
      const view = mountStrict();
      fireEvent.click(await screen.findByText("COMI.CA"));
      await screen.findByRole("region", { name: "COMI.CA data readiness" });
      await waitFor(() => expect(scroll.calls).toHaveLength(1));
      view.again();
      await waitFor(() => expect(screen.getByRole("region", { name: "COMI.CA data readiness" })).toBeTruthy());
      expect(scroll.calls).toHaveLength(1);
      fireEvent.click(screen.getByRole("button", { name: "Back to the list" }));
      expect(scroll.calls).toHaveLength(2);                      // the list, then the same history picked again
      const list = screen.getByRole("table", { name: "Data readiness by security" });
      fireEvent.click(within(list).getByText("COMI.CA"));
      await waitFor(() => expect(scroll.calls).toHaveLength(3));
      for (const c of scroll.calls) expect(c.arg).toEqual({ block: "start" });
      expect(mocks.candidate).toHaveBeenCalledTimes(1);          // no extra read for any of it
    } finally {
      scroll.restore();
    }
  });

  it("takes the keyboard selection to the heading too, and moves no focus", async () => {
    const scroll = installScrollRecorder();
    try {
      mocks.candidates.mockResolvedValue(LIST([history(), history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010" })]));
      mocks.candidate.mockImplementation((id: string) => Promise.resolve(DETAIL({
        history: history({ series_id: id, symbol: id === "ser_infi" ? "INFI.CA" : "COMI.CA" }),
      })));
      mount();
      const table = await screen.findByRole("table", { name: "Data readiness by security" });
      const [, second] = Array.from(table.querySelectorAll("tbody tr")) as HTMLElement[];
      second!.focus();
      fireEvent.keyDown(second!, { key: "Enter" });
      const region = await screen.findByRole("region", { name: "INFI.CA data readiness" });
      await waitFor(() => expect(scroll.calls).toHaveLength(1));
      expect(scroll.calls[0]!.el).toBe(region.querySelector("h4"));
      expect(document.activeElement).toBe(second);               // the row keeps focus; nothing was taken from it
    } finally {
      scroll.restore();
    }
  });
});

describe("fix 3: a superseded copy is explained once, with its reasons still separate", () => {
  const SUPERSEDED = () => history({
    current: false,
    application_use: { research_close_only: "NOT_SUITABLE", recommendation: "NOT_CANDIDATE" },
    application_reasons: { research_close_only: ["40 sessions < 120"], recommendation: [] },
  });

  async function superseded() {
    const h = SUPERSEDED();
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    return openDetail(h.symbol);
  }

  it("states that no admission decision was made about this copy once, not three times", async () => {
    const region = await superseded();
    const said = (region.textContent ?? "").match(/admission decision was made/gi) ?? [];
    expect(said).toHaveLength(1);
    expect(region.textContent).toMatch(/this is not a refusal and not an approval/i);
    expect(within(region).queryAllByText(/No admission decision was made about this copy/)).toHaveLength(0);
  });

  it("keeps the status word, the two uses and the close-only reason all distinct", async () => {
    const region = await superseded();
    const cards = Array.from(region.querySelectorAll(".rd-answer"));
    expect(cards).toHaveLength(2);
    expect(cards[1]!.textContent).toContain("Not decided on this copy");
    expect(cards[1]!.textContent).not.toMatch(/Not allowed|Blocked/);      // not turned into a refusal
    expect(cards[0]!.textContent).toContain("First reason as recorded: Below the configured minimum");
    expect(region.textContent).toMatch(/Close-only research · 1 reason/);
    expect(region.querySelectorAll("li.rd-block")).toHaveLength(1);
  });

  it("still gives the verbatim service reason in full", async () => {
    const region = await superseded();
    const raw = region.querySelector("details.rd-raw") as HTMLDetailsElement;
    expect(raw.textContent).toContain("40 sessions < 120");
  });

  it("leaves an unknown status and an unrecorded decision exactly as they were", async () => {
    const h = history({ application_use: { research_close_only: "SUITABLE_LIMITED", recommendation: "QUANTUM_FLUX" },
      application_reasons: { research_close_only: [], recommendation: [] } });
    mocks.candidates.mockResolvedValue(LIST([h]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: h }));
    mount();
    const region = await openDetail(h.symbol);
    const cards = Array.from(region.querySelectorAll(".rd-answer"));
    expect(cards[1]!.textContent).toContain("QUANTUM_FLUX");               // the code as it arrived
    expect(cards[1]!.textContent).toMatch(/no wording for/i);
    expect(cards[1]!.textContent).toMatch(/No blocker is recorded for this use\./);
    const none = history({ application_use: { research_close_only: null, recommendation: null }, application_reasons: {} });
    mocks.candidates.mockResolvedValue(LIST([none]));
    mocks.candidate.mockResolvedValue(DETAIL({ history: none }));
    cleanup();
    mount();
    const plain = await openDetail(none.symbol);
    expect(within(plain).getAllByText("Not recorded").length).toBeGreaterThanOrEqual(2);
    expect(plain.textContent).toMatch(/An absent decision is not an approval/);
  });
});
