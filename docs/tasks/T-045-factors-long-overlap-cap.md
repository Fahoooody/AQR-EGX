# T-045 — Size-first cap on EWC cosine terms at long overlap (B-1a)

Status: DONE (integrated locally at b5bf39c on the owner's "Yes, merge it"; not pushed; B-1a closed only within RR8's limits; S-1 open for the owner)
Writer: Claude Code / Opus 5.5 (director) for this pre-registration; then Claude Code / Sonnet 5.5 (implementer, sole
writer of this worktree) from the hand-over recorded in the Log
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-045   Branch: task/T-045   Base: e777919 (integration head, T-044 DONE)
Resources: test-home
Frontend checks: not needed (no file under `web/` is touched; grep finds no reader of `hac_df` in `web/src` or `docs/API.md`)

## Goal
T-044 closed B-1 only for `L = ceil(h/rebalance) - 1 <= 3`. At longer overlap the EWC test still rejects a true zero
mean IC 7–8 % of the time at nominal 5 %, because `nu = floor(0.4 n^(2/3))` ignores the horizon. Cap `nu` by the number of
overlapping windows, and show by pre-declared checks on fresh seeds and new designs whether long-overlap rejection is
then near nominal. Nothing here is investment validation; no EGX data is used.

## Why the current rule fails, and why this rule (director's derivation, before any test of the rule)
Source: Lazarus, Lewis, Stock & Watson (2018), the file pinned by T-044 (`outputs\tasks\T-044\sources\LLSW2018_har_JBES_v8.pdf`,
SHA-256 `8175998586eb78737eaafd6e1053d708a213d5bed31cd749a630a41c71131b6f`).
- p. 4 limits the rules to persistence no greater than an AR(1) with rho = 0.7. Eq. (23) with Table 2's notes gives
  `nu* ∝ (assumed curvature)^(-1/3)` with `curvature = 2 rho / (1 - rho)^2`, which is 15.56 at rho = 0.7 (checked against Table 2:
  0.41, 0.30, 0.18 at rho = 0.7, 0.8, 0.9). Rendered p. 17 and p. 36.
