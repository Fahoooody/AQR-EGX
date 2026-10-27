// @vitest-environment jsdom
// The research lab: a study's joint report must never let a refused member look like a result, a sign disagreement must
// read as a warning rather than a failure and must never be turned into one figure, a split panel must be shouted about,
// and both writes must send exactly the documented body. Synthetic fixtures; only the network layer is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: ["DEMO"], context: "RESEARCH",
  generated_at: "2026-10-16T00:00:00Z", report: null, notes: [] };

const mocks = vi.hoisted(() => ({
  quantPresets: vi.fn(), quantStudies: vi.fn(), quantStudy: vi.fn(), quantPresetSave: vi.fn(), quantStudyRun: vi.fn(),
}));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, ...mocks } };
});

import { ResearchLab } from "./quantStudy";

const ENGINE = (over: Record<string, unknown>) => ({
  version: "1.0", summary: "A research method.", panel_kinds: ["synthetic", "demo"], params: [], uses_costs: false,
  limitations: ["Says nothing about EGX securities."], capability: { backend_complete: "YES", investment_validated: "NO" },
  min_assets: 2, available_panels: ["synthetic", "demo"], family: "portfolio", purpose: "", inputs: [], timing: "",
  produces: [], requires: [], optional_requires: [], comparable: [], evidence: "IMPLEMENTED", ...over,
});

const COV = ENGINE({ name: "covariance", title: "Covariance cleaning", family: "portfolio",
  purpose: "Estimate a usable covariance matrix.", produces: ["covariance_cleaned"], evidence: "IMPLEMENTED",
  params: [{ name: "method", kind: "choice", default: "ledoit_wolf", help: "estimator", min: null, max: null,
    choices: ["ledoit_wolf", "sample"] }] });
const EPO = ENGINE({ name: "epo", title: "Enhanced portfolio optimisation", family: "portfolio",
  purpose: "Build weights from a cleaned covariance.", produces: ["epo_weights"], optional_requires: ["covariance_cleaned"],
  params: [{ name: "max_weight", kind: "float", default: 0.25, help: "cap", min: 0.05, max: 1, choices: [] }] });
const TAILS = ENGINE({ name: "tails", title: "Tail risk", family: "risk", purpose: "How fat is the tail?",
  requires: ["covariance_cleaned"], produces: ["tail_index"], evidence: "SYNTHETIC_ONLY" });

const ENGINES = {
  engines: [COV, EPO, TAILS], available_panels: ["synthetic", "demo", "none"],
  capability_columns: ["backend_complete", "investment_validated"],
  cost_fields: [{ name: "fee_profile", default: "owner-flat-egp2", help: "fee" },
    { name: "spread_bps", default: 0, help: "half-spread" }],
};

const JOINT = (over: Record<string, unknown> = {}) => ({
  version: "joint-analysis/1", preset_id: "qp_1", name: "Risk and strategy",
  panel: { digests: ["sha256:aaaa"], origin: "SYNTHETIC", consistent: true, note: "every member ran on the same panel" },
  shared_assumptions: { costs: null, preset_seed: 1, note: "members share the panel and the preset seed" },
  methods_run: [{ member: 0, engine: "covariance", label: "Covariance cleaning", title: "Covariance cleaning",
    family: "portfolio", purpose: "Estimate a usable covariance matrix.", evidence: "IMPLEMENTED", engine_version: "1.0+abc",
    experiment_id: "qx_a", summary: { n_obs: 500 } }],
  methods_not_run: [{ member: 1, engine: "tails", label: "Tail risk", status: "REFUSED",
    reason: "the panel has too few observations for a tail index", purpose: "How fat is the tail?", experiment_id: null }],
  output_dependencies: [],
  comparisons: [],
  correlated_evidence: [],
  evidence_states: { IMPLEMENTED: 1 },
  supported_conclusions: [],
  unanswered_questions: ["How fat is the tail? is unanswered: tails did not run (REFUSED)."],
  rules: ["Outputs are never averaged and no universal score is produced."],
  ...over,
});

const STUDY = (joint: Record<string, unknown> = {}) => ({ meta: META, data: { study: {
  study_id: "qs_1", version: "quant-study/1", preset_id: "qp_1", name: "Risk and strategy", panel: { kind: "synthetic" },
  members: [
    { engine: "covariance", label: "Covariance cleaning", status: "SUCCEEDED", experiment_id: "qx_a", error: null, params: {}, seed: null },
    { engine: "tails", label: "Tail risk", status: "REFUSED", experiment_id: null,
      error: "the panel has too few observations for a tail index", params: {}, seed: null },
  ],
  joint: JOINT(joint), created_at_utc: "2026-10-16T09:00:00+00:00", code_revision: "abc1234",
} } });

