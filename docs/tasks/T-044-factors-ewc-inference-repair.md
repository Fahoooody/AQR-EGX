# T-044 — Repair of the factors HAC calibration defect (B-1 / T-010 F-2) with the EWC test

Status: IN PROGRESS (pre-registered; implementation not started)
Writer: Claude Code / Opus 5.5 (director) for this pre-registration; then Claude Code / Sonnet 5.5 (implementer, sole
writer of this worktree) from the hand-over recorded in the Log
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-044   Branch: task/T-044   Base: fc01c74 (integration head, T-028 accepted)
Resources: test-home
Frontend checks: not needed (no file under `web/` is touched; no `web/` file reads the changed keys)

## Goal
Replace the inference the factors engine reports for the mean IC — today a Newey–West (Bartlett) t with lag
`ceil(h/rebalance) - 1` and a t(n-1) reference, measured to reject a true zero-mean IC 14.58 % of the time at nominal
5 % (T-010 F-2, J9) — with the equal-weighted cosine (EWC) test recommended by Lazarus, Lewis, Stock & Watson (2018),
and show by pre-declared simulations whether the new test is calibrated. Nothing here is investment validation; no EGX
data is used.

## Source (paper-pinned)
Lazarus, E., Lewis, D. J., Stock, J. H. & Watson, M. W. (2018), "HAR Inference: Recommendations for Practice",
Journal of Business & Economic Statistics 36(4), 541–559. Authors' accepted manuscript (14 July 2018), UCL Discovery
`https://discovery.ucl.ac.uk/10160486/1/har_JBES_v8.pdf`, saved as
`outputs\tasks\T-044\sources\LLSW2018_har_JBES_v8.pdf` (970,916 bytes, SHA-256
`8175998586eb78737eaafd6e1053d708a213d5bed31cd749a630a41c71131b6f`, retrieved 2026-11-04 04:07 UTC). Pinned items:
- eq. (10), manuscript p. 10: `Ω̂_EWC = (1/B) Σ_{j=1..B} Λ̂_j Λ̂_j'`, `Λ̂_j = sqrt(2/T) Σ_{t=1..T} ẑ_t cos[π j (t − 1/2)/T]`
  (Type II discrete cosine transform).
- eq. (4), p. 5: `ν = 0.4 T^(2/3)` cosine terms (B = ν); footnote 3: "For EWP/EWC ... we round down ν".
- p. 5: the fixed-b null distribution of the EWC t-ratio is Student `t_ν` (Müller 2004).
Not in scope: the NW fixed-b alternative (rule (3)), the F/Wald form, EWP.

## Scope
Editable: `src/egxlab/quant/factors.py`; `tests/unit/test_quant_factors_independent.py`;
`tests/unit/test_quant_research_inference.py`; a new `tests/unit/test_quant_factors_ewc.py`; this file.
Read only: everything else. Not touched: T-037 (another worker), `web/`, every other engine.
Out of scope: factor definitions, forward returns, Spearman IC, the train/holdout split, Holm itself, exposures,
`long_short`, B-2, B-3, real data, installs, push, integration.

## Specification (director rulings, fixed before any EWC number was computed)
- R1 New function `ewc_mean(ic)` in `factors.py`: on the finite IC points `x_1..x_n` (NaN dropped as today):
  `nu = floor(0.4 * n ** (2/3))`; `lam_j = sqrt(2/n) * sum_t (x_t - mean) * cos(pi * j * (t - 0.5) / n)`, `j = 1..nu`;
  `omega = mean_j lam_j**2`; `se = sqrt(omega / n)`; `t = mean / se`; two-sided `p = 2 * t_nu.sf(|t|)`. (Demeaning does
  not change `lam_j` for `j >= 1`; it is kept for numerical clarity.) Returns the same keys as `hac_mean` except `lag`,
  plus `df` (= nu) and `method` = `"EWC"`. With `n < 2` no t (existing note). With `nu < 1` (n <= 3) no HAR t and a
  note saying so. A rounding guard (`nu` computed with a tiny tolerance so that e.g. n = 125 gives nu = 10, not 9) is
  allowed and must be tested. No minimum-sample cut-off beyond that; no clamping of `nu`.
- R2 The engine (`run`) reports EWC for every inference column that today comes from `hac_mean`: `ic_t_hac`, `ic_p_hac`,
  `train_ic_t_hac`, `train_ic_p_hac`, `holdout_ic_t_hac` and the summary `strongest_*_t_hac` / `*_p_hac` keys keep
  their names (EWC is a heteroskedasticity- and autocorrelation-robust test) and change meaning. Holm adjusts the
  training EWC p-values. The column `hac_lag` is replaced by `hac_df`, `train_hac_df`, `holdout_hac_df` (nu per window);
  the summary key `ic_lag_policy` is replaced by `ic_inference_policy` stating the method, the nu rule and the source.
  EWC is applied whether or not horizons overlap; the iid t (`ic_t`) and the `overlap` label stay.
- R3 `hac_mean` and `overlap_lag` stay unchanged and exported (Newey–West, P010-conformant): they are no longer used for
  the engine's reported p-values. Their tests (J3, P010, edge cases) stay. The J9 tests measure `hac_mean` and stay as
  they are, **including the strict xfail**: the Newey–West estimator is still liberal; that record is not converted.
