# T-003 — Hawkes residual-GOF repair: input order and labelling (T-002 findings F-1 to F-4)

Status: IN_PROGRESS (started 2026-10-27 23:41 Cairo)
Writer: Claude Code / Opus 5.5 lead (this file only), since 2026-10-27 23:41 Cairo. Code and tests: a Sonnet implementer subagent (`egx-implementer`). Lead and implementer never write at the same time. Reviewer: a separate Sonnet subagent (`egx-code-reviewer`), read only, author of nothing it reviews.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-003   Branch: task/T-003   Base: `78918b6207637a7004fa765d28b78c24025dea88` (`task/T-002` tip; T-002 is not integrated)
Base check (2026-10-27): S `c2a4087f` is an ancestor of both the base and the main checkout's `ab3ec569`. The base is not in main. The base adds only the T-002 independent tests and the T-002/T-003 task files to S. No `task/T-003` branch or worktree existed before. T-002 and the main checkout were both clean. Blobs at the base:
- `hawkes.py` `88aa3d9e`;
- `test_quant_hawkes.py` `d74153eb`;
- `test_quant_hawkes_independent.py` `7cc00599` (working file SHA-256 `e4056589…` in T-002 with LF, CRLF here).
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
- 2026-10-27 23:41 Cairo (same session): "Proceed with T-003: repair the four Hawkes findings, test the changes and
  obtain independent review." Decisions:
  - "F-1: reject unsorted event times explicitly. Do not silently sort them."
  - "F-2: enforce resid_n_mc = 0 or ≥10 and give the correct withholding/refusal reason for the condition encountered."
  - "F-3: correct the docstring to describe the actual algorithm."
  - "F-4: disclose that the calibration null uses fitted parameters. The reviewer must determine whether that
    disclosure accurately bounds the statistical claim; wording alone must not conceal a mathematical defect."
  - "Any necessary change to independent tests must be explained and separately reviewed; do not weaken their numerical
    expectations."
  - "integrate locally only when permitted by the recorded approval rules … Do not push."

## Implementation decisions (lead, 2026-10-27; routine, within the owner's decisions)
- D-a, F-1: a single validator applies to `fit`, `compensator`, `transformed_residuals`, `residual_ks` and
  `calibrate_residual_ks`. It checks, in this order: finite; no time below 0; strictly increasing (an unsorted or
  duplicate stream is refused with a message that says so); the last event before the horizon. `fit` stops sorting.
  This is the owner's "do not silently sort". The existing refusal messages are kept for the conditions they already
  name.
- D-b, F-2: `run` refuses `resid_n_mc` in 1-9 (`MethodRefused`, so REFUSED). `ParamSpec` stays `[0, 500]`, because one
  range cannot say "0 or at least 10". A direct `calibrate_residual_ks` call with `n_mc < 10` stays a withholding
  rather than an exception, so the T-002 bookkeeping tests that call it directly remain meaningful. The reason then
  names the binding condition, and a new field `resid_withheld_condition` (`"min_draws_requested"`,
  `"min_valid_draws"` or `"valid_fraction"`) says which one. Kinds keep their names.
- D-c, F-4: the calibrated kind gets a non-empty `why`. It states that the null is the fitted exponential-kernel
  Hawkes (a plug-in, approximately valid for large samples, not exact). It states that it accounts for estimating
  mu, alpha and beta but not for the choice of model class. It also states the conditioning on usable draws. The run
  limitations carry the same caveat.
- Independent tests, expected edits: L268 (`why == ""`) changes to a positive assertion on the disclosure. Every other
  numerical expectation stays. Any further edit is logged with its reason and reviewed separately.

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
- 2026-10-27 23:41 Cairo, Claude Code (Opus 5.5 lead): started. Created the worktree at `78918b6` after the base check
  in the header; recorded the owner decisions and the implementation decisions D-a to D-c.
- 2026-10-27 23:40 Cairo, Claude Code (Opus 5.5): opened as PROPOSED from T-002's findings. Committed on `task/T-002`
  so that it is integrated with T-002. No worktree, no writer.

## Next action
Owner: assign a writer (client and model), then create the worktree
`git worktree add C:\Users\mofah\Desktop\AQR-EGX-wt\T-003 -b task/T-003 <base>`, with `<base>` as described in the
header, and record the base SHA. The writer then reproduces F-1 and F-2 with failing tests first.
