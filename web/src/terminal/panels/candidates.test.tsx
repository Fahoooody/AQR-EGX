// @vitest-environment jsdom
// The candidate-histories panel (research only): the rows show the stored values, the detail states "no candles" and
// reads a missing volume as "missing" (not 0), masked and refused returns are withheld with their reasons, each action asks
// for confirmation and posts exactly {action, confirm}, a refusal is shown, and no control names a forbidden use.
// Synthetic fixtures shaped like the API's answers; only the network layer (and the chart canvas) is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

const SHA = "d".repeat(64);
const history = (over: Record<string, unknown> = {}) => ({
  series_id: "ser_comi", symbol: "COMI.CA", isin: "EGS60121C018", source: "EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE", current: true,
  derived_from: null, label: "RESEARCH_ONLY historical download", first_session: "2026-01-04", last_session: "2026-01-13", rows: 8,
  fields: ["close", "volume"], currency: "EGP", price_basis: "UNKNOWN", known_at: "2026-01-14T17:30:01.000000+00:00",
  capture_id: "20260114T173000000000Z_COMI", raw_sha256: SHA, raw_verified_by_application: false, raw_verification: null,
  null_volume: 1, zero_volume: 1, required_return_masks: ["2026-01-13"], matrix_masks: null,
  package_eligibility: { descriptive_charts: "ALLOWED", close_only_research: "ALLOWED", ohlc_replay: "DENIED", recommendations: "DENIED" },
  application_use: { research_close_only: "NOT_SUITABLE", research_ohlc: "NOT_SUITABLE", execution_backtest: "DISABLED", recommendation: "NOT_ADMITTED" },
  application_reasons: { research_close_only: ["basis not event-consistent"] },
  reconciliation: [
    { peer_series_id: "ser_peer1", status: "IDENTICAL", overlap: 8, equal: 8, differences: 0, lineage: "a second copy of the same provider evidence, not an independent confirmation" },
    { peer_series_id: "ser_peer2", status: "IDENTICAL", overlap: 8, equal: 8, differences: 0, lineage: "second copy" },
  ],
  issues: [], ...over,
});
const LIST = (over: Record<string, unknown> = {}) => ({ meta: META, data: {
  imported: true, label: "RESEARCH_ONLY historical download (not point-in-time; price basis UNKNOWN; close and volume only)",
  package_version: "egx_price_integration_candidate_v4_20261016", manifest_sha256: "m".repeat(64),
  histories: [history(), history({ series_id: "ser_infi", symbol: "INFI.CA", isin: "EGS01041C010", reconciliation: [], rows: 9,
    raw_verified_by_application: true, raw_verification: { status: "VERIFIED", verification_id: "crv_1", evidence: "candidate_evidence/blobs/dd/x.bin" },
    issues: [{ kind: "CROSS_SOURCE_CONFLICT", severity: "BLOCKING", detail: "2 differing values" }] })],
  provenance_clarifications: [{ reviewed_service_checkpoint: "7c2f830", statement: "The manifest field names the historical base, not the reviewed checkpoint." }],
  forbidden: ["ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"],
  commands: ["egxlab staging price-candidate import --review-home R", "egxlab staging price-candidate status --review-home R"], ...over,
} });
const DETAIL = (over: Record<string, unknown> = {}) => ({ meta: META, data: {
  history: history(), chart_label: NO_CANDLES,
  points: [{ session: "2026-01-04", close: 10.5 }, { session: "2026-01-05", close: 10.6 }],
  volume: [{ session: "2026-01-04", volume: 1000 }, { session: "2026-01-05", volume: null }, { session: "2026-01-06", volume: 0 }],
  returns: { series_id: "ser_comi", use: "close_only_research", label: "ISOLATED_DIAGNOSTIC; RESEARCH_ONLY historical download",
    app_research_gate: "x", known_at: "2026-01-14T17:30:01+00:00", masked: 1, mask_policy: "package required masks + event masks",
    dividend_ex_dates_info: [], returns: [
      { anchor: "2026-01-04", end: "2026-01-05", gap_sessions: 0, masked: false, mask_reasons: [], return: "0.0095238" },
      { anchor: "2026-01-12", end: "2026-01-13", gap_sessions: 0, masked: true, mask_reasons: ["package_mask"], return: null }] },
  returns_refused: null,
  uses: [
    { use: "descriptive_charts", package_decision: "ALLOWED", application_decision: "ALLOWED_LABELLED", reasons: [NO_CANDLES] },
    { use: "close_only_research", package_decision: "ALLOWED", application_decision: "NOT_SUITABLE", reasons: ["basis not event-consistent"] },
    { use: "recommendations", package_decision: "DENIED", application_decision: "NOT_ADMITTED", reasons: ["not admitted"] },
    { use: "orders", package_decision: "DENIED", application_decision: "NEVER", reasons: ["This program never places orders."] }],
  ...over,
} });

