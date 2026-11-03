# T-040 — Repair of the Hill / EVT tail-risk defects found by T-030 (DEFECT-1, DEFECT-2, DEFECT-3)

Status: DONE (tail-risk/2; Opus `egx-reviewer` ACCEPT_WITH_CHANGES at `cd9f76e`, fix accepted by the Opus director at `44984d9`)
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 13:40 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-040   Branch: task/T-040   Base: ca793036a1546f35393f47cb469221840dfbfafb
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

## Goal

Repair the three defects that T-030's independent tests reproduce as strict xfails in `src/egxlab/quant/tails.py`
(`tail-risk/1`): a VaR/ES level below the fitted tail's validity bound printed as a number (DEFECT-1, HIGH), public helpers
accepting non-finite losses (DEFECT-2, LOW), and limitations silent on unconditional EVT (DEFECT-3, MEDIUM). Engine
mathematics (Hill estimator, GPD fit, P020 eq. (10)/(14) formulas, every default) is NOT changed. This is a src repair task;
the T-030 tests are the oracle. (The task number T-037 belongs to another worker's task; T-030's "→ T-037" note means this task.)

## Scope

Editable: `src/egxlab/quant/tails.py`; in `tests/unit/test_quant_tails_independent.py` only the removal of the seven
`@pytest.mark.xfail(strict=True, ...)` decorator lines (and the matching header table lines) — never an assertion, plus the single version-pin literal `tail-risk/1` -> `tail-risk/2` in `test_s10_the_engine_is_reachable_...` (a pin made stale by the mandated bump, disclosed here);
`tests/unit/test_quant_tails.py` (new regressions, version pins); this file.
Read only: everything else.
Out of scope: any change to the Hill estimator, GPD fit, eq. (10)/(14), defaults, `GOF_VERSION` (unless GOF output changes),
GARCH-filtered (conditional) EVT, real data, other engines.

## Specification of the repairs (frozen before editing)

1. DEFECT-1. For a level p strictly below `1 - n_u/n` (tail probability `(n/n_u)(1-p) > 1`), `var_gpd` raises
   `MethodRefused` naming the bound; `var_es_table` already turns that into a row with `var=None, es=None` and the reason in
   that row's own `note`. Whole-run clause (director rule, T-030; added after review 1 item A): if NO requested level has a VaR, `run`
   raises `MethodRefused` naming the bound and the requested levels; with at least one valid level the run succeeds and keeps it. Per S4b (director, T-030 review 1) at exactly `p = 1 - n_u/n` the engine reports `u`; comparison uses
   a stated relative tolerance `1e-9` on the tail probability, because `(1000/50)*(1-0.95) = 1.0000000000000009`. Inside the
   tolerance band the result is clamped to `u` (not a hair below it). `run` fills `es_refused_reason` ONLY from rows that
   have a VaR but no ES (a real ES refusal, e.g. xi >= 1); a below-bound level keeps its reason in the level's own note.
