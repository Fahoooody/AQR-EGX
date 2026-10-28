# T-011 — Frontier out-of-sample accounting and disclosure repair (from T-008)

Status: DONE and INTEGRATED LOCALLY (2026-10-28): repaired and independently reviewed (final check of `c8e907f`:
ACCEPT); fast-forwarded into `claude/egx-quant-lab-build-xrej1s` (`758c878` -> `d5036e4`) on the owner's instruction,
together with the T-008 verification commits it is built on. Not pushed.
Writer: Claude Code / Opus 5.5 lead (this file only). Code and tests: a Sonnet implementer subagent (`egx-implementer`),
sole code writer while it works. Reviewer: a separate Sonnet subagent (`egx-code-reviewer`), read only, author of
nothing it reviews.
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-011   Branch: task/T-011   Base: `79ead87` (task/T-008 tip = `758c878`
plus T-008's independent tests and records; the same pattern as T-005 from task/T-004). Not integrated: local
integration of T-011 is NOT authorised by the instruction below and needs a separate owner decision.
Resources: test-home
Frontend checks: needed only if an API payload or `web/` changes (none planned: summary keys are added, not renamed;
the UI renders summary fields generically)

## Goal
Repair the confirmed T-008 findings in `src/egxlab/quant/frontier.py` without changing any optimisation objective or
estimator, and relabel OAS and HRP per the owner's decisions. Evidence: `outputs\tasks\T-008\conformance\CONFORMANCE_RECORDS.md`,
`verification\VERIFIER_LOG.md`, `REVIEW_1.md`; tests at T-008 `0d1544d` (`tests/unit/test_quant_frontier_independent.py`).

## Owner decisions
- 2026-10-28 (owner, chat): "Integrate task/T-011 locally into claude/egx-quant-lab-build-xrej1s (fast-forward if
  possible), run its Acceptance selection in a detached check worktree, and record it. Do not push."
- 2026-10-28 (owner, chat): "Start T-011 (frontier entry-cost and disclosure repair) under the same workflow. For D-a
  and D-b take your recommendations: relabel OAS and HRP now."
  - D-a = (a): relabel `oracle_approximating` as scikit-learn's simplified OAS, which differs from Chen et al. eq. (23);
    the estimator is NOT changed and T-008's strict xfail on eq. (23) stays as nonconformance evidence.
  - D-b = (a): relabel HRP as an AQR hierarchical construction in the HRP family (condensed-distance single linkage),
    not shown to be López de Prado (2016)'s procedure (paper not in the library); the construction is NOT changed and
    T-008's F-H7 pin stays.
- Standing: no push; no integration without a separate decision; never weaken a test to manufacture a pass.

