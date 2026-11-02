# T-033 — Almgren-Chriss execution (`almgren-chriss/1`): independent verification

Status: REVIEW
Writer: Claude Code / Sonnet 5.5 (verifier), since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-033   Branch: task/T-033   Base: 44d35148065c666829a81ed11543dab99f90ef28 (integration head; the brief's `9ce59643` predates it, E-10 is repaired here)
Resources: test-home
Frontend checks: not needed (test-only change)

## Goal

Verify `src/egxlab/quant/execution.py` (`almgren-chriss/1`) against oracles derived independently of the engine: the
expected cost and variance of an arbitrary schedule (exact algebra plus a declared-band Monte Carlo), the optimal
schedule of `E + lam*V` (own tridiagonal solve and the sinh closed form), the limits, the frontier shape, units and
refusals, and reachability and labelling through the workbench registry. No change to `src/`.

## Scope

Editable: this file; `tests/unit/test_quant_execution_independent.py` (new).
Read only: `src/egxlab/quant/execution.py`, `src/egxlab/quant/workbench.py`, `tests/unit/test_quant_execution.py`.
Out of scope: any change to `src/`; real EGX data; calibration of impact parameters; investment validity.
Outside the repository (not committed): `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-033\conformance\CONFORMANCE_RECORDS.md`,
`...\T-033\VERIFIER_LOG.md`.

## Specification (frozen before comparing with engine output)

Source pin: P024 (Almgren & Chriss 2000, "Optimal Execution of Portfolio Transactions") is LINK-ONLY in the library
(`PAPER_REGISTER.csv`: third-party mirror URL, no PDF in `pdfs\`, no hash in `PDF_HASHES.sha256`). Paper conformance
(equations, pages) is **UNRESOLVED**; nothing is downloaded. P037 (on disk, `pdfs\P037.pdf`, sha256
`55a750ab...978242c0`; the register names it Frazzini-Israel-Moskowitz "Trading Costs of Asset Pricing Anomalies", not
Novy-Marx-Velikov) is not an AC source and the engine does not use it (no reference to it in `src/`): not pinned.
The "standard AC form" below is derived here and recorded as unpinned to a paper page.

Model as stated in the module docstring (units: EGP, shares, sessions). N slices of tau = T/N, x_0 = X, x_N = 0,
n_k = x_{k-1} - x_k. Obtained price S~_k = S_{k-1} - (eta/tau) n_k; unaffected S_k = S_{k-1} - gamma n_k +
sigma sqrt(tau) xi_k; sigma = S_0 sigma_ann / sqrt(252). Cost C = X S_0 - sum n_k S~_k.

Derivation (mine). C is affine in xi: C = c_0 + sum_j w_j xi_j with w_j = -sigma sqrt(tau) (n_{j+1}+...+n_N) =
-sigma sqrt(tau) x_j. Hence E[C] = (eta/tau) sum n^2 + gamma sum_k n_k (X - x_{k-1}) and Var[C] = sigma^2 tau sum_{j=1}^{N-1}
x_j^2; sum_k n_k(X - x_{k-1}) = (X^2 - sum n^2)/2. Objective J = etaT sum n_k^2 + lam sigma^2 tau sum x_k^2 (+ gamma X^2 / 2),
etaT = eta/tau - gamma/2 (the paper's eta~ is tau*etaT). First-order condition in x_j (1 <= j <= N-1):
etaT (2 x_j - x_{j-1} - x_{j+1}) + lam sigma^2 tau x_j = 0, a tridiagonal system, convex iff etaT > 0. Its solution is
x_j = X sinh(theta (N-j)) / sinh(theta N) with cosh(theta) = 1 + lam sigma^2 tau / (2 etaT) (= 1 + kT^2 tau^2/2 with
kT^2 = lam sigma^2 / (eta (1 - gamma tau/(2 eta)))). The engine REPORTS the continuous form (theta = kappa tau,
kappa = sqrt(lam sigma^2 / eta)), which is a DECLARED_VARIANT of the exact discrete optimum; it also reports the exact one.

Predictions fixed before running: (1) engine moments equal the affine-in-xi evaluation to 1e-12 relative; (2) MC mean within
4 SE and sd within 4 asymptotic SE (per-check false-alarm 6.3e-5, fixed seeds make each run deterministic); (3) the
engine's `schedule_exact_discrete` equals my QP solve to 1e-9, and the reported closed form differs from it by O(tau) when
gamma > 0 (O(tau^2) when gamma = 0); (4) lam = 0 gives equal slices; large lam front-loads; (5) cost rises and std falls
with lam inside the domain etaT > 0; (6) refusals for eta <= 0, gamma < 0, lam < 0, X <= 0, N < 2, missing seed.

## Acceptance

- [x] New file passes in full — proved by: `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-033 -CommandLine "python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX"`
- [x] Existing engine tests pass — proved by: same form with `tests/unit/test_quant_execution.py`
- [x] Isolation rule passes (E-10 repaired) — proved by: same form with `tests/unit/test_default_suite_isolation.py`
- [x] A planted mutation (no gamma*tau/(2 eta) correction; tau in place of 1/tau; wrong variance index) makes a named key test fail
- [x] Defects, if any, reproduced as strict xfail and reported; `src/` untouched (`git diff 44d3514 -- src` empty)
- [x] Final stamps on a committed clean tree; status REVIEW

## Owner decisions

Quoted verbatim from `docs/tasks/T-028-engine-completion-scope.md` (branch `task/T-028`), "Owner decisions":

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
| 2026-11-02 23:54 | PASS (22 passed) | clean tree, code commit af9cbf6 (0 changed paths) | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-033\runs\20261102T235459377Z_bc691a_af9cbf6c\stamp.json` |
| 2026-11-02 23:54 | PASS (34 passed) | clean tree, code commit af9cbf6 (0 changed paths) | `python -m pytest tests/unit/test_quant_execution.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-033\runs\20261102T235440885Z_e1f828_af9cbf6c\stamp.json` |
| 2026-11-02 23:54 | PASS (19 passed, 1 xfailed (DEFECT-1, strict)) | clean tree, code commit af9cbf6 (0 changed paths) | `python -m pytest tests/unit/test_quant_execution_independent.py -p no:randomly -rfEsxX -q` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-033\runs\20261102T235418809Z_d3e65d_af9cbf6c\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-03 | Conformance record: verdicts, DEFECT-1, open questions | Sonnet 5.5 | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-033\conformance\CONFORMANCE_RECORDS.md` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-03 Sonnet 5.5: three clean-tree stamps PASS at af9cbf6; conformance record and VERIFIER_LOG written outside the repo; status REVIEW. `git diff 44d3514 -- src` is empty.
- 2026-11-03 Sonnet 5.5: tests committed (af9cbf6). The tau-for-1/tau mutant first SURVIVED because every parameter set had tau = 1; sets changed to tau in {0.5, 2} and the mutant is now killed (the existing engine test file also uses tau = 1 in its SMALL set).
- 2026-11-03 Sonnet 5.5: pre-registration (spec + acceptance) written before any test.

## Next action
Independent review of the code commit af9cbf6 (tests only; `src/` unchanged). Director decides whether DEFECT-1 opens a repair task.