2. DEFECT-2. `hill_estimate`, `gpd_fit`, `hill_path`, `exceedance_dependence` raise `MethodRefused` ("... non-finite ...
   drop or mask it") for NaN/inf losses. The engine path goes through `to_losses` (already refuses) and `dropna`, so it is unchanged.
3. DEFECT-3. `SPEC.limitations` gains a sentence that the method is unconditional EVT on raw losses (McNeil-Frey's
   GARCH-filtered conditional step is not implemented) so VaR/ES do not respond to current volatility.
4. `VERSION = "tail-risk/2"` (VaR/ES output and limitations change). `GOF_VERSION` stays `evt-gof/1` (GOF output unchanged).

## Acceptance

- [x] Reproduce first: the independent file shows 7 xfailed on the base — proved by: verify.ps1 -Task T-040 -CommandLine "python -m pytest tests/unit/test_quant_tails_independent.py -p no:randomly -rfEsxX"
- [x] After the repair the seven xfail decorators are removed and those tests pass — same command, 0 xfailed
- [x] `tests/unit/test_quant_tails.py`, `test_api_quant.py`, `test_quant_study.py`, `test_default_suite_isolation.py` PASS
- [x] `git diff ca79303 -- src` touches only `tails.py`; no Hill/GPD/eq.(10)/(14)/default change

## Owner decisions

- 2026-11-03 "Local integration of accepted engine work is authorised by this assignment, subject to existing
  repository gates. Pushing is not authorised." — owner assignment (chat), Phase 2.
- 2026-11-03 "Historical EGX data acquisition is deferred … Verify mathematics and software using suitable synthetic
  data, independent examples and permitted reference datasets." — owner assignment (chat).
- 2026-11-01 "Missing historical EGX data must not block software or mathematical verification. Keep real-market and
  investment validation explicitly pending." — owner brief §2 (quoted in T-025).
- 2026-10-28 "yes do that" — approving paper-based independent verification of existing engines (vault
  `Paper-Based Method Verification`).

(All four quoted verbatim from `git show task/T-028:docs/tasks/T-028-engine-completion-scope.md`.) Director rulings carried
from T-030 review 1: S4b boundary convention (at p = bound report u; strictly below is not estimable; compare with a tolerance).

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-03 | PASS (19 passed) | 44984d9 (clean) | `tests/unit/test_quant_study.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T160648832Z_1f2f62_44984d91\stamp.json |
| 2026-11-03 | PASS (33 passed) | 44984d9 (clean) | `tests/unit/test_quant_tails.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T160534238Z_731abc_44984d91\stamp.json |
| 2026-11-03 | PASS (48 passed, 0 xfailed) | 44984d9 (clean) | `tests/unit/test_quant_tails_independent.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T160516308Z_bb06b6_44984d91\stamp.json |
| 2026-11-03 | PASS (22 passed) | cd9f76e (clean) | `tests/unit/test_default_suite_isolation.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T044514291Z_028144_cd9f76e0\stamp.json |
| 2026-11-03 | PASS (19 passed) | cd9f76e (clean) | `tests/unit/test_quant_study.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T044425810Z_8638e4_cd9f76e0\stamp.json |
| 2026-11-03 | PASS (6 passed) | cd9f76e (clean) | `tests/unit/test_api_quant.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T044403389Z_b7b2cb_cd9f76e0\stamp.json |
| 2026-11-03 | PASS (31 passed) | cd9f76e (clean) | `tests/unit/test_quant_tails.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T044236953Z_17528c_cd9f76e0\stamp.json |
| 2026-11-03 | PASS (48 passed, 0 xfailed) | cd9f76e (clean) | `tests/unit/test_quant_tails_independent.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T044215836Z_e9f5a5_cd9f76e0\stamp.json |
| 2026-11-03 | PASS (41 passed, 7 xfailed = reproduction on base) | 3ba7cc1 | `tests/unit/test_quant_tails_independent.py` | C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-040\runs\20261103T043904787Z_e28ece_3ba7cc1d\stamp.json |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `cd9f76e` (head `a27d70f`) | Claude Code / Opus 5.5 (`egx-reviewer`, read only) - `outputs\tasks\T-040\review\REVIEW_1.md` | ACCEPT_WITH_CHANGES: A (MEDIUM) a run with no valid level succeeded with all VaR/ES empty and no summary reason; B (INFO) no DEFECT-3 line in the independent header map | A applied: `run` raises MethodRefused naming bound and levels when no level has a VaR; regressions for the all-invalid and the mixed case. B applied (header line only). |
| `44984d9` (changed lines `cd9f76e..44984d9`) | Claude Code / Opus 5.5 (T-028 director) | **ACCEPT.** One guard in `run`: `table["var"].isna().all()` → MethodRefused naming the levels, the bound 1 − n_u/n, n_u and n; both remedies in the message (lower `threshold_quantile`, raise `k_tail`) raise n_u and so lower the bound. No computational line changed. Stamps 48 / 33 / 19 PASS. | DONE; integrated by the director (post-integration check covers `test_api_quant.py` and the isolation test). |

## Log (newest first)
- 2026-11-03 Claude Code / Sonnet 5.5: review 1 applied (item A whole-run refusal + 2 regressions, item B header line); spec line updated; re-stamped.
- 2026-11-03 14:00 Claude Code / Sonnet 5.5: repair committed as cd9f76e; 7 xfails reproduced on the base then removed and passing; five stamps PASS on a clean tree. Disclosed: one version-pin literal in the independent file and two header-table words changed; no assertion edited.
- 2026-11-03 13:40 Claude Code / Sonnet 5.5: task file written (pre-registration) before any src edit.

## Next action
None in this task (integrated by the T-028 director; post-integration check recorded in T-028).