- Overlap of K = L + 1 windows gives triangular autocorrelation `1 - j/K`, so its curvature (eq. 17, q = 2) is
  `(K^2 - 1)/6` (director's algebra). That exceeds 15.56 from K = 10, so the paper's rule does not cover L >= 9.
- The paper's own scaling is not enough: it leaves h = 60, rebalance = 5 at nu = 5, the design measured at 8 %.
- A cap `nu <= n/(2K)` holds `curvature * (nu/n)^2` constant at about 1/24, so the variance bias is stable across designs.

**This rule is the project's own, not the paper's.** It first appeared post hoc in T-044's review (Q7), where it measured 5.2 / 5.2 /
4.3 % with a floor of nu = 1. Those three designs and seeds are development data; they are not acceptance evidence here.

Exact expected variance over true variance, triangular autocorrelation (`E[Omega_hat]/Omega`; arithmetic, no simulation;
`outputs\tasks\T-045\probes\t045_grid.py`, reproduced as E2):

| Design | n | K | nu now | ratio now | nu capped | ratio capped | Predicted 5 % rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| h=40 r=5 | 60 | 8 | 6 | 0.776 | 3 | 0.894 | 0.0573 |
| h=60 r=5 | 56 | 12 | 5 | 0.637 | 2 | 0.844 | 0.0585 |
| h=120 r=5, T=800 | 124 | 24 | 9 | not computed | 2 | 0.864 | 0.0572 |
| h=20 r=1 | 320 | 20 | 18 | 0.695 | 8 | 0.904 | 0.0597 |
| n = 2K (worst case, nu = 1) | 24 | 12 | 3 | not computed | 1 | 0.665 | 0.0613 |

Grid K in 2..60, n in 2K..1000: minimum ratio 0.663 and worst predicted rate 0.0613, both at n = 2K, nu = 1. The predicted rate
is `P(|t_nu| > crit * sqrt(ratio))`, an approximation that treats the bias as a pure scale. Binding at small K: never for K <= 2;
K = 3 at n = 4, 5; K = 4 at n = 4–7, 12–15, 21–23. So T-044's measured designs (K = 4 at n = 16, 40, 64) are unchanged.

## Scope
Editable: `src/egxlab/quant/factors.py`; `tests/unit/test_quant_factors_ewc.py`; `tests/unit/test_quant_factors_independent.py`;
`tests/unit/test_quant_research_inference.py`; a new `tests/unit/test_quant_factors_overlap.py`; this file.
Read only: everything else. Not touched: T-037 (another worker), `web/`, every other engine.
Out of scope: factor definitions, forward returns, Spearman IC, the train/holdout split, Holm itself, **the selection rule**,
exposures, `long_short`, B-2, B-3, real data, installs, push, integration.

## Specification (director rulings, fixed before any test of the rule)
- R1 `ewc_mean(ic, windows=1)`: `nu = min(floor(0.4 n^(2/3) + 1e-9), n // (2 * windows))`; `windows` is K, the number of
  overlapping forward windows per IC point; `windows < 1` raises ValueError. Everything else in R1 of T-044 stands, including
  the zero-variance guard. Two distinct notes when `nu < 1`: the existing one when `floor(0.4 n^(2/3)) = 0`, and a new one when
  the cap alone gives 0, naming n and K. **No floor at nu = 1** (owner's choice: rows with n < 2K show no test). No other clamp.
- R2 The engine passes `windows = overlap_lag(h, rebalance) + 1` for all three windows (full, training, holdout), using each
  window's own n. Columns and summary keys keep their names; `hac_df = 0` means no test. No new column. The selection rule
  stays `|train_ic_mean|` and may select a row with no test; such a row reports a null p and its note. Rows with no test leave
  the Holm family, which `search_family` and `family_size` already disclose.
- R3 `hac_mean` and `overlap_lag` stay unchanged and exported, with their tests. The Newey–West J9 strict xfail stays.
- R4 `VERSION = "factor-evaluation/5"` (reported p-values change at long overlap). Every test pin moves to `/5`.
- R5 Text: module docstring, `ewc_mean` docstring, `SPEC.limitations` and `ic_inference_policy` state the rule; that it is the
  project's, derived from curvature, not the paper's; the stamped numbers of this task, never guessed; that the T-044 long-overlap
  figures were measured before the cap; that nu = 1 has almost no power; that rows with n < 2K show no test; and that the
  training window's n sets the Holm p, so it binds harder than the full sample. If an acceptance criterion fails, the text says so.
- R6 The A5–A10 own-pipeline oracle computes the capped nu with its own code, never by calling `ewc_mean`.

## Pre-registered acceptance (declared 2026-11-04 before any capped result on these designs or seeds exists)
Fresh seeds: 970000 and up. The director's search found no earlier test or probe using them (T-044's review stopped at 960000+).
- E1 Conformance. A literal table, written by hand here and not computed from `ewc_mean`:
  `(n, K) -> nu`: (64,4)->6, (40,4)->4, (60,8)->3, (56,12)->2, (44,24)->0, (320,20)->8, (28,6)->2, (54,6)->4, (124,24)->2,
  (280,60)->2, (24,12)->1, (23,12)->0, (125,1)->10, (1000,1)->40, (3375,1)->90. The T-044 double-loop oracle, given that nu, equals
  `ewc_mean`'s `lam`, `omega`, `se`, `t`, `p`, `df` (rel 1e-10). With `windows=1` the result equals the T-044 rule for every n in
  2..5000. Wherever the cap does not bind, `windows=K` output is identical to `windows=1`. `windows=0` raises.
- E2 Exact bias (no simulation; independent code in the test, using the triangular covariance directly): capped ratio >= 0.66 on
  the grid above; control: uncapped ratio at (56,12) < 0.65 and at (44,24) < 0.30, so the measure detects the defect.
- E3 Gaussian triangular series, direct on `ewc_mean` (each z_t the mean of K iid normals; exact for overlapping iid returns), 20,000
  replications, seeds 970000+: designs (60,8), (56,12), (124,24), (320,20), (24,12), (32,12): 5 % rejection `<= 0.0707` each.
  Predicted values are reported beside the measured ones. A measured rate above 0.0613 + 3 MC se is reported as a miss of the
  prediction, even if it is under the bound.
- E4 Noise panels through `factor_panels`, `forward_returns`, `evaluate`, `ewc_mean`: N = 20, sigma 0.02, 500 replications each, seeds
  `980000 + 10000 i`. Each design's 5 % rejection `<= 0.05 + 3 sqrt(0.05·0.95/500)` = 0.0792; pooled over all eight
  `<= 0.05 + 3 sqrt(0.05·0.95/4000)` = 0.0603. Uncapped EWC (`windows=1`) on the same seeds is reported as the control.
  - D1 momentum 60/5, h=40, r=5, T=400
  - D2 momentum 60/5, h=60, r=5, T=400
  - D3 low_volatility, h=60, r=5, T=400
  - D4 momentum 60/5, h=60, r=10, T=600
  - D5 momentum 60/5, h=120, r=5, T=800
  - D6 momentum 60/5, h=20, r=1, T=400
  - D7 momentum, engine default lookback and skip, h=60, r=5, T=500
  - D8 training window only, as the engine builds it (forward windows cut at the split): momentum 60/5, h=60, r=5, T=600
- E5 Informational only (no pass/fail beyond 0 < rate < 1): power, capped against uncapped, on a planted-drift panel at h=60, r=5
  and h=20, r=1, 200 replications, printed; labelled data-dependent. Raw power of an uncapped test that over-rejects is not
  a fair comparison, so size-adjusted figures are printed beside it.
- E6 Engine: a row with n < 2K has null t and p, its note, no Holm p, and leaves `family_size`; a selected row with no test
  reports null p without error; T-044's designs (K <= 4 with the cap not binding) give identical p-values to `windows=1`; the
  T-044 pin stands (seed 0: train n = 120, nu = 9, t 3.937, Holm 0.0205); Holm < 0.05 on seeds 0–29 still passes.
- E7 Planted mutations must each fail E1, E2 or E6 (a probe, recorded, not committed as a test): `n // windows`; `n // (2*windows + 1)`;
  `max` for `min`; `lag` for `lag + 1` in `run`; the full-sample n for the training window's; a floor at nu = 1.
- E8 No passing test pins a defective output; no strict xfail is removed or added; **every test over about 60 s carries a stated
  `pytest.mark.timeout`** (the lesson of T-044's stamp 839430).
- Stamps PASS on committed clean trees for: the four factors test files; `tests/unit/test_quant_core.py`, `test_quant_study.py`,
  `test_quant_study_t006.py`, `test_api_quant.py`, `test_quant_verification.py`; then the full suite.
If E3 or E4 fails, the failure is recorded with its number, the cap still ships only if the director and reviewer judge it strictly
better than the uncapped rule on the same seeds, and B-1a stays OPEN for that design. **No constant in the rule and no bound above
is changed after a result is seen**; a new constant needs a new pre-registration and the owner.

## Owner decisions
- 2026-11-04 "Yes, take B-1a" — owner (chat), in reply to "Should I pre-register a fix for long overlap (B-1a) next?".
- 2026-11-04 "Size-first cap (Recommended)" — owner (chat), choosing among: the size-first cap `nu = min(0.4 n^(2/3), floor(n/2K))`,
  with rows where n < 2K showing no test; the paper's curvature scaling; disclosure only.
- Standing: pushing is not authorised. Integration needs the owner's yes for this task; none has been given.
- 2026-11-05 "Yes, merge it" — owner (chat), in reply to "Should I merge T-045 into the integration branch locally?". This names Claude Code /
  Opus 5.5 (director) as integrator of T-045. It does not decide S-1 and does not authorise a push.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-05 13:19 | **PASS** — post-integration acceptance, callers | `b5bf39c` detached check worktree `T-045-check` | the callers command below | `outputs\tasks\T-045\runs\20261105T131916851Z_b035a8_b5bf39cf` |
| 2026-11-05 12:35 | **PASS** — post-integration acceptance, four factors files (NW J9 xfail only) | `b5bf39c` detached check worktree `T-045-check` | the factors command below | `outputs\tasks\T-045\runs\20261105T123517840Z_54d816_b5bf39cf` |
| 2026-11-05 11:13 | **PASS** — full suite, 4577 passed, 4 skipped, 30 deselected, 6 xfailed, 0 failed (4695 s); same 6 xfails and 4 skips as T-044; 4524 baseline passes + 53 new | `b5e92bd` clean; last code or test change `df26a14` | `python -m pytest tests -rfEsxX -p no:randomly --junitxml=...\full_b5e92bd_junit.xml` | `outputs\tasks\T-045\runs\20261105T111340065Z_92712d_b5e92bdc` |
| 2026-11-05 11:13 | PASS (7 RR tests, including the tightened RR5c and the new training-only RR6) | `b5e92bd` clean | `python -m pytest tests/unit/test_quant_factors_overlap.py -k RR -p no:randomly -q` | `outputs\tasks\T-045\runs\20261105T111307323Z_3ec184_b5e92bdc` |
| 2026-11-04 14:13 | PASS | HEAD 98dfb38 clean (last code-changing commit, review fixes RR1-RR8) | callers: the five files as above (94 tests, all passed) | `20261104T141317732Z_b5900b_98dfb38c` |
| 2026-11-04 14:13 | PASS | HEAD 98dfb38 clean | four factors files `-p no:randomly -q -s -rx` (142 collected by the collect-only stamp `20261104T151337978Z_264220_98dfb38c`: 141 passed, 1 strict xfail, the Newey-West J9, unchanged) | `20261104T141315985Z_eaa447_98dfb38c` |
| 2026-11-04 14:00 | PASS | HEAD 98dfb38 clean | E7 probe extended with the reviewer's M01, M07, M14 (adapted to the post-RR6 source) and the RR tests; baseline 0 failures; every one of 10 mutations fails (M01: RR5a; M07: RR5b and RR1; M14: RR5c and RR6) | `20261104T135506036Z_a311dd_98dfb38c` |
| 2026-11-04 13:51 | FAIL (RR6 and RR1 first, as intended) | HEAD 8898e76 clean (wip tests only, code of 93919d8 era) | `... test_quant_factors_overlap.py -k RR -p no:randomly -q`: `test_RR6_...` and `test_RR1_...` fail; RR5a, RR5b, RR5c pass on the unmutated code | `20261104T135118834Z_d3802a_8898e762` |
| 2026-11-04 11:50 | PASS | HEAD 88907b5 clean (collection only: 137 tests, 4 files) | `python -m pytest <four factors files> -p no:randomly --collect-only -q` | `20261104T115049422Z_3738b1_88907b59` |
| 2026-11-04 11:13 | PASS | HEAD 88907b5 clean (last code-changing commit) | callers: `python -m pytest tests/unit/test_quant_core.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py tests/unit/test_quant_verification.py -p no:randomly -q` (94 tests, all passed) | `20261104T111348823Z_257b73_88907b59` |
| 2026-11-04 11:13 | PASS | HEAD 88907b5 clean | four factors files `... -p no:randomly -q -s -rx` (137 tests: 136 passed, 1 strict xfail = the Newey-West J9, unchanged; verify.ps1 hides the pytest summary line, counts from collection and the progress dots) | `20261104T111345574Z_db4692_88907b59` |
| 2026-11-04 10:55 | PASS | HEAD 93919d8 clean | E7 mutation probe `python C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-045\probes\e7_mutations.py` (not committed) | `20261104T105544734Z_98213b_93919d85` |
| 2026-11-04 10:55 | PASS | HEAD 93919d8 clean | `... test_quant_factors_overlap.py -k E5 -p no:randomly -q -s` | `20261104T105521333Z_4bd0ce_93919d85` |
| 2026-11-04 10:55 | PASS | HEAD 93919d8 clean | `... -k E4 ...` (8 designs + pooled) | `20261104T105519656Z_57eabf_93919d85` |
| 2026-11-04 10:55 | PASS | HEAD 93919d8 clean | `... -k E3 ...` (6 designs) | `20261104T105512529Z_ded151_93919d85` |
| 2026-11-04 10:54 | PASS | HEAD 930148a + 4 modified tracked files (implementation not yet committed) | `... -k E2 ...` | `20261104T105421137Z_15df20_930148a2` |
| 2026-11-04 10:51 | PASS | HEAD 930148a + 4 modified tracked files | `... test_quant_factors_overlap.py -p no:randomly -q` (E1 and E6; 24 tests at that point) | `20261104T105100922Z_974897_930148a2` |
| 2026-11-04 10:49 | FAIL (reproduction) | HEAD 930148a clean (E1 and E6 tests only, current `ewc_mean`) | `... test_quant_factors_overlap.py -p no:randomly -q`: every E1 test with `windows` and the E6 engine and version tests fail (`windows` is not an argument; version is /4) | `20261104T104954056Z_a6dcbc_930148a2` |
| 2026-11-04 11:13 | INVALID (usage error, proves nothing) | HEAD 93919d8 | my own malformed `-k` expression (exit 4: "file or directory not found: or"); no test ran | `20261104T111328508Z_580bcb_93919d85` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-04 | E3, E4, E5 and E7 ran on the clean tree 93919d8, before the R5 text commit 88907b5; 88907b5 changes only docstrings, `SPEC.limitations` and the `ic_inference_policy` string in `factors.py`. The final four-file stamp reran every E1-E6 test on 88907b5 and printed identical E2, E3, E4 and E5 numbers. | Claude Code / Sonnet 5.5 | stamps `20261104T111345574Z_db4692_88907b59`, `...105512529Z_ded151_93919d85`, `...105519656Z_57eabf_93919d85` |
| 2026-11-04 | The E5 null replications use seeds 990000+, the same integer range as E4's D2 (seeds 990000+). E5 uses a different generator (drift redrawn every 60 sessions, momentum 10/0), so the panels are not the same, and E5 is informational only. | Claude Code / Sonnet 5.5 | test file |
| 2026-11-04 | D3 and the other E4 designs use `vol_window=20` and `reversal_window=5` (the T-044 recipe `q7_overlap_probe.py`); the pre-registration did not state `vol_window`. D7 uses the engine defaults for lookback (120) and skip (5), `vol_window` 20. | Claude Code / Sonnet 5.5 | test file |
| 2026-11-04 | E2 grid: the director's probe grid (K in 15 values, n = 2K..200 every integer, then 225..1000 step 25; 2,915 cells with nu >= 1), not every n in 2K..1000 for every K in 2..60. Independent matrix code (triangular covariance), same minimum 0.663 at (120, 60, 1) and worst predicted rate 0.0613. | Claude Code / Sonnet 5.5 | `test_E2_capped_ratio_is_at_least_066_on_the_whole_grid` |
| 2026-11-04 | Existing assertions changed (besides the `/5` pins and the R6 oracle): in `test_quant_research_inference.py::test_a_null_panel_...` the `hac_df` assertion now reads `min(_nu(points), points // 8)` (K = 4 at h = 20, rebalance = 5) instead of `_nu(points)`, and two comments that said nu does not depend on the horizon were rewritten. The behaviour did not change at those n (the cap does not bind), and the assertion that h = 5 and h = 20 give equal `hac_df` is unchanged. No existing assertion failed. | Claude Code / Sonnet 5.5 | commit 93919d8 |
| 2026-11-04 | Corrections (RR7): stamp `20261104T111328508Z_580bcb_93919d85` carries the verdict FAIL with 1 changed path in its record (usage error, exit 4, no test ran); the Checks row calls it INVALID and says HEAD 93919d8 and stays as written. D7's uncapped 11.6 % in the E4 table is luck (fresh uncapped 8.64 % at 5,000 replications, stamp 857d88); the direction stands. | Claude Code / Sonnet 5.5 | review F8, Q3 |

| 2026-11-04 | Correction (RR7): stamp `580bcb` records verdict FAIL with 1 changed path, not INVALID as its Checks row says. It was a usage error (exit 4, no test ran), so it proves nothing either way. | Claude Code / Opus 5.5 | stamp `580bcb` |
| 2026-11-04 | Correction (RR7): D7's uncapped 0.1160 in the E4 table is a 500-replication draw and was not reproduced: fresh 5000 replications give 8.64 % [7.89, 9.45] (direction stands). D3 0.0340 and D8 0.0400 likewise: fresh 5.03 % and 6.10 %. The E4 table stands as the pre-registered record. | Claude Code / Opus 5.5 | review stamp `857d88`, `REVIEW_1.md` |
| 2026-11-04 17:16–19:07 local | **The full-suite run on 656ab94 is not evidence, pass or fail.** pytest printed 130 failed, 4411 passed, 4 skipped, 30 deselected, 6 xfailed, 35 errors, and verify.ps1 wrote no `stamp.json`, so the folder has no verdict. The session restarted during the run. All 165 bad tests launch a subprocess; failures start 783 s in and run to the end; 126 carry exit 3221225794 (0xC0000142), "No process is on the other end of the pipe" on the console buffer, or empty JSON output; the other 39 show the same empty output. All 165 passed at T-044's baseline; no factors test is among them; all 4534 baseline tests are present plus the 52 new ones. Likely cause: the run lost its console at the restart. This is a diagnosis from the log; the rerun tests it. | Claude Code / Opus 5.5 | `outputs\tasks\T-045\runs\20261104T151653042Z_713722_656ab946\run.log`, `outputs\tasks\T-045\full_656ab94_junit.xml` |

## Measured results (all from the stamps above; fresh seeds 970000 and up; no constant, bound, design, seed or replication count was changed)
Implementation: `ewc_mean(ic, windows=1)`, `nu = min(floor(0.4 n^(2/3) + 1e-9), n // (2 windows))`, no floor at 1; `run` passes
`windows = overlap_lag(h, rebalance) + 1` to the full, training and holdout windows; `VERSION = "factor-evaluation/5"`.

E1 conformance (`test_E1_*`): all pass. The 15-row hand table matches the engine and the double-loop oracle (lam, omega, se, t, p, df,
rel 1e-10); `windows=1` equals the exact-integer T-044 rule for every n in 2..5000; where the cap does not bind (8 sample sizes, every K from 1 to 29
where it does not bind) `windows=K` output equals `windows=1` exactly; `windows` 0 and -1 raise ValueError; two distinct notes (the cap note
names n and K).

E2 exact bias (no simulation), `E[omega_hat] / (n Var(mean))`: capped (60,8) nu 3: 0.894; (56,12) nu 2: 0.844; (124,24) nu 2: 0.864;
(320,20) nu 8: 0.904; (24,12) nu 1: 0.665; all >= 0.66 and equal to the pre-registered table. Grid minimum 0.663 at (n,K,nu) = (120,60,1),
worst predicted rate 0.0613 (2,915 cells). Control, uncapped: (56,12) nu 5: 0.637 (< 0.65); (44,24) nu 4: 0.262 (< 0.30).

E3 Gaussian triangular series, 20,000 replications, seeds 970000+, bound 0.0707 (all pass; none above 0.0613 + 3 MC se = 0.0659, so no
prediction miss):

| (n, K) | nu | Measured 5 % rate | Bound | Predicted | Result |
| --- | --- | --- | --- | --- | --- |
| (60, 8) | 3 | 0.0588 | 0.0707 | 0.0573 | pass |
| (56, 12) | 2 | 0.0606 | 0.0707 | 0.0585 | pass |
| (124, 24) | 2 | 0.0579 | 0.0707 | 0.0572 | pass |
| (320, 20) | 8 | 0.0600 | 0.0707 | 0.0597 | pass |
| (24, 12) | 1 | 0.0611 | 0.0707 | 0.0613 | pass |
| (32, 12) | 1 | 0.0551 | 0.0707 | 0.0569 | pass |

E4 noise panels (N = 20, sigma 0.02, 500 replications each, seeds 980000 + 10000 i), bound 0.0792 per design; capped is the rule,
uncapped (`windows=1`) is the control on the same seeds; no replication lacked a test:

| Design | Factor, T, h, rebalance | mean n | mean nu | Capped | Bound | Uncapped control | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | momentum 60/5, 400, 40, 5 | 60.0 | 3 | 0.0580 | 0.0792 | 0.0580 | pass |
| D2 | momentum 60/5, 400, 60, 5 | 56.0 | 2 | 0.0580 | 0.0792 | 0.0860 | pass |
| D3 | low_volatility, 400, 60, 5 | 66.0 | 2 | 0.0340 | 0.0792 | 0.0580 | pass |
| D4 | momentum 60/5, 600, 60, 10 | 48.0 | 4 | 0.0400 | 0.0792 | 0.0560 | pass |
| D5 | momentum 60/5, 800, 120, 5 | 124.0 | 2 | 0.0540 | 0.0792 | 0.0660 | pass |
| D6 | momentum 60/5, 400, 20, 1 | 320.0 | 8 | 0.0520 | 0.0792 | 0.0740 | pass |
| D7 | momentum default (120/5), 500, 60, 5 | 64.0 | 2 | 0.0580 | 0.0792 | 0.1160 | pass |
| D8 | momentum 60/5, 600, 60, 5, training window only | 60.0 | 2 | 0.0400 | 0.0792 | 0.0660 | pass |
| Pooled | 8 designs, 4,000 replications | | | 0.0493 | 0.0603 | 0.0725 | pass |

Lower side (rates below nominal): D3 0.034, D4 0.040 and D8 0.040 are below 0.05; at 500 replications the MC se is 0.0097, so each is
about 1 to 1.7 se below nominal and none is distinguishable from nominal alone, but the pooled capped rate 0.0493 is not above nominal
either. The one-sided check of conservativeness was not pre-registered and is not claimed.

E5 power (informational, 200 replications, planted drift sd 0.002, data-dependent; null seeds 990000+, drift seeds 991000+):
h = 60, rebalance = 5 (K = 12): raw capped 0.160, raw uncapped 0.340; size-adjusted (own empirical 5 % |t| critical value from 200
null replications: capped 4.11, uncapped 2.43) capped 0.190, uncapped 0.350. h = 20, rebalance = 1 (K = 20): raw capped 0.560, raw
uncapped 0.635; size-adjusted (crit 2.09 and 2.17) capped 0.615, uncapped 0.605. So the cap costs power at h = 60 and about nothing
after size adjustment at h = 20, rebalance = 1; the size-adjusted figures rest on 200-replication critical values (rough).

E6 engine (`test_E6_*`): pass. A training window with n = 23 < 2K = 24 (h = 60, rebalance = 5) shows null train t, p and Holm p and its
note, while the same row's full sample (n = 39) shows a test with nu 1; the rows without a train test leave `family_size` (it equals
the number of rows with a training p) and Holm over the tested rows equals `multipletests` on them; with h = 120 every window has
n < 2K, the selected row reports null p without error and `family_size` is 0. T-044's designs (K <= 4, cap not binding, h in 1, 5, 20
on a 700-session panel) give t and p equal to the independent double loop at the T-044 nu for the full, training and holdout windows.
The existing seed-0 pin (train n = 120, nu 9, t 3.937, Holm 0.0205) and the 30-seed Holm < 0.05 test pass unchanged.

