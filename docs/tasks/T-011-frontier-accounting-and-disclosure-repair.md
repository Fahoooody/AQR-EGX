# T-011 — Frontier out-of-sample accounting and disclosure repair (from T-008)

Status: PROPOSED (prepared 2026-10-28 by the T-008 lead as a file only; not started). Owner decisions D-a and D-b
are needed before the labelling items; R1–R3 can start on the owner's go-ahead.
Writer: none
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-011   Branch: task/T-011   Base: the integration commit current at start
Resources: test-home
Frontend checks: needed only if an API payload or `web/` changes

## Goal
Repair the confirmed T-008 findings in `src/egxlab/quant/frontier.py` (and the shared `montecarlo.wealth_paths` path
it calls) without changing any optimisation objective or estimator unless the owner decides so (D-a, D-b). Evidence:
`outputs\tasks\T-008\conformance\CONFORMANCE_RECORDS.md`, `verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at
T-008 `0d1544d` (`tests/unit/test_quant_frontier_independent.py`).

## Findings to repair
| ID | Severity | Repair (computation, not just a label) | Acceptance |
| --- | --- | --- | --- |
| F-H1 | Medium | OOS figures (total return, CAGR, vol, Sharpe, drawdown) measured from the capital before the entry trade, so the entry cost is inside every figure; `rebalance_costs` unchanged. Keep `montecarlo.run` (already correct) untouched; change only the frontier OOS path or add an explicit start value. VERSION bump of every engine whose `oos_*` changes (frontier, covariance, epo — callers to be listed by search). | T-008 `test_H1_oos_total_return_includes_entry_cost` strict xfail passes (only the marker is removed; the assertion stays); the H1 pin is replaced, with the change logged |
| F-X1 + vol slack | Low | When `target_return` is below the min-variance return (or `target_volatility` above the highest attainable), keep Markowitz's E-V answer and add an explicit diagnosis (`reason` naming the target and the delivered value, plus `delivered_return`/`delivered_volatility`) | the two F-X1 strict xfails pass as written |
| F-H6 | Low | An unreachable volatility target states the LONG-ONLY floor under the actual bounds (own min-variance solve), not PyPortfolioOpt's unconstrained floor or a bare solver error | `test_H6_target_volatility_infeasible_reason_states_the_long_only_floor` passes |
| F-X2 | Low | max Sharpe with rf just below the best μ: solve robustly (e.g. rescale the change of variables, or use the closed form when only one asset has a positive excess return) instead of reporting INFEASIBLE | the F-X2 strict xfail passes |
| H2, H3/M11 | Low (disclosure) | SPEC limitations state: gap rows drop the real price move across the gap and rebalancing counts surviving rows; `oos_sharpe_ann` subtracts no rf and uses √252 (P062's IID rule) | a test that reads `SPEC.limitations` |

## Owner decisions needed (not to be assumed)
- **D-a (F-M5, Low):** `oracle_approximating` is scikit-learn's simplified OAS, not P015 eq. (23) (1.5–2.2 % per
  entry). Options: (a) relabel as "scikit-learn OAS (simplified; differs from Chen et al. eq. 23)"; (b) implement
  eq. (23) as a new estimator version. Recommendation: (a) now; (b) only if the owner wants paper conformance.
- **D-b (F-H7, Medium labelling):** HRP is labelled "Lopez de Prado 2016" but uses condensed-distance single linkage,
  and the paper (P018) is not in the library. Options: (a) relabel as an AQR hierarchical construction in the HRP
  family; (b) approve obtaining P018's full text (SSRN 2708678) so its conformance can be decided. Recommendation: (a)
  now, (b) if HRP is to be claimed as the published method.

## Scope (when started)
Editable: `src/egxlab/quant/frontier.py`, the OOS start-value path in `src/egxlab/quant/montecarlo.py` only if needed,
version constants of affected callers, and tests (`tests/unit/test_quant_frontier_independent.py`: xfail markers
removed only for repaired findings; pins replaced with logged reasons; existing tests updated only where they pin the
old base). Read only: everything else.

## Acceptance (draft)
- [ ] RED stamp first: the targeted strict xfails, run without their markers, fail on the base.
- [ ] The repairs make them pass without editing their assertions; all other T-008 tests and the T-008 Acceptance
      selection pass.
- [ ] Separate reviewer; versioning recorded; old stored records not rewritten.

## Next action
Owner: approve starting R1–R3 (F-H1, F-X1/vol slack, F-H6, F-X2, disclosures) and decide D-a and D-b.
