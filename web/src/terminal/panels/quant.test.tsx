// @vitest-environment jsdom
// The quant workbench panel: a form generated from a mocked engine spec (defaults prefilled), the exact run request
// behind a confirm step with the server's message (including "already recorded"), a SUCCEEDED experiment's summary
// values and dated-table chart, a REFUSED experiment's error, and the compare warning when the engines differ.
// Synthetic fixtures; only the network layer is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: ["DEMO"], context: "RESEARCH",
  generated_at: "2026-10-16T00:00:00Z", report: null, notes: [] };

const mocks = vi.hoisted(() => ({
  quantEngines: vi.fn(), quantExperiments: vi.fn(), quantExperiment: vi.fn(), quantCompare: vi.fn(), quantRun: vi.fn(),
  executionProfiles: vi.fn(),
}));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { QuantPanel } from "./quant";

const ENGINE = {
  name: "momentum", version: "1.0", title: "Momentum strategy backtester", summary: "Trend momentum on a research panel.",
  panel_kinds: ["synthetic", "demo", "staged"], available_panels: ["synthetic", "demo"], uses_costs: true, min_assets: 2,
  limitations: ["Simulated performance says nothing about EGX securities."],
  capability: { backend_complete: "YES", investment_validated: "NO" },
  params: [
    { name: "mode", kind: "choice", default: "replay", help: "replay or signal study", min: null, max: null, choices: ["replay", "signal_study"] },
    { name: "lookback", kind: "int", default: 120, help: "signal lookback in sessions", min: 2, max: 500, choices: [] },
    { name: "cash_buffer", kind: "float", default: 0.02, help: "cash share", min: 0, max: 0.5, choices: [] },
    { name: "grid_top_k", kind: "list_float", default: [], help: "other top_k values", min: 1, max: 50, choices: [] },
    { name: "evaluate_holdout", kind: "bool", default: false, help: "read the holdout once", min: null, max: null, choices: [] },
  ],
};
const ENGINES = { meta: META, data: { engines: [ENGINE], available_panels: ["synthetic", "demo", "none"],
  capability_columns: ["backend_complete", "investment_validated"], unavailable: [],
  cost_fields: [{ name: "fee_profile", default: "owner-flat-egp2", help: "fee" }, { name: "spread_bps", default: 0, help: "half-spread" },
    { name: "borrow_bps_annual", default: null, help: "short borrow" }] } };

const ROW = (id: string, over: Record<string, unknown> = {}) => ({ experiment_id: id, engine: "momentum", origin: "SYNTHETIC",
  label: "SYNTHETIC data", status: "SUCCEEDED", created_at_utc: "2026-10-16T08:00:00+00:00", error: null,
  summary: [{ key: "total_return", value: 0.123456789 }], ...over });
const LIST = (rows: unknown[]) => ({ meta: META, data: { experiments: rows } });

const DETAIL = (over: Record<string, unknown> = {}, contents?: Record<string, unknown>) => ({ meta: META, data: {
  experiment: { experiment_id: "qx_ok", engine: "momentum", engine_version: "1.0+abc", origin: "SYNTHETIC", label: "SYNTHETIC data: generated, not market evidence",
    status: "SUCCEEDED", error: null, seed: 1, created_at_utc: "2026-10-16T08:00:00+00:00",
    summary: { total_return: 0.123456789, n_trades: 1234, benchmark_return: null }, params: { lookback: 20 }, costs: null,
    limitations: ["Simulated performance says nothing about EGX securities."], capability: { backend_complete: "YES", investment_validated: "NO" }, ...over },
  contents: contents ?? {
    equity_curves: { kind: "table", columns: ["session", "strategy", "benchmark"], rows_total: 3, truncated: false,
      rows: [["2026-01-04", 100, 100], ["2026-01-05", 101, 100.5], ["2026-01-06", 102.5, null]] },
    implementation: { kind: "json", value: { source_sha256: "abc" } },
  } } });

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><QuantPanel /></QueryClientProvider>);
}

beforeEach(() => {
  for (const m of Object.values(mocks)) m.mockReset();
  mocks.quantEngines.mockResolvedValue(ENGINES);
  mocks.quantExperiments.mockResolvedValue(LIST([]));
  mocks.executionProfiles.mockResolvedValue({
    meta: META,
    data: { profiles: [], default_profile: "exec-baseline-zero", editable: true, edit_note: "" },
  });
});
afterEach(cleanup);

