# T-038 — Repair of the Monte Carlo defects found in T-031 (`montecarlo-risk/1` → `/2`)

Status: DONE (montecarlo-risk/2; Opus `egx-reviewer` ACCEPT_WITH_CHANGES at dc73bb0, fixes and the R3 correction accepted by the Opus director at d17a65a)
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-038   Branch: task/T-038   Base: 0d2ee1a4645c1c9d7fc89e0d2f28cff447f4b7d8
Resources: test-home
Frontend checks: not needed (no frontend change; the summary already carries nulls and the panels render null as n/a)

## Goal
Repair DEFECT-1 (VaR/ES float boundary) and disclose DEFECT-2 (non-uniform row inclusion near gaps) and DEFECT-3
(`parametric_t` mean of exp(t) not an expectation) of T-031, plus disclose the stress conventions, so the four strict
xfails of `tests/unit/test_quant_montecarlo_independent.py` pass without editing any assertion.

## Director's repair decisions (T-038 brief)
1. DEFECT-1: make VaR/ES robust to the floating-point boundary; ties at the quantile belong to the tail; state the convention.
2. DEFECT-2: DISCLOSE in `SPEC.limitations` (no change of sampling scheme: a scheme change is a method change needing its own
   decision), using wording the xfail accepts, stating the consequence.
3. DEFECT-3: preferred report `None` for the mean under `parametric_t` with a note, keeping median and quantiles, after
   checking every caller; otherwise disclose via `SPEC.limitations`.
4. One `SPEC.limitations` sentence for the stress conventions.
5. `VERSION` `montecarlo-risk/1` → `montecarlo-risk/2`; update pins.

## Scope
Editable: `src/egxlab/quant/montecarlo.py`; in `tests/unit/test_quant_montecarlo_independent.py` ONLY the four strict-xfail
decorators (and the `montecarlo-risk/1` literal of the version pin at the registry test, director-ordered by decision 5; no
other assertion); `tests/unit/test_quant_montecarlo.py` (new regression tests, version pin); this file.
Read only: everything else.
Out of scope: any other src file, sampling-scheme change, other engines, push, real data, dependencies.

