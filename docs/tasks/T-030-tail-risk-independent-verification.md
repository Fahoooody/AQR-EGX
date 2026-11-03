# T-030 — Independent paper-pinned verification of the Hill / EVT tail-risk engine (P020, P019 link-only)

Status: DONE (verification; re-review ACCEPT_WITHIN_STATED_SCOPE by Claude Code / Opus 5.5 at `1a00863`; DEFECT-1..3 open → T-037)
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 12:00 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-030   Branch: task/T-030   Base: 9ce59643e1c34643dd85293cebb05f106b537b07
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Independently verify `src/egxlab/quant/tails.py` (`tail-risk/1`, `evt-gof/1`): the sign convention, the Hill estimator,
the generalised-Pareto (GPD) fit, the GPD VaR and Expected Shortfall closed forms, the KS statistic, the Ljung-Box
dependence screen, the two Monte-Carlo goodness-of-fit p-values, the threshold rules and the workbench path, against
the primary source where one is on disk (P020) and against oracles derived by the verifier where not (P019). Engine code
is read only. Results are synthetic; nothing here is EGX evidence or investment validation.

## Sources and what is pinned

| Id | Source | Status |
| --- | --- | --- |
| P020 | McNeil, A.J. and Frey, R., "Estimation of Tail-Related Risk Measures for Heteroscedastic Financial Time Series: an Extreme Value Approach", manuscript dated 19 June 1999 (journal: J. Empirical Finance 2000). Local PDF `...\outputs\quant_paper_library_20261028\pdfs\P020.pdf`, SHA-256 `9ab9f1149fe5acb8e9e6502e245676a855c4c629e3207179d4c0090acc465e03` (recomputed 2026-11-03; equals `PDF_HASHES.sha256`). | ON DISK. Read by page render (text layer is one word per line; MuPDF reports LZW stream errors). Equations read: GPD df (p.7, unnumbered), tail estimator (8), (9), quantile inversion (10) on p.8; Hill estimator and Hill quantile (13) on p.10; GPD mean-excess (14) on p.14; ES/quantile ratio and Table 3 on p.15. **The lower half of printed p.14 (the ES closed form that follows (14)) is blank in this copy (corrupt LZW stream); its equation number cannot be read.** |
| P019 | Hill, B.M. (1975), "A simple general approach to inference about the tail of a distribution", Ann. Statist. 3(5), 1163-1174 | LINK-ONLY, not on disk. Paper conformance of the Hill estimator is **UNRESOLVED**; the estimator is verified against the verifier's own derivation and against P020's printed form of it (p.10). |
| none | Ljung-Box (1978) portmanteau, Kolmogorov-Smirnov statistic, Rényi representation of exponential order statistics | Standard definitions with no paper in the library; own implementations, no paper-conformance claim. |

## Frozen specification (written before any engine output was compared)

S1 **Sign and units.** `L = -r` (simple return fraction). `xi` is the tail index of the right tail of `L`. VaR and ES are
positive loss magnitudes, fraction of position value; returns are not demeaned. Hence `r = -L`: a left-heavy return
series has large `xi`; a right-heavy one does not.

S2 **Hill.** With losses sorted descending `L_(1) >= ... >= L_(n)`: `xi = (1/k) sum_{i=1..k} ln L_(i) - ln L_(k+1)`,
`se = xi/sqrt(k)`. This is P020's printed form (p.10) with the threshold at the (k+1)-th order statistic. Domain: `2 <= k < n`
and `L_(k+1) > 0`. Own derivation (Rényi): for an exact Pareto(alpha), `ln L_(i) - ln L_(k+1)` are, jointly, `xi * Exp`
spacings, so `xi_hat ~ xi * Gamma(k,1)/k` for every `n > k`: mean `xi`, variance `xi^2/k`. That makes `se = xi/sqrt(k)`
the exact standard deviation on exact Pareto data, not only an asymptotic. Scale invariance: `xi(c L) = xi(L)`, `c > 0`.
Hill is **not** shift invariant (it is defined on positive losses), so a return series is not demeaned.

