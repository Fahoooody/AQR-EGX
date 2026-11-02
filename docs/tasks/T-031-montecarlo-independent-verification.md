# T-031 — Independent paper-pinned verification of the Monte Carlo risk engine (`montecarlo-risk/1`)

Status: REVIEW
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-031   Branch: task/T-031   Base: 9ce59643 (full sha: `git rev-parse 9ce59643`)
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Verify independently of the module's own tests that `src/egxlab/quant/montecarlo.py` (`montecarlo-risk/1`) simulates the
processes it declares, with exact lognormal/binomial/analytic oracles, declared Monte Carlo acceptance bands, planted
mutations, and refusal/labelling checks. Engine code is read only; a defect becomes a strict xfail plus a report.

## Source pins (read for the specification only; default-suite tests never open them)

| Id | Source | SHA-256 (recomputed = register) | What it genuinely supports |
| --- | --- | --- | --- |
| P001 | Metropolis & Ulam (1949), "The Monte Carlo Method", JASA 44(247):335-341 (text layer) | `c5ea659721e67d4d5b84fbc375f08a349cf18ac09872ef39d1c0ef0f5db931a1` | An estimate from a finite number of simulated trials is "never confined within given limits with certainty, but only ... with great probability" (printed p. 336, PDF p. 3); the process is sampled from stated probabilities (p. 337, PDF p. 4); a draw with a prescribed density is `y = g(x)` of a uniform draw (p. 340, PDF p. 7); the sampling-error estimate "would be of great practical importance" but is not given in general (p. 341, PDF p. 8). It supports: separate sampling error from model error, declare acceptance bands, seed. It gives NO standard-error formula, estimator or acceptance rule: those are my own derivations. |
| P003 | Uhlenbeck & Ornstein (1930), Phys. Rev. 36:823 (text layer, OCR-noisy) | `3b9d4f5cd6cceb1cbb4bdff132844a889d6622ddf87decd0e0207c028b81ee35` | Einstein's free-particle displacement is Gaussian with mean square `s^2 = 2Dt`, linear in time (PDF p. 1, eq. (1); density eq. (7), PDF p. 3). Pinned ONLY for "a sum of independent Gaussian increments is Gaussian with variance linear in the number of steps" (the aggregation test). Not an equity model; the paper's Ornstein-Uhlenbeck mean reversion is not used by this engine. |
| P027 | Black & Scholes (1973), J. Political Economy 81(3):637-654 (image-only PDF; read on page renders) | `6dae2f2f588aa9f296d01f8f3817a848c67171fcf82662cd86140052a6304794` | Assumption (b), printed p. 640 (PDF p. 5): the stock price follows a random walk in continuous time with variance rate proportional to the square of the price, so the distribution of prices at the end of any finite interval is lognormal; the variance rate of the return is constant. Footnotes 1-2, printed p. 639 (PDF p. 4): variance rate and expected-return rate as limits of per-interval variance and mean divided by interval length. The paper does NOT state `ln S_T ~ N(ln S_0 + (mu - sigma^2/2)T, sigma^2 T)` nor `E[S_T] = S_0 e^{mu T}`; I derive these. The risk-neutral pricing result of P027 is NOT used and the engine disclaims it. |

## Frozen specification (before any engine output was compared)

Parametric generators (`parametric_normal`, `parametric_t`):
- Input: complete usable rows of simple returns (no NaN, none withheld). `m` = sample mean of `ln(1+r)` per asset,
  `S` = sample covariance (ddof 1). Step simple return = `exp(m + z) - 1`, `z ~ N(0,S)` i.i.d. over steps and paths.
  AQR CONVENTION (no paper equation): the estimated mean of LOG returns is the log-drift directly, so it is NOT
  corrected again by `-sigma^2/2`; equivalently the implied expected-return rate is `m + sigma^2/2` per session.
- Derived consequences: one asset `ln(W_T/W_0) ~ N(h m, h s^2)`, `E[W_T/W_0] = exp(h (m + s^2/2))`, variance
  `exp(2hm + h s^2)(exp(h s^2) - 1)`; portfolios (buy and hold): `E = sum_i w_i exp(h(m_i + s_i^2/2))`,
  `Cov(ratio_i, ratio_j) = exp(h(m_i+m_j) + h(s_i^2+s_j^2)/2)(exp(h c_ij) - 1)`.
- Student-t: `z = N(0,S) * sqrt(df/chi2_df) * sqrt((df-2)/df)`; marginal = location-scale t with the SAME variance;
  one chi-square shared across assets (multivariate t).
- `PPY = 252` sessions per year; `vol_ann = sqrt(diag S) * sqrt(252)`; daily cash rate `(1+r)^(1/252) - 1`.
Bootstrap (`historical_block`): stationary bootstrap restricted to gap-free runs: block length Geometric(1/block_len)
(mean `block_len`), start uniform over usable rows, block truncated at its run end and at the horizon. Derivation: a new
block starts at every step `t >= 1` with probability `p = 1/block_len` (memoryless), so expected joins per path
`= 1 + (H-1) p` away from truncation; the lag-1 autocorrelation of a bootstrapped series is `(1-p) rho_1`.
Portfolio: buy and hold or constant-mix rebalance; initial purchase cost `c0 = fee*n_held + bps*sum(w)*V` (fee EGP 2 per
order, OWNER_MODEL; assumed spread/slippage); `W_0 = V - c0`; terminal return `= W_T / V - 1` (cost included).
Risk numbers: loss-positive empirical VaR = `-quantile_{1-level}` (linear interpolation), ES = `-mean(x <= q)`.
Refusals: no seed; `n_paths*horizon*assets > 20,000,000`; custom weights of wrong length or non-positive sum; parameter
bounds of `validate_params`; fewer than `max(30, 2n)` complete rows for parametric; no usable run for the bootstrap.
Variance reduction: none is declared. The engine must draw independently (no antithetic pairing).