- R4 `VERSION = "factor-evaluation/4"` (reported p-values change). Every test pin of the version moves to `/4`.
- R5 Text: module docstring, `hac_mean` / `ewc_mean` docstrings and `SPEC.limitations` state the method, the source,
  the measured calibration (numbers from the stamp of this task, never guessed), that `nu` does not depend on `h` and
  that calibration is established only for the designs below; `test_T017_F2_...` is updated to read the new text
  (the 14.58 / 12.8 figures stay, attributed to the retained Newey–West estimator).
- R6 Tests that pin old engine output (`hac_lag` columns, `|HAC t| ≈ |iid t|` at lag 0, the A5–A10 own-pipeline oracle)
  move to the new columns; the A5–A10 oracle computes EWC with its own independent code (below), never by calling
  `ewc_mean`.

## Pre-registered acceptance (declared 2026-11-04 before any EWC result exists)
Independent oracle: `scipy.fft.dct(z, type=2, norm="ortho")[1:nu+1]` equals `lam_j` (scipy's orthonormal DCT-II is
`sqrt(2/n) sum z_t cos(pi k (2t+1) / (2n))` for `k >= 1`, zero-indexed `t`), plus a literal double-loop transcription of
eq. (10); neither calls `ewc_mean`.
- E1 Conformance: `ewc_mean`'s `lam`, `omega`, `se`, `t`, `p`, `df` equal both oracles (rel 1e-10) on random series,
  n ∈ {4, 5, 20, 64, 125, 300}; `nu` equals `floor(0.4 n^(2/3))` with the rounding case n = 125 → 10 and n = 3 → 0.
- E2 Planted mutations must each fail E1 (a probe, recorded, not committed as a test): `t` instead of `t - 0.5`; `nu`
  rounded up; normal instead of `t_nu`; `B` divisor `nu + 1`.
- E3 Exactness on iid Gaussian ICs (the fixed-b result is exact there): 20,000 replications each for n = 20 and n = 64,
  seeds 940000+: 5 % rejection within `0.05 ± 3 sqrt(0.05·0.95/20000)` = [0.0454, 0.0546].
- E4 J9 design, declared bound unchanged (momentum 60/5, T = 400, N = 20, h = 20, rebalance = 5, 240 replications,
  seeds 910000+): EWC 5 % rejection `<= 0.128`. A new passing test; the Newey–West J9 xfail stays.
- E5 Fresh-seed calibration, stricter: same panel design, 1000 replications, seeds 930000+, for `momentum` and for
  `low_volatility` separately: EWC 5 % rejection `<= 0.05 + 3 sqrt(0.05·0.95/1000)` = 0.0707. Lower side reported,
  not a criterion.
- E6 Informational only (no pass/fail beyond 0 < rate < 0.5): reversal T = 400 (30 reps), momentum T = 160 (40 reps,
  about 20 IC points, nu = 2), and power on a planted-IC panel versus the Newey–West t (rates printed).
- E7 Engine: the existing planted-effect, split-isolation, later-data and Holm-family tests pass with EWC (a planted
  effect still reaches the stated significance; if one does not, report it — never weaken the planted effect or the
  threshold to make it pass).
- E8 No passing test pins a defective output; no strict xfail is removed (the NW J9 xfail stays).
- Stamps PASS on committed clean trees for: the three factors test files; `tests/unit/test_quant_study.py`,
  `tests/unit/test_quant_study_t006.py`, `tests/unit/test_api_quant.py`, `tests/unit/test_quant_verification.py` (callers
  that run every engine and pin versions/ids).
If E4 or E5 fails, the failure is recorded with its number, the reported inference still switches to EWC only if the
director and reviewer judge it strictly better than Newey–West on the same seeds, and B-1 stays OPEN.

## Owner decisions
- 2026-11-04 "Yes, take B-1" — owner (chat), in reply to "Shall we take B-1 (HAC calibration) next?". This reopens the
  2026-10-31 decision D-d option (a) ("disclose only") recorded in T-017.
- 2026-11-04 "EWC test (Recommended)" — owner (chat), choosing the repair among: EWC (LLSW 2018, nu = floor(0.4 n^(2/3)),
  t_nu, bump factor-evaluation/3 -> /4); Newey–West with 1.3 sqrt(n) and Kiefer–Vogelsang fixed-b critical values; keep
  disclosure only.
- 2026-11-04 "Yes, download it" — owner (chat), permitting the download of the method's source paper so conformance
  can be checked against it.
- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), quoted in T-028.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-04 04:06 UTC | A first download from `nber.org/.../w23285.pdf` was the wrong paper (Acemoglu–Restrepo, "Robots and Jobs"; the director misremembered the number). Kept, renamed `MISTAKEN_DOWNLOAD_Acemoglu_Restrepo_w23285_not_a_source.pdf`, not used; the owner may delete it. | Claude Code / Opus 5.5 | `outputs\tasks\T-044\sources\` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-04 Claude Code / Opus 5.5 (director): task pre-registered from the owner's three decisions; source saved and
  hashed; implementation to be handed to Sonnet 5.5.

## Next action
Implementer (Sonnet 5.5): reproduce first (E1/E3 tests fail without `ewc_mean`), implement R1–R6, run E2 as a probe,
stamp, commit, report the E3–E6 numbers.