S3 **GPD fit.** Exceedances `y = L - u` for `L > u` (strict), `loc = 0`, maximum likelihood for `(xi, beta)`,
`beta > 0`. Original method (P020 p.7-8): ML on the `k` excesses over the (k+1)-th order statistic, `N = k`. AQR
adaptation: the threshold is either the `threshold_quantile` of the losses (`quantile` mode, `k = #{L > u}`) or the
(k+1)-th largest loss (`k` mode); the fit is `scipy.stats.genpareto.fit(floc=0)` (a library routine, so my comparison
oracle is my own profile-likelihood maximiser, not scipy).

S4 **VaR (P020 eq. (10)).** `VaR_p = u + (beta/xi) * ((n/n_u * (1-p))^(-xi) - 1)`, `xi = 0` limit `u - beta ln(n/n_u (1-p))`
(P020's `k` is the engine's `n_u`, `z_(k+1)` is `u`). The paper states validity only for `p > 1 - k/n`, i.e. beyond the
threshold. Own exact oracle: for a Pareto(alpha, xm) loss, `u = xm (n_u/n)^(-1/alpha)`, `xi = 1/alpha`, `beta = xi u` gives
`VaR_p = xm (1-p)^(-1/alpha)` exactly.

S4b **Boundary convention (director, after review 1).** P020 p.8 states the domain strictly (q > 1 - k/n). At exactly
p = 1 - n_u/n eq. (10) reduces to u, the empirical quantile at that level, and the engine reports u there: a declared AQR
convention, not the paper's. Only p strictly below 1 - n_u/n is "not estimable" (DEFECT-1); compare with exact arithmetic or a stated
tolerance (p n >= n - n_u) so float error cannot flip the boundary.