describe("quant workbench panel", () => {
  it("names a declared method that is missing from this installation instead of showing a shorter list", async () => {
    mocks.quantEngines.mockResolvedValue({ ...ENGINES, data: { ...ENGINES.data, unavailable: [
      { module: "hawkes", engine: "hawkes", error: "ImportError: no backend" }] } });
    mount();
    const notes = await screen.findAllByRole("alert");
    const text = notes.map((n) => n.textContent).join(" ");
    expect(text).toContain("is missing 1 declared method");
    expect(text).toContain("hawkes (ImportError: no backend)");
    expect(text).toContain("nothing here was silently removed");
  });

  it("builds the form from the engine spec with its defaults and offers only the available data sources", async () => {
    mount();
    await screen.findByRole("form", { name: "Run an experiment" });
    expect((screen.getByLabelText(/^lookback/) as HTMLInputElement).value).toBe("120");
    expect((screen.getByLabelText(/^lookback/) as HTMLInputElement).max).toBe("500");
    expect((screen.getByLabelText(/^cash_buffer/) as HTMLInputElement).value).toBe("0.02");
    expect((screen.getByLabelText(/^mode/) as HTMLSelectElement).value).toBe("replay");
    expect((screen.getByLabelText("evaluate_holdout") as HTMLInputElement).checked).toBe(false);
    const sources = within(screen.getByLabelText("Data source")).getAllByRole("option").map((o) => o.textContent);
    expect(sources).toEqual(["Synthetic (generated, with a seed)", "DEMO data of this home"]);
    expect(screen.getByText(/owner-flat-egp2, modeled fees/)).toBeTruthy();
    expect(screen.getByLabelText(/^spread_bps \(ASSUMPTION\)/)).toBeTruthy();
    expect(screen.getByLabelText(/^borrow_bps_annual \(HYPOTHETICAL\)/)).toBeTruthy();
    expect(screen.getByText(/investment validated: NO/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /order|approve|recommend/i })).toBeNull();
  });

  it("posts the exact run body after a confirm step and shows the message, including already recorded", async () => {
    mocks.quantRun.mockResolvedValueOnce({ meta: META, data: { ok: true, message: "Experiment qx_ok recorded: SUCCEEDED.", effect: "RESEARCH_ONLY record.",
      experiment_id: "qx_ok", status: "SUCCEEDED", new: true, error: null } });
    mocks.quantRun.mockResolvedValueOnce({ meta: META, data: { ok: true, message: "Already recorded (same inputs): qx_ok (SUCCEEDED). Not recomputed.",
      effect: "", experiment_id: "qx_ok", status: "SUCCEEDED", new: false, error: null } });
    mocks.quantExperiment.mockResolvedValue(DETAIL());
    mount();
    await screen.findByRole("form", { name: "Run an experiment" });
    fireEvent.change(screen.getByLabelText(/^lookback/), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText(/^mode/), { target: { value: "signal_study" } });
    fireEvent.change(screen.getByLabelText(/^grid_top_k/), { target: { value: "2, 4" } });
    fireEvent.change(screen.getByLabelText("Panel seed"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Assets"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Sessions"), { target: { value: "150" } });
    fireEvent.change(screen.getByLabelText(/^spread_bps/), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    expect(mocks.quantRun).not.toHaveBeenCalled();                    // nothing is sent before the confirmation
    const confirm = await screen.findByRole("group", { name: "Confirm: run experiment" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Confirm run" }));
    await waitFor(() => expect(mocks.quantRun).toHaveBeenCalledTimes(1));
    expect(mocks.quantRun.mock.calls[0]![0]).toStrictEqual({
      engine: "momentum", panel: { kind: "synthetic", seed: 5, n_assets: 4, n_sessions: 150 },
      params: { mode: "signal_study", lookback: 20, cash_buffer: 0.02, grid_top_k: [2, 4], evaluate_holdout: false },
      seed: 1, costs: { spread_bps: 10 }, confirm: "RESEARCH_ONLY",
    });
    expect(await screen.findByText("Experiment qx_ok recorded: SUCCEEDED.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    fireEvent.click(within(await screen.findByRole("group", { name: "Confirm: run experiment" })).getByRole("button", { name: "Confirm run" }));
    expect(await screen.findByText(/Already recorded \(same inputs\)/)).toBeTruthy();
  });

  it("refuses an out-of-range value in the browser before anything is sent", async () => {
    mount();
    await screen.findByRole("form", { name: "Run an experiment" });
    fireEvent.change(screen.getByLabelText(/^lookback/), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    expect(await screen.findByText(/^lookback: enter a value/)).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Confirm: run experiment" })).toBeNull();
    expect(mocks.quantRun).not.toHaveBeenCalled();
  });

  it("shows a refused run's message", async () => {
    mocks.quantRun.mockResolvedValue({ meta: META, data: { ok: false, message: "Refused (nothing recorded): lookback must be within [2.0, 500.0]",
      effect: "", experiment_id: null, status: null, new: null, error: null } });
    mount();
    await screen.findByRole("form", { name: "Run an experiment" });
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    fireEvent.click(within(await screen.findByRole("group", { name: "Confirm: run experiment" })).getByRole("button", { name: "Confirm run" }));
    const alert = await screen.findByText(/Refused \(nothing recorded\)/);
    expect(alert.closest("[role=alert]")).toBeTruthy();
  });

  it("renders a SUCCEEDED experiment's summary, a chart for the dated table and the export links", async () => {
    mocks.quantExperiments.mockResolvedValue(LIST([ROW("qx_ok")]));
    mocks.quantExperiment.mockResolvedValue(DETAIL());
    mount();
    fireEvent.click(await screen.findByText("qx_ok"));
    expect(await screen.findByText("SYNTHETIC data: generated, not market evidence")).toBeTruthy();
    expect(screen.getByText("0.123457")).toBeTruthy();                // numbers formatted
    expect(screen.getByText("1,234")).toBeTruthy();
    expect(screen.getAllByText("n/a").length).toBeGreaterThan(0);                      // null reads n/a, never 0
    const chart = screen.getByRole("img", { name: /equity_curves: 2 series, 3 dates from 2026-01-04 to 2026-01-06/ });
    expect(chart.querySelectorAll("path")).toHaveLength(2);
    expect(screen.getByRole("table", { name: "Table equity_curves" })).toBeTruthy();
    expect(screen.getByText(/source_sha256/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Export equity_curves (CSV)" }) as HTMLAnchorElement;
    expect(link.getAttribute("href")).toBe("/api/v1/quant/experiments/qx_ok/export/equity_curves");
  });

  it("does not chart a table whose first column is not dates", async () => {
    mocks.quantExperiments.mockResolvedValue(LIST([ROW("qx_ok")]));
    mocks.quantExperiment.mockResolvedValue(DETAIL({}, { grid: { kind: "table", columns: ["name", "v"], rows_total: 2, truncated: false,
      rows: [["a", 1], ["b", 2]] } }));
    mount();
    fireEvent.click(await screen.findByText("qx_ok"));
    expect(await screen.findByRole("table", { name: "Table grid" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /grid:/ })).toBeNull();
  });

  it("shows a REFUSED experiment's error", async () => {
    mocks.quantExperiments.mockResolvedValue(LIST([ROW("qx_no", { status: "REFUSED", error: "staged data may not be replayed" })]));
    mocks.quantExperiment.mockResolvedValue(DETAIL({ experiment_id: "qx_no", status: "REFUSED", error: "staged data may not be replayed", summary: {} }, {}));
    mount();
    fireEvent.click(await screen.findByText("qx_no"));
    expect((await screen.findAllByText("staged data may not be replayed")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("REFUSED").length).toBeGreaterThan(0);
  });

  it("warns when the compared experiments use different engines or panels", async () => {
    mocks.quantExperiments.mockResolvedValue(LIST([ROW("qx_a"), ROW("qx_b", { engine: "pairs" })]));
    mocks.quantCompare.mockResolvedValue({ meta: META, data: {
      experiments: [{ experiment_id: "qx_a", engine: "momentum", origin: "SYNTHETIC", label: "A", status: "SUCCEEDED" },
        { experiment_id: "qx_b", engine: "pairs", origin: "SYNTHETIC", label: "B", status: "SUCCEEDED" }],
      same_engine: false, same_panel: false, metrics: { total_return: { qx_a: 0.1, qx_b: null } } } });
    mount();
    await screen.findByText("qx_a");
    expect((screen.getByRole("button", { name: "Compare selected" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Compare qx_a"));
    fireEvent.click(screen.getByLabelText("Compare qx_b"));
    fireEvent.click(screen.getByRole("button", { name: "Compare selected" }));
    await waitFor(() => expect(mocks.quantCompare).toHaveBeenCalledWith(["qx_a", "qx_b"]));
    expect(await screen.findByText(/use different engines/)).toBeTruthy();
    expect(screen.getByText(/ran on different panels/)).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Compared metrics" })).getByText("n/a")).toBeTruthy();
  });

  it("omits unmodified execution scenario fields from quant-run payload and shows manual overrides live", async () => {
    mocks.quantEngines.mockResolvedValue({
      meta: META,
      data: {
        ...ENGINES.data,
        engines: [
          {
            ...ENGINE,
            cost_fields: undefined,
          },
        ],
        cost_fields: [
          { name: "fee_profile", default: "owner-flat-egp2", help: "fee" },
          { name: "spread_bps", default: 0, help: "half-spread" },
          { name: "slippage_bps", default: 0, help: "slippage" },
          { name: "impact_bps_at_full_volume", default: 0, help: "sqrt impact" },
          { name: "cash_rate_annual", default: 0, help: "cash rate" },
          { name: "borrow_bps_annual", default: null, help: "short borrow" },
        ],
      },
    });
    mocks.executionProfiles.mockResolvedValue({
      meta: META,
      data: {
        profiles: [
          {
            profile_id: "exec-liquid-bluechip",
            basis: "SCENARIO",
            label: "SCENARIO: Liquid bluechip",
            identity: "exec-liquid-bluechip@0123456789abcdef",
            effective_from: "2026-01-01",
            fee_profile: "owner-flat-egp2",
            version: "1",
            half_spread_bps: "10",
            slippage_bps: "5",
            impact_bps_at_full_volume: "25",
            linear_impact_bps: "0",
            cash_reserve_pct: "5",
            min_trade_egp: "500",
            settlement_days: 2,
            excluded: [],
            provenance: "Shipped scenario.",
            source: "shipped",
            versions: null,
            description: {},
          },
        ],
        default_profile: "exec-baseline-zero",
        editable: true,
        edit_note: "",
      },
    });
    mocks.quantRun.mockResolvedValue({
      meta: META,
      data: { ok: true, message: "Experiment qx_sc recorded: SUCCEEDED.", effect: "RESEARCH_ONLY.", experiment_id: "qx_sc", status: "SUCCEEDED", new: true, error: null },
    });
    mocks.quantExperiment.mockResolvedValue(DETAIL({ experiment_id: "qx_sc" }));
    mount();
    await screen.findByRole("form", { name: "Run an experiment" });
    const preset = await screen.findByLabelText(/Execution scenario preset \(T-100\)/i);
    fireEvent.change(preset, { target: { value: "exec-liquid-bluechip" } });
    expect(screen.getByText(/Applied by simulator: owner-flat-egp2, half-spread 10 bps, slippage 5 bps, sqrt impact 25 bps\./)).toBeTruthy();
    expect(screen.queryByText(/manual override:/)).toBeNull();

    fireEvent.change(screen.getByLabelText("Panel seed"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Assets"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Sessions"), { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    fireEvent.click(within(await screen.findByRole("group", { name: "Confirm: run experiment" })).getByRole("button", { name: "Confirm run" }));
    await waitFor(() => expect(mocks.quantRun).toHaveBeenCalledTimes(1));
    expect(mocks.quantRun.mock.calls[0]![0]).toMatchObject({
      costs: { execution_profile: "exec-liquid-bluechip" },
    });
    expect(mocks.quantRun.mock.calls[0]![0].costs).toStrictEqual({ execution_profile: "exec-liquid-bluechip" });

    fireEvent.change(screen.getByLabelText(/^spread_bps/), { target: { value: "40" } });
    expect(screen.getByText(/half-spread 40 bps, slippage 5 bps, sqrt impact 25 bps \(manual override: spread_bps\)/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    fireEvent.click(within(await screen.findByRole("group", { name: "Confirm: run experiment" })).getByRole("button", { name: "Confirm run" }));
    await waitFor(() => expect(mocks.quantRun).toHaveBeenCalledTimes(2));
    expect(mocks.quantRun.mock.calls[1]![0].costs).toStrictEqual({ execution_profile: "exec-liquid-bluechip", spread_bps: 40 });
  });
});
