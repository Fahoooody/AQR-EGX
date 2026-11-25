// @vitest-environment jsdom
// The ML workbench panel (DEMO research only): the permanent DEMO note, the refusal state without forms, the run form's
// exact request body built from the server catalogue, a missing metric read as "unavailable" with its reason, the
// fold table with its planned test window and the diagnostic-only OOB label, and a refused action's message.
// Synthetic fixtures shaped like the API's real answers; only the network layer is replaced.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const META = { api_version: "egx-api/1", mode: "demo", demo: true, origins: ["DEMO"], context: "RESEARCH",
  generated_at: "2026-10-10T00:00:00Z", report: null, notes: [] };
const DEMO = "DEMO research only. A direction probability is not a price forecast or an instruction; no result feeds reports, "
  + "strategies, gates or orders. Investment validation: NOT VALIDATED.";

const mocks = vi.hoisted(() => ({
  ml: vi.fn(), mlRun: vi.fn(), mlBuildDataset: vi.fn(), mlRunModel: vi.fn(), mlTune: vi.fn(), mlTuning: vi.fn(),
}));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, ml: mocks.ml, mlRun: mocks.mlRun, mlBuildDataset: mocks.mlBuildDataset, mlRunModel: mocks.mlRunModel,
    mlTune: mocks.mlTune, mlTuning: mocks.mlTuning } };
});

import { MlPanel } from "./ml";

const SCORE = (acc: number, brier: number) => ({ n: 100, up: 50, up_rate: 0.5, accuracy: acc, brier, log_loss: 0.69, auc: 0.5, unavailable: {} });
const COMPARISON = { accuracy_difference: 0.01, brier_difference: 0.002, log_loss_difference: 0.003, auc_difference: 0.004, brier_skill: -0.0123, unavailable: {} };

const CATALOGUE = [
  { model_id: "base_rate", title: "Training base rate", kind: "BASELINE", describe: "Predicts the training share of up outcomes.", params: [], fixed: {} },
  { model_id: "random_forest", title: "Random Forest classifier", kind: "CANDIDATE", describe: "Shallow decision trees.", fixed: { n_jobs: 1 },
    params: [
      { name: "n_estimators", default: 200, minimum: 10, maximum: 300, choices: null },
      { name: "max_depth", default: 4, minimum: 1, maximum: 12, choices: null },
      { name: "max_features", default: "sqrt", minimum: null, maximum: null, choices: ["sqrt", "log2"] },
    ] },
];

const DATASET = {
  dataset_id: "mld_aaa", origin: "DEMO", knowledge: "available", cutoff: "2025-08-18T12:00:00Z", first_session: "2024-02-04",
  data_end: "2025-08-18", horizon: 5, holdout_fraction: 0.2, holdout_start: "2025-04-22", built_at: "2026-10-10T02:18:44Z",
  counts: { rows: 2624, labelled: 2574, unlabelled_tail: 30, label_excluded: 20, securities: 7, up: 1342, not_up: 1232, research_labelled: 2100, holdout_labelled: 474 },
  exclusions: { NO_TRADE_IN_WINDOW: 399 },
  source: { observations: [{ generator: "demo/1", seed: 7, sessions: 420, observation_id: "obs_demo_prices_s7_n420" }] },
  holdout_looks: 1, variations: 1,
};

const RUN_ROW = {
  run_id: "mlr_111", dataset_id: "mld_aaa", model_id: "random_forest", params: { n_estimators: 50 }, folds: 4, holdout_examined: false,
  status: "COMPLETED", attempts: 1, started_at: "2026-10-10T02:18:45Z",
  research: { model: SCORE(0.4852, 0.2551), baseline: SCORE(0.4732, 0.2507), comparison: COMPARISON },
};

const WB = (over: Record<string, unknown> = {}) => ({ meta: META, data: {
  pilot: "DEMO research workbench", available: true, refusal: null, datasets: [DATASET], runs: [RUN_ROW], tunings: [], catalogue: CATALOGUE,
  threshold: 0.5, feature_definitions: [{ id: "ret_1", definition: "close(t) / close(t-1) - 1" }],
  limitations: ["DEMO data: generated prices, not market evidence."], ...over,
} });

const FOLD = {
  set: "fold", fold: 1, test_start: "2024-05-02", test_end: "2024-07-29", train_rows: 413, purged_rows: 28, train_first: "2024-02-04",
  train_last: "2024-04-25", train_last_label_end: "2024-05-02", train_last_label_known: "2024-05-02T12:00:00+00:00",
  train_cutoff: "2024-05-02T12:00:00+00:00", test_rows: 416, test_unscored_rows: 5, skipped: null,
  model: SCORE(0.4567, 0.2606), baseline: SCORE(0.4952, 0.2509), comparison: COMPARISON,
  diagnostics: { oob_accuracy: 0.5835, oob_note: "out-of-bag" },
};