const STUDY_ROW = { study_id: "qs_1", preset_id: "qp_1", name: "Risk and strategy",
  created_at_utc: "2026-10-16T09:00:00+00:00", n_run: 1, n_not_run: 1, panel_consistent: true,
  members: [{ engine: "covariance", status: "SUCCEEDED", experiment_id: "qx_a" },
    { engine: "tails", status: "REFUSED", experiment_id: null }] };

const NO_STUDIES = { meta: META, data: { studies: [] } };
const NO_PRESETS = { meta: META, data: { presets: [] } };

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><ResearchLab data={ENGINES as never} /></QueryClientProvider>);
}

/** Open the one saved study and wait for its joint report. */
async function openStudy() {
  fireEvent.click(await screen.findByText("qs_1"));
  await screen.findByRole("region", { name: "Comparisons" });
}

beforeEach(() => {
  for (const m of Object.values(mocks)) m.mockReset();
  mocks.quantPresets.mockResolvedValue(NO_PRESETS);
  mocks.quantStudies.mockResolvedValue(NO_STUDIES);
  mocks.quantStudy.mockResolvedValue(STUDY());
});
afterEach(cleanup);

describe("research lab", () => {
  it("shows a refused member as not run with its reason, never as a success", async () => {
    mocks.quantStudies.mockResolvedValue({ meta: META, data: { studies: [STUDY_ROW] } });
    mount();
    await openStudy();
    expect(screen.getByText(/1 of 2 methods did not run/)).toBeTruthy();
    const notRun = screen.getByRole("table", { name: "Methods that did not run" });
    expect(within(notRun).getByText("REFUSED")).toBeTruthy();
    expect(within(notRun).getByText(/too few observations for a tail index/)).toBeTruthy();
    expect(within(notRun).getByText(/How fat is the tail\?/)).toBeTruthy();
    expect(within(notRun).queryByText("SUCCEEDED")).toBeNull();
    // and the member list on the study record itself says REFUSED, not SUCCEEDED, for that member
    expect(screen.getAllByText("REFUSED").length).toBeGreaterThan(0);
    const ran = screen.getByRole("table", { name: "Methods that ran" });
    expect(within(ran).queryByText("tails")).toBeNull();
  });

  it("shows a sign disagreement as a warning and never produces one combined figure", async () => {
    mocks.quantStudies.mockResolvedValue({ meta: META, data: { studies: [STUDY_ROW] } });
    mocks.quantStudy.mockResolvedValue(STUDY({
      comparisons: [{
        metric: "oos_sharpe_ann", directional: true,
        values: [{ engine: "momentum", experiment_id: "qx_m", value: 0.8 },
          { engine: "pairs", experiment_id: "qx_p", value: -0.3 }],
        min: -0.3, max: 0.8, spread: 1.1, relative_spread: 1.375, families: ["strategy"], alternatives: false,
        verdict: "DISAGREE_SIGN", note: "the methods reporting it disagree in sign",
      }],
    }));
    mount();
    await openStudy();
    const region = screen.getByRole("region", { name: "Comparisons" });
    const chip = within(region).getByText("DISAGREE SIGN");
    expect(chip.className).toContain("warn");
    expect(chip.className).not.toContain("bad");                 // a disagreement is a finding, not a failure
    expect(within(region).getByText(/the methods reporting it disagree in sign/)).toBeTruthy();
    expect(within(region).getByText("0.8")).toBeTruthy();         // each method's own value, side by side
    expect(within(region).getByText("-0.3")).toBeTruthy();
    // no averaged, pooled or single stand-in figure anywhere in the comparison output
    expect(within(region).queryByText(/average|mean|combined|pooled|aggregate|score/i)).toBeNull();
    expect(within(region).queryByText("1.1")).toBeNull();         // the spread is not rendered as a summary either
  });

  it("warns loudly when the members ran on different panels", async () => {
    mocks.quantStudies.mockResolvedValue({ meta: META, data: { studies: [STUDY_ROW] } });
    mocks.quantStudy.mockResolvedValue(STUDY({
      panel: { digests: ["sha256:aaaa", "sha256:bbbb"], origin: ["SYNTHETIC", "DEMO"], consistent: false,
        note: "MEMBERS RAN ON DIFFERENT PANELS: differences may come from the data, not the methods" },
    }));
    mount();
    await openStudy();
    const hits = screen.getAllByText(/MEMBERS RAN ON DIFFERENT PANELS/);
    expect(hits.some((h) => h.closest("[role=alert]") !== null)).toBe(true);
    expect(screen.getByText("sha256:bbbb")).toBeTruthy();
    expect(screen.getAllByText("DEMO").length).toBeGreaterThan(0);
  });

  it("saves a preset with exactly the documented body keys and the confirm literal", async () => {
    mocks.quantPresetSave.mockResolvedValue({ meta: META, data: { ok: true, message: "Preset saved: qp_1", effect: "",
      preset_id: "qp_1", new: true } });
    mount();
    await screen.findByLabelText("Preset name (required)");
    fireEvent.change(screen.getByLabelText("Preset name (required)"), { target: { value: "Two methods" } });
    fireEvent.click(screen.getByLabelText("Covariance cleaning"));
    fireEvent.click(screen.getByLabelText("Enhanced portfolio optimisation"));
    fireEvent.click(screen.getByRole("button", { name: "Save preset" }));
    expect(mocks.quantPresetSave).not.toHaveBeenCalled();         // nothing is sent before the confirmation
    const confirm = await screen.findByRole("group", { name: "Confirm: save preset" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Confirm save" }));
    await waitFor(() => expect(mocks.quantPresetSave).toHaveBeenCalledTimes(1));
    expect(mocks.quantPresetSave.mock.calls[0]![0]).toStrictEqual({
      name: "Two methods", description: "",
      panel: { kind: "synthetic", seed: 1, n_assets: 8, n_sessions: 500 },
      members: [
        { engine: "covariance", params: { method: "ledoit_wolf" }, seed: null },
        { engine: "epo", params: { max_weight: 0.25 }, seed: null },
      ],
      feeds: [], costs: null, seed: null, confirm: "RESEARCH_ONLY",
    });
    expect(await screen.findByText("qp_1")).toBeTruthy();
    expect(screen.getByText("New preset.")).toBeTruthy();
  });

  it("runs a saved study with only the preset id and the confirm literal", async () => {
    mocks.quantPresetSave.mockResolvedValue({ meta: META, data: { ok: true, message: "Preset saved: qp_1", effect: "",
      preset_id: "qp_1", new: false } });
    mocks.quantStudyRun.mockResolvedValue({ meta: META, data: { ok: true, message: "Study qs_1 recorded: 2 of 2 methods ran.",
      effect: "RESEARCH_ONLY record.", study_id: "qs_1", new: true, members: [] } });
    mount();
    await screen.findByLabelText("Preset name (required)");
    fireEvent.change(screen.getByLabelText("Preset name (required)"), { target: { value: "Two methods" } });
    fireEvent.click(screen.getByLabelText("Covariance cleaning"));
    fireEvent.click(screen.getByLabelText("Enhanced portfolio optimisation"));
    fireEvent.click(screen.getByRole("button", { name: "Save preset" }));
    fireEvent.click(within(await screen.findByRole("group", { name: "Confirm: save preset" }))
      .getByRole("button", { name: "Confirm save" }));
    fireEvent.click(await screen.findByRole("button", { name: "Run this study" }));
    expect(mocks.quantStudyRun).not.toHaveBeenCalled();
    const confirm = await screen.findByRole("group", { name: "Confirm: run study" });
    fireEvent.click(within(confirm).getByRole("button", { name: "Confirm run" }));
    await waitFor(() => expect(mocks.quantStudyRun).toHaveBeenCalledTimes(1));
    expect(mocks.quantStudyRun.mock.calls[0]![0]).toStrictEqual({ preset_id: "qp_1", confirm: "RESEARCH_ONLY" });
    expect(await screen.findByText(/Study qs_1 recorded: 2 of 2 methods ran/)).toBeTruthy();
  });

  it("marks a method whose required port no selected method produces, and names the port", async () => {
    mount();
    await screen.findByLabelText("Preset name (required)");
    fireEvent.click(screen.getByLabelText("Tail risk"));
    expect(await screen.findByText(/1 of 1 selected methods cannot run/)).toBeTruthy();
    expect((await screen.findAllByText("covariance_cleaned")).length).toBeGreaterThan(0);
    // adding a producer clears the warning
    fireEvent.click(screen.getByLabelText("Covariance cleaning"));
    expect(await screen.findByText(/Every selected method can run/)).toBeTruthy();
  });

  it("shows an empty state before any preset or study exists", async () => {
    mount();
    expect(await screen.findByText("No preset has been saved yet")).toBeTruthy();
    expect(screen.getByText("No study has been run yet")).toBeTruthy();
  });

  it("surfaces a failed read as an error rather than an empty list", async () => {
    mocks.quantStudies.mockRejectedValue(new Error("The local service answered 500."));
    mount();
    expect(await screen.findByText(/This panel could not be shown/)).toBeTruthy();
  });
});
