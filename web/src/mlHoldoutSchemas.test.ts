// T-049: the frontend contract for T-042's fields. Every object here is a labelled SYNTHETIC shape, not a stored
// record. These tests exercise the parse boundary: a field the API stops sending must stay UNKNOWN to the UI, never
// become a reassuring 0, and the compatibility key must keep working for older readers.
import { describe, expect, it } from "vitest";
import * as S from "./schemas";

const SYNTHETIC = "SYNTHETIC T-049 schema fixture";

const MIN_DATASET = { dataset_id: "mld_synthetic", horizon: 5 };
const EXPOSURE = {
  dataset_id: "mld_other_synthetic", sessions: 4, run_ids: ["mlr_synthetic"], tuning_ids: ["mlt_synthetic"],
  upper_bound: true,
};
const UNKNOWN_EXPOSURE = {
  dataset_id: "mld_unreadable_synthetic", sessions: null, run_ids: [], tuning_ids: [], unknown: true,
  upper_bound: false,
};

describe("T-049 ML schemas (SYNTHETIC fixtures)", () => {
  it("never invents a zero for holdout fields that a legacy dataset did not carry", () => {
    expect(SYNTHETIC).toContain("SYNTHETIC");
    const d = S.MlDataset.parse(MIN_DATASET);
    expect(d.holdout_looks).toBeUndefined();
    expect(d.holdout_looks_shared).toBeUndefined();
    expect(d.holdout_looks_own).toBeUndefined();
    expect(d.variations).toBeUndefined();
    expect(d.research_exposure).toBeUndefined();
  });

  it("carries the T-042 look fields and research exposure, including upper_bound and unknown", () => {
    const d = S.MlDataset.parse({ ...MIN_DATASET, holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2,
      variations: 3, research_exposure: [EXPOSURE, UNKNOWN_EXPOSURE] });
    expect(d.holdout_looks).toBe(5);                  // compatibility field, unchanged in meaning
    expect(d.holdout_looks_shared).toBe(5);
    expect(d.holdout_looks_own).toBe(2);
    expect(d.variations).toBe(3);
    expect(d.research_exposure).toHaveLength(2);
    expect(d.research_exposure?.[0]?.upper_bound).toBe(true);
    expect(d.research_exposure?.[0]?.sessions).toBe(4);
    expect(d.research_exposure?.[1]?.unknown).toBe(true);
    expect(d.research_exposure?.[1]?.sessions).toBeNull();
  });

  it("keeps the shared/own split on a run detail (the outer object is not passthrough)", () => {
    const detail = {
      run: { run_id: "mlr_synthetic", dataset_id: "mld_synthetic", model_id: "base_rate" },
      attempts: [], status: "COMPLETED", result: null, dataset: null, limitations: [],
      holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2,
    };
    const d = S.MlRunDetail.parse(detail);
    expect(d.holdout_looks).toBe(5);
    expect(d.holdout_looks_shared).toBe(5);
    expect(d.holdout_looks_own).toBe(2);
  });

  it("exposes a run result's stored warnings and a null/legacy warnings list", () => {
    const withWarnings = S.MlRunResult.parse({ result_id: "r_synthetic", status: "COMPLETED", warnings: ["WARNING: synthetic"] });
    expect(withWarnings.warnings).toEqual(["WARNING: synthetic"]);
    const legacy = S.MlRunResult.parse({ result_id: "r_synthetic", status: "COMPLETED" });
    expect(legacy.warnings).toBeUndefined();
  });

  it("keeps the shared/own split on a tuning detail and the own before/after on each result", () => {
    const tuning = { tuning_id: "mlt_synthetic", dataset_id: "mld_synthetic", model_id: "random_forest",
      objective: "brier", direction: "lower", selection_rule: "lowest", grid: {}, n_folds: 4, min_train_rows: 200 };
    const result = { result_id: "r1", tuning_id: "mlt_synthetic", number: 1, status: "COMPLETED", trials: [],
      n_trials: 0, selected: null, selection_reason: "none", holdout_looks_before: 2, holdout_looks_after: 2,
      notes: ["SELECTION BIAS: synthetic"], holdout_looks_own_before: 2, holdout_looks_own_after: 2,
      overlapping_examined_holdouts: [{ dataset_id: "mld_other_synthetic", looks: 3 }],
      research_runs_on_dataset: { total: 2 }, tunings_on_dataset: 1 };
    const d = S.MlTuningDetail.parse({ tuning, results: [result], status: "COMPLETED",
      holdout_looks: 5, holdout_looks_shared: 5, holdout_looks_own: 2 });
    expect(d.holdout_looks).toBe(5);
    expect(d.holdout_looks_shared).toBe(5);
    expect(d.holdout_looks_own).toBe(2);
    expect(d.results[0]?.holdout_looks_own_before).toBe(2);
    expect(d.results[0]?.holdout_looks_own_after).toBe(2);
    expect(d.results[0]?.holdout_looks_before).toBe(2);
    expect(d.results[0]?.notes).toEqual(["SELECTION BIAS: synthetic"]);
  });

  it("preserves an existing compatibility behaviour: a null metric stays null with its reason", () => {
    const parsed = S.MlMetrics.parse({ n: 10, up: 5, up_rate: 0.5, accuracy: 0.5, brier: 0.25,
      log_loss: null, auc: null, unavailable: { auc: "only one class among the evaluated rows" } });
    expect(parsed.auc).toBeNull();
    expect((parsed.unavailable as Record<string, unknown>)?.auc).toBe("only one class among the evaluated rows");
  });
});