const DETAIL = (over: Record<string, unknown> = {}) => ({ meta: META, data: {
  run: { run_id: "mlr_111", dataset_id: "mld_aaa", model_id: "random_forest", params: { n_estimators: 50 }, threshold: 0.5, min_train_rows: 200,
    features: ["ret_1"], label: { definition: "up after h" }, rows_sha256: "r".repeat(8),
    folds: [{ fold: 1, test_start: "2024-05-02", test_end: "2024-07-29", train_cutoff: "2024-05-02T12:00:00+00:00" }], holdout: null,
    implementation: { code_sha256: "c0de", python: "3.12.14" } },
  attempts: [{ attempt_id: "mlr_111.a1", attempt: 1, started_at: "2026-10-10T02:18:45Z", finished_at: "2026-10-10T02:18:46Z", status: "COMPLETED", error: null }],
  status: "COMPLETED",
  result: { result_id: "x", status: "COMPLETED", finished_at: "2026-10-10T02:18:46Z", folds: [FOLD],
    summary: { folds_evaluated: 1, folds_skipped: 0, research: { model: SCORE(0.4852, 0.2551), baseline: SCORE(0.4732, 0.2507), comparison: COMPARISON }, holdout: null },
    artifact: "runs/mlr_111/p.csv", artifact_sha256: "a".repeat(8), error: null },
  dataset: DATASET, holdout_looks: 1, limitations: ["Out-of-bag accuracy is a diagnostic only."], ...over,
} });

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={qc}><MlPanel /></QueryClientProvider>);
}

beforeEach(() => {
  mocks.ml.mockReset(); mocks.mlRun.mockReset(); mocks.mlBuildDataset.mockReset(); mocks.mlRunModel.mockReset();
  mocks.mlTune.mockReset(); mocks.mlTuning.mockReset();
});
afterEach(cleanup);

