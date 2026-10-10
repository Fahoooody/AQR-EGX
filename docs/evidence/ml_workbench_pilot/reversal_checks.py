"""Reversal (mutation) checks for the research workbench pilot (DR-010): undo one guard at a time in an isolated copy of
the working tree and confirm that the named regression fails; the unmutated copy must pass. Never writes to the
repository.

Usage: python reversal_checks.py <empty work dir> <out.json>"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(r"C:\Users\mofah\Desktop\AQR-EGX")
WORK, OUT = Path(sys.argv[1]), Path(sys.argv[2])
PY = r"C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe"
T, A = "tests/unit/test_ml_workbench.py::", "tests/unit/test_api_ml.py::"
DS, WB = "src/egxlab/research/ml/dataset.py", "src/egxlab/research/ml/workbench.py"
APP, CON = "src/egxlab/api/app.py", "src/egxlab/api/contracts.py"
MUTATIONS = [
    ("B1 unknown tail outcomes become a 0 class (the LSE label bug)", DS,
     [('LABEL_ID: None, "label_end": None, "label_available_at": None, "label_status": TAIL}',
       'LABEL_ID: 0, "label_end": None, "label_available_at": None, "label_status": LABELLED}')],
     T + "test_unknown_tail_outcomes_are_never_a_class"),
    ("B2 a feature reads later sessions (centred volatility)", DS,
     [('"vol_20": np.std(np.diff(np.log(c)), ddof=1)',
       '"vol_20": np.std(np.diff(np.log([cl.get(calendar[min(q, len(calendar) - 1)], c[-1]) '
       'for q in range(i - 10, i + 11)])), ddof=1)')],
     T + "test_features_and_labels_use_no_later_data"),
    ("B3 duplicate observations keep one of them", DS,
     [('dup = df.duplicated(["security_id", "session"], keep=False)',
       'dup = df.duplicated(["security_id", "session"], keep="first")')],
     T + "test_missing_sessions_duplicates_invalid_values_and_no_trade_have_explicit_outcomes"),
    ("B4 a corporate action inside a window is ignored", DS,
     [("            if any(calendar[lo] < d <= calendar[hi] for d in ex):", "            if False:")],
     T + "test_a_corporate_action_inside_a_window_excludes_it_and_a_rename_does_not"),
    ("B5 labels not yet known at the cutoff are trained on (purge and guard removed)", WB,
     [("    train = before[known]", "    train = before"),
      ('    if len(train) and max(max(train["label_available_at"]), max(train["feature_available_at"])) > cutoff:',
       "    if False:")],
     T + "test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline"),
    ("B6 the purge is removed (the guard alone must fail the run)", WB,
     [("    train = before[known]", "    train = before")],
     T + "test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline"),
    ("B18 rows whose features were revised after the cutoff are trained on (review finding 2)", WB,
     [("    known = [lt <= cutoff and ft <= cutoff for lt, ft in", "    known = [lt <= cutoff for lt, ft in"),
      ('    if len(train) and max(max(train["label_available_at"]), max(train["feature_available_at"])) > cutoff:',
       '    if len(train) and max(train["label_available_at"]) > cutoff:')],
     T + "test_a_row_whose_features_were_revised_after_the_cutoff_is_never_trained_on"),
    ("B19 research test rows may score holdout outcomes (review finding 3)", WB,
     [("        keep = [e < labels_before for e in test[\"label_end\"]]", "        keep = [True for e in test[\"label_end\"]]")],
     T + "test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline"),
    ("B20 the dataset is re-read through a text-compared cutoff (review finding 1)", WB,
     [("    bars = latest\n", "    bars = bars_asof(store, cutoff, knowledge=\"available\", origins=[origin], end=end)\n")],
     T + "test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline"),
    ("B21 a modified predictions file is reported as OK (review finding 6)", WB,
     [("        return str(e)\n    return \"OK\"", "        return \"OK\"\n    return \"OK\"")],
     A + "test_build_run_and_read_a_result_end_to_end"),
    ("B22 the API takes loose JSON types (review finding 4)", CON,
     [("    examine_holdout: StrictBool = False", "    examine_holdout: bool = False")],
     A + "test_unsupported_models_paths_code_and_extra_fields_are_refused_before_anything_runs"),
    ("B7 the baseline is fitted on the test outcomes", WB,
     [('p_b, _ = M.fit_predict("base_rate", {}, X_tr, y_tr, X_te)',
       'p_b, _ = M.fit_predict("base_rate", {}, X_te, y_te, X_te)')],
     T + "test_a_run_trains_only_on_labels_known_at_each_cutoff_and_compares_with_the_baseline"),
    ("B8 the model is fitted on the test rows (leakage)", WB,
     [("p_m, diag = M.fit_predict(run.model_id, run.params, X_tr, y_tr, X_te)",
       "p_m, diag = M.fit_predict(run.model_id, run.params, X_te, y_te, X_te)")],
     T + "test_models_never_see_test_rows_while_fitting"),
    ("B9 a modified dataset artifact is read without its hash check", WB,
     [("    if D.sha256(data) != sha:", "    if False:")],
     T + "test_a_modified_or_conflicting_artifact_is_refused_never_used_or_overwritten"),
    ("B10 an existing artifact may be overwritten", WB,
     [("        if D.sha256(p.read_bytes()) != D.sha256(data):", "        if False:")],
     T + "test_a_modified_or_conflicting_artifact_is_refused_never_used_or_overwritten"),
    ("B11 the run id ignores the implementation", WB,
     [('"implementation": implementation()}', '"implementation": {}}')],
     T + "test_identical_requests_reuse_and_any_change_is_a_new_run"),
    ("B12 a FAILED result is reused instead of retried", WB,
     [('        if r is not None and r.status == "COMPLETED":\n            return spec, r, False',
       "        if r is not None:\n            return spec, r, False")],
     T + "test_a_failure_is_recorded_as_failed_and_an_interruption_never_completes"),
    ("B13 an attempt without a result is never called INTERRUPTED", WB,
     [("    if later or (now or utcnow()) - a.started_at > timedelta(seconds=MAX_ATTEMPT_SECONDS):", "    if later:")],
     T + "test_a_failure_is_recorded_as_failed_and_an_interruption_never_completes"),
    ("B14 holdout looks are not counted", WB,
     [("    return sum(len(attempts(store, rid)) for rid in examined)", "    return 0")],
     T + "test_the_holdout_is_examined_only_on_request_and_every_look_is_counted"),
    ("B15 the pilot accepts a non-DEMO mode", WB,
     [('    if mode != "demo":\n        raise WorkbenchRefused(PILOT_ONLY)\n    if not 1 <= horizon <= 20:',
       '    if False:\n        raise WorkbenchRefused(PILOT_ONLY)\n    if not 1 <= horizon <= 20:')],
     T + "test_the_pilot_writes_only_research_records_and_refuses_real_mode"),
    ("B16 the API accepts any model id", CON,
     [('    model_id: Literal["base_rate", "random_forest"]\n    params', "    model_id: str\n    params")],
     A + "test_unsupported_models_paths_code_and_extra_fields_are_refused_before_anything_runs"),
    ("B17 the API takes the writer lock in real mode", APP,
     [('        if settings.mode != "demo":                     # refused before the writer lock is taken',
       "        if False:")],
     A + "test_real_mode_refuses_the_pilot_without_taking_the_writer_lock"),
]


def fresh(name: str) -> Path:
    root = WORK / name
    if root.exists():
        shutil.rmtree(root)
    for part in ("src", "tests", "config", "fixtures", "third_party"):
        if (REPO / part).exists():
            shutil.copytree(REPO / part, root / part, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    shutil.copy2(REPO / "pyproject.toml", root / "pyproject.toml")
    return root


def pytest(root: Path, *targets: str) -> tuple[bool, str]:
    env = {**os.environ, "PYTHONPATH": str(root / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([PY, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider", *targets], cwd=root,
                       env=env, capture_output=True, text=True)
    lines = [x for x in r.stdout.splitlines() if x.strip() and not x.startswith("  ")]
    return r.returncode == 0, lines[-1] if lines else r.stderr[-300:]


results = []
base = fresh("unmutated")
ok, last = pytest(base, "tests/unit/test_ml_workbench.py", "tests/unit/test_api_ml.py")
results.append({"check": "unmutated test_ml_workbench.py and test_api_ml.py", "passed": ok, "summary": last})
if not ok:                                   # a failing baseline makes every "catch" meaningless
    OUT.write_text(json.dumps({"unmutated_pass": False, "caught": None, "results": results}, indent=1), encoding="utf-8")
    sys.exit(f"unmutated copy fails: {last}")
for i, (label, rel, edits, target) in enumerate(MUTATIONS):
    root = fresh(f"b{i + 1}")
    f = root / rel
    text = f.read_text(encoding="utf-8")
    bad = [old for old, _ in edits if text.count(old) != 1]
    if bad:
        results.append({"check": label, "caught": None, "summary": f"mutation text not found exactly once: {bad[0][:60]}"})
        continue
    for old, new in edits:
        text = text.replace(old, new, 1)
    f.write_text(text, encoding="utf-8")
    ok, last = pytest(root, target)
    results.append({"check": label, "caught": not ok, "test": target, "summary": last})
    shutil.rmtree(root)
caught = sum(1 for r in results if r.get("caught"))
summary = {"unmutated_pass": all(r["passed"] for r in results if "passed" in r), "caught": caught,
           "mutations": len(MUTATIONS), "results": results}
OUT.write_text(json.dumps(summary, indent=1), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("unmutated_pass", "caught", "mutations")}))