E7 mutation probe (script `outputs\tasks\T-045\probes\e7_mutations.py`, run on in-memory copies of `factors.py`; baseline 0 failures;
the tracked tree was not edited): every mutation fails E1, E2 or E6.

| Mutation | Failing tests | Caught by |
| --- | --- | --- |
| `n // windows` | 5 | E1, E2 |
| `n // (2*windows + 1)` | 5 | E1, E2 |
| `max` for `min` | 10 | E1, E2 |
| `lag` for `lag + 1` in `run` (literal) | 2 (ValueError for h <= rebalance) | E6 |
| `max(1, lag)` for `lag + 1` in `run` | 1 | E6 |
| full-sample n for the training window | 1 | E6 |
| floor at nu = 1 | 5 | E1, E6 |

E8: no passing test pins a defective output; no strict xfail was added or removed (one strict xfail, the Newey-West J9, remains); the
long tests carry `pytest.mark.timeout` (E2 grid 1800 s, each E3 design 1800 s, each E4 design and the pooled test 3600 s, E5 3600 s).
Not yet run: the full suite (the director runs it after review).

## Results note after review (implementer, 2026-11-04; RR1-RR8 applied; nothing above is rewritten)
- RR5: `test_RR5a_*` (cap uses finite n with NaN points at `windows` 6), `test_RR5b_*` (planted-drift design, seed 973003: the selected
  row is the largest `|train_ic_mean|` and has no training test while 4 of 6 rows have one), `test_RR5c_*` (a holdout-only missing
  test keeps its note). They pass on the unmutated code; the extended E7 probe shows M01 fails RR5a, M07 fails RR5b (and RR1), M14
  fails RR5c (and RR6). Stamp `20261104T135506036Z_a311dd_98dfb38c`.