## Findings to repair
| ID | Severity | Repair (computation, not just a label) | Acceptance |
| --- | --- | --- | --- |
| F-H1 | Medium | OOS figures (total return, CAGR, vol, Sharpe, drawdown) measured from the capital before the entry trade (`initial_value`), so the entry cost is inside every figure; `rebalance_costs` unchanged. Keep `montecarlo.wealth_paths` and `montecarlo.run` untouched; change only the frontier OOS path (e.g. the curve's `start` row = `initial_value`, the capital before trading). Bump VERSION of every engine whose `oos_*` changes: `efficient-frontier/3`; `covariance` (`mp-cleaning/4`) and `epo` (`epo/5`) call `FR.oos` and must be bumped too. | `test_H1_oos_total_return_includes_entry_cost` passes with only its xfail marker removed; `test_H1_pin_default_run_magnitude…` (which pins the old curve start) is replaced by a test of the new base, change logged |
| F-X1 + vol slack | Low | Keep Markowitz's E-V answer; add an explicit diagnosis: `reason` naming the target and the delivered value, plus `delivered_return` / `delivered_volatility` keys | both F-X1 strict xfails pass as written |
| F-H6 | Low | An unreachable volatility target states the LONG-ONLY floor under the actual bounds/turnover (own min-variance solve), not PyPortfolioOpt's unconstrained floor or a bare solver error | `test_H6_target_volatility_infeasible_reason_states_the_long_only_floor` passes as written |
| F-X2 | Low | Max Sharpe with rf just below the best μ solved robustly (e.g. closed form when exactly one asset has a positive excess return, or a rescaled problem) | the F-X2 strict xfail passes as written |
| H2, H3/M11 | Low | SPEC limitations: gap rows drop the real price move across the gap and rebalancing counts surviving rows; `oos_sharpe_ann` subtracts no rf and uses √252 (Lo 2002's IID rule) | new tests read `SPEC.limitations` |
| D-a | (label) | OAS relabel in the module docstring, the `covariance` ParamSpec help and a limitation | new test reads the text; the F-M5 eq. (23) xfail stays strict |
| D-b | (label) | HRP relabel in `hrp_weights`' docstring, the module docstring and a limitation; `SPEC.summary` wording | new test reads the text; the F-H7 pin stays |

Not repaired here (and not to be touched): F-M5 (OAS formula), F-H7 (HRP construction), H5 (cost approximation).

## Scope
Editable: `src/egxlab/quant/frontier.py`; the VERSION constants (and version-history docstring lines) of
`src/egxlab/quant/covariance.py` and `src/egxlab/quant/epo.py` only; tests: `tests/unit/test_quant_frontier_independent.py`
(xfail markers removed ONLY for the repaired findings, assertions unchanged; old-behaviour pins replaced with logged
reasons), and existing tests in `test_quant_frontier.py`, `test_quant_covariance*.py`, `test_quant_epo*.py`,
`test_quant_study*.py`, `test_api_quant.py` only where they pin a version string or the old OOS base — each edit
logged with its reason. Read only: everything else (`montecarlo.py` included).

Selection command (Acceptance):
`powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-011 -CommandLine "python -m pytest tests/unit/test_quant_frontier_independent.py tests/unit/test_quant_frontier.py tests/unit/test_quant_epo.py tests/unit/test_quant_epo_independent.py tests/unit/test_quant_epo_t005.py tests/unit/test_quant_covariance.py tests/unit/test_quant_study.py tests/unit/test_quant_study_t006.py tests/unit/test_api_quant.py -rxX"`

## Acceptance
- [x] RED stamp first: the targeted strict xfails (H1, both F-X1, H6, X2) run without their markers fail on the base.
- [x] Repairs make them pass with the assertions unchanged; the F-M5 xfail stays (strict) and the F-H7 pin passes.
- [x] Selection PASS on a clean commit; versions bumped; old stored records not rewritten.
- [x] Separate review; blocking/high findings resolved.

## Bookkeeping-only paths
This file.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-011\runs\`)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-28 13:40 | **PASS, 242 passed, 5 xfailed; post-integration** | integrated `d5036e4`, detached `AQR-EGX-wt\T-011-check`, 0 changed paths | Acceptance selection, `-ExpectBranch DETACHED` | `runs\20261028T134013757Z_b9bfcd_d5036e44` |
| 2026-10-28 13:28 | **PASS, 242 passed, 5 xfailed; final, clean** | HEAD `c8e907f` | Acceptance selection | `runs\20261028T132852310Z_cfc824_c8e907f7` |
| 2026-10-28 12:57 | PASS, 235 passed, 5 xfailed; clean | HEAD `7c76e84` | Acceptance selection | `runs\20261028T125734512Z_20ef42_7c76e84b` |
| 2026-10-28 12:37 | **RED as intended: FAIL, 5 failed** (targeted tests, markers removed, base engine) | 4ecc83f + marker removal | targeted tests | `runs\20261028T123748062Z_91728b_4ecc83f0` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| 7c76e84 | Claude Code / separate Sonnet subagent (`egx-code-reviewer`, the T-008 reviewer; author of nothing here), read only; `outputs\tasks\T-011\REVIEW_1.md`, probes `review_probes\` | **ACCEPT WITH CHANGES**, no Blocking/High. F-H1 correct (same point count; rebalance_costs unchanged; covariance/epo version-only). Five targeted tests: markers only. Edits to T-008 tests legitimate, none weakened (two soft spots). `_max_sharpe` = true optimum (SLSQP scan, worst shortfall 2.1e-6). 25 mutants: 21 killed; survivors: max-Sharpe bounds dropped ×2, slack flagged always, solver-status check removed. Medium: max-Sharpe bounds untested in a binding case. Low: H6 floor self-compared; renormalise after clip; `user_limit` mapped to INFEASIBLE and undocumented; exact-target and non-optimal-branch tests missing; H2 curve[0] unasserted. Escalation: first OOS return carries the entry cost | Lead rulings: all items to the implementer (revision 1); non-optimal solver outcomes → existing status UNSUPPORTED with a reason plus a limitation; entry-cost convention accepted and to be stated in a limitation |
| c8e907f | same reviewer, final check | **ACCEPT.** Mutants t11, t12, t16, t19 killed (t18 now equivalent); binding-bound expectations from own CVXPY with the bound shown active; status monkeypatch non-vacuous; nothing loosened | Closed |

## Log (newest first)
- 2026-10-28 13:42 UTC lead: integration. Preconditions: main clean at `758c878`; `758c878` is an ancestor of
  `task/T-011` (fast-forward); the reviewed commit `c8e907f` is the last code-changing commit (only this file changed
  after it) and has a clean PASS. `git merge --ff-only task/T-011`: `758c878` -> `d5036e4` (9 files: frontier.py,
  covariance.py and epo.py version strings, tests, task files T-008/T-011). Post-integration selection PASS in a detached
  check worktree (stamp above). Not pushed. Worktrees `T-011` and `T-011-check` left in place.
- 2026-10-28 13:35 UTC lead: final check ACCEPT; T-011 DONE (repaired, reviewed, not integrated).
- 2026-10-28 13:05 UTC lead: implementation committed as `7c76e84` (Sonnet `egx-implementer`); RED stamp
  `runs\20261028T123748062Z_91728b_4ecc83f0` (5 failed: the targeted tests with markers removed, base engine); clean
  stamp `runs\20261028T125734512Z_20ef42_7c76e84b` PASS 235 passed, 5 xfailed. Review ACCEPT WITH CHANGES; revision 1
  requested.
- 2026-10-28 lead: task activated on the owner's instruction (D-a, D-b = relabel); worktree created from `79ead87`.

## Next action
Owner: the remaining repair proposals (T-019, T-017, T-018, T-016, T-015); push only on the owner's approval.