describe("ML workbench panel", () => {
  it("always shows the DEMO research-only note", async () => {
    mocks.ml.mockResolvedValue(WB());
    mount();
    expect(await screen.findByText(DEMO)).toBeTruthy();
    expect(screen.getByRole("form", { name: "Build a DEMO dataset" })).toBeTruthy();
  });

  it("shows the refusal and no forms when the workbench is unavailable", async () => {
    mocks.ml.mockResolvedValue(WB({ available: false, refusal: "The workbench is off in real mode.", datasets: [], runs: [] }));
    mount();
    expect(await screen.findByText("The workbench is off in real mode.")).toBeTruthy();
    expect(screen.getByText(DEMO)).toBeTruthy();
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.queryByRole("button", { name: /Build dataset|Run model/ })).toBeNull();
  });

  it("posts exactly the documented run keys, with parameters taken from the catalogue", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRunModel.mockResolvedValue({ meta: META, data: { ok: true, message: "Run mlr_111 completed (4 folds evaluated).", effect: "DEMO record only.",
      dataset_id: null, run_id: "mlr_111", status: "COMPLETED" } });
    mocks.mlRun.mockResolvedValue(DETAIL());
    mount();
    await screen.findByRole("form", { name: "Run a model" });
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "random_forest" } });
    // the parameter inputs come from the catalogue: bounded numbers, and a select for the one with choices
    const trees = screen.getByLabelText(/^n_estimators/) as HTMLInputElement;
    expect(trees.min).toBe("10"); expect(trees.max).toBe("300");
    expect((screen.getByLabelText("max_features") as HTMLSelectElement).tagName).toBe("SELECT");
    fireEvent.change(trees, { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("max_features"), { target: { value: "log2" } });
    fireEvent.change(screen.getByLabelText(/^Folds/), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText(/^Minimum training rows/), { target: { value: "300" } });
    fireEvent.click(screen.getByLabelText("Examine the holdout"));
    expect(screen.getByText("Each look is counted; after the first look the holdout is no longer untouched.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run model" }));
    await waitFor(() => expect(mocks.mlRunModel).toHaveBeenCalledTimes(1));
    expect(mocks.mlRunModel.mock.calls[0]![0]).toStrictEqual({
      dataset_id: "mld_aaa", model_id: "random_forest", params: { n_estimators: 50, max_depth: 4, max_features: "log2" },
      n_folds: 5, min_train_rows: 300, examine_holdout: true,
    });
    expect(await screen.findByText("Run mlr_111 completed (4 folds evaluated).")).toBeTruthy();
  });

  it("builds a dataset with only the documented keys", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [], runs: [] }));
    mocks.mlBuildDataset.mockResolvedValue({ meta: META, data: { ok: true, message: "Built dataset mld_new.", effect: "", dataset_id: "mld_new", run_id: null, status: null } });
    mount();
    await screen.findByRole("form", { name: "Build a DEMO dataset" });
    fireEvent.click(screen.getByRole("button", { name: "Build dataset" }));
    await waitFor(() => expect(mocks.mlBuildDataset).toHaveBeenCalledTimes(1));
    expect(mocks.mlBuildDataset.mock.calls[0]![0]).toStrictEqual({ horizon: 5, holdout_fraction: 0.2, data_end: null });
    expect(await screen.findByText("Built dataset mld_new.")).toBeTruthy();
  });

  it("reads a null metric as unavailable with the server's reason, never 0", async () => {
    const flat = { ...SCORE(0.5, 0.25), auc: null, unavailable: { auc: "only one class among the evaluated rows" } };
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockResolvedValue(DETAIL({ result: { ...DETAIL().data.result,
      summary: { folds_evaluated: 1, folds_skipped: 0, holdout: null,
        research: { model: flat, baseline: SCORE(0.5, 0.25), comparison: { ...COMPARISON, auc_difference: null, brier_skill: null,
          unavailable: { brier_skill: "the baseline Brier score is zero or unavailable" } } } } } }));
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    expect(await screen.findAllByText("unavailable (only one class among the evaluated rows)")).not.toHaveLength(0);
    expect(screen.getAllByText(/the baseline Brier score is zero or unavailable/).length).toBeGreaterThan(0);
    const aucRow = screen.getByRole("table", { name: "Research scores" }).querySelector("tbody tr:last-child")!;
    expect(aucRow.textContent).not.toMatch(/0\.0000/);                // the missing AUC is not shown as zero
    expect(aucRow.textContent).toMatch(/^AUCunavailable/);
  });

  it("shows the fold table with the planned test window and the diagnostic-only OOB label", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockResolvedValue(DETAIL());
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    const folds = await screen.findByRole("table", { name: "Folds" });
    expect(within(folds).getByText("Planned test window")).toBeTruthy();
    expect(within(folds).getByText("2 May 2024 to 29 Jul 2024")).toBeTruthy();
    expect(within(folds).getByText("413")).toBeTruthy();           // train rows
    expect(within(folds).getByText("Last label end")).toBeTruthy();
    expect(within(folds).getByText("Skipped reason")).toBeTruthy();
    expect(screen.getAllByText(/diagnostic only/).length).toBeGreaterThan(0);
    expect(screen.getByText("0.5835")).toBeTruthy();
  });

  it("shows a refused action's message", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRunModel.mockResolvedValue({ meta: META, data: { ok: false, message: "Refused: n_estimators: Input should be less than or equal to 300",
      effect: "", dataset_id: null, run_id: null, status: null } });
    mount();
    await screen.findByRole("form", { name: "Run a model" });
    fireEvent.change(screen.getByLabelText("Model"), { target: { value: "random_forest" } });
    fireEvent.click(screen.getByRole("button", { name: "Run model" }));
    const alert = await screen.findByText("Refused: n_estimators: Input should be less than or equal to 300");
    expect(alert.closest("[role=alert]")).toBeTruthy();
  });
});

const BIAS = "SELECTION BIAS: the selected candidate's research score is optimistically biased by selection among 3 trials; no "
  + "multiple-testing correction is applied; an unbiased estimate needs the holdout, which tuning never examines; evaluate the "
  + "selected params with an explicit holdout run, which counts as a holdout look.";
const WARN = "WARNING: this dataset's holdout was already examined 1 time(s) before this tuning, so it is no longer an untouched test "
  + "for this selection.";
const TRIAL = (i: number, depth: number, over: Record<string, unknown> = {}) => ({
  candidate_index: i, params: { n_estimators: 20, max_depth: depth }, run_id: `mlr_t${i}`, result_id: `mlr_t${i}.a1.result`,
  status: "COMPLETED", objective_value: 0.25 + i / 100, folds_evaluated: 4, unavailable_reason: null, ...over,
});
const TUNING_ROW = { tuning_id: "mlt_111", dataset_id: "mld_aaa", model_id: "random_forest", objective: "brier", n_trials: 3,
  status: "PARTIAL", selected_params: { n_estimators: 20, max_depth: 3 }, created_at: "2026-10-17T01:00:00Z" };
