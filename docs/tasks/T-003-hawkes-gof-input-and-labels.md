# T-003 — Hawkes residual-GOF repair: input order and labelling (T-002 findings F-1 to F-4)

Status: DONE: repaired, independently reviewed (no blocking, high or medium findings; review recorded below), integrated locally into `claude/egx-quant-lab-build-xrej1s` at `e5e6d68` (2026-10-28), post-integration check PASS. Not pushed. Assessment: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-003\ASSESSMENT.md`.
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
- [x] F-1: unsorted, duplicate, negative and non-finite streams are refused by `residual_ks` and
      `calibrate_residual_ks`, and by `compensator`/`transformed_residuals` if they stay public. T-002's reproduction
      becomes a refusal. Proved by a new regression test that fails on `bc06ffd8` and passes after the fix.
- [x] F-2: the reason text names the binding condition. `run_experiment` with `resid_n_mc` in 1-9 gives REFUSED (not
      FAILED, not SUCCEEDED). `resid_n_mc = 0` and `>= 10` behave exactly as before. Proved by a regression test.
- [x] F-3: the docstring matches L241 (observation, with the diff).
- [x] F-4: the calibrated kind carries a non-empty note naming the plug-in null; the persisted record shows it after
      a reload. Proved by a regression test.
- [x] Unchanged behaviour: `tests/unit/test_quant_hawkes_independent.py`, minus only the edits listed in the Log,
      passes. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-003 -CommandLine "python -m pytest tests/unit/test_quant_hawkes_independent.py"`
- [x] Regression selection passes. Proved by:
      `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-003 -CommandLine "python -m pytest tests/unit/test_quant_hawkes.py tests/unit/test_quant_hawkes_independent.py tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_study.py tests/unit/test_quant_verification.py"`
- [x] A separate read-only review of the final code-changing commit, by a client or model other than its author, is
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
- 2026-10-28 00:47 Cairo (same session): "I name Claude Code (this session) as integrator for T-002 and T-003. Integrate
  task/T-003 locally into claude/egx-quant-lab-build-xrej1s, run the post-integration check in a detached worktree, do
  not push."
  Procedure:
  1. Merge the main branch (`ab3ec569`) into `task/T-003`; the only extra path is T-001's own task file.
  2. Fast-forward `claude/egx-quant-lab-build-xrej1s` to that merge.
  3. Run the six-file selection in `AQR-EGX-wt\T-003-check`, detached at the integrated commit, with `-ExpectBranch DETACHED`.
  
  No push. No worktree is removed without the owner's agreement.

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
| 2026-10-27 21:53 | **PASS, 199 passed, 1 warning; post-integration** | integrated commit `e5e6d68` in the detached `AQR-EGX-wt\T-003-check`, 0 changed paths; egxlab from that worktree | `-ExpectBranch DETACHED -CommandLine "python -m pytest` + the six-file selection `"` | `runs\20261027T215306808Z_2af944_e5e6d681\stamp.json` |
| 2026-10-27 | **PASS, 199 passed, 1 warning**, final; clean tree | HEAD `29f8764` (reviewed commit), 0 changed paths; egxlab from T-003 | six-file selection (both Hawkes files, test_quant_core, test_api_quant, test_quant_study, test_quant_verification) | `runs\20261027T213324659Z_e610ac_29f87645\stamp.json` |
| 2026-10-27 21:22 | PASS, 199 passed, 1 warning | e1abd7e + dirty = 29f8764 content | six-file selection | `runs\20261027T212208796Z_1e92cc_e1abd7e6\stamp.json` |
| 2026-10-27 21:16 | PASS, 40 passed | same | `python -m pytest tests/unit/test_quant_hawkes_independent.py` | `runs\20261027T211621991Z_75bba0_e1abd7e6\stamp.json` |
| 2026-10-27 21:15 | PASS, 77 passed | same | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T211542629Z_c89130_e1abd7e6\stamp.json` |
| 2026-10-27 21:15 | PASS, 48 passed (twice) | same | `... test_quant_hawkes.py -k t003` | `runs\20261027T211501285Z_4f955b_e1abd7e6`, `…211523000Z_771476_e1abd7e6` |
| 2026-10-27 21:14 | FAIL, 1 failed, 47 passed | review-correction draft | `-k t003` | `runs\20261027T211429312Z_9f1107_e1abd7e6`: test bug (missing `intensity_points` in a test helper); fixed in the test |
| 2026-10-27 21:13 | FAIL, 2 failed, 46 passed | review-correction draft | `-k t003` | `runs\20261027T211346122Z_dad39d_e1abd7e6`: test bugs (exact float equality on an order-dependent sum; the same missing param); fixed in the tests, no source change |
| 2026-10-27 20:59 | PASS, 193 passed, 1 warning | 8fca806 + dirty = e1abd7e content | six-file selection | `runs\20261027T205916303Z_4537d8_8fca806c\stamp.json` |
| 2026-10-27 20:58 | PASS, 71 passed | same | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T205838062Z_2b4d3a_8fca806c\stamp.json` |
| 2026-10-27 20:53 | PASS, 40 passed | same | `python -m pytest tests/unit/test_quant_hawkes_independent.py` | `runs\20261027T205330602Z_a8fcbd_8fca806c\stamp.json` |
| 2026-10-27 20:48 | FAIL, 2 failed, 38 passed | first draft (note said "FITTED") | `python -m pytest tests/unit/test_quant_hawkes_independent.py` | `runs\20261027T204818030Z_af9474_8fca806c`: the source note was corrected; the test was not loosened |
| 2026-10-27 20:47 | PASS, 71 passed | first draft | `python -m pytest tests/unit/test_quant_hawkes.py` | `runs\20261027T204726589Z_e194d8_8fca806c\stamp.json` |
| 2026-10-27 20:45 | **RED as intended: FAIL, 39 failed, 3 passed** | 8fca806 engine (`88aa3d9e`) + new regression tests | `python -m pytest tests/unit/test_quant_hawkes.py -k t003` | `runs\20261027T204539670Z_ff6afe_8fca806c\stamp.json`: 31 DID NOT RAISE, 4 KeyError, 3 FAILED instead of REFUSED, 1 empty note; the 3 passes are controls |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| e1abd7e (hawkes `91a1d660`) | Claude Code / separate Sonnet reviewer subagent (`egx-code-reviewer`), read only; `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-003\REVIEW_1.md` | No blocking or high findings; no mathematical defect. F-4: the mechanism is accurate but "approximately valid in large samples" is OVERSTATED: no theorem for Hawkes time-rescaled residuals, and T-002 measured one point only. GAP-1: public `loglik`/`intensity` unvalidated (Low). GAP-2: horizon/shape unvalidated; empty observed stream into calibrate (Low). Withheld message omits `required` when both bounds fail (Low). DESCRIPTIVE_ONLY lacks `resid_withheld_condition` (Low). Sorted-stream test accepts either kind (Low). Keep RESID_GOF_VERSION `/1` (lead decides). Notes: two wrong statements (line endings, "nothing committed"). | All accepted and fixed in 29f8764, except: `intensity` left unvalidated (its sum over `t_j < t` is order-independent; documented and tested); RESID_GOF_VERSION stays `/1` (lead decision: the computation is unchanged and the payload additive; experiment ids already change via the source hash, workbench L319-321). |
| 29f8764 (hawkes `2656c082`, test_quant_hawkes `d8116c3d`) | same reviewer, targeted re-review; `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-003\REVIEW_2.md` | F-4 now accurately bounds the claim; no overclaim, no concealed defect. GAP-1/2 and the other corrections are correct and tested. T-002 behaviour unchanged. Low: public `loglik` now raises instead of returning −inf for horizon ≤ last event (intended, invalid input only); a non-numeric horizon raises TypeError rather than MethodRefused (no run path reaches it); optional wording "with limited power". Failed attempts explained. **No blocking/high findings.** | Accepted as recorded Low notes; not changed. |

