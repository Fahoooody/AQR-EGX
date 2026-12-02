# T-145 — Phase 3: JKP-aligned factor library, journal-grade econometrics, EGX crash-warning model

Status: DONE (on task/T-145; not integrated, not pushed). All results are RESEARCH_ONLY.
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktree: C:/Users/mofah/Desktop/AQR-EGX-wt/T-145 (integration branch for T-143, T-144, T-145b, T-145c)
Branch: task/T-145
Base: task/T-143 f04587b; merged task/T-144, task/T-145b (B9), task/T-143 review fixes (B19), task/T-145c (B10)
Resources: test-home; research venv `C:\Users\mofah\AppData\Local\egx-research-py312` (-Python); lakehouse_v2.

## What was built

- B9 (Sonnet, 61a1d46) `quant/asset_pricing.py`: Fama-MacBeth (linearmodels, NW), Shanken (1992) correction, GRS
  (1989), two-way FE (pyfixest), MCS/SPA (arch), quantile sorts with NW and EWC t. The worker corrected two formulas the
  lead's brief had wrong (GRS with the MLE residual covariance is (T−N−K)/N·α'Σ⁻¹α/(1+μ'Ω⁻¹μ); Shanken's Σ_f term is
  divided by T); a 400-run Monte Carlo confirms GRS size. Accepted by the lead.
- B8 (Sonnet, f3a9d97, month-end fix 6643115) `quant/egx_factors.py`: PIT characteristics (ret_12_1, ret_1_0,
  rvol_252d, zero_trades_252d, ami_252d, beta_dimson_252d with lags −2..+2, beta_fx_252d; size/be_me/ope_be/at_gr1
  wired but empty), forward returns, sorts + Fama-MacBeth; CLI `egxlab research factors`. Month-end observation =
  last bar in the month's last 5 sessions.
- B10 (Sonnet, aa4519a) `research/crash_warning.py`: `LAKEHOUSE_EW_PROXY` (not EGX30), crash/1 labels, GARCH(1,1)
  recursion written to avoid arch's full-sample backcast, filtered (never smoothed) Markov regimes, breadth, FX stress,
  aggregate Amihud; walk-forward logistic and a fixed threshold rule with 60-session embargo; Wilson intervals.

## Canonical data

Snapshot `lakehouse_v2/derived/research_snapshot_20261202T060342691631Z`, snapshot_sha256
`e51e63d1fd5deaad4d41b3a67c4495f82e3c0e507058df1a1825c1710810c250` (consensus/3 after review fixes). A later snapshot
`research_snapshot_20261202T062826091248Z` has identical content (same sha) and lists all 5 exclusions; downstream
phases pass the canonical one explicitly.

## Results (monthly, excess over T-bill; NW t for Q5−Q1, FM t for λ)

| characteristic | tier | assets | months | Q5−Q1 (NW t) | FM λ (t) |
|---|---|---|---|---|---|
| ret_12_1 | B | 177 | 26 | +0.08% (0.10) | +0.45% (2.27) |
| ret_12_1 | C | 213 | 302 | −0.01% (−0.02) | +0.05% (0.23) |
| ret_1_0 | B | 194 | 36 | −2.86% (−4.09) | −1.13% (−4.53) |
| ret_1_0 | C | 217 | 311 | +0.14% (0.24) | +0.06% (0.27) |
| rvol_252d | B | 177 | 26 | +0.34% (0.32) | +0.07% (0.30) |
| rvol_252d | C | 213 | 302 | +1.30% (1.87) | +0.43% (1.77) |
| zero_trades_252d | B | 177 | 26 | +2.03% (1.55) | +0.43% (1.59) |
| zero_trades_252d | C | 213 | 302 | +0.15% (0.21) | +0.17% (0.77) |
| ami_252d | B | 187 | 32 | +2.82% (1.91) | +0.93% (2.40) |
| ami_252d | C | 214 | 287 | +1.75% (2.29) | +0.64% (2.56) |
| beta_dimson_252d | B | 184 | 28 | −0.84% (−2.03) | −0.04% (−0.34) |
| beta_dimson_252d | C | 213 | 304 | −0.37% (−0.26) | −0.13% (−0.27) |
| beta_fx_252d | B | 184 | 28 | −1.28% (−1.88) | −0.52% (−2.09) |
| beta_fx_252d | C | 214 | 299 | −0.70% (−1.21) | −0.19% (−1.03) |

Tier B (two or more agreeing sources) only exists from 2023-10, so it rests on 26–37 months; tier C reaches back to
2000 on Yahoo-only history. Read as preliminary: short-term reversal in the recent multi-source sample and an
illiquidity (Amihud) premium in both samples are the strongest signals; none is adjusted for multiple testing here
(T-148 applies DSR/PBO/MCS). Size, value, profitability and investment are empty: statements cover one company and
vendor share counts are only known from 2026-11-30.

Crash warning (15% drawdown within 60 sessions): 2008-01..2023-09, 20 episodes — logistic recall 3/20 (Wilson 0.05–
0.36), AUC 0.42, Brier 0.248 vs baseline 0.205; threshold rule 4/20, AUC 0.52. 2023-10..present: 2 episodes, none
caught. Conclusion: no out-of-sample skill on this proxy; too few episodes for significance.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 06:46 | PASS | `66431151` | `egxlab research crash-warning --snapshot …060342691631Z` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T064619974Z_965454_66431151/stamp.json>) |
| 2026-12-02 06:45 | PASS | `66431151` | `egxlab research factors --min-tier C` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T064531677Z_b5d490_66431151/stamp.json>) |
| 2026-12-02 06:45 | PASS | `66431151` | `egxlab research factors --min-tier B` | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T064511059Z_5ff7cd_66431151/stamp.json>) |
| 2026-12-02 06:28 | PASS | `66431151` | `egxlab lakehouse snapshot` (062826091248Z, 5 exclusions) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T062821505Z_2c8ab9_66431151/stamp.json>) |
| 2026-12-02 06:27 | PASS | `0af3f34f` + month-end fix (committed 6643115) | test_egx_factors.py | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T062751196Z_694468_0af3f34f/stamp.json>) |
| 2026-12-02 06:26 | PASS | `0af3f34f` | exclude 3 superseded IMF batches | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T062629132Z_dd0a6a_0af3f34f/stamp.json>) |
| 2026-12-02 06:24 | PASS | `0af3f34f` | combined lakehouse/filings/sentiment/asset-pricing/factors/crash tests | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-145/runs/20261202T062413294Z_3c2918_0af3f34f/stamp.json>) |

## Limitations

- Equal-weighted market (no PIT market cap); delisted names without a next-month return are NaN (no delisting returns);
  no winsorisation (FM uses rank z-scores).
- The crash model's FX stress is derived from the snapshot's USD returns; GDR premium omitted (74 days only).

## Next action

T-148 model lab and factor R&D on the canonical snapshot (DSR/PBO/MCS over every trial), then T-150 paper.
