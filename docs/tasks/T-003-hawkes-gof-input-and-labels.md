# T-003 — Hawkes residual-GOF repair: input order and labelling (T-002 findings F-1 to F-4)

Status: PROPOSED (opened 2026-10-27 23:40 Cairo at the owner's request; not started, no worktree yet)
Writer: none
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-003   Branch: task/T-003   Base: to be set when the worktree is created. It must contain T-002's commits (at least `e6fbf61`), so it is either the integration commit after T-002 is merged or `task/T-002`'s tip. Record the full SHA here.
Resources: test-home
Frontend checks: not needed (no frontend change; the labels reach the UI only as data)

## Goal
Repair the four Low findings that T-002's independent verification recorded in `src/egxlab/quant/hawkes.py` (blob
`88aa3d9e`, SHA-256 `bc06ffd8…a82a9`). Do not change the verified behaviour: the default descriptive output, the
calibration procedure and p-value formula, the withholding threshold `max(10, ceil(0.5 n_mc))`, and the refusal of
negative or non-finite times.

## Findings to repair (from T-002, `docs/tasks/T-002-hawkes-residual-gof.md` Review; detail in
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-002\DELIVERY.md`)
- **F-1 (Low, engine): order is not checked.** `fit` sorts its input (L251). `compensator`, `transformed_residuals`,
  `residual_ks` and `calibrate_residual_ks` do not (L157-188, L214).
  - Reproduction: a valid 142-event stream, shuffled; `H.fit` on it, then `H.calibrate_residual_ks(shuffled, 150.0, f,
    n_mc=10, seed=1, n_starts=2)`. The result is kind `parametric_bootstrap_calibrated`, p = 1/11 and statistic 0.556,
    against 0.078 for the sorted stream; the residuals contain −inf.
  - Evidence: `outputs\tasks\T-002\verification\probe_misc.py`, stamp `runs\20261027T194431038Z_bd9360_c2a4087f`.
  - `run` is not affected, because both of its sources produce sorted events.
  - Required: the public functions refuse (`MethodRefused`) a stream that is not strictly increasing, non-finite or
    negative, using the same domain rule as `fit`. Refusing, not silently sorting, is the proposed rule, because a
    caller passing unsorted times has a bug. The owner may choose otherwise; record the choice under Owner decisions.
- **F-2 (Low, labelling): small `resid_n_mc` is always withheld, with a false reason.** For `resid_n_mc` 1-9 the
  p-value is always withheld, because of the floor of 10 valid draws, even when every draw is valid. The reason then
  reads "only k of k draws produced a refittable stationary process…" (L231-239). The ParamSpec range `[0, 500]`
  (L89) allows 1-9.
  - Required: (a) the reason says which condition withheld the p-value: the minimum of 10 valid draws, or the
    50 per cent usable fraction; (b) `run` refuses `resid_n_mc` 1-9 with `MethodRefused` and a clear message.
  - `ParamSpec` has one `[min, max]` range (workbench L71), so "0 or at least 10" cannot be expressed as a minimum
    without forbidding 0. Do not change `ParamSpec` for this.
- **F-3 (Low, docstring): the denominator is misdescribed.** The `calibrate_residual_ks` docstring (L210-212) says
  unusable draws are "not silently dropped from the denominator". The code drops them (`1 + valid`, L241) and reports
  them in `resid_draws_too_short` and `resid_draws_non_stationary`.
  - Required: correct the text to match the code. The behaviour is correct and stays.
- **F-4 (Low, labelling): the plug-in caveat is missing from the payload.** The kind `parametric_bootstrap_calibrated`
  is reported with an empty `why` (L242). The caveat that the null uses the fitted parameters (a plug-in
  approximation under the one-kernel model) appears only in the docstring (L206-208).
  - Required: a non-empty `why`/`ks_pvalue_note` for the calibrated kind, stating the plug-in null and the model class.
  - Optionally add a limitation line in the same sense. Do not rename any kind.

## Scope
Editable:
- `src/egxlab/quant/hawkes.py`.
- `tests/unit/test_quant_hawkes.py`: new regression tests, plus the single wording assertion at L291 if F-2 changes
  the reason text.
- `tests/unit/test_quant_hawkes_independent.py`, only where a repair changes behaviour that it pins:
  - L268 asserts `why == ""` for the calibrated kind, so F-4 breaks it;
  - the small-`n_mc` tests (around L299-305) remain valid for direct calls; check them.
  
  Each such edit is listed in the Log with the reason. The reviewer confirms that no check is weakened.
- This file.

Read only: every other engine, `workbench.py`, `tails.py`, T-002's evidence folder.

Out of scope:
- the limitations recorded in T-002: power, a single parameter point, `n_starts`, seed coupling in `run`, the
  integer-lattice panel times, non-converged refits;
- any other Hawkes or engine change;
- the full repository suite run;
- the `epo` review.

## Acceptance
- [ ] F-1: unsorted, duplicate, negative and non-finite streams are refused by `residual_ks` and
      `calibrate_residual_ks`, and by `compensator`/`transformed_residuals` if they stay public. T-002's reproduction
      becomes a refusal. Proved by a new regression test that fails on `bc06ffd8` and passes after the fix.
- [ ] F-2: the reason text names the binding condition. `run_experiment` with `resid_n_mc` in 1-9 gives REFUSED (not
      FAILED, not SUCCEEDED). `resid_n_mc = 0` and `>= 10` behave exactly as before. Proved by a regression test.
- [ ] F-3: the docstring matches L241 (observation, with the diff).
- [ ] F-4: the calibrated kind carries a non-empty note naming the plug-in null; the persisted record shows it after
      a reload. Proved by a regression test.
- [ ] Unchanged behaviour: `tests/unit/test_quant_hawkes_independent.py`, minus only the edits listed in the Log,
      passes. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-003 -CommandLine "python -m pytest tests/unit/test_quant_hawkes_independent.py"`
- [ ] Regression selection passes. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-003 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py tests/unit/test_quant_hawkes_independent.py tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_study.py tests/unit/test_quant_verification.py"`
- [ ] A separate read-only review of the final code-changing commit, by a client or model other than its author, is
      recorded under Review.

## Owner decisions
- 2026-10-27 23:40 Cairo: "Open a Hawkes-only engine repair task for F-1 to F-4 (task file only, not started)." —
  Claude Code session that ran T-002.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-10-27 23:40 Cairo, Claude Code (Opus 5.5): opened as PROPOSED from T-002's findings. Committed on `task/T-002`
  so that it is integrated with T-002. No worktree, no writer.

## Next action
Owner: assign a writer (client and model), then create the worktree
`git worktree add C:\Users\mofah\Desktop\AQR-EGX-wt\T-003 -b task/T-003 <base>`, with `<base>` as described in the
header, and record the base SHA. The writer then reproduces F-1 and F-2 with failing tests first.