## Acceptance
All checks from this worktree root, form
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-038 -CommandLine "python -m pytest tests/unit/<file>.py -p no:randomly -rfEsxX"`
- [ ] Before any src change the independent file shows 4 xfailed (reproduction stamp).
- [ ] After the repair, with the four markers removed, `test_quant_montecarlo_independent.py` passes entirely.
- [ ] `test_quant_montecarlo.py` (with new regression tests), `test_api_quant.py`, `test_quant_study.py`,
      `test_quant_study_t006.py`, `test_default_suite_isolation.py` pass on a committed clean tree.

## Owner decisions
Verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md`, section Owner decisions:
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 04:41 | PASS | d17a65a (clean) | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX` (19 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T044104058Z_ac1ec5_d17a65af\stamp.json |
| 2026-11-03 04:40 | PASS | d17a65a (clean) | `python -m pytest tests/unit/test_quant_montecarlo.py -p no:randomly -rfEsxX` (14 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T044046408Z_e6ae4b_d17a65af\stamp.json |
| 2026-11-03 04:40 | PASS | d17a65a (clean) | `python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX` (62 passed, 0 xfailed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T044016188Z_0493b9_d17a65af\stamp.json |
| 2026-11-03 04:38 | PASS | 8e76b27 (clean) | `python -m pytest tests/unit/test_quant_study_t006.py -p no:randomly -rfEsxX` (11 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T043801055Z_0b65ae_8e76b271\stamp.json |
| 2026-11-03 04:37 | PASS | 8e76b27 (clean) | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX` (19 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T043707782Z_8bc98c_8e76b271\stamp.json |
| 2026-11-03 04:36 | PASS | 8e76b27 (clean) | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` (6 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T043647805Z_7a56d7_8e76b271\stamp.json |
| 2026-11-03 04:36 | PASS | 8e76b27 (clean) | `python -m pytest tests/unit/test_quant_montecarlo.py -p no:randomly -rfEsxX` (13 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T043631237Z_b5025f_8e76b271\stamp.json |
| 2026-11-03 04:35 | PASS | 8e76b27 (clean) | `python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX` (62 passed, 0 xfailed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T043558228Z_bb1b23_8e76b271\stamp.json |
| 2026-11-03 04:29 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` (22 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042944815Z_076b25_dc73bb03\stamp.json |
| 2026-11-03 04:29 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_quant_study_t006.py -p no:randomly -rfEsxX` (11 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042911231Z_8774b3_dc73bb03\stamp.json |
| 2026-11-03 04:28 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX` (19 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042832278Z_b38177_dc73bb03\stamp.json |
| 2026-11-03 04:28 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` (6 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042814864Z_bbff5e_dc73bb03\stamp.json |
| 2026-11-03 04:27 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_quant_montecarlo.py -p no:randomly -rfEsxX` (12 passed: 7 old + 5 new) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042756664Z_9a412d_dc73bb03\stamp.json |
| 2026-11-03 04:27 | PASS | dc73bb0 (clean) | `python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX` (62 passed, 0 xfailed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042731356Z_807ffe_dc73bb03\stamp.json |
| 2026-11-03 04:24 | PASS (reproduction before any src change) | 657498c (clean) | `python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX` (58 passed, 4 xfailed = DEFECT-1 x2, -2, -3) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-038\runs\20261103T042400538Z_4b92b5_657498c7\stamp.json |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| dc73bb0 (head 99eab4e) | Claude Code / Opus 5.5 | ACCEPT_WITH_CHANGES: R1 MEDIUM gap limitation states wrong condition/pattern; R2 LOW stress sentence says asset sleeve; R3 LOW relative ES tolerance widened by outliers, inf gives ES=-inf; R4 INFO callers safe. Record: outputs\tasks\T-038\review\REVIEW_1.md | All three fixed in 8e76b27: R1 reworded (first rows after every gap under-drawn, run end not over-drawn, keyword non-uniform kept); R2 reworded (whole portfolio, cash earning nothing); R3 tail counted in index space (pos=(n-1)(1-level) snapped within 1e-9, tail = floor(pos)+1 smallest), non-finite input REFUSED (ValueError) not excluded, because callers pass complete historical rows or simulated terminals so non-finite means overflow/bad input and dropping it would understate the tail; regression tests added (1e4 outlier, 1001-point tie, non-finite). Awaiting director check of changed lines. |
| 8e76b27 (changed lines `dc73bb0..8e76b27`) | Claude Code / Opus 5.5 (T-028 director; implementer Sonnet 5.5) | NEEDS_FIX: the index-space tail `sort(x)[:floor(pos)+1]` drops ties beyond the position, contradicting the stated "mean of all returns at or below it" (x = [-5,0,0,0], level 0.5: definition ES 1.25, code 2.5); ties are realistic for short-horizon historical resampling | Corrected in d17a65a |
| d17a65a (changed lines `8e76b27..d17a65a`) | Claude Code / Opus 5.5 (T-028 director) | **ACCEPT.** Tail = `x[x <= sort(x)[floor(pos)]]`: cut at an actual order statistic (scale-free; an outlier cannot widen it), every tie included, equal to `x <= q` absent float trouble. Hand-checked: [-4,-2,-2,-2,1,3,5,7,9,11] at 0.6 → pos 3.6, x_(3) = -2, q = -2 + 0.6·3 = -0.2 → VaR 0.2, ES mean(-4,-2,-2,-2) = 2.5, as tested; [-5,0,0,0] → ES 1.25. Stamps 62/14/19 PASS. | DONE; integrated by the director. |

## Log (newest first)
- 2026-11-03 Claude Code / Sonnet 5.5: director check of 8e76b27 corrected R3: the ES tail is now `x[x <= sort(x)[floor(pos)]]` (every tie with the k-th order statistic included; equals `x <= q` absent floating-point trouble because interpolation puts q in [x_(k), x_(k+1)] and q = x_(k+1) only if pos is an integer, then k = pos, or x_(k+1) = x_(k)). Counter-example [-5,0,0,0] level 0.5 now ES 1.25; hand-derived tied case added. Committed d17a65a, re-stamped PASS (62/14/19).
- 2026-11-03 Claude Code / Sonnet 5.5: review-1 fixes R1-R3 committed 8e76b27, re-stamped all PASS (62/13/6/19/11); status REVIEW.
- 2026-11-03 Claude Code / Sonnet 5.5: repair committed dc73bb0 (montecarlo-risk/2) and stamped; all PASS on a clean tree; status REVIEW.
  DEFECT-1: `var_es` tail = `x <= q + 1e-12*max|x|` (ties at the quantile included), convention in a code comment and in SPEC.limitations.
  DEFECT-2: disclosed in SPEC.limitations (non-uniform near gaps; run-start rows drawn less, run-end rows more when runs are shorter than the block length); scheme unchanged.
  DEFECT-3: option "report None" chosen: `terminal_return_mean` is None under parametric_t with `terminal_return_mean_note`, the `bands['mean']` column is omitted, median/quantiles kept, plus a SPEC.limitations sentence. Callers checked (grep of src, web/src, tests): the only readers of `terminal_return_mean` are montecarlo.py and the independent tests (parametric_normal only); `wealth_bands` has no src reader besides the generic artifact viewer; `api/quant_view.py` and `workbench` compare pass summary values through and already handle None (hist_1session_var may be None); `web/src/terminal/panels/quant.tsx` renders null as n/a; study does not read these keys (`comparable` is empty). No frontend change.
  Stress conventions sentence added. Version pin: the registry test's literal `montecarlo-risk/1` in the independent file was changed to `/2` (the only non-decorator edit there, forced by decision 5).
- 2026-11-03 Claude Code / Sonnet 5.5: task file written (pre-registration of the repair decisions).

## Next action
None in this task (integrated by the T-028 director; post-integration check recorded in T-028).
