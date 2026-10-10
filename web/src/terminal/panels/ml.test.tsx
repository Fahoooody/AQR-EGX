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
  ml: vi.fn(), mlRun: vi.fn(), mlBuildDataset: vi.fn(), mlRunModel: vi.fn(),
}));
vi.mock("../../api", async (orig) => {
  const real = await orig<typeof import("../../api")>();
  return { ...real, api: { ...real.api, ml: mocks.ml, mlRun: mocks.mlRun, mlBuildDataset: mocks.mlBuildDataset, mlRunModel: mocks.mlRunModel } };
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
  pilot: "DEMO research workbench", available: true, refusal: null, datasets: [DATASET], runs: [RUN_ROW], catalogue: CATALOGUE,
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
