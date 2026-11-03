# T-041 — Repair of order-book defects DEFECT-1..4 (`lob-sim/1` → `lob-sim/2`)

Status: DONE (lob-sim/2; reviewed ACCEPT by Claude Code / Opus 5.5 at `a2c17cd` + `1690c4d`)
Writer: Claude Code / Sonnet 5.5, since 2026-11-03 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-041   Branch: task/T-041   Base: 5025861 (full sha recorded below)
Resources: test-home
Frontend checks: not needed (no frontend change in scope)

Base (full): 5025861e75bd61fc2e11e45421cb4bd9916e96bf

## Goal
Repair the four defects reproduced as strict xfails by T-034 in `src/egxlab/quant/orderbook.py`, leaving the matching-core
rules and the generator's declared distributions unchanged except as stated, and turn the four strict xfails into passes.

## Repairs (specification, frozen before coding)
1. DEFECT-1 (LOW): the driver picks a cancel target from the book AFTER expiries for that event time, so no intended
   cancel is refused as "EXPIRED, not resting".
2. DEFECT-2 (MEDIUM, causality): `_reference_path` decides using only data available by each session. Rule: the reference
   security is the one with the earliest first usable close (ties: panel column order); data after session t cannot change
   events at or before t. Stated in the docstring.
3. DEFECT-3 (LOW): a refused cancel of a non-resting order changes no book state (no clock advance, no expiries), like every
   other refusal.
4. DEFECT-4 (LOW, presentation): a `units` artifact states lots vs shares for every summary quantity; keys are NOT renamed
   (`test_quant_orderbook.py` pins them). Docstring wording "behind the touch / so the order crosses" corrected: offsets are
   measured from the last traded price.
5. Authorised test replacement (director, T-034 Review row 2, finding B): `test_the_run_refuses_and_records_the_events_it_cannot_honour`
   relied on DEFECT-1's spurious refusals; its refusal source is replaced by genuinely invalid events.
6. `VERSION` `lob-sim/1` → `lob-sim/2` (RNG use and artifacts change); pins updated.

## Scope
Editable: `src/egxlab/quant/orderbook.py`; the four `@pytest.mark.xfail(strict=True, ...)` decorator lines in
`tests/unit/test_quant_orderbook_independent.py` (removal only; no assertion edited); `tests/unit/test_quant_orderbook.py`
(new regressions, version pin, the one authorised replacement); this file.
Read only: everything else.
Out of scope: matching-core rules, generator distributions, other engines, push.

## Acceptance
- [ ] Reproduction at base: independent file shows 4 xfailed.
- [ ] After repair and decorator removal the four former xfails pass; independent file full PASS.
- [ ] `test_quant_orderbook.py`, `test_api_quant.py`, `test_quant_study.py`, `test_default_suite_isolation.py` PASS on the committed clean tree.
  Each via `scripts\verify.ps1 -Task T-041 -CommandLine "python -m pytest tests/unit/<file>.py -p no:randomly -rfEsxX"`.

## Owner decisions (verbatim from `task/T-028:docs/tasks/T-028-engine-completion-scope.md`)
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
| 2026-11-03 | PASS 55 passed | 1690c4d | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T161604286Z_ad9c6f_1690c4de\stamp.json` |
| 2026-11-03 | PASS 22 passed | a2c17cd | `python -m pytest tests/unit/test_default_suite_isolation.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T160738052Z_50c397_a2c17cdc\stamp.json` |
| 2026-11-03 | PASS 19 passed | a2c17cd | `python -m pytest tests/unit/test_quant_study.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T160737869Z_5a69ec_a2c17cdc\stamp.json` |
| 2026-11-03 | PASS 6 passed | a2c17cd | `python -m pytest tests/unit/test_api_quant.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T160737725Z_3a5a80_a2c17cdc\stamp.json` |
| 2026-11-03 | PASS 29 passed | a2c17cd | `python -m pytest tests/unit/test_quant_orderbook.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T160737628Z_d360ca_a2c17cdc\stamp.json` |
| 2026-11-03 | FAIL 54 passed, 1 failed (version pin `lob-sim/1`, see Log) | a2c17cd | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T160737553Z_1af7c6_a2c17cdc\stamp.json` |
| 2026-11-03 | PASS 51 passed, 4 xfailed (reproduction at base) | 0a0edb6 | `python -m pytest tests/unit/test_quant_orderbook_independent.py -p no:randomly -rfEsxX` | `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-041\runs\20261103T155848869Z_fce5f7_0a0edb6c\stamp.json` |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `a2c17cd` + `1690c4d` (head `b4b051f`) | Claude Code / Opus 5.5 (`egx-reviewer`, read only; implementer Sonnet 5.5) — `outputs\tasks\T-041\review\REVIEW_1.md`; stamps `runs\20261103T162932420Z_4f18a4_b4b051fa` (84 passed), `runs\20261103T162817205Z_5bd49a_b4b051fa` (probes) | **ACCEPT.** DEFECT-1: RNG stream identical to base without expiry on 6 seeds, first differs exactly where the live-order filter removes a candidate; 0 refusals; generator distribution tests pass. DEFECT-2: probe P3 152/152 events ≤ t in both panels; 40 randomised staggered-listing panels, 0 trials where data after t changed events ≤ t. DEFECT-3: eight kinds of refused cancel leave the full state unchanged. DEFECT-4: units artifact covers every lot/share quantity, no key renamed, docstring fixed. Replacement refusal source genuinely invalid (46/400 non-positive prices). Matching core (`_match`, `submit`, `_advance`, `_fill`, tick/lot conversion) not in the diff. LOW: comment at `tests/unit/test_quant_orderbook.py:222` says the book refuses them (the driver's guard does). INFO: four count keys have no units entry; the independent file header still says lob-sim/1. | DONE; integrated by the T-028 director. LOW/INFO wording items recorded, not repaired (no behaviour; no further cycle). |

## Log (newest first)
- 2026-11-03 22:40 Cairo Claude Code / Opus 5.5 (T-028 director): Opus review ACCEPT recorded; DONE.
- 2026-11-03 Claude Code / Sonnet 5.5: director authorised (via coordinator) changing the two `lob-sim/1` identity pins at :940 and :953 of the independent file to `lob-sim/2` (same precedent as T-038/T-040); done in 1690c4d, nothing else touched; independent file 55 passed. Other stamps are at a2c17cd (the only later change is those two literals in the independent file).
- 2026-11-03 Claude Code / Sonnet 5.5: repairs 1-6 committed in a2c17cd; the four former xfails pass (54 of 55 in the independent file). BLOCKED: `test_registry_reachability_labels_units_and_limitations` (not an xfail) asserts `d["version"] == "lob-sim/1"` and `rec.engine_version.startswith("lob-sim/1")` (lines 940, 953); the required VERSION bump makes it fail and the scope forbids editing an assertion. Authorisation to change those two literals to `lob-sim/2` is requested; nothing else fails.
- 2026-11-03 Claude Code / Sonnet 5.5: task file created (pre-registration).

## Next action
None in this task (integrated by the T-028 director; post-integration check recorded in T-028).
