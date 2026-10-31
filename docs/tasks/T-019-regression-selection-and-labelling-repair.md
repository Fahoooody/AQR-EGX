# T-019 — Regression engine headline-selection and labelling repair (from T-014)

Status: DONE (2026-10-31). Final reviewed code commit `cf002b2` (three independent review passes; the last APPROVE
with no findings). **Locally integrated** (owner-authorised 2026-10-31) into `claude/egx-quant-lab-build-xrej1s` as a
fast-forward `7e3ac45 -> d68bdbf`; `d68bdbf` differs from `cf002b2` only by adding this task file. Post-integration
acceptance and caller selections PASS on `d68bdbf` through `verify.ps1 -ExpectBranch DETACHED` in a detached check
worktree, imports resolving there. The branch tip after this bookkeeping record differs from the tested `d68bdbf` only
in this task file. Not pushed. The calibration question stays OPEN; no selection adjustment; no investment or
production-data validation (see Next action).
Writer: Qoder Desktop / session model (the client exposes no model selector, so no model was requested or pinned), since 2026-10-31 15:35 Cairo, through review; integration and this record by Claude Code / claude-opus-5-5 (owner-named integrator, 2026-10-31). One active writer.
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-019`   Branch: `task/T-019`   Base: `7e3ac45b96928505601987f61f273028aea52dd0`
Resources: test-home
Frontend checks: not needed — the repair is additive `summary` keys plus text; a grep over `web/src` on 2026-10-31 finds no
mention of `best_model`, `best_ic`, `beats_baseline_ic_ci`, `oos_ic` or `oos_r2`.

## Goal
Repair the T-014 findings in `src/egxlab/quant/regression.py` (`regression-study/1`) **without changing any estimator,
fitted value, interval, metric or existing summary value**: disclose that the headline model is selected on the same
test window it is scored on (D-e option (a)); disclose the measured interval under-coverage and the limited calibration
evidence without implying selection alone explains it; label the elastic net as the **naive** Zou–Hastie form and state
the ridge/elastic-net scaling relation; name the stationary bootstrap (Politis–Romano 1994). Evidence: T-014
`conformance\CONFORMANCE_RECORDS.md`, `verification\VERIFIER_LOG.md`, `verification\REVIEW_1.md`; tests pinned at T-014
`1cea52c`.

## Scope
Editable:
- `src/egxlab/quant/regression.py` — module docstring, `SPEC` summary/limitations, `ParamSpec` help strings, the
  `fit_model` elastic-net note, `VERSION`, and **additive** `summary` keys. No numeric expression.
- `tests/unit/test_quant_regression_independent.py` — imported byte-identically from T-014 `1cea52c` (blob
  `fcc96a6244a3ba89d6d0166c5e88004c9bed28cc`), then only the documented defect pins move.
- `tests/unit/test_quant_regression_disclosure.py` — new file; the D1–D5 disclosure regression tests.
- `tests/fixtures/regression_t019_baseline.json` — new golden fixture captured from the **unmodified** base engine,
  read by the numerical-invariance test. `fixtures/**` stays byte-exact once committed.
- `docs/tasks/T-019-regression-selection-and-labelling-repair.md` (bookkeeping).

Read only: `src/**` other than the file above; the T-014 evidence folders; the pinned papers; other engines; `web/`.
Out of scope: a selection method change (D-e (b)); interval recalibration; any DSR/SPA selection adjustment; new
empirical measurements beyond an optional reproduction of the recorded T-014 probe; any other engine; UI changes;
integration; push.

## What this task freezes (do not change)
- Every estimator equation, solver, tolerance, penalty and scaling (ridge P007 k = α/n; lasso P008; elastic net P009
  naive criterion with λ₁ = 2√n·α·r, λ₂ = α(1−r)).
- The target, features, purge/embargo/split arithmetic, rolling origin, train-only scaler, refusal paths and trial
  accounting.
- The bootstrap scheme, seed and indices; the interval formulas; every metric formula.
- `SPEC.comparable = ("oos_ic", "oos_r2")`.
- Every existing `summary` key **name and value**. Additive keys only.
- Every existing assertion except the two documented defect pins below. No xfail is converted; no tolerance or
  criterion is loosened.

## Owner decisions
- 2026-10-31 (owner, chat; this task's authorisation) — recorded verbatim:

  > Proceed with T-019 using D-e option (a): disclosure and labelling changes only. This authorises implementation and
  > independent review, not integration or push.
  >
  > Read the saved ASSESSMENT.md and PROPOSED_TASK_FILE.md under outputs/tasks/T-019, then follow AGENTS.md and the
  > task workflow. Verify current integration HEAD and ownership before creating the task branch/worktree; do not
  > assume 7e3ac45 is still current.
  >
  > Record this instruction as the selected scope:
  > - Explain that headline model selection and scoring use the same test window, without selection adjustment.
  > - Disclose the observed interval under-coverage and the limited calibration evidence. Do not imply selection alone
  >   explains it.
  > - Identify the naive elastic-net formulation, clarify the ridge scaling convention, and name the stationary
  >   bootstrap accurately.
  > - Preserve existing numerical outputs, estimators, selection logic, consumed keys and paper mappings. Add the
  >   proposed explanatory fields and bump the engine version appropriately.
  > - Keep the statistical calibration issue OPEN; this task does not fix it.
  >
  > Import only the required, pinned T-014 tests—not its whole branch. Write the disclosure regression tests first and
  > demonstrate their intended failures. Any change to an existing test must be individually explained and
  > independently checked for weakening. Confirm numerical outputs remain unchanged on fixed fixtures.
  >
  > Run the focused acceptance and caller selections through verify.ps1. Have a separate reviewer inspect the final
  > code-changing commit and evidence; resolve findings within this scope.
  >
  > Use Haiku for bounded evidence checks and Sonnet for implementation/review if model routing is available. Report
  > actual participation honestly.
  >
  > Continue without routine confirmation requests. Stop only for an unresolved consequential decision, ownership
  > conflict or scope change. Finish at REVIEW with the reviewed/tested commits, stamps, verdict and remaining
  > limitations. Do not integrate, push, run the full suite or touch production data.

- 2026-10-30 (owner, chat; recorded in T-016/T-017): disclose-and-caveat precedent — T-017 D-d option (a), disclose
  only, keep the estimator and the strict pin as evidence, defect stays OPEN.
- 2026-10-28 (owner, chat; recorded in T-013/T-014): "Do not change mathematics merely to pass tests; distinguish
  published methods from custom variants."
- 2026-10-28 (T-014 lead, recorded in the proposal): selection is a Medium **reporting** finding; the elastic net is a
  Low **labelling** finding; no computation of a coefficient, interval or metric is wrong.

## Items
| ID | Severity | Repair | Acceptance |
| --- | --- | --- | --- |
| D1 | Medium (reporting) | Additive `summary["headline_selection"]` naming the rule (highest **test-window** IC among N requested candidate models; the baseline likewise; the interval is the winner's; not adjusted for selection) + the same statement in the module docstring and one `SPEC.limitations` item. No value changes. | `test_DE1_…` fails before, passes after; the T-014 pin's **non-disclosure line only** is replaced |
| D2 | Medium (evidence scope, disclosure) | Additive `summary["beats_baseline_ic_ci_note"]` and docstring/limitations text: the flag is a one-sided 95 % percentile block-bootstrap lower bound on the **selected** difference; the interval is anti-conservative under overlapping targets **and** selection, with the measured null rates and their exact provenance; the dominant excess is not selection; it is **not a test of superiority**; calibration covers only `baseline_previous`, h=20, n_boot=200 (block coverage 0.72 vs nominal 0.95, IID 0.33), not the default h=5/1000, no fitted-model IC interval and no error-differential interval. Keep the calibration issue OPEN. | `test_DE2_…` fails before, passes after |
| D3 | Low (labelling) | Say "naive elastic net (Zou & Hastie 2005 eq. (3); scikit-learn parametrisation; the paper's corrected estimate is (1 + λ₂) × these standardised coefficients)" in the module docstring, `SPEC` text, `fit_model` note and the `l1_ratio` help. Keep the model id `elastic_net`. | `test_EN1_…` fails before, passes after; the T-014 EN **text block only** is replaced |
| D4 | Low (naming) | Name the **stationary** bootstrap and Politis–Romano 1994 in the docstring; keep `summary["bootstrap"]` unchanged. | `test_BS1_…` fails before, passes after |
| D5 | Low (help text) | `l1_ratio` help states the ridge equivalence only at α_ridge = n·α. | `test_LR1_…` fails before, passes after |
| N1 | (invariance) | Confirm every numeric output is unchanged on a fixed fixture captured from the unmodified base engine. | `test_NUM1_…` fails if any pinned number moves |

D6 ("withhold the flag") is **not** authorised and is not implemented.

## Test pins that must move (documented, not loosened)
Every numeric assertion below stays byte-identical; each move is recorded in the Log and checked by the reviewer.

1. `tests/unit/test_quant_regression_independent.py::test_U6_selection_pin_headline_best_figures_are_chosen_on_the_test_window_they_are_scored_on`
   — **only** the final line `assert "selected" not in R.__doc__.lower() and "winner" not in " ".join(R.SPEC.limitations).lower()`
   moves. It becomes an assertion that the selection rule **is** disclosed in the summary, the docstring and the
   limitations. The argmax, `oos_ic == best_ic`, CI-equality, baseline and flag-definition assertions are unchanged.
2. `tests/unit/test_quant_regression_independent.py::test_U4_elastic_net_is_the_naive_form_and_the_papers_corrected_estimate_differs_by_exactly_one_plus_lambda2`
   — **only** the text block that asserts absence of "naive elastic" / "elastic net" / "zou" / "(1 + lambda" /
   "1 + lam" (module text) and "naive" / "rescal" (fit note) moves. It asserts the required label instead. The
   scaling, KKT, orthogonality and `(1 + λ₂)` numeric assertions are unchanged.
3. No other assertion is relaxed or removed. Do **not** touch `test_the_workbench_records_a_run_and_a_refusal`'s key
   list, the random-walk null test, or any estimator test.

## New regression tests (RED before the production edit)
In `tests/unit/test_quant_regression_disclosure.py`:
- `test_DE1_the_summary_states_the_headline_selection_rule_and_that_it_is_not_corrected`
- `test_DE2_the_beats_flag_carries_the_measured_false_positive_caveat_and_the_calibration_scope`
- `test_EN1_the_naive_elastic_net_and_the_one_plus_l2_correction_are_disclosed_in_every_user_visible_text`
- `test_BS1_the_docstring_names_the_stationary_bootstrap_of_politis_and_romano`
- `test_LR1_the_l1_ratio_help_states_the_ridge_alpha_scaling`
- `test_NUM1_fixed_fixture_numeric_outputs_match_the_base_engine`
- `test_VERSION1_the_engine_version_is_regression_study_2` (text/version only; no numeric change)

Each must fail on the unmodified engine for the intended reason (`KeyError` / missing phrase / version mismatch), not
for a test-writing error. The RED stamp is recorded before the production edit.

## Acceptance
- [x] Imported T-014 tests pass on the base before any test edit (stamp `935ca6`, 38 passed).
- [x] RED stamp: new tests fail before the production edit, only in the intended items (`e5eeb6`, 7 failed / 2 passed).
- [x] Smallest repair: `git diff` contains docstrings / `SPEC` text / help strings / `VERSION` / additive summary keys
      only. No numeric expression, no key rename, no value change.
- [x] The two documented pin moves are the only assertion changes; their numeric halves are byte-identical
      (`observations/t014_pin_diff.txt`).
- [x] Numerical outputs unchanged on the fixed fixture (`test_NUM1_…`, passes before and after).
- [x] Acceptance and caller selections pass through `verify.ps1` from this worktree (`8baf0a`, `dbb064`, `a7826e`,
      `2a06be`).
- [x] Every quoted figure has a saved artifact under `outputs\tasks\T-019\` or an exact attribution + procedure
      (T-014 `verification\VERIFIER_LOG.md` / `review_probes\sel_probe.py`; attributed as not re-measured).
- [x] Version `regression-study/2`; no stored record rewritten; no other test pins the version string.
- [x] A separate read-only review of the final code-changing commit; findings resolved or recorded; the writer does
      not mark the task DONE. Three independent review passes: `75b82dc1` (APPROVE WITH FINDINGS), `3dcafc7`
      (APPROVE WITH FINDINGS, one LOW), `cf002b2` (APPROVE, no findings). Status left at REVIEW for the owner.

## Acceptance commands (exact; run from the task worktree root)
```
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-019 -CommandLine "python -m pytest tests/unit/test_quant_regression_independent.py -rxX"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-019 -CommandLine "python -m pytest tests/unit/test_quant_regression_disclosure.py -rxX"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-019 -CommandLine "python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py -rxX"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-019 -CommandLine "python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py tests/unit/test_api_quant.py -rxX"
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-019 -CommandLine "python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py"
```
(1) provenance on the base; (2) RED then GREEN of the disclosure file; (3) acceptance without the caller; (4)
acceptance with the caller; (5) caller/workbench selection. Post-integration (owner only): detached check worktree
with `-ExpectBranch DETACHED` and the same selections. No full-suite run is required by this task; say so if skipped.

## Review requirements
- A separate read-only reviewer, not the writer, reviews the final code-changing commit.
- Checks: spec → test → result; no numeric expression in the diff; only the two documented pins moved and their
  numeric halves byte-identical; the imported T-014 tests otherwise pass unchanged; quoted figures reproduced or
  correctly attributed; the text does not overclaim (must say "not corrected"/"not adjusted for selection", "not a
  test of superiority", "mitigation, not a cure", and must not blame selection alone for the interval error).
- The review is of software and reporting, not investment validation. The engine stays `investment_validated = NO`
  and `production_data_eligible = NO`.

## Versioning
`regression-study/1` → `regression-study/2`: additive summary keys and user-visible text change; no estimator, no
fitted value, no interval and no metric changes.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-019\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31T14:44:51Z | **PASS — 20 passed, 1 warning (Starlette testclient/httpx deprecation, as before); caller, post-integration** | HEAD `d68bdbf` (integrated), detached, 0 changed paths; `egxlab` from `T-019-check\src` | `python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py`, from `T-019-check` | `20261031T144451436Z_d4089a_d68bdbf4` |
| 2026-10-31T14:43:27Z | **PASS — 72 passed, 1 warning (same); acceptance with caller, post-integration** | HEAD `d68bdbf` (integrated), detached, 0 changed paths; `egxlab` from `T-019-check\src` | the four-file selection `-rxX`, from `T-019-check` | `20261031T144327925Z_da7089_d68bdbf4` |
| 2026-10-31T14:42:29Z | **PASS — 66 passed; acceptance, post-integration** | HEAD `d68bdbf` (integrated), detached, 0 changed paths; `egxlab` from `T-019-check\src` | independent + unit + disclosure `-rxX`, from `T-019-check` | `20261031T144229184Z_0a7d4d_d68bdbf4` |
| 2026-10-31T14:42:17Z | **PASS — 9 passed; disclosure, post-integration** | HEAD `d68bdbf` (integrated), detached, 0 changed paths; `egxlab` from `T-019-check\src` | disclosure `-rxX`, from `T-019-check` | `20261031T144217947Z_79f6d6_d68bdbf4` |
| 2026-10-31T14:41:32Z | **PASS — 38 passed; imported T-014 tests, post-integration** | HEAD `d68bdbf` (integrated), detached, 0 changed paths; `egxlab` from `T-019-check\src` | independent `-rxX`, from `T-019-check` | `20261031T144132637Z_f4b4ec_d68bdbf4` |
| 2026-10-31T14:22:24Z | PASS — 66 passed (review 3) | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T142224014Z_e3ac28_cf002b22` |
| 2026-10-31T14:22:03Z | PASS — 9 passed (review 3) | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T142203954Z_2e4f55_cf002b22` |
| 2026-10-31T14:19:35Z | PASS — 20 passed, 1 warning | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py` | `20261031T141935461Z_aaad63_cf002b22` |
| 2026-10-31T14:18:34Z | PASS — 72 passed, 1 warning | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py tests/unit/test_api_quant.py -rxX` | `20261031T141834164Z_17201b_cf002b22` |
| 2026-10-31T14:17:36Z | PASS — 66 passed | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T141736943Z_5ad989_cf002b22` |
| 2026-10-31T14:17:19Z | PASS — 9 passed | `cf002b2`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T141719492Z_274f3e_cf002b22` |
| 2026-10-31T14:16:51Z | PASS — 9 passed (pre-commit gate for `cf002b2`) | `3dcafc7` + edit, uncommitted | disclosure `-rxX` | `20261031T141651238Z_59b4b6_3dcafc72` |
| 2026-10-31T14:14:01Z | PASS — 66 passed (review 2) | `3dcafc7`; only this task file untracked | independent + unit + disclosure `-rxX` | `20261031T141401303Z_877d6e_3dcafc72` |
| 2026-10-31T14:13:40Z | PASS — 9 passed (review 2) | `3dcafc7`; only this task file untracked | disclosure `-rxX` | `20261031T141340329Z_cd1201_3dcafc72` |
| 2026-10-31T14:09:26Z | PASS — 20 passed, 1 warning | `3dcafc7`; only this task file untracked | `python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py` | `20261031T140926571Z_b690df_3dcafc72` |
| 2026-10-31T14:08:14Z | PASS — 72 passed, 1 warning | `3dcafc7`; only this task file untracked | the four-file selection `-rxX` | `20261031T140814356Z_149364_3dcafc72` |
| 2026-10-31T14:07:06Z | PASS — 66 passed | `3dcafc7`; only this task file untracked | independent + unit + disclosure `-rxX` | `20261031T140706521Z_9c6587_3dcafc72` |
| 2026-10-31T14:06:43Z | PASS — 9 passed | `3dcafc7`; only this task file untracked | disclosure `-rxX` | `20261031T140643609Z_7f91b8_3dcafc72` |
| 2026-10-31T14:06:09Z | PASS — 9 passed (pre-commit gate for `3dcafc7`) | `75b82dc1` + edit, uncommitted | disclosure `-rxX` | `20261031T140609434Z_a6a9e8_75b82dc1` |
| 2026-10-31T14:00:47Z | PASS — 20 passed, 1 warning (review 1) | `75b82dc1`; only this task file untracked | `python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py` | `20261031T140047516Z_bc6b12_75b82dc1` |
| 2026-10-31T13:59:06Z | PASS — 66 passed (review 1) | `75b82dc1`; only this task file untracked | independent + unit + disclosure `-rxX` | `20261031T135906703Z_a2a611_75b82dc1` |
| 2026-10-31T13:51:01Z | PASS — 20 passed, 1 warning | `75b82dc1`; only this task file untracked (code tree clean) | `python -m pytest tests/unit/test_api_quant.py tests/unit/test_quant_core.py` | `20261031T135101057Z_2a06be_75b82dc1` |
| 2026-10-31T13:49:52Z | PASS — 72 passed, 1 warning | `75b82dc1`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py tests/unit/test_api_quant.py -rxX` | `20261031T134952180Z_a7826e_75b82dc1` |
| 2026-10-31T13:48:56Z | PASS — 66 passed | `75b82dc1`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T134856352Z_dbb064_75b82dc1` |
| 2026-10-31T13:48:35Z | PASS — 9 passed | `75b82dc1`; only this task file untracked | `python -m pytest tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T134835525Z_8baf0a_75b82dc1` |
| 2026-10-31T13:46:11Z | PASS — 38 passed | base `7e3ac45` + engine edit + flipped pins, uncommitted | `python -m pytest tests/unit/test_quant_regression_independent.py -q` | `20261031T134611879Z_63a3ce_7e3ac45b` |
| 2026-10-31T13:44:08Z | PASS — 9 passed | base `7e3ac45` + engine edit, uncommitted | `python -m pytest tests/unit/test_quant_regression_disclosure.py -q` | `20261031T134408474Z_5cf92c_7e3ac45b` |
| 2026-10-31T13:38:25Z | FAIL — RED, 7 failed / 2 passed (intended) | base `7e3ac45` + new disclosure tests; engine untouched | `python -m pytest tests/unit/test_quant_regression_disclosure.py -rxX` | `20261031T133825936Z_e5eeb6_7e3ac45b` |
| 2026-10-31T13:36:25Z | PASS — fixture captured (84511 bytes) | base `7e3ac45`, engine untouched | `python …\observations\capture_t019_fixture.py` | `20261031T133625377Z_26f40c_7e3ac45b` |
| 2026-10-31T13:35:49Z | FAIL — capture-script error (`EngineResult` has no attribute `notes`); says nothing about the engine | base `7e3ac45` | same capture script | `20261031T133549344Z_507013_7e3ac45b` |
| 2026-10-31T13:34:27Z | PASS — 38 passed | base `7e3ac45` + imported T-014 test; engine untouched | `python -m pytest tests/unit/test_quant_regression_independent.py -rxX` | `20261031T133427439Z_935ca6_7e3ac45b` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-31 15:36 Cairo | Fixture captured through `verify.ps1` from the unmodified base: all 7 models, seed 11, `n_boot=200`, `h=5`, 231 train / 158 test rows; `best_model=ols`, `beat_baseline_ic_ci=False`. | writer | `outputs/tasks/T-019/observations/fixture_base.json`; stamp `26f40c` |
| 2026-10-31 15:38 Cairo | RED is exactly the intended set: `VERSION1`, `DE1`, `DE1b`, `DE2`, `EN1`, `BS1`, `LR1` fail (version, missing keys, missing phrases, old help text); `DE2b` (flag definition) and `NUM1` (numeric invariance vs the base fixture) pass before any engine edit. | writer | stamp `e5eeb6`, `junit.xml` |
| 2026-10-31 15:46 Cairo | Diff of the imported T-014 test file against pinned blob `fcc96a62…`: only the two documented pin text blocks and their docstrings changed; every numeric assertion is byte-identical. | writer | `outputs/tasks/T-019/observations/t014_pin_diff.txt` (reviewer to regenerate from the commit) |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `cf002b2` (final code-changing commit; delta from `3dcafc7`), with the full task history | Qoder Desktop, separate read-only AQR Validator subagent (runtime reported model `qfmodel`); writer did not review | No new findings; APPROVE. Confirmed the LOW fix separates the U7a 0.72 figure from the recorded probes, one file / 10+ / 8− text-only, no numeric or key change. | Accepted as the final reviewed commit. |
| `3dcafc7` (delta from `75b82dc1`) | Qoder Desktop, separate read-only AQR Validator subagent (runtime reported model `qfmodel`) | M1 (medium, h=1 attribution) and L1/L2/N1 resolved; one LOW residual: the 0.72/0.33 figure still grouped under "review probes" in the docstring/SPEC limitations. | LOW fixed in `cf002b2`; M1/L1/L2/N1 fixed in `3dcafc7`. |
| `75b82dc1` (first code-changing commit, parent `7e3ac45`) | Qoder Desktop, separate read-only AQR Validator subagent (runtime reported model `qfmodel`) | APPROVE WITH FINDINGS. Scope, pin moves, labels and numeric invariance passed; adversarial in-memory mutations killed the pins. M1 (medium): h=1 figures attributed to `sel_probe.py` but measured by the `REVIEW_1.md` addendum (300 reps, n_boot=500). L1: 0.72/0.33 credited as "review probes" but from U7a. L2: "drive most of the excess" vs "largest single contributor at h=5". N1: `lambda_2` undefined in user text. N2/N3 notes: NUM1 compares pinned keys only; figures reproduce T-014. | All fixed in later text-only commits; no blocking finding. The calibration question itself remains OPEN by design. |

## Log (newest first)
- 2026-10-31 16:46 Cairo integration (owner-authorised in chat, local only, no push; integrator Claude Code /
  claude-opus-5-5): verified first that the main checkout was clean (`git status --porcelain` empty) at `7e3ac45`, this
  task's base and an ancestor of `task/T-019`; that the T-019 worktree was clean at `d68bdbf` (only ignored
  `.pytest_cache/`); that the Review table approves `cf002b2` with no findings (the review is recorded only here, no
  separate review artifact under `outputs\tasks\T-019\`); that `cf002b2` is the last code-changing commit and its six
  stamps (`274f3e`, `5ad989`, `17201b`, `aaad63`, `2e4f55`, `e3ac28`) are PASS with HEAD `cf002b2` before and after,
  no state differences, imports from `T-019\src`, and exactly one changed path in every run: this task file untracked
  (`??`, SHA-256 `7084192d…`), not a clean tree; and that `d68bdbf`, the only successor, adds only this task file (the
  listed bookkeeping path; committed SHA-256 `68121c5c…`, the later Log/Checks edits). The `7e3ac45..cf002b2` engine
  diff was read: docstring, `SPEC`/help text, `VERSION` and the two additive summary keys only. Integrated as a
  fast-forward `7e3ac45 -> d68bdbf`, with no merge commit, conflict or resolution. Post-integration selections 1–5
  through `verify.ps1 -ExpectBranch DETACHED` (test-home) in `C:\Users\mofah\Desktop\AQR-EGX-wt\T-019-check`: 38, 9,
  66, 72 (1 warning) and 20 (1 warning) passed (stamps `f4b4ec`, `79f6d6`, `0a7d4d`, `da7089`, `d4089a`); counts from
  junit.xml; every stamp 0 changed paths, `egxlab_file` and `pythonpath_used` inside `T-019-check\src`, no protected-path
  warnings, no evidence violations. No full suite (no material issue: the integrated code equals the reviewed
  `cf002b2`), no production-data run, no installation, no push. The `T-019` and `T-019-check` worktrees are retained.
- 2026-10-31 16:23 Cairo writer: third independent pass APPROVES `cf002b2` with no findings; acceptance commands 2–5
  pass on that HEAD (`274f3e`, `5ad989`, `17201b`, `aaad63`); status set to REVIEW. The calibration question stays
  OPEN. Not integrated, not pushed, full suite not run.
- 2026-10-31 16:16 Cairo writer: second review's single LOW finding fixed (separate the U7a coverage figure from the
  recorded probes) and committed as `cf002b2`; disclosure suite green before the commit (`59b4b6`).
- 2026-10-31 16:13 Cairo writer: second independent pass on `3dcafc7` APPROVE WITH FINDINGS (one LOW); the earlier
  M1/L1/L2/N1 findings were verified against `REVIEW_1.md` and `VERIFIER_LOG.md` and fixed in `3dcafc7` (text only).
- 2026-10-31 15:59 Cairo writer: first independent pass on `75b82dc1` APPROVE WITH FINDINGS (M1 medium, L1/L2 low,
  N1–N3 notes); reviewer independently ran the selections (`a2a611`, `bc6b12`) and an adversarial mutation check.
- 2026-10-31 15:48 Cairo writer: acceptance commands 2–5 pass on committed `75b82dc1` (stamps `8baf0a`, `dbb064`,
  `a7826e`, `2a06be`); the only untracked path during those runs was this task file. No full suite was run.
- 2026-10-31 15:45 Cairo writer: engine edits complete — `VERSION` `regression-study/2`; stationary-bootstrap naming;
  naive-elastic-net and `l1_ratio`/`alpha_ridge = n * alpha` paragraphs; headline-selection paragraph and docstring
  limitations (7)–(8); `SPEC.summary`, `SPEC.limitations`, `l1_ratio` help; elastic-net `fit_model` note; additive
  `summary["headline_selection"]` and `summary["beats_baseline_ic_ci_note"]`; one result-limitation line. Two pins
  flipped with documented rationale. Committed `75b82dc1`.
- 2026-10-31 15:35 Cairo writer: worktree `task/T-019` created from integration `7e3ac45` (clean, 97 ahead/unpushed,
  no other `task/T-019` branch or worktree); D-e (a) recorded above; implementation start.

## Next action
Owner: agree (or not) to remove the `T-019` and `T-019-check` worktrees with `git worktree remove` (the branch stays);
decide separately on any push (D5). Integrated locally as above; not pushed. Remaining limitations are the task's own: the calibration
question is OPEN (option (a) discloses, it does not fix), no selection adjustment or interval recalibration was done,
the default h=5 / n_boot=1000 configuration was never calibrated, and the figures quoted are T-014's recorded probes
(not reproduced here). The checks are software evidence only: the engine stays `investment_validated = NO` and
`production_data_eligible = NO`; no investment or production-data validation was done.