S5 **ES.** From P020 eq. (14) `E[W | W > w] = (w+beta)/(1-xi)` (`xi < 1`) and `Z - z_p | Z > z_p` GPD with scale
`beta + xi (z_p - u)`: `ES_p = z_p + (beta + xi (z_p-u))/(1-xi) = VaR_p/(1-xi) + (beta - xi u)/(1-xi)` (my derivation; the
paper's own numbered ES formula is unreadable in the local copy). Own numerical oracle: `ES_p = (1/(1-p)) int_p^1 VaR_s ds`
by quadrature of the quantile function. Pareto closed form `ES_p = alpha/(alpha-1) VaR_p`. Refused for `xi >= 1`
(P020 requires `xi < 1`).

S6 **Unconditional, not conditional EVT.** P020's contribution is the two-stage GARCH filter plus EVT on residuals
(its "conditional EVT"). The engine applies EVT directly to raw losses, which P020 calls "unconditional EVT" (p.9-10, Table 2)
and describes as much less satisfactory for non-iid data. **Verdict class: DECLARED_VARIANT; the McNeil-Frey conditional
method (AR-GARCH filter, eqs. (2)-(3) VaR/ES scaling `mu + sigma*z_q`) is NOT implemented and NOT verified here.**

S7 **KS statistic.** `D = max_i max(i/m - F(y_(i)), F(y_(i)) - (i-1)/m)` against the fitted GPD, descriptive only.

S8 **Ljung-Box screen.** `Q = n(n+2) sum_{h=1..H} rho_h^2/(n-h)`, `p = chi2.sf(Q, H)`, `H = 10`, applied to the exceedance
indicator and to squared (mean-centred) losses; OR of two 0.05 tests; `UNDETERMINED` when fewer than 10 exceedances or
fewer than `2H` body points.

S9 **GOF p-values (calibration claim).** The engine claims two Monte-Carlo p-values. Statistical calibration is assessed by
a declared-criteria study (below); a single seeded p-value is not calibration.

S10 **Refusals.** Empty or non-finite returns; `k < 2`, `k >= n`, non-positive `L_(k+1)`; fewer than 10 exceedances;
identical exceedances; `xi >= 1` for ES; missing seed; `min_obs`. A `ValueError` that is not a `MethodRefused` is a caller
contract break (non-int `k`, bad level, bad mode).

## Declared simulation criteria (fixed before running)

Every Monte-Carlo test states its acceptance band as a multiple of the analytic standard error of the statistic. A band of
4 standard errors has a two-sided false-alarm probability of about 6e-5 per assertion (normal approximation; the Gamma and
binomial cases are checked by their exact moments). Seeds are fixed, so the suite is deterministic.

* H1 Hill on exact Pareto(3), `n = 400`, `k = 40`, 2000 replications: mean within 4 `xi/sqrt(k*reps)` of `1/3`; variance ratio
  `var/(xi^2/k)` within `1 +/- 4 sqrt((2 + 6/k)/reps)` (Gamma(k) variance-of-variance).
* H2 GPD fit on exact GPD(xi = 0.3, beta = 1), `m = 2000` exceedances: `|xi_hat - xi| < 4 (1+xi)/sqrt(m)` and my own profile-likelihood maximiser
  agrees with the engine's `xi_gpd`, `beta_gpd` to `1e-3` relative and has no higher log-likelihood than the engine's by more than `1e-6`.
* H3 (calibration, run as a script, results in the conformance record): iid exact Pareto(3), `n = 500`, quantile 0.95, `gof_n_mc = 99`,
  200 replications. Criterion for "not mis-calibrated at the 5% level": among non-withheld replications, the rate of `p < 0.05`
  is at most `0.05 + 4 sqrt(0.05*0.95/R_eff)`; and rate of `p < 0.5` within `0.5 +/- 4 sqrt(0.25/R_eff)`. If the study is not run or any
  criterion fails the status is NOT ESTABLISHED / DEFECT as the case may be.

Disclosure on H2 (review 1 item 4): the first test file loosened H2 (2e-3, a 1e-3 log-likelihood slack, an unregistered x1.5 on the beta
band). Amended to the registered limits: 1e-3 relative on xi and beta with an absolute floor of 1e-4 on xi (one case has xi = 0, where
a relative limit is meaningless; this floor is the only deviation) and 1e-6 on the log-likelihood; the x1.5 is removed.

## Scope

Editable: `tests/unit/test_quant_tails_independent.py` (new); this file.
Read only: `src/egxlab/quant/tails.py`, `tests/unit/test_quant_tails.py`, `src/egxlab/quant/workbench.py`, P020, `scripts/verify.ps1`.
Out of scope: any `src/` change (a defect becomes a strict xfail plus a report), the McNeil-Frey GARCH conditional method,
real EGX data, integration, push.

Out-of-repo deliverables (not committed): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-030\conformance\CONFORMANCE_RECORDS.md`,
`...\conformance\VERIFIER_LOG.md`, probe and study scripts under `...\outputs\tasks\T-030\`.

## Acceptance

All checks use: `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-030 -CommandLine "python -m pytest <file> -p no:randomly -rfEsxX"`

- [x] S1 sign and units, scale invariance, shift non-invariance — `tests/unit/test_quant_tails_independent.py`
- [x] S2 Hill hand example, own implementation, order-statistic anchor (k+1) vs the k-th variant, Rényi exact moments H1
- [x] S3 GPD fit vs own profile-likelihood MLE, exact-GPD recovery H2
- [x] S4 VaR hand example, Pareto exact identity, `xi = 0` limit, `xi < 0`, domain `p <= 1 - n_u/n`
- [x] S5 ES vs quadrature, Pareto closed form, refusal at `xi >= 1`, units
- [x] S7 KS statistic vs own implementation
- [x] S8 Ljung-Box vs own implementation and chi-square
- [x] S9 GOF calibration study H3 reported (script) and bounded conclusion stated
- [x] S10 refusals; registry reachability and EngineResult labels
- [x] A planted mutation (anchor `k` instead of `k+1`; sign of `xi` in VaR) is killed by the new tests
- [x] `git diff 9ce59643 -- src` empty; existing `tests/unit/test_quant_tails.py` passes; `test_default_suite_isolation.py` fails ONLY on the
      known base offender `tests/unit/test_quant_factors_independent.py` (finding E-10, repaired separately in T-029) and the new file is not named

## Owner decisions

- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

Open, not decided here (each remains disclosed in code and records): B-1 HAC calibration, B-2 headline selection,
B-3 embargo default, D-c pairs ticker-order symmetry (T-015), G-1 AI-analysis claim, the T-025 review-independence
judgement, and whether to fetch the three link-only primary sources (P019 Hill 1975, P024 Almgren–Chriss 2000, P025
Cont–Stoikov–Talreja 2010). Until fetched, paper conformance for those sub-methods is UNRESOLVED and verification
uses independent analytic oracles.

(Quoted verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md`.)