const TUNING = () => ({ meta: META, data: {
  tuning: { tuning_id: "mlt_111", dataset_id: "mld_aaa", model_id: "random_forest", objective: "brier", direction: "lower",
    selection_rule: "the candidate with the lower pooled research brier", grid: { max_depth: [2, 3, 4] }, n_folds: 4, min_train_rows: 200 },
  results: [{ result_id: "mlt_111.r1", tuning_id: "mlt_111", number: 1, status: "PARTIAL", finished_at: "2026-10-17T01:01:00Z",
    trials: [TRIAL(0, 2, { status: "FAILED", objective_value: null, folds_evaluated: null, unavailable_reason: "RuntimeError: fit exploded" }),
      TRIAL(1, 3), TRIAL(2, 4)],
    n_trials: 3, selected: { candidate_index: 1, params: { n_estimators: 20, max_depth: 3 }, run_id: "mlr_t1", result_id: "mlr_t1.a1.result",
      objective_value: 0.26, comparison: COMPARISON },
    selection_reason: "candidate 1 has the lower brier (0.26) among 2 scored of 3 trials", objective_range: { min: 0.26, max: 0.27, n_scored: 2 },
    holdout_looks_before: 1, holdout_looks_after: 1, notes: [BIAS, WARN] }],
  status: "PARTIAL", holdout_looks: 1 } });