function mount(staging = true, go: TermValue["go"] = () => undefined) {
  const value: TermValue = { mode: "real", theme: "dark", url: { view: "overview" }, go, report: undefined,
    rid: undefined, staging, openPanel: () => undefined };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><TermCtx.Provider value={value}><CandidatesPanel /></TermCtx.Provider></QueryClientProvider>);
}

beforeEach(() => { for (const m of Object.values(mocks)) m.mockReset(); });
afterEach(cleanup);

describe("candidate histories panel", () => {
  it("renders one readiness row per copy, with both statuses as words and a blocker count", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mount();
    const table = await screen.findByRole("table", { name: "Data readiness by security" });
    expect(Array.from(table.querySelectorAll("thead th")).map((x) => x.textContent)).toEqual(
      ["Security", "Covered", "Sessions", "Fields", "Basis", "Close-only research", "Recommendation"]);
    const [comi, infi] = Array.from(table.querySelectorAll("tbody tr"));
    const c = Array.from(comi!.querySelectorAll("td")).map((x) => x.textContent);
    expect(c[0]).toContain("COMI.CA");
    expect(c[0]).toContain("EGS60121C018");
    expect(c[0]).toContain("Current");                              // the copy chip sits with the identity now
    expect(c[1]).toContain("4 Jan 2026 – 13 Jan 2026");
    expect(c[2]).toBe("8");                                         // sessions: their own right-aligned number column
    expect(c[3]).toContain("close, volume");
    expect(c[3]).toContain("no open/high/low");
    expect(c[4]).toBe("UNKNOWN");
    expect(c[5]).toContain("Not allowed");
    expect(c[5]).toContain("1 blocker");
    expect(c[6]).toContain("Blocked");
    const i = Array.from(infi!.querySelectorAll("td")).map((x) => x.textContent);
    expect(i[0]).toContain("EGS01041C010");
    expect(i[5]).toContain("1 blocker");                          // the open BLOCKING issue reaches research too
    expect(screen.getAllByText(/RESEARCH_ONLY/).length).toBeGreaterThan(0);
  });

  it("shows the commands and only the import action when nothing is imported", async () => {
    mocks.candidates.mockResolvedValue(LIST({ imported: false, histories: [] }));
    mount();
    expect(await screen.findByText("No candidate histories are staged yet")).toBeTruthy();
    expect(screen.getByText("egxlab staging price-candidate import --review-home R")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Import candidate histories" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Verify raw evidence" })).toBeNull();
  });

  it("is not offered in demo mode", async () => {
    mount(false);
    expect(await screen.findByText(/Not shown in demo mode/)).toBeTruthy();
    expect(mocks.candidates).not.toHaveBeenCalled();
  });

  it("the detail says no candles, draws closes only and reads a missing volume as missing, not 0", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidate.mockResolvedValue(DETAIL());
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    expect((await screen.findAllByText(NO_CANDLES)).length).toBeGreaterThan(0);
    expect(mocks.candidate).toHaveBeenCalledWith("ser_comi");
    const drawn = mocks.line.mock.calls.at(-1)![0] as { points: Record<string, unknown>[] };
    expect(drawn.points).toEqual([{ date: "2026-01-04", value: 10.5 }, { date: "2026-01-05", value: 10.6 }]);
    const vol = screen.getByRole("table", { name: "Reported volume" });
    const rows = Array.from(vol.querySelectorAll("tbody tr")).map((r) => Array.from(r.querySelectorAll("td")).map((x) => x.textContent));
    expect(rows).toEqual([["6 Jan 2026", "0"], ["5 Jan 2026", "missing"], ["4 Jan 2026", "1000"]]);
    expect(document.body.textContent).not.toMatch(/candlestick chart|open\/high\/low data/i);
  });

  it("withholds a masked return with its reason, and states a refusal instead of any return", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidate.mockResolvedValue(DETAIL());
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const t = await screen.findByRole("table", { name: "Close-to-close returns" });
    const rows = Array.from(t.querySelectorAll("tbody tr")).map((r) => Array.from(r.querySelectorAll("td")).map((x) => x.textContent));
    expect(rows[0]![3]).toBe("withheld");
    expect(rows[0]![4]).toBe("package mask");
    expect(rows[1]![3]).toBe("0.95%");
    cleanup();
    mocks.candidate.mockResolvedValue(DETAIL({ returns: null, returns_refused: "open BLOCKING issues apply to ser_comi: CROSS_SOURCE_CONFLICT" }));
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    expect(await screen.findByText(/open BLOCKING issues apply to ser_comi/)).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Close-to-close returns" })).toBeNull();
  });

  it("shows uses, lineage, verification and provenance, and no control for a forbidden use", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidate.mockResolvedValue(DETAIL());
    mount();
    fireEvent.click(await screen.findByText("COMI.CA"));
    const uses = await screen.findByRole("table", { name: "Decision by use" });
    expect(within(uses).getByText("This program never places orders.")).toBeTruthy();
    expect(within(uses).getByText("NEVER")).toBeTruthy();
    const lin = screen.getByRole("table", { name: "Cross-source reconciliation" });
    expect(within(lin).getAllByText("IDENTICAL")).toHaveLength(2);
    expect(within(lin).getByText(/not an independent confirmation/)).toBeTruthy();
    expect(screen.getByText("Raw check", { selector: "dt" }).nextElementSibling?.textContent).toBe("Not checked");
    expect(screen.getByText(/names the historical base, not the reviewed checkpoint/)).toBeTruthy();
    expect(screen.getAllByText(/Recommendations, portfolio values, orders and backtests are not available/).length).toBeGreaterThan(0);
    const names = screen.getAllByRole("button").map((b) => b.textContent ?? "");
    expect(names.join(" ")).not.toMatch(/\b(orders?|recommend\w*|backtests?|portfolio)\b/i);
  });

  it("asks for confirmation, then posts exactly the documented body and shows the message", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidateAction.mockResolvedValue({ meta: META, data: { ok: true, message: "Raw check: 2 checked, 2 VERIFIED",
      effect: "RESEARCH_ONLY: nothing else is fed.", summary: {} } });
    mount();
    await screen.findByRole("table", { name: "Data readiness by security" });
    fireEvent.click(screen.getByRole("button", { name: "Verify raw evidence" }));
    expect(mocks.candidateAction).not.toHaveBeenCalled();         // nothing is sent before the confirm step
    fireEvent.click(screen.getByRole("button", { name: "Confirm raw check" }));
    await waitFor(() => expect(mocks.candidateAction).toHaveBeenCalledTimes(1));
    expect(mocks.candidateAction.mock.calls[0]![0]).toStrictEqual({ action: "verify-raw", confirm: "RESEARCH_ONLY" });
    expect(await screen.findByText("Raw check: 2 checked, 2 VERIFIED")).toBeTruthy();
    await waitFor(() => expect(mocks.candidates.mock.calls.length).toBeGreaterThan(1));   // refetched
  });

  it("cancelling sends nothing, and a refusal is displayed as an alert", async () => {
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidateAction.mockResolvedValue({ meta: META, data: { ok: false,
      message: "Refused (nothing written): MANIFEST_DIGEST_MISMATCH: manifest sha256 abc is not the pinned def", effect: "", summary: null } });
    mount();
    await screen.findByRole("table", { name: "Data readiness by security" });
    fireEvent.click(screen.getByRole("button", { name: "Import candidate histories" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mocks.candidateAction).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Import candidate histories" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm import" }));
    const alert = await screen.findByText(/Refused \(nothing written\): MANIFEST_DIGEST_MISMATCH/);
    expect(alert.closest("[role=alert]")).toBeTruthy();
    expect(mocks.candidateAction.mock.calls[0]![0]).toStrictEqual({ action: "import", confirm: "RESEARCH_ONLY" });
  });

  it("links a current candidate history to the terminal selection when clicked", async () => {
    const go = vi.fn();
    mocks.candidates.mockResolvedValue(LIST());
    mocks.candidate.mockResolvedValue(DETAIL());
    mount(true, go);
    fireEvent.click(await screen.findByText("COMI.CA"));
    const linkBtn = await screen.findByRole("button", { name: "Open in linked chart & company" });
    fireEvent.click(linkBtn);
    expect(go).toHaveBeenCalledWith(expect.objectContaining({ series: "ser_comi", stock: undefined }));
  });
});
