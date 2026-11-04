# T-045 — Size-first cap on EWC cosine terms at long overlap (B-1a)

Status: PRE-REGISTERED (no result of this rule on the acceptance designs or seeds exists yet)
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
- 2026-11-04 Claude Code / Opus 5.5 (director): task pre-registered from the owner's two decisions; no capped result on the
  acceptance designs or seeds exists. Hand-over to the implementer follows the commit of this file.

## Next action
Implementer: reproduce first (E1 fails on the current `ewc_mean`, FAIL stamp), then R1–R6, then E3–E5 numbers, then stamps.