describe("Bounded tuning", () => {
  const LGB = { model_id: "lightgbm", title: "LightGBM", kind: "CANDIDATE", describe: "Boosted trees.", fixed: {}, params: [
    { name: "num_leaves", default: 8, minimum: 2, maximum: 63, choices: null },
    { name: "seed", default: 7, minimum: 0, maximum: 2147483647, choices: null }] };
  const RF_SEED = { ...CATALOGUE[1]!, params: [...CATALOGUE[1]!.params, { name: "seed", default: 7, minimum: 0, maximum: 2147483647, choices: null }] };
  const wb = (over: Record<string, unknown> = {}) => WB({ catalogue: [CATALOGUE[0], RF_SEED, LGB], ...over });
  // the server sends the JSON-schema type: a float default such as 1.0 arrives as the integer 1 in JSON
  const LGB_TYPED = { ...LGB, params: [
    { name: "colsample_bytree", default: 1, minimum: 0.5, maximum: 1, choices: null, type: "number" },
    { name: "max_depth", default: 3, minimum: 1, maximum: 12, choices: null, type: "integer" }] };
  const typed = () => WB({ catalogue: [CATALOGUE[0], LGB_TYPED] });

  it("takes decimals for a number-typed parameter whose default looks whole, in the tuning form", async () => {
    mocks.ml.mockResolvedValue(typed());
    mocks.mlTune.mockResolvedValue({ meta: META, data: { ok: true, message: "Tuning mlt_222 completed.", effect: "", tuning_id: "mlt_222", status: "COMPLETED" } });
    mocks.mlTuning.mockResolvedValue(TUNING());
    mount();
    await screen.findByRole("form", { name: "Bounded tuning" });
    const form = within(screen.getByRole("form", { name: "Bounded tuning" }));
    fireEvent.change(form.getByLabelText(/^Grid values: colsample_bytree/), { target: { value: "0.5, 0.8" } });
    fireEvent.change(form.getByLabelText(/^Grid values: max_depth/), { target: { value: "2.5" } });
    fireEvent.click(form.getByRole("button", { name: "Run tuning" }));
    expect((await form.findByRole("alert")).textContent).toMatch(/max_depth: enter a whole number from 1 to 12/);
    expect(mocks.mlTune).not.toHaveBeenCalled();
    fireEvent.change(form.getByLabelText(/^Grid values: max_depth/), { target: { value: "2" } });
    fireEvent.click(form.getByRole("button", { name: "Run tuning" }));
    await waitFor(() => expect(mocks.mlTune).toHaveBeenCalledTimes(1));
    expect(mocks.mlTune.mock.calls[0]![0]).toStrictEqual({
      dataset_id: "mld_aaa", model_id: "lightgbm", grid: { colsample_bytree: [0.5, 0.8], max_depth: [2] },
      n_folds: 4, min_train_rows: 200, objective: "brier",
    });
  });

  it("takes a decimal for a number-typed parameter in the run form too", async () => {
    mocks.ml.mockResolvedValue(typed());
    mocks.mlRunModel.mockResolvedValue({ meta: META, data: { ok: true, message: "Run mlr_333 completed.", effect: "", run_id: "mlr_333", status: "COMPLETED" } });
    mocks.mlRun.mockResolvedValue(DETAIL());
    mount();
    const form = within(await screen.findByRole("form", { name: "Run a model" }));
    fireEvent.change(form.getByLabelText("Model"), { target: { value: "lightgbm" } });
    fireEvent.change(form.getByLabelText(/^colsample_bytree/), { target: { value: "0.8" } });
    fireEvent.click(form.getByRole("button", { name: "Run model" }));
    await waitFor(() => expect(mocks.mlRunModel).toHaveBeenCalledTimes(1));
    expect(mocks.mlRunModel.mock.calls[0]![0]).toMatchObject({ model_id: "lightgbm", params: { colsample_bytree: 0.8, max_depth: 3 } });
    fireEvent.change(form.getByLabelText(/^max_depth/), { target: { value: "2.5" } });
    fireEvent.click(form.getByRole("button", { name: "Run model" }));
    expect((await form.findByRole("alert")).textContent).toMatch(/max_depth: enter a whole number/);
    expect(mocks.mlRunModel).toHaveBeenCalledTimes(1);
  });

  it("renders the section from the catalogue: no baseline, no seed, and posts only the documented keys", async () => {
    mocks.ml.mockResolvedValue(wb());
    mocks.mlTune.mockResolvedValue({ meta: META, data: { ok: true, message: "Tuning mlt_111 completed: 4 trials, candidate 0 selected. The holdout was not examined.",
      effect: "DEMO record only.", dataset_id: null, run_id: null, tuning_id: "mlt_111", status: "COMPLETED" } });
    mocks.mlTuning.mockResolvedValue(TUNING());
    mount();
    await screen.findByRole("form", { name: "Bounded tuning" });
    const model = screen.getByLabelText("Tuning model") as HTMLSelectElement;
    expect([...model.options].map((o) => o.value)).toEqual(["random_forest", "lightgbm"]);
    expect(screen.queryByLabelText(/^Grid values: seed/)).toBeNull();
    const depth = screen.getByLabelText(/^Grid values: max_depth/) as HTMLInputElement;
    expect(depth.type).toBe("text");
    fireEvent.change(depth, { target: { value: "2, 3" } });
    fireEvent.change(screen.getByLabelText(/^Grid values: n_estimators/), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText(/^Grid values: max_features/), { target: { value: "sqrt, log2" } });
    fireEvent.change(screen.getByLabelText("Objective"), { target: { value: "auc" } });
    fireEvent.change(screen.getByLabelText(/^Tuning folds/), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Run tuning" }));
    await waitFor(() => expect(mocks.mlTune).toHaveBeenCalledTimes(1));
    expect(mocks.mlTune.mock.calls[0]![0]).toStrictEqual({
      dataset_id: "mld_aaa", model_id: "random_forest", grid: { n_estimators: [20], max_depth: [2, 3], max_features: ["sqrt", "log2"] },
      n_folds: 3, min_train_rows: 200, objective: "auc",
    });
    expect(await screen.findByText(/Tuning mlt_111 completed/)).toBeTruthy();
    fireEvent.change(model, { target: { value: "lightgbm" } });
    expect(screen.queryByLabelText(/^Grid values: max_depth/)).toBeNull();
    expect(screen.getByLabelText(/^Grid values: num_leaves/)).toBeTruthy();
  });

  it("refuses an empty, out-of-bound, non-listed or oversized grid before sending anything", async () => {
    mocks.ml.mockResolvedValue(wb());
    mount();
    await screen.findByRole("form", { name: "Bounded tuning" });
    const run = () => fireEvent.click(screen.getByRole("button", { name: "Run tuning" }));
    run();
    expect((await within(screen.getByRole("form", { name: "Bounded tuning" })).findByRole("alert")).textContent).toMatch(/at least one parameter/);
    const depth = screen.getByLabelText(/^Grid values: max_depth/);
    fireEvent.change(depth, { target: { value: "2, 99" } });
    run();
    await waitFor(() => expect(within(screen.getByRole("form", { name: "Bounded tuning" })).getByRole("alert").textContent).toMatch(/max_depth: enter a whole number from 1 to 12/));
    fireEvent.change(depth, { target: { value: "1, 2, 3, 4, 5, 6, 7" } });
    run();
    await waitFor(() => expect(within(screen.getByRole("form", { name: "Bounded tuning" })).getByRole("alert").textContent).toMatch(/at most 6 values/));
    fireEvent.change(depth, { target: { value: "1, 2, 3, 4" } });
    fireEvent.change(screen.getByLabelText(/^Grid values: n_estimators/), { target: { value: "10, 20, 30, 40" } });
    run();
    await waitFor(() => expect(within(screen.getByRole("form", { name: "Bounded tuning" })).getByRole("alert").textContent).toMatch(/at most 12 candidates/));
    fireEvent.change(screen.getByLabelText(/^Grid values: n_estimators/), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(/^Grid values: max_features/), { target: { value: "all" } });
    run();
    await waitFor(() => expect(within(screen.getByRole("form", { name: "Bounded tuning" })).getByRole("alert").textContent).toMatch(/max_features: choose from sqrt, log2/));
    expect(mocks.mlTune).not.toHaveBeenCalled();
  });

  it("shows the trials with the selected one marked, a failed trial's reason, and the notes verbatim", async () => {
    mocks.ml.mockResolvedValue(wb({ tunings: [TUNING_ROW] }));
    mocks.mlTuning.mockResolvedValue(TUNING());
    mount();
    fireEvent.click(await screen.findByText("mlt_111"));
    const trials = await screen.findByRole("table", { name: "Tuning trials" });
    const rows = within(trials).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    expect(rows[0]!.textContent).toMatch(/FAILED/);
    expect(rows[0]!.textContent).toMatch(/unavailable/);
    expect(rows[0]!.textContent).toMatch(/RuntimeError: fit exploded/);
    expect(rows[1]!.textContent).toMatch(/Selected/);
    expect(rows[1]!.textContent).toMatch(/0\.2600/);
    expect(rows[2]!.textContent).not.toMatch(/Selected/);
    expect(screen.getByText(BIAS)).toBeTruthy();
    expect(screen.getByText(WARN)).toBeTruthy();
    expect(screen.getByText("candidate 1 has the lower brier (0.26) among 2 scored of 3 trials")).toBeTruthy();
  });
});

// -----------------------------------------------------------------------------------------------------------------
// T-049: holdout use, overlapping exposure and warnings. Every fixture below is labelled SYNTHETIC and is shaped like
// the T-042 API payloads; none is a stored record or a production result. DOM tests are not visual-quality evidence.
// -----------------------------------------------------------------------------------------------------------------
const FIXTURE_LABEL = "SYNTHETIC T-049 fixture";
const EXPOSURE_EXACT = {
  dataset_id: "mld_bbb_synthetic", sessions: 3, run_ids: ["mlr_b1_synthetic", "mlr_b2_synthetic"],
  tuning_ids: ["mlt_b1_synthetic"], upper_bound: false,
};
const EXPOSURE_BOUND = {
  dataset_id: "mld_ccc_synthetic", sessions: 4, run_ids: ["mlr_c1_synthetic"], tuning_ids: [], upper_bound: true,
};
const EXPOSURE_UNKNOWN = {
  dataset_id: "mld_ddd_synthetic", sessions: null, run_ids: [], tuning_ids: [], unknown: true, upper_bound: false,
};
const LOOKED = {
  ...DATASET, holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2,
  research_exposure: [EXPOSURE_EXACT],
};
const LEGACY = { dataset_id: "mld_legacy_synthetic", horizon: 5 };   // a record with no T-042 fields at all
const ZEROED = { ...DATASET, holdout_looks: 0, holdout_looks_shared: 0, holdout_looks_own: 0, research_exposure: [] };
const HOLDOUT_WARNINGS = [
  "WARNING: this dataset's holdout was already examined 1 time(s) before this run.",
  "WARNING: this holdout was already exposed to research on dataset mld_bbb_synthetic: 3 session(s) inside it were "
    + "scored by 2 research run(s); this is a research exposure, not a holdout look.",
];

/** The visible value paired with a metric label in the design system's metric strip. */
function metric(region: HTMLElement, label: string): string {
  return within(region).getByText(label).closest("div")?.querySelector("dd")?.textContent ?? "";
}
const regionName = (id: string) => `Holdout use and research exposure for ${id}`;

describe("T-049 holdout use and research exposure (SYNTHETIC fixtures)", () => {
  it("shows own and overlap-aware looks as two different counts and never adds them together", async () => {
    expect(FIXTURE_LABEL).toContain("SYNTHETIC");
    mocks.ml.mockResolvedValue(WB({ datasets: [LOOKED] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    expect(metric(region, "This dataset's holdout looks")).toContain("2");
    expect(metric(region, "Overlap-aware holdout looks")).toContain("5");
    expect(metric(region, "Overlap-aware holdout looks")).not.toContain("7");
    expect(region.textContent).toMatch(/not a holdout look/i);
    expect(region.textContent).toContain("holdout_looks (compatibility)");
  });

  it("keeps research exposure separate from looks, with the exact measure and provenance ids available", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [LOOKED] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    expect(metric(region, "Research exposure")).toMatch(/1 dataset/);
    expect(region.textContent).toMatch(/3 holdout sessions were scored \(exact, from completed results\)/);
    expect(region.textContent).toContain("mld_bbb_synthetic");
    expect(within(region).getByText("mlr_b1_synthetic").closest("code")).toBeTruthy();
    expect(within(region).getByText("mlt_b1_synthetic").closest("code")).toBeTruthy();
    expect(metric(region, "Overlap-aware holdout looks")).toContain("5");   // exposure was not added
    expect(metric(region, "This dataset's holdout looks")).toContain("2");
  });

  it("labels an upper bound and an unknown exposure differently from an exact measure", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [{ ...LOOKED, research_exposure: [EXPOSURE_BOUND, EXPOSURE_UNKNOWN] }] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    expect(metric(region, "Research exposure")).toMatch(/2 datasets/);
    expect(region.textContent).toMatch(/up to 4 holdout sessions were scored \(upper bound/);
    expect(region.textContent).toMatch(/could not be determined/);
    expect(region.textContent).toMatch(/possibly exposed/);
    expect(region.textContent).not.toMatch(/were scored \(exact, from completed results\)/);
  });

  it("does not turn absent/legacy fields into a measured zero", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [LEGACY] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_legacy_synthetic") });
    expect(metric(region, "This dataset's holdout looks")).toContain("Not recorded");
    expect(metric(region, "Overlap-aware holdout looks")).toContain("Not recorded");
    expect(metric(region, "Research exposure")).toContain("Not recorded");
    const counts = [...region.querySelectorAll("dl.t-metrics dd")].map((x) => x.textContent ?? "").join(" | ");
    expect(counts).not.toMatch(/\b0\b/);
  });

  it("shows a measured zero without claiming independence or investment performance", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [ZEROED] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    expect(metric(region, "This dataset's holdout looks")).toContain("0");
    expect(metric(region, "Overlap-aware holdout looks")).toContain("0");
    expect(metric(region, "Research exposure")).toContain("None recorded");
    expect(region.textContent).toMatch(/does not prove that this holdout is untouched/);
    expect(region.textContent).toMatch(/does not invalidate a strategy/);
    expect(region.textContent).toMatch(/does not establish investment performance/);
  });

  it("labels a holdout evaluation and shows the run's stored warnings verbatim", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [LOOKED] }));
    mocks.mlRun.mockResolvedValue(DETAIL({
      run: { ...DETAIL().data.run, holdout: { test_start: "2025-04-22", test_end: "2025-08-18" } },
      dataset: LOOKED,
      holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2,
      result: { ...DETAIL().data.result, warnings: HOLDOUT_WARNINGS },
    }));
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    expect(await screen.findByText("Holdout evaluation")).toBeTruthy();
    expect(screen.getByText("Warnings and notes that affect interpretation")).toBeTruthy();
    for (const w of HOLDOUT_WARNINGS) expect(screen.getByText(w)).toBeTruthy();
    const region = await screen.findByRole("region", { name: regionName("mlr_111") });
    expect(metric(region, "This dataset's holdout looks")).toContain("2");
    expect(region.textContent).toContain("mld_bbb_synthetic");
  });

  it("labels a research run, and treats a legacy detail with no warnings as unknown rather than safe", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockResolvedValue(DETAIL());      // no shared/own, no warnings (legacy shape)
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    const region = await screen.findByRole("region", { name: regionName("mlr_111") });   // wait for the async detail
    expect((await screen.findAllByText("Research run")).length).toBeGreaterThan(0);   // table column + run detail chip
    expect(screen.getByText(/No warnings or notes were stored with this result\. That is a record, not proof of independence\./)).toBeTruthy();
    expect(metric(region, "This dataset's holdout looks")).toContain("Not recorded");
    expect(metric(region, "Overlap-aware holdout looks")).toContain("Not recorded");
  });

  it("labels a tuning run and shows own before/after, shared looks, overlap provenance and notes", async () => {
    const base = TUNING().data;
    const tuned = {
      ...base, holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2,
      results: [{ ...base.results[0]!, holdout_looks_own_before: 2, holdout_looks_own_after: 2,
        overlapping_examined_holdouts: [{ dataset_id: "mld_zzz_synthetic", holdout_start: "2025-03-01", data_end: "2025-08-18", looks: 3 }] }],
    };
    mocks.ml.mockResolvedValue(WB({ tunings: [TUNING_ROW] }));
    mocks.mlTuning.mockResolvedValue({ meta: META, data: tuned });
    mount();
    fireEvent.click(await screen.findByText("mlt_111"));
    expect(await screen.findByText("Tuning run")).toBeTruthy();
    expect(screen.getByText(BIAS)).toBeTruthy();
    expect(screen.getByText(WARN)).toBeTruthy();
    const region = await screen.findByRole("region", { name: regionName("mlt_111") });
    expect(metric(region, "This dataset's holdout looks")).toContain("2");
    expect(metric(region, "Overlap-aware holdout looks")).toContain("5");
    expect(metric(region, "Research exposure")).toContain("Not supplied here");
    expect(screen.getByText(/2 → 2/)).toBeTruthy();
    expect(region.textContent).toContain("mld_zzz_synthetic");
  });

  it("shows loading, empty and error states without inventing counts", async () => {
    mocks.ml.mockReturnValue(new Promise(() => {}));
    mount();
    expect(await screen.findByText("Loading the ML workbench…")).toBeTruthy();
    cleanup();

    mocks.ml.mockRejectedValue(new Error("synthetic network failure"));
    mount();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByRole("region", { name: regionName("mld_aaa") })).toBeNull();
    cleanup();

    mocks.ml.mockResolvedValue(WB({ datasets: [], runs: [] }));
    mount();
    expect(await screen.findByText("No dataset has been built yet.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: regionName("mld_aaa") })).toBeNull();
  });

  it("keeps the explanation in a native, keyboard-focusable disclosure and long ids in wrapping code", async () => {
    mocks.ml.mockResolvedValue(WB({ datasets: [LOOKED] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    const summary = within(region).getByText("What these counts mean, and provenance");
    expect(summary.tagName).toBe("SUMMARY");
    expect((summary as HTMLElement).tabIndex).toBe(0);
    (summary as HTMLElement).focus();
    expect(document.activeElement).toBe(summary);
    const disclosure = summary.closest("details")!;
    expect(disclosure.open).toBe(false);
    fireEvent.click(summary);
    expect(disclosure.open).toBe(true);
    expect(region.querySelector("dl.t-metrics")).toBeTruthy();     // the wrapping design-system metric strip
    expect(region.querySelector("table")).toBeNull();            // counts are not a fixed-width table
    expect(within(region).getByText("mlr_b2_synthetic").closest("code")).toBeTruthy();
  });

  it("shows an unmeasured exposure as unmeasured, not as an exact zero", async () => {
    const unmeasured = { dataset_id: "mld_eee_synthetic", sessions: null, run_ids: [], tuning_ids: [], upper_bound: false };
    mocks.ml.mockResolvedValue(WB({ datasets: [{ ...LOOKED, research_exposure: [unmeasured] }] }));
    mount();
    const region = await screen.findByRole("region", { name: regionName("mld_aaa") });
    expect(region.textContent).toMatch(/the number of exposed sessions was not recorded/);
    expect(region.textContent).not.toMatch(/were scored \(exact, from completed results\)/);
  });

  it("shows the stored notice when a tuning has no result, with no invented counts", async () => {
    mocks.ml.mockResolvedValue(WB({ tunings: [TUNING_ROW] }));
    mocks.mlTuning.mockResolvedValue({ meta: META, data: { ...TUNING().data, results: [] } });
    mount();
    fireEvent.click(await screen.findByText("mlt_111"));
    expect(await screen.findByText("No result is stored for this tuning yet.")).toBeTruthy();
    expect(screen.queryByRole("region", { name: regionName("mlt_111") })).toBeNull();
  });

  it("shows loading and error states for a selected run and a selected tuning", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockReturnValue(new Promise(() => {}));
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    expect(await screen.findByText("Loading the stored run…")).toBeTruthy();
    cleanup();

    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockRejectedValue(new Error("synthetic run detail failure"));
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    expect(await screen.findByText(/This panel could not be shown\./)).toBeTruthy();
    expect(screen.getByText(/synthetic run detail failure/)).toBeTruthy();
    cleanup();

    mocks.ml.mockResolvedValue(WB({ tunings: [TUNING_ROW] }));
    mocks.mlTuning.mockReturnValue(new Promise(() => {}));
    mount();
    fireEvent.click(await screen.findByText("mlt_111"));
    expect(await screen.findByText("Loading the stored tuning…")).toBeTruthy();
  });

  it("uses run-specific copy rather than tuning copy when run detail has dataset=null (T-049 F-1)", async () => {
    mocks.ml.mockResolvedValue(WB());
    mocks.mlRun.mockResolvedValue(DETAIL({ dataset: null }));
    mount();
    fireEvent.click(await screen.findByText("mlr_111"));
    const region = await screen.findByRole("region", { name: regionName("mlr_111") });
    expect(region.textContent).toMatch(/dataset record for this run was not returned/i);
    expect(region.textContent).not.toMatch(/tuning's notes below/i);
  });
});