## Bookkeeping-only paths

This file. The test file is a code change and needs its own stamp.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 04:17 | FAIL (expected at base; only offender `unit/test_quant_factors_independent.py` line 62, E-10; main has the repair 44d3514, branch not rebased) | `1a00863` clean; 21 passed, 1 failed | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261103T041750230Z_a58f43_1a008630\stamp.json` |
| 2026-11-03 04:16 | PASS | `1a00863` clean; 23 passed | `python -m pytest tests/unit/test_quant_tails.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261103T041643954Z_9bbce1_1a008630\stamp.json` |
| 2026-11-03 04:16 | PASS | `1a00863` clean; 41 passed, 7 xfailed (DEFECT-1, DEFECT-3, DEFECT-2 x5) | `python -m pytest tests/unit/test_quant_tails_independent.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261103T041627345Z_9d739d_1a008630\stamp.json` |
| 2026-11-03 04:18 | FAIL (planted, meaningfulness): k-th Hill anchor patched into src in isolated clone `outputs\tasks\T-030\mutation_m1\repo`, new test file; 7 failed | `1a00863` test blob + one changed src path | `python -m pytest tests/unit/test_quant_tails_independent.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261103T041813762Z_a7982c_3d26603b\stamp.json` |
| (earlier rows, tested `014d9ea`, are superseded; see git history of this file) | | | | |
| 2026-11-03 01:46 | FAIL (expected at base; only offender `unit/test_quant_factors_independent.py` line 62, E-10) | `014d9ea` clean; 21 passed, 1 failed | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261102T234620626Z_9de7ec_014d9eaa\stamp.json` |
| 2026-11-03 01:44 | PASS | `014d9ea` clean; 23 passed | `python -m pytest tests/unit/test_quant_tails.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261102T234450250Z_5c5224_014d9eaa\stamp.json` |
| 2026-11-03 01:42 | PASS | `014d9ea` clean; 41 passed, 4 xfailed | `python -m pytest tests/unit/test_quant_tails_independent.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261102T234217293Z_9898b3_014d9eaa\stamp.json` |
| 2026-11-03 01:41 | FAIL (planted, meaningfulness): k-th Hill anchor patched into src in isolated clone `outputs\tasks\T-030\mutation_m1\repo` | `014d9ea` + one changed path; 7 failed | `python -m pytest tests/unit/test_quant_tails_independent.py -p no:randomly -rfEsxX -q` | `outputs\tasks\T-030\runs\20261102T234145868Z_80334b_4e54be76\stamp.json` |

Stamp `20261102T234245503Z_7ba462_014d9eaa` is void (INVALID_STATE_CHANGED: the H3 script wrote a JSON file into the worktree).

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 | H3 calibration, ONE study: exact Pareto(3), R=200, n=500, gof_n_mc=99, 181 usable (19 withheld by the screen). Pre-registered criteria met: rate(p<0.05)=4/181=0.022 vs limit 0.115; rate(p<0.5)=0.414 within band. With 99 draws p<0.05 means p<=0.04 (nominal rate 0.04); 4/181 has P=0.147 under 0.04, so it is consistent with nominal, NOT shown conservative. The GPD(0.3) run shares the seeds and is a duplicate of the same draws (same 19 withheld), not an independent study. Calibration beyond this null is NOT ESTABLISHED. | Claude Code / Sonnet 5.5 | `outputs\tasks\T-030\study_h3_pareto3.json`, `study_h3_gpd03.json`, `study_h3.py` |

