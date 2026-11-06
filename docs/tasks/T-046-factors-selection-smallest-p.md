# T-046 — Select the strongest factor and horizon by smallest training p (S-1)

Status: DONE (integrated locally at ab9e3d3 on the owner's "Yes, merge it"; not pushed; S-1 closed for the noise-selection defect only, RR9)
2026-11-07: the independent final-repair review of `f962fe0` is now recorded in Review (ACCEPT_WITH_NOTES, no blocking findings); DONE/integrated status unchanged — an additional review record, not a new integration.
Writer: Claude Code / Opus 5.5 (director) for this pre-registration; then Claude Code / Sonnet 5.5 (implementer, sole
writer of this worktree) from the hand-over recorded in the Log
2026-11-07: Qoder Desktop is the temporary bookkeeping-only writer of this file, solely to record that review; no implementation
authorship. No active writer was found: status DONE, last recorded activity the 2026-11-06 merge, and the review's own ownership
check recorded no competing owner.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-046   Branch: task/T-046   Base: 2fa0cfc (integration head, T-045 DONE)
Resources: test-home
Frontend checks: not needed (no file under `web/` is touched; grep finds no reader of `strongest_*` or `selected_on_training` in
`web/src`, `docs/API.md` or `docs/READINESS.md`, and none in `src` outside `factors.py`)

## Goal
`run` chooses the "strongest" row as the largest `|train_ic_mean|`, tested or not. Longer horizons have noisier means, so noise
wins: T-045's review (stamp `078812`, development data here) measured h = 120 selected on 76.9 % of pure-noise runs at T = 400 with
no test, and 52.1 % at T = 600 with nu = 1 and a planted effect at shorter horizons. The chosen row also spends the one-shot
holdout. Replace the ranking so selection has no built-in preference for noisy rows. Nothing here is investment validation; no
EGX data is used.

## Why this rule (director's reasoning, before any test of the rule)
Under a true zero mean IC each test's p is about uniform whatever its horizon or nu, so ranking by p gives no row a built-in
advantage for being noisy. It is the number Holm already adjusts, so the selected row is the row with the smallest Holm p. Excluding
untested rows alone fails (nu = 1 rows still won 52.1 %). Ranking by |t| fails because t is not comparable across nu.
**Equal shares are not expected:** rows are correlated (the same factor at nearby horizons), so a correlated group wins less than its
row count suggests, and calibration is about 5.4 %, not exactly 5 %. The bounds below allow for that.
**What it changes in meaning:** "strongest" becomes most statistically significant, not largest effect. A small, steady effect can
beat a larger, noisier one. The mean stays reported beside it.

## Scope
Editable: `src/egxlab/quant/factors.py`; `tests/unit/test_quant_factors_independent.py`; `tests/unit/test_quant_factors_overlap.py`;
`tests/unit/test_quant_research_inference.py`; a new `tests/unit/test_quant_factors_selection.py`; this file.
Read only: everything else. Not touched: T-037 (another worker), `web/`, every other engine.
Out of scope: the EWC rule and cap, Holm itself, factor definitions, forward returns, the train/holdout split, B-2, B-3, real data,
installs, push, integration.

## Specification (director rulings, fixed before any test of the rule)
- R1 `best` is the row with the smallest `train_ic_p_hac` among rows with a training p (`ic.loc[tested, "train_ic_p_hac"].idxmin()`, the
  `tested` mask `run` already builds). Ties take the first row in table order. Nothing outside the training window enters selection.
- R2 If no row has a training p, nothing is selected: `best = None`, no row has `selected_on_training`, every `strongest_*` figure is
  null and `strongest_inference_note` states that no row has a training test. A row's mean alone can no longer be selected.
- R3 `strongest_inference_note` otherwise keeps its meaning: null with both tests, else the selected row's note. A selected row always
  has a training test, so only a holdout note can appear.
- R4 `VERSION = "factor-evaluation/6"`; every test pin moves. Reported p-values do not change; the selected row and every `strongest_*`
  figure can.
- R5 Text: module docstring, `SPEC.limitations`, `strongest_factor_selected_on` and `ic_inference_policy` state the rule, that "strongest"
  means smallest training p and not largest effect, that the T-045 selection figures described the former rule, and this task's
  stamped numbers, never guessed. If a criterion fails, the text says so.
- R6 Tests that pin the former rule move to the new one and are listed in Observations: at least `test_quant_factors_independent.py`
  around the own-pipeline selection oracle, `test_quant_factors_overlap.py::test_RR5b_*` and `test_RR1_*`. The oracle computes the
  argmin with its own code. Any planted-effect assertion that fails under the new rule is reported to the director, never loosened.

## Pre-registered acceptance (declared 2026-11-05 before any result of this rule on these designs or seeds exists)
Fresh seeds: 3000000 and up (T-045's review stopped below that). All panels N = 20, sigma 0.02, `lookback=60, skip=5, reversal_window=5,
vol_window=20`, `rebalance=5`, all four factors, unless stated. A fast emulation is allowed only if a test shows it equals `F.run`'s
training p for every row on at least 3 seeds. The former rule on the same seeds is the control.
- S1 Conformance: a literal hand table of training p-values, including NaN rows and a tie, gives the expected row; the own-pipeline
  oracle's argmin equals `run`'s row on at least 3 panels; the selected row's Holm p equals the family's minimum Holm p.
- S2 Null, horizons [5, 20, 120], T = 600, 500 replications, seeds 3000000+: h = 120's selected share `<= 0.45` and at least 0.15 below
  the former rule's share on the same seeds; each horizon's share `>= 0.15`; no selected row lacks a training test. Shares are printed.
- S3 Planted effect, the T-045 review's generator (`t045_review_probe.py`, `part_select`), horizons [5, 20, 120], T = 400, 500 replications
  each at drift sd 0.002 (seeds 3100000+) and 0.003 (seeds 3200000+): selected rows at h != 120 exceed the former rule's share by
  at least 0.10 at each sd. No selected row lacks a training test. If no row is tested in a replication it is counted and printed.
- S4 Family-wise error needs no new simulation: S1's identity makes "selected Holm p < 0.05" the same event as "any Holm p < 0.05", so T-045's
  stamp `826669` carries over; the test asserts the identity on noise panels.
- S5 Holdout honesty on the selected row, pure noise, horizons [5, 20], T = 750, 500 replications, seeds 3300000+: 5 % rejection of the
  selected row's holdout test `<= 0.0792`. Replications without a holdout test are counted and printed.
- S6 Engine: no tested row gives R2's output without error; later-data invariance of the choice holds (existing test); a holdout-only note
  reaches `strongest_inference_note`; the T-044 and T-045 pins that do not concern selection stand; Holm < 0.05 on seeds 0–29 still passes.
- S7 Planted mutations must each fail S1, S2's fast checks or S6 (a probe, recorded, not committed as a test): `idxmax` for `idxmin`; the
  former `|train_ic_mean|` rule; full-sample `ic_p_hac` for the training p; holdout t in the ranking; R2 falling back to the mean.
- S8 No passing test pins a defective output; no strict xfail is removed or added; every test over about 60 s carries a stated
  `pytest.mark.timeout`.
- Stamps PASS on committed clean trees for: the factors test files including the new one; `tests/unit/test_quant_core.py`,
  `test_quant_study.py`, `test_quant_study_t006.py`, `test_api_quant.py`, `test_quant_verification.py`; then the full suite.
If S2, S3 or S5 fails, the failure is recorded with its number, the rule ships only if the director and reviewer judge it strictly better
than the former rule on the same seeds, and S-1 stays OPEN for that design. **No bound above is changed after a result is seen.**

## Owner decisions
- 2026-11-05 "Yes, take S-1" — owner (chat), in reply to "Should I pre-register a fix for the selection flaw (S-1) next?".
- 2026-11-05 "Smallest training p (Recommended)" — owner (chat), choosing among: smallest training p among tested rows; largest mean among
  tested rows; largest |t| among tested rows; no change.
- Standing: pushing is not authorised. Integration needs the owner's yes for this task; none has been given.
- 2026-11-06 "Yes, merge it" — owner (chat), in reply to "Should I merge T-046 into the integration branch locally?", after being told the
  trade-off, S3, and that `f962fe0` had no independent review. This names Claude Code / Opus 5.5 (director) as integrator of T-046. It
  does not authorise a push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-06 03:59 | **PASS** — post-integration acceptance, callers | `ab9e3d3` detached check worktree `T-046-check` | the five caller files `-p no:randomly -q` | `outputs\tasks\T-046\runs\20261106T035809541Z_2e9f65_ab9e3d32` |
| 2026-11-06 03:58 | **PASS** — post-integration acceptance, five factors files (Newey-West J9 strict xfail only) | `ab9e3d3` detached check worktree `T-046-check` | the five factors files `-p no:randomly -q -rx` | `...\20261106T031953485Z_b115fd_ab9e3d32` |
| 2026-11-05 23:41 | **PASS** — full suite: 4593 passed, 0 failed, 4 skipped, 30 deselected, 6 xfailed, 4383 s; state_differences empty; compared test by test with T-045's `full_b5e92bd_junit.xml`: 0 status changes, the same 6 xfails and 4 skips, 20 added and 4 removed, all of them the new selection tests and the renames listed in Observations | `03f258a` clean (only this file changed after `f962fe0`) | `python -m pytest tests -rfEsxX -p no:randomly --junitxml=...\outputs\tasks\T-046\full_03f258a_junit.xml` | `...\20261105T222753923Z_1803ac_03f258ae` |
| 2026-11-05 18:03 | **PASS** — callers (94 tests, 0 failures) | `f962fe0` clean (last code-changing commit) | the five caller files `-p no:randomly -q` | `outputs\tasks\T-046\runs\20261105T175805798Z_e9b677_f962fe03` |
| 2026-11-05 18:03 | **PASS** — five factors files with `-s -rx` (159 tests, 0 failures, 1 strict xfail = the Newey-West J9; S2/S3/S5 numbers identical to `464dac`) | `f962fe0` clean | as the 15:02 row | `...\20261105T175805798Z_bfdc65_f962fe03` |
| 2026-11-05 18:03 | **PASS** — review-fix mutant probe `probes\rr_mutants.py` (not committed): baseline 0 failing of 4; p rounded to 2 dp caught by the hand-table test; cut at the split removed caught by the later-data test; **cut one session short NOT caught** (survives) | `f962fe0` clean | `python ...\probes\rr_mutants.py` | `...\20261105T175805822Z_893de6_f962fe03` |
| 2026-11-05 17:56 | **FAIL (RR7 pin first, as intended)** — `test_S6_no_tested_row_selects_nothing_and_says_so` and `test_S6_no_tested_row_on_the_real_engine_runs_without_error` fail on `holdout_note`; the RR6 hand table (with the 0.044 row), the rewritten later-data test and the other selected tests pass on the unchanged code | `7132d75` clean | `... test_quant_factors_selection.py test_quant_research_inference.py -k "S6 or S1_literal or S1_the or later_data"` | `...\20261105T175612483Z_989fb3_7132d75e` |
| 2026-11-05 15:02 | **PASS** — callers: `tests/unit/test_quant_core.py test_quant_study.py test_quant_study_t006.py test_api_quant.py test_quant_verification.py` (94 tests, 0 failures) | `c2fc589` clean (last code-changing commit) | `python -m pytest <the five files> -p no:randomly -q` | `outputs\tasks\T-046\runs\20261105T150235341Z_d4c02e_c2fc589b` |
| 2026-11-05 15:02 | **PASS** — five factors files, S1-S6 incl. S2, S3, S5 numbers (159 tests, 0 failures, 1 strict xfail = the Newey-West J9, unchanged) | `c2fc589` clean | `python -m pytest tests/unit/test_quant_factors_selection.py ..._independent.py ..._overlap.py test_quant_research_inference.py test_quant_factors_ewc.py -p no:randomly -q -s -rx` | `...\20261105T150235341Z_464dac_c2fc589b` |
| 2026-11-05 15:02 | **PASS** — S7 mutation probe, rerun on the committed tree; baseline 0 failures, all 5 mutations fail | `c2fc589` clean | `python ...\outputs\tasks\T-046\probes\s7_mutations.py` (not committed) | `...\20261105T150235341Z_da7a30_c2fc589b` |
| 2026-11-05 14:40 | PASS — S7 probe, first run (same result) | `877d428` + uncommitted edits | as above | `...\20261105T144028240Z_ff8a82_877d4286` |
| 2026-11-05 14:21 | PASS — S2, S3 (both sd), S5 and the emulation-equality test | `877d428` + uncommitted edits (factors.py selection lines, test moves; docstrings not yet written) | `... test_quant_factors_selection.py -p no:randomly -q -s -k "S2 or S3 or S5 or emulation"` | `...\20261105T142102516Z_e4a87e_877d4286` |
| 2026-11-05 14:21 | FAIL (as intended at that point) — only `test_S6_the_selection_text_states_the_rule...` failed; the R5 text was not yet written; every other selection, independent, overlap, research-inference and EWC test passed | `877d428` + uncommitted edits | the five factors files with `-k "not S2 and not S3 and not S5"` | `...\20261105T142102516Z_5bd6e0_877d4286` |
| 2026-11-05 14:16 | FAIL (my test bug, proves nothing about the rule) — `-x` stopped at `test_S6_a_holdout_only_note...`: the test's expected note repeated the prefix "holdout: " that `run` adds. Test fixed. | `877d428` + uncommitted edits | the five factors files, `-x` | `...\20261105T141639725Z_1dd450_877d4286` |
| 2026-11-05 14:14 | **FAIL (reproduction on the former rule)** — 9 of 9 S1 and S6 tests fail (`-k "S1 or S6"`): the literal table, the tie, Holm identity, no-tested-row, holdout note, version, text | `877d428` clean | `... test_quant_factors_selection.py -p no:randomly -q -k "S1 or S6"` | `...\20261105T141427993Z_91da0f_877d4286` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-05 | Existing tests changed (R6), all because they pinned the former rule or the version: (1) `test_quant_factors_independent.py::test_J8_selection_is_argmax_of_abs_train_ic_mean_and_exactly_one_row` became `test_J8_selection_is_the_smallest_training_p_among_tested_rows_and_exactly_one_row`, parametrised over three panels (MAIN, SMALL, a new `synthetic_panel(seed=17, 6 assets, 240 sessions)`), with a new own-code `own_argmin_train_p` and the Holm comparison restricted to tested rows plus "equals the family minimum"; (2) `test_J8_pin_strongest_ic_figures...` now takes the row from `own_argmin_train_p` (assertions unchanged); (3) `test_quant_factors_overlap.py::test_E6_a_selected_row_with_no_test_reports_null_p_without_error` became `test_E6_with_no_tested_row_nothing_is_selected_and_every_strongest_figure_is_null` (R2 on the same design); (4) `test_RR5b_selection_is_the_largest_abs...` became `test_RR5b_a_row_with_no_test_is_not_selected_even_when_it_has_the_largest_abs_train_ic_mean` (same panel and design: the former rule's row is untested and is not selected; the selected row is the smallest tested training p); (5) `test_RR1_strongest_inference_note...`: the second half, which selected a row with no training test and checked a training note, now checks on the same two panels that the selected row has a training test and the note is null or a holdout note; (6) version pins `/5` -> `/6` in `test_E6_version_is_6` (overlap) and, outside the Scope list but required by R4, `test_quant_factors_ewc.py::test_version_columns_and_retained_newey_west_exports` (one line). `test_quant_research_inference.py` needed no change: its planted-effect assertions (`momentum h20`, Holm 0.0205 at seed 0, Holm < 0.05 on seeds 0-29) all pass under the new rule. No planted-effect assertion failed or was loosened. | Claude Code / Sonnet 5.5 | commits 877d428, c2fc589 |
| 2026-11-05 | S1's hand table is run through the real `run` by replacing `ewc_mean` with a literal table (monkeypatch; rows in `run`'s call order full / training / holdout), so the engine's own selection sees only hand-written numbers. The table has two NaN rows (one with the largest and one with the most negative mean), and a tie at 0.04 between rows 2 and 3 (row 2 expected). The holdout t differs by row (1 + i) so a ranking that read it would show. | Claude Code / Sonnet 5.5 | `test_quant_factors_selection.py` |
| 2026-11-05 | The fast emulation (`fast_ic` in the new test file, the T-045 review probe's) equals `F.run` on three seeds (T = 600 horizons 5, 20, 120; T = 750 horizons 5, 20) for training p, t, mean, df and holdout t and df, every row; the holdout p is checked as the same function of (t, df). S2/S3/S5 use the emulation; no pre-registered number came from `run` directly except S1, S4's identity (40 noise panels through `run`) and S6. | Claude Code / Sonnet 5.5 | `test_the_fast_emulation_equals_run_for_every_row_on_three_seeds` |
| 2026-11-05 | S4: no new simulation; the test asserts, on 40 noise panels through `run` (seeds 3950000+, T = 400, horizons 5, 20, 60), that the selected row's Holm p equals the family minimum and that "selected Holm < 0.05" equals "any Holm < 0.05". | Claude Code / Sonnet 5.5 | `test_S1_identity_selected_holm_below_005_iff_any_holm_below_005_on_noise_panels` |
| 2026-11-05 | The first reproduction stamp (`91da0f`) was run with `-k "S1 or S6"` on a commit that already contained the S2/S3/S5 and emulation tests (they were not selected). The S2/S3/S5 numbers were first produced after the rule was implemented; none was seen before the code and tests were fixed. S3's H != 120 column for the new rule is 500/500 at both sd (the new rule never selected h = 120 there), so its gap equals 1 minus the former rule's share. | Claude Code / Sonnet 5.5 | stamps above |

## Measured results (stamp `464dac` on `c2fc589`; the same numbers came from `e4a87e`; no bound, design, seed or replication count was changed)
| Criterion | Design | Measured | Bound | Former rule, same seeds | Verdict |
| --- | --- | --- | --- | --- | --- |
| S2 | null, horizons 5, 20, 120, T = 600, 500 reps, seeds 3000000+ | h = 120 selected 34.4 % [30.4, 38.7] (172/500); h = 5 33.4 %, h = 20 32.2 %; no replication without a tested row; every selected row has a training test | h = 120 <= 0.45; gap to the former rule >= 0.15; each horizon >= 0.15 | h = 120 81.0 % [77.3, 84.2] (405/500); gap 0.466; former rule's selected row untested in 0/500 here | met |
| S3 sd 0.002 | `part_select` generator, horizons 5, 20, 120, T = 400, 500 reps, seeds 3100000+ | selected at h != 120: 100.0 % [99.2, 100.0] (500/500); 0 reps without a tested row | gap >= 0.10 | 39.0 % [34.8, 43.3] (195/500); gap 0.610 | met |
| S3 sd 0.003 | same, seeds 3200000+ | 100.0 % [99.2, 100.0] (500/500); 0 reps without a tested row | gap >= 0.10 | 70.2 % [66.0, 74.0] (351/500); gap 0.298 | met |
| S5 | null, horizons 5, 20, T = 750, 500 reps, seeds 3300000+ | selected row's 5 % holdout rejection 5.2 % [3.6, 7.5] (26/500); 0 reps without a holdout test, 0 without a tested row | <= 0.0792 | 5.4 % [3.7, 7.7] (27/500) | met |
| S1 | literal hand table (NaN rows, a tie), own-pipeline argmin on 3 panels, Holm identity | all pass (stamp `464dac`) | exact | the 9 S1/S6 tests failed on the former rule (`91da0f`) | met |
| S4 | identity on 40 noise panels | holds; family-wise error carried over from T-045's stamp `826669` | identity | n/a | met |
| S6 | no tested row, later-data invariance, holdout-only note, T-044/T-045 pins, Holm < 0.05 on seeds 0-29 | all pass | pass | n/a | met |
| S7 | five mutations (see Checks, stamps `ff8a82` and `da7a30`) | `idxmax` for `idxmin`: fails 5 (S1 x3, S6 holdout-note, S2-fast); former `|mean|` rule: fails 7; full-sample `ic_p_hac` for the training p: fails 5; holdout t in the ranking: fails 3 (S1 literal, S1 tie, S2-fast); R2 falls back to the mean: fails 2 (both S6 no-tested-row tests) | each fails at least one | n/a | met |
| S8 | no strict xfail added or removed (the Newey-West J9 stays); S2, S3 (two parameters) and S5 carry `pytest.mark.timeout(1800)` | | | | met |

Notes. (a) S3's new-rule column is 100 % presumably because the h = 120 rows have no training test at T = 400 (training IC points fewer than 2K = 48; not counted separately here), so the rule cannot select them; that follows from the T-045 cap and the design, not from this rule's ranking, and the bound is a gap to the former rule, which is met. S3 therefore does not show the rule choosing the planted factor or horizon among tested rows. (b) The shares are close to equal at T = 600 (about one third each), but this is not guaranteed: correlated rows win less than their count suggests. (c) The planted-effect assertions in `test_quant_research_inference.py` all passed unchanged. (d) Not measured: other panel designs, a common factor, heavier tails, unequal horizons, or T-045's other designs under the new rule.

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `c2fc589` | Claude Code / Opus 5.5 `egx-reviewer` (independent; implementer Sonnet 5.5). Text saved by the director: `outputs\tasks\T-046\review\REVIEW_1.md` | **ACCEPT_WITH_CHANGES; no financial or causal defect.** F1 H a 187 s test has no timeout and timed out at 300 s (d5b740), so S8 was not met; F2 M the mechanical "100 %" ships in the text; F3 M the long-horizon cost of the rule is undisclosed; F4 M T-044's later-data test cannot see a leak across the split; F5 L S2/S3/S5 measure the rule through the test's own helper; F6 L "p rounded to 2 dp" survives; F7 L two summary strings describe a row on the no-selection path; F8 L a text stamp is on a dirty tree. | Rulings RR1–RR9 below. |
| `f962fe0` (fixes `7132d75`, `f962fe0`) | Claude Code / Opus 5.5 (director, a different model from the implementer, Sonnet 5.5; **not an independent review:** the director wrote the rulings RR1–RR9 and the pre-registration) | ACCEPT after reading the changed lines. RR1–RR8 applied. The mutant "cut one session short" survives the later-data test only; review stamp `701cb8` shows the emulation, J8 and pin tests catch it. No second reviewer read `f962fe0`, unlike T-044's and T-045's fix commits. | Accepted; stated to the owner with the merge question. |
| `f962fe0` (full `f962fe032fb3832581650d18aeab6f7359585f52`) | Qoder Desktop; underlying model not exposed in the report (the owner separately reports selecting Sonus). Independent: a different client from the implementation (Claude Code / Sonnet 5.5) and from the director rulings (Claude Code / Opus 5.5). | **ACCEPT_WITH_NOTES; no blocking findings.** No tests rerun — the reviewer inspected retained evidence (read-only Git/diff checks, source and record inspection, retained stamps/JUnit comparison, input hashing). Non-blocking qualifications N1/N2 in the dated addendum below. | Accepted 2026-11-07; the missing independent final-repair review is now supplied. Artifact path and SHA-256 in the addendum below. |

### Independent final-repair review (appended 2026-11-07; bookkeeping only, no implementation change)
- Reviewed commit: `f962fe032fb3832581650d18aeab6f7359585f52` (`f962fe0`, the last code-changing commit; repairs on top of baseline `c2fc589b9b6fad7397b878231c391aa446c16b04`).
- Verdict: **ACCEPT_WITH_NOTES; no blocking findings.** Independent acceptance of the repairs; not investment validation or a new full-suite certification.
- Reviewer: Qoder Desktop. The underlying model is not exposed in the report; the owner separately reports selecting Sonus. Different-client independence from the implementation (Claude Code / Sonnet 5.5) and from the director's rulings and pre-registration (Claude Code / Opus 5.5); no participation in either.
- Review path: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_T046_final_repair_review_20261107\REVIEW.md`
  SHA-256: `2ad5b008b484720146d822b8ebd91542dd5e5b8ead59717b9316897dbb7b60dd` (the folder also holds `EVIDENCE_CHECK.json`, `INPUT_MANIFEST.json`, `VERIFICATION.json`).
- No tests were rerun. The reviewer executed only read-only Git identity/diff checks, source and record inspection, structured extraction/comparison of retained stamps and JUnit, and input hashing.
- Dated correction: the 2026-11-06 row above stating "No second reviewer read `f962fe0`" was accurate when written. That missing independent final-repair review is now supplied by this record; the director's ACCEPT row stands as history.
- Non-blocking qualifications (recorded; no repository code or text change):
  - N1 (LOW; RR9 claim precision): no statistically detected factor imbalance in the tested design does not prove no preference. The retained c09508 factor-uniformity test reports p = 0.1228; "no factor systematically favoured" must be read that narrowly when communicating closure.
  - N2 (LOW; RR3 denominator attribution): the c09508 simulation examples have different denominators. The 18.0%/96.2% comparison uses 600 replications; the 81.7% noise control uses 1,200; "mean smaller in 66.2%" is 265/400 and concerns absolute observed training means, not known population effects. The "1,000 replications" introduction applies to Q1 only. The numbers are accurate; label their individual denominators when reusing the paragraph.
- Preserved limitations: the RR4 off-by-one test-coverage limitation stands — the rewritten later-data test catches the cut-at-split mutant but not the "cut one session short" mutant (at n_train = 489 the leaked rows 488/484/469 are off the rebalance-5 grid); the older 701cb8 emulation/J8/seed-zero evidence catches it but was not re-executed on the final commit, and the rewritten test alone is not an off-by-one guard. RR9 closure stays noise-selection-only: it does not establish largest-effect identification, uniform selection, or investment performance.
- Status unchanged: DONE, integrated locally at `ab9e3d3`, not pushed. This is an additional review record, not a new integration; no source, test or evidence file changed.

## Director rulings after review (2026-11-05; appended; R1–R6 and S1–S8 above are not rewritten)
- RR1 (F1). `@pytest.mark.timeout(1200)` on the identity test; keep the test and its `seen >= 30` guard. **S8 was not met at `c2fc589`**, and that stands in the record.
  It repeats T-044's failure, which S8 existed to prevent.
- RR2 (F2, S3). **S3 is met by construction and is uninformative:** h = 120 had no training test at T = 400 (nu = 0 in 300 of 300 replications), so it could not win. This was
  the director's design error. The bound stands. The text drops the "100 % / 100 %" figure, says h = 120 cannot be selected at T = 400, and cites the review's post-hoc
  testable designs (stamp c09508, 1000 replications, outside the pre-registration): a row at h != 120 87.3 % against 50.4 % (T = 600, sd .002), 97.7 % against 83.0 % (sd .003).
- RR3 (F3). The text states the cost, citing stamp c09508 and marking it outside the pre-registration: the rule names the single largest-effect row less often at every testable
  design (momentum h20 40.5 % against 81.3 % at T = 600, sd .003), and a real long-horizon effect is often not selected (18.0 % against 96.2 % at T = 750, nu = 1, on the reviewer's
  own design with a large effect), while the former rule's figure means little because it picks h = 120 81.7 % on pure noise. **The selected row can have half the
  effect of another row (selected mean smaller in 66.2 % of one design). "Strongest" being short is not evidence that long horizons have nothing: read `ic_summary`.**
  This is surfaced to the owner before any merge. The key names are not changed in this task.
- RR4 (F4). `test_quant_research_inference.py`'s later-data test gets a name-specific perturbation of rows >= n_train, including volume. A probe must show it now fails on both mutants:
  the cut at the split removed, and the cut one session short. If the second cannot be caught because rebalance sampling skips that row, record that.
- RR5 (F5). Recorded: S2, S3, S5 measure the rule through the test's helper, tied to `run` by S1, J8 and the emulation test. The measured-results text says so.
- RR6 (F6). The hand table gets a row with p 0.044 before one with 0.041; the probe shows the 2 dp mutant now fails.
- RR7 (F7). On the no-selection path `holdout_note` and `strongest_factor_selected_on` state that nothing was selected. Pin it.
- RR8 (F8). The text cites `464dac`, not `e4a87e`.
- RR9 (S-1 status). S2 and S5 are confirmed on fresh seeds: h = 120's null share 37.8 % against 81.7 %, holdout rejection 3.9 %, and no factor systematically favoured. S-1 closes for the
  noise-selection defect only. It does not show the rule picks the largest effect; it does not.
- Scope slip recorded: the director's Scope omitted `tests/unit/test_quant_factors_ewc.py`, whose version pin R4 required; the one-line change is accepted.
- The reviewer's own process notes are in `REVIEW_1.md`, including one bare `python -` heredoc that ran no project code, and verify warnings that `data` and the collector output changed
  during its runs (not attributable; no writes by the reviewer).

## Results note after review (appended; the Measured results table above is not rewritten)
- RR5. S2, S3 and S5 measure the rule through the test file's own helper (`pick_smallest_p`, `table_rows`); that helper is tied to `run` by S1 (literal table through `run`), J8 (own-pipeline argmin on three panels) and the emulation-equality test.
- RR2. **S3 is met by construction and is uninformative** (h = 120 had no training test at T = 400, so it could not win); the 100 % figures are no evidence about the rule. **S8 was not met at `c2fc589`**: the identity test (187 s) had no timeout and timed out at 300 s (review stamp d5b740). It now carries `pytest.mark.timeout(1200)`; the five-file stamp `bfdc65` passed on `f962fe0`.
- RR4. The later-data test now rewrites every close and volume from `n_train` on with name-specific noise. The mutant "forward windows not cut at the split" is caught by it. **The mutant "cut one session short" is not caught, and I did not change the design to catch it:** in this test `n_train = int(700 * 0.7) = 489`, rebalance is 5, the horizons are 1, 5, 20, and the one uncut row of each horizon (rows 488, 484, 469) is not on the rebalance grid (0, 5, 10, ...), so no sampled IC reads the perturbed session. The reviewer's design (T = 750, `n_train` = 525) sampled it.
- RR6. The hand table's row 0 now has p 0.044 (it was 0.30) and rows 2 and 3 have p 0.041 (were 0.04): a p rounded to 2 dp ties rows 0, 2, 3 and picks row 0; the mutant is caught. The table keeps six rows, so no row was added; one was changed.
- RR7. With no selection `holdout_note` reads "nothing was selected, so no holdout is reported for a chosen combination" and `strongest_factor_selected_on` reads "nothing selected: no row has a training test"; both are pinned in the two no-tested-row tests (first failure `989fb3`).
- RR2/RR3/RR8. The module docstring, `SPEC.limitations` and `ic_inference_policy` drop the "100 % / 100 %" figure, cite `464dac`, give the review's figures (stamp `c09508`) marked outside the pre-registration, and state the cost. Changed existing test: only the later-data test (RR4). No bound, design, seed or replication count changed; VERSION stays `/6`.

## Log (newest first)
- 2026-11-07 Qoder Desktop (temporary bookkeeping-only writer; no implementation authorship): recorded the existing independent final-repair review of `f962fe0` — ACCEPT_WITH_NOTES, no blocking findings; N1/N2 qualifications and the preserved RR4/RR9 limitations appended under Review, artifact SHA-256 recorded. Worktree was clean at `c62ad26` before the edit; no active writer found. No tests rerun, no source change, no integration, no push. The integration checkout does not yet contain this record commit.
- 2026-11-06 Claude Code / Opus 5.5 (director): merged at `ab9e3d3`, tree equal to the task tip; both acceptance stamps PASS there (`b115fd`, `2e9f65`); status DONE. Not pushed. Worktrees `T-046` and `T-046-check` stay until the owner agrees to remove them.
- 2026-11-06 Claude Code / Opus 5.5 (director): owner said "Yes, merge it"; gates checked: main checkout clean, integration head `2fa0cfc` is the merge base, the last code or test commit `f962fe0` is reviewed and stamped, only this file changed after it.
- 2026-11-06 Claude Code / Opus 5.5 (director): full suite PASS at `03f258a` (stamp `1803ac`), compared with T-045's baseline: 0 status changes. Review row for `f962fe0` recorded. S-1 closes for the noise-selection defect only (RR9), on merge. Not pushed, not merged.
- 2026-11-05 Claude Code / Sonnet 5.5 (implementer): review fixes RR1-RR8 applied. Commits `7132d75` (tests), `f962fe0` (code and text; last code-changing). Stamps `989fb3` FAIL (RR7 first), `bfdc65`, `e9b677`, `893de6` on `f962fe0`. Mutant "cut one session short" survives (see the note above). Full suite not run. Not pushed, not merged.
- 2026-11-05 Claude Code / Opus 5.5 (director): review saved; rulings RR1–RR9 appended; fixes handed back to the implementer.
- 2026-11-05 Claude Code / Sonnet 5.5 (implementer): R1-R6 implemented. Commits: `877d428` (wip: S1, S6, emulation and S2/S3/S5 tests; reproduction FAIL `91da0f`), `c2fc589` (the rule in `factors.py`: two selection lines, the no-selection note, `strongest_factor_selected_on`, VERSION, the R5 text; test moves). Focused stamps PASS on `c2fc589`: five factors files (`464dac`), callers (`d4c02e`), S7 probe (`da7a30`). S2, S3, S5 all met (table above). Full suite not run (not asked of the implementer). Not pushed, not merged.
- 2026-11-05 Claude Code / Opus 5.5 (director): task pre-registered from the owner's two decisions; no result of this rule on the
  acceptance designs or seeds exists. Hand-over to the implementer follows the commit of this file.

## Next action
None for the director. Owner: receive the 2026-11-07 review-record bookkeeping commit from `task/T-046` into the integration checkout (the integration branch does not yet contain it); any push; and whether worktrees `T-046` and `T-046-check` are removed.