- RR6: `inference_note` is now `"training: <note>"`, `"holdout: <note>"` or both joined by `"; "`, null when neither window has a note;
  the full-sample note is not in the column. `test_RR6_*` failed first (stamp 135118834).
- RR1: new summary key `strongest_inference_note` (the selected row's `inference_note`, null when both windows have a test);
  `test_RR1_*` failed first. No existing contract test enumerated the summary keys; none changed.
- Text (RR1-RR4, RR8): module docstring (Inference, Calibration, new Selection and the Holm family paragraphs), `ewc_mean` docstring,
  `SPEC.limitations` and `ic_inference_policy`. Superseded sentences were replaced: "keeps the variance bias stable" now says the ratio
  is 0.66 to 0.90, "exact predictions" is "approximate predictions", the 200-replication power clause is replaced by stamp 441564, the
  4.93 % pooled figure is no longer the headline (5.39 % [5.04, 5.76], stamp 857d88, is). The two outside-pre-registration
  measurements (Student-t3 6.47 %, N = 6 6.37 %, stamp 5d6597) are marked as such. B-1a is stated closed only for the measured N = 20
  Gaussian designs at about 5.4 %. Stamp ids cited in the text: 857d88, 5d6597, 441564, 826669, 7ca2e5, 078812 (review runs) and
  ded151, 57eabf, 15df20 (this task's E3, E4, E2 stamps).
- Needles: `test_T017_F2_*` and the other text-reading tests pass unchanged; no needle was loosened. The T-044 long-overlap figures
  (8.0 / 7.0 / 8.0 %, 20.0 / 28.6 / 12.0 %) stay in the texts, labelled as measured before the cap.
- Small note: the module docstring cites the 2,915-cell grid as run (stamp 15df20) and the reviewer's wider grid (7ca2e5) beside it.

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `88907b5` | Claude Code / Opus 5.5 `egx-reviewer` (independent; implementer Sonnet 5.5). Text saved by the director: `outputs\tasks\T-045\review\REVIEW_1.md` | **ACCEPT_WITH_CHANGES; no code defect.** F1 M an untested row wins selection, undisclosed (76.9 % on one null design); F2 M a 200-replication power figure in the text; F3 M no warning that a long-horizon non-rejection is not evidence of no effect; F4 M nu = 1 rows shrink other rows' Holm power, undisclosed; F5 L "exact predictions"; F6 L grid and per-design figures read too strong; F7 L three surviving mutations; F8 L record mismatches; F9 L the note does not name the window. Rule, K, wiring, size claims and Holm validity confirmed. | Rulings RR1–RR8 below; fixes handed back to the implementer. |
| `98dfb38` (changed lines `def7dd9..98dfb38`) | Claude Code / Opus 5.5 (T-045 director; implementer Sonnet 5.5) | **ACCEPT, with one director text correction (`656ab94`, RR9).** Code limited to `inference_note` and `strongest_inference_note`; figures match the stamps; M01, M07, M14 caught. | No further Opus cycle. |
| `656ab94` (range `def7dd9..656ab94`; the last commit is the director's) | Claude Code / Sonnet 5.5 `egx-code-reviewer` (read-only) | **ACCEPT_WITH_CHANGES; all LOW.** 1 `strongest_inference_note` could become NaN under pandas 3; 2 `test_RR6` passes with no training-only row, `test_RR5c` does not check the prefix; 3 the task file still says 0.66 to 0.90 in two places. | RR9 below. |
| `df26a14` (range `656ab94..df26a14`, tests only; author Opus 5.5) | Claude Code / Sonnet 5.5 `egx-code-reviewer` (read-only, static) | **ACCEPT.** Nothing under `src/` changed; no assertion weakened; the new test is not vacuous. Optional, not taken: `"for 8 overlapping windows" in note` would be tighter than `"8" in note`. | No change; `df26a14` is the last code or test change, stamped by 92712d at `b5e92bd`. |

## Director rulings after review (2026-11-04; appended; R1–R6 and E1–E8 above are not rewritten)
- RR1 (F1). Selection stays out of scope. The text states that the selected row may have no test or nu = 1, because long
  horizons have noisier means and selection is on `|train_ic_mean|`, and gives the measured figures. New summary key
  `strongest_inference_note`: null when the selected row has both a training and a holdout test, otherwise that row's note(s). This
  is the only addition to R2's "no new column" (it is a summary key, not a column). The selection flaw is a named follow-up, **S-1**,
  for the owner.
- RR2 (F2, F3). The h = 20, rebalance = 1 size-adjusted clause and "about nothing" are withdrawn: the text cites stamp 441564 (fresh, 4000
  null and 2000 drift replications): h = 60, rebalance = 5 size-adjusted 21.6 % against 37.5 % at drift sd 0.002, 47.3 % against 81.9 %
  at 0.003; h = 20, rebalance = 1 57.0 % against 62.5 %. The text states plainly that **a long-horizon non-rejection is not evidence of
  no effect**, and that on that generator the uncapped test was already near size (null 5.25 %), so the cost bought little there. The
  E5 record above stays; it is labelled 200-replication and superseded for text purposes.
- RR3 (F4). Disclosed, with the figures (46.2 % against 53.2 %; best row's Holm p 1.33 times larger). nu = 1 rows stay in the family:
  changing that needs a new pre-registration. FWER validity is stated with stamp 826669.
- RR4 (F5, F6, INFO). "exact predictions" becomes "approximate predictions" (the variance ratio is exact, the rate is a pure-scale
  approximation). The grid is stated as run, citing stamp 7ca2e5. Per-design figures state T and replications. The headline size figure
  is the fresh one: 5.39 % [5.04, 5.76] pooled over D2, D5, D7 at 5000 replications each, stamp 857d88, against 7.72 % uncapped.
  "Stable" becomes the range 0.66 to 0.90. D3 3.4 % and D8 4.0 % are not presented as conservative (fresh 5.03 % and 6.10 %). The text
  states that T-044's h = 120, T = 400 design now has no test (n = 44 < 48). This task's "about 1/24" derivation line stays as written; it
  is an upper bound.
- RR5 (F7). Three tests, written first and failing on the mutation: cap uses finite n when NaN points exist with `windows > 1`; selection
  picks the largest `|train_ic_mean|` even when that row has no test and other rows do; a holdout note is not lost.
- RR6 (F9). `inference_note` names the window ("training: ...", "holdout: ...") and keeps both when both fire. The full-sample note may
  stay out of this column. Pin it.
- RR7 (F8). Record corrections are appended in Observations; the Checks rows are not rewritten.
- RR8 (B-1a status). All pre-registered criteria are met. **B-1a closes for the measured N = 20 Gaussian designs, at about 5.4 %, not exactly 5 %.
  It is not closed for fat tails (Student-t3, D2: 6.47 % [5.64, 7.40], interval excludes 5 %), for N = 6 (6.37 %), or for panels not
  measured (common factor, slowly varying true IC, name-level gaps).** The text states this, cites stamp 5d6597 and marks those two
  measurements as outside the pre-registration. Rule constants and bounds are unchanged; version stays `/5`.
- RR9 (2026-11-05, line review of `656ab94`). Correction to RR4: "0.66 to 0.90" was the director's error, not a general range (K = 4, n = 64 gives
  0.937). The claim is a floor of 0.66, against 0.26 uncapped at (44, 24); the wording in RR4 and in the Results note stands as history and
  `factors.py` carries the floor. Finding 1: no change, pandas 2.3.3 is installed, no upgrade is in scope, and `test_RR1` would catch a NaN. Finding 2:
  tests tightened and a training-only case added.

## Log (newest first)
- 2026-11-05 Claude Code / Opus 5.5 (director): merged at b5bf39c, tree equal to the task tip; both acceptance stamps PASS there (54d816, b035a8);
  task DONE. Not pushed.
- 2026-11-05 Claude Code / Opus 5.5 (director): owner said "Yes, merge it"; gates checked: main checkout clean, integration head e777919 is the
  merge base, the last code or test commit df26a14 is reviewed and stamped.
- 2026-11-05 Claude Code / Opus 5.5 (director): full suite PASS at b5e92bd (stamp 92712d). All 165 tests that failed in the run on 656ab94
  pass with no code change, which supports the console-loss diagnosis in Observations. Not merged: integration waits for the owner.
- 2026-11-05 Claude Code / Opus 5.5 (director): text correction 656ab94, line review recorded, RR9 appended, tests tightened; the full-suite
  run on 656ab94 ended without a stamp (Observations), so the suite is rerun on the final tree.
- 2026-11-04 Claude Code / Sonnet 5.5 (implementer): RR1-RR8 applied. wip tests 8898e76 (RR6 and RR1 failed first), code and text
  98dfb38 (the last code-changing commit); extended E7 probe 10 of 10 mutations fail; four factors files (142 tests: 141 passed,
  1 strict xfail) and the five caller files (94 passed) PASS on clean 98dfb38. Full suite not run. Not pushed or merged.
- 2026-11-04 Claude Code / Opus 5.5 (director): review saved; rulings RR1–RR8 appended; fixes handed back to the implementer.
- 2026-11-04 Claude Code / Sonnet 5.5 (implementer): R1-R6 implemented in `factors.py` (commit 93919d8, text in 88907b5, the last
  code-changing commit); E1 and E6 tests written first and failing on the old `ewc_mean` (stamp 104954056); E2-E5 measured, all within
  the pre-registered bounds; E7 probe run; four factors files and the five caller files stamped PASS on clean 88907b5. Nothing was
  pushed or merged. The R5 text reports the stamped numbers, labels the T-044 figures as measured before the cap, and says the
  criteria were met on the designs measured only; it does not call B-1a closed.
- 2026-11-04 Claude Code / Opus 5.5 (director): task pre-registered from the owner's two decisions; no capped result on the
  acceptance designs or seeds exists. Hand-over to the implementer follows the commit of this file.

## Next action
None on this task. The owner decides S-1 (selection), any push, and whether worktrees `T-045` and `T-045-check` are removed.
(Before the hand-over this line read: Implementer: reproduce first (E1 fails on the current `ewc_mean`, FAIL stamp), then R1–R6, then E3–E5 numbers, then stamps.)