## Review

| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `014d9ea` (head `6a4e064`) | Claude Code / Opus 5.5 (`egx-reviewer`, read only; verifier Sonnet 5.5) — `outputs\tasks\T-030\review\REVIEW_1.md` | ACCEPT_WITH_CHANGES: (1) HIGH DEFECT-1 confirmed (a default-like run prints var_95 below the threshold); (2) the xfail could not pass after a correct repair (NaN cell); (3) boundary rule vs S6 needs a decision; (4) H2 tolerances looser than registered; (5) H3 overclaimed (99-draw discreteness, duplicate study); (6) unconditional EVT undisclosed; (7) DEFECT-2 wider; (8) engine literals; (9) NaN panel had no NaN | Director ruled (3): at exactly p = 1 − n_u/n report u (declared convention), strictly below "not estimable". All nine applied in `1a00863`. |
| `1a00863` (head `9da136b`) | Claude Code / Opus 5.5 (`egx-reviewer`, re-review of changed scope) — `outputs\tasks\T-030\review\REVIEW_2.md`, `probe_repair2.py`; stamps `runs\20261103T043416811Z_88f79b` (7 xfails pass under simulated repairs) and `runs\20261103T042244003Z_bffb44` (same 7 fail without) | **ACCEPT_WITHIN_STATED_SCOPE.** Every strict xfail passes under a correct repair and fails without one; equality test and S6 pass under the repair; note (1000/50)·(1 − 0.95) = 1.0000000000000009, so the repair needs a tolerance at the bound. Leftovers: INFO `CONFORMANCE_RECORDS.md:70` "nulls"; LOW DEFECT-3 xfail pins the words "unconditional"/"current volatility"; INFO `tails.py:669,700` fills `es_refused_reason` from the first table note, so a DEFECT-1 reason would appear under the ES-refusal label. | DONE as a verification; integrated by the director. The two LOW/INFO repair notes are carried into the tails repair task **T-037**. |

## Log (newest first)

- 2026-11-03 06:45 Cairo Claude Code / Opus 5.5 (T-028 director): both reviews recorded; DONE; repair task renamed T-037 (T-036 became the Almgren–Chriss repair).

- 2026-11-03 04:20 Claude Code / Sonnet 5.5: review 1 (ACCEPT_WITH_CHANGES) applied, tests and docs only. Boundary convention recorded (p = bound reports u); DEFECT-1 xfail rewritten to strictly-below levels via run(threshold_quantile=0.99), asserting pd.isna / None plus a reason naming 0.99 and the valid level still returned; DEFECT-2 widened (hill_path, exceedance_dependence); DEFECT-3 (MEDIUM, presentation: SPEC.limitations silent on unconditional EVT and volatility blindness) added; the vacuous garch assertion and the passing test that pinned the defective output were deleted; H2 tightened to the registered limits; literals written as closed forms; the NaN panel now has gaps and the drop path is tested; H3 conclusion corrected. Tested commit `1a00863`.

- 2026-11-03 01:50 Claude Code / Sonnet 5.5: verification complete, status REVIEW. DEFECT-1 (VaR printed for levels <= 1 - n_u/n; director: expected behaviour is no number plus an explicit reason, valid levels still returned; repair in T-036) and DEFECT-2 (Low, non-finite input to hill_estimate/gpd_fit) kept as strict xfails; src untouched. Base: isolation test fails only on the factors file (E-10, repaired in main 44d3514; branch not rebased). Hill (1975) UNRESOLVED; P020 ES equation unreadable in the library copy. Conformance record: outputs\tasks\T-030\conformance\CONFORMANCE_RECORDS.md.

- 2026-11-03 12:00 Claude Code / Sonnet 5.5: pre-registration written (spec S1-S10, simulation criteria H1-H3) before comparing any engine output.

## Next action

None in this task. DEFECT-1, DEFECT-2 and DEFECT-3 are repaired in T-037 (the tails repair; T-036 is the Almgren–Chriss repair).