## Log (newest first)
- 2026-10-28 Claude Code (Opus 5.5): the owner approved: "Yes, remove the T-002, T-003 and T-003-check worktrees with
  git worktree remove; keep the branches."
  - Before removal: all three were clean (T-003 held only generated `__pycache__`), and `task/T-002` and `task/T-003`
    are ancestors of main.
  - The worktrees are removed after this commit, without `--force`. The branches `task/T-002` and `task/T-003` stay.
- 2026-10-28 00:55 Cairo, Claude Code (Opus 5.5, integrator named by the owner): integrated.
  - Merged main `ab3ec569` into `task/T-003` (`e5e6d68`; the only path brought in was T-001's task file).
  - Fast-forwarded `claude/egx-quant-lab-build-xrej1s` from `ab3ec569` to `e5e6d68`. The main checkout was clean before
    and after. Changed paths vs `ab3ec569`: `hawkes.py`, `test_quant_hawkes.py`, `test_quant_hawkes_independent.py` and
    the T-002/T-003 task files.
  - Post-integration check PASS in the detached `AQR-EGX-wt\T-003-check` (Checks).
  - Not pushed. No worktree removed.
- 2026-10-28 Claude Code (Opus 5.5 lead): final assessment `ASSESSMENT.md`. Hawkes residual GOF technically accepted within the stated bounds. Not integrated: AGENTS.md requires the owner to integrate or name the integrator in this file, and no one is named. Not pushed.
- 2026-10-27 Claude Code: review corrections 29f8764 (implementer), targeted re-review clean.
- 2026-10-27 Claude Code: repair e1abd7e (Sonnet implementer; red then green); REVIEW_1.
- 2026-10-27 Claude Code: Haiku scout inventory of callers and test impact. Result: no src caller outside hawkes.py; `test_quant_hawkes.py:145` appends an out-of-order duplicate, and the independent C4 tests append bad values last, so the validator checks finite, negative and duplicate before order.
- 2026-10-27 23:41 Cairo, Claude Code (Opus 5.5 lead): started. Created the worktree at `78918b6` after the base check
  in the header; recorded the owner decisions and the implementation decisions D-a to D-c.
- 2026-10-27 23:40 Cairo, Claude Code (Opus 5.5): opened as PROPOSED from T-002's findings. Committed on `task/T-002`
  so that it is integrated with T-002. No worktree, no writer.

## Next action
None for T-003 (worktrees removed on the owner's approval; branches kept). Pushing needs the owner's approval for that push (D5). Not part of T-003,
and outstanding: the full repository suite run and the independent `epo` review.