## Declared acceptance bands and their false-alarm rates

- Moment/quantile/probability checks: `|estimate - truth| <= 4 SE_theory`, with `SE_theory` from the exact distribution
  (not from the sample). Two-sided normal 4-sigma false-alarm probability = 6.3e-5 per check for a fresh seed. Seeds are
  fixed, so each test is deterministic and a pass is reproducible; a family of 5 comparisons has at most 3.2e-4.
- Two independent-simulation comparisons (engine vs my own numpy GBM): `|difference| <= 4 sqrt(SE1^2 + SE2^2)`.
- Hand/analytic identities: `rel=1e-12`; scaling invariances: `rel=1e-9`.
- This is software conformance of the sampling distribution under stated assumptions only. Calibration of the process to
  real EGX data, parameter-uncertainty coverage and any forecasting claim are NOT ESTABLISHED and not tested.

## Scope

Editable: `tests/unit/test_quant_montecarlo_independent.py` (new); this file.
Read only: `src/egxlab/quant/montecarlo.py`, `tests/unit/test_quant_montecarlo.py`, `src/egxlab/quant/{workbench,panel,costs}.py`, P001/P003/P027.
Out of scope: any `src/` change, other engines, integration, push, real data, dependencies.

## Acceptance

All checks from this worktree root:
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-031 -CommandLine "python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX"`

- [x] GBM moments, quantiles, variance of `ln W_T` and breach probabilities vs exact lognormal within 4 SE (single asset, portfolio, t).
- [x] Aggregation: `Var ln(W_k/W_0)` and the mean path in k, for several k.
- [x] Seed reproducibility, seed independence, no hidden global RNG state, no antithetic pairing.
- [x] Price-scale invariance; initial-value invariance of the buy-and-hold ratio.
- [x] Causality: result depends only on the rows supplied (cut at an as-of date; future rows perturbed).
- [x] Bootstrap: join rate, uniform start, lag-1 dependence property, gap respect.
- [x] VaR/ES by hand and against exact lognormal tail formulas; max drawdown vs brute force and an independent simulation.
- [x] Refusals; registry reachability; labels and units (rule 9).
- [x] Planted mutations (drift double-correction, t scaling, antithetic pairing) make the oracle fail.
- [x] Stamps on a committed clean tree: new file, `tests/unit/test_quant_montecarlo.py`, `tests/unit/test_default_suite_isolation.py` (only acceptable isolation offender: `tests/unit/test_quant_factors_independent.py` line 62, finding E-10 of T-010, repaired separately in T-029; the new file must not appear).

## Owner decisions

- 2026-10-28 (owner-approved method, `outputs\paper_based_engine_verification_20261028\WORKER_HANDOFF.md`, as restated in `outputs\tasks\T-028\VERIFIER_BRIEF.md`): pin the primary source (local PDF, SHA-256, equations, pages); freeze the specification before comparing; independent oracles with declared acceptance criteria and a stated false-alarm rate; planted-mutation checks; one seeded simulation or one p-value is not calibration (calibration NOT ESTABLISHED unless a declared study is run); verdict per sub-method CONFORMS_WITHIN_TESTED_SCOPE / DECLARED_VARIANT / DEFECT / UNRESOLVED; do not change engine mathematics in a verification task. The T-028 decision list itself is held by the director; this entry is the brief's paraphrase, not a verbatim copy.

## Bookkeeping-only paths

This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-02 23:42 | FAIL (expected, only offender is E-10) | f8ac45f (clean) | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` (1 failed, 21 passed; sole offender `unit/test_quant_factors_independent.py` line 62, E-10, repaired in T-029; the new file does not appear) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-031uns61102T234232214Z_54ec16_f8ac45f1\stamp.json |
| 2026-11-02 23:42 | PASS | f8ac45f (clean) | `python -m pytest tests/unit/test_quant_montecarlo.py -p no:randomly -rfEsxX` (7 passed) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-031uns61102T234214609Z_96ed52_f8ac45f1\stamp.json |
| 2026-11-02 23:41 | PASS | f8ac45f (clean) | `python -m pytest tests/unit/test_quant_montecarlo_independent.py -p no:randomly -rfEsxX` (55 passed, 1 xfailed = DEFECT-1) | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-031uns61102T234149110Z_3c3b1c_f8ac45f1\stamp.json |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 | `parametric_t` summary mean unstable (E[exp t] infinite; df 2.5 seed 3 gives 917.6), no limitation says so; worst-window/stress conventions (daily rebalanced, log-sum) not in labels; no as-of parameter | Claude Code / Sonnet 5.5 | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-031\conformance\CONFORMANCE_RECORDS.md (pinned by passing test `test_observation_student_t_terminal_mean_...`) |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-03 Claude Code / Sonnet 5.5: stamps recorded at f8ac45f; DEFECT-1 (Low) `var_es` float boundary reproduced as strict xfail (`test_defect_1_*`), repair needed in a separate task; conformance record and verifier log written outside the repo; status REVIEW.
- 2026-11-03 Claude Code / Sonnet 5.5: tests written (55 passed, 1 xfailed) and committed f8ac45f.
- 2026-11-03 Claude Code / Sonnet 5.5: pre-registration written (sources pinned, specification frozen, bands declared); tests not yet written.

## Next action
Independent review of f8ac45f (read-only): then a repair task for DEFECT-1 (`var_es` float boundary; remove the strict xfail marker in the same change) and optional disclosure additions (t-summary mean, stress conventions).
