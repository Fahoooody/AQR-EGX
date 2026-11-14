# T-078 — Mixed-Horizon Label-End Disjointness Guard, CPCV & Splitter Comparator

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 22:25 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-078   Branch: task/T-078   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline synthetic session/return fixtures)
Frontend checks: not needed (backend research/validation module only)

## Goal
Implement explicit per-observation label-end disjointness auditing (`check_label_end_disjointness`), mixed-horizon purged walk-forward splits (`purged_walk_forward_label_ends`), combinatorial purged CV (`combinatorial_purged_cv`), and fixed-vs-mixed splitter regime comparison (`compare_splitter_regimes`) in `src/egxlab/research/validation.py`.

## Scope
Editable:
- `docs/tasks/T-078-splitter-comparator.md`
- `src/egxlab/research/validation.py`
- `tests/unit/test_validation_splitter_comparator.py`
Read only: everything else.
Out of scope: changing live experiment baselines or integrating into main.

## Acceptance
- [x] `check_label_end_disjointness` catches mixed-horizon overlaps (`t <= ends[u] and et >= u`) and post-cutoff extensions (`et > training_cutoff_idx`), rejecting invalid non-causal label ends (`e_i < i`) — proved by `c8b784`.
- [x] `purged_walk_forward_label_ends` and `combinatorial_purged_cv` keep train/test label intervals strictly disjoint, separate purged vs embargoed counts, and emit deterministic `canonical_json` membership digests — proved by `c8b784`.
- [x] Post-split test price mutations produce zero change (`atol=1e-12`) in safe training realized forward labels — proved by `c8b784`.
- [x] Focused+dependent suite (28 passed in 580.77s) and `-m invariant` suite pass on clean commit `abbfabf0`; independent read-only Pro review (`outputs/tasks/T-078/REVIEW_abbfabf.md`) approved.

## Owner decisions
- 2026-11-13 "Finish actionable checks for reproducible runs, chronology, leakage..." — Completion Checklist Section 8.
- ID verification 2026-11-13: `T-078` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-078-splitter-comparator.md`) and `outputs/tasks/T-078/REVIEW_abbfabf.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:08:32Z | PASS (104 passed — detached Batch 3 acceptance) | `10ddc0dd` (`T-078-check`, `-ExpectBranch DETACHED`, merged `T-076` @ `5215d4a0`, `T-077` @ `44d21b3a`, `T-078` @ `10ddc0dd`) | `python -m pytest tests/unit/test_openfigi_corroboration.py tests/unit/test_identity_master.py tests/unit/test_quant_pairs_fixed_income_contract.py tests/unit/test_quant_pairs.py tests/unit/test_quant_fixed_income.py tests/unit/test_validation_splitter_comparator.py tests/invariants/test_chronological_validation.py -v` | `outputs/tasks/T-078/runs/20261114T010817363Z_4a4975_10ddc0dd/stamp.json` |
| 2026-11-13T21:03:44Z | PASS | `abbfabf07f023efdc77f038cfe6111111a0a9cf3` (clean, 0 changed paths) | `python -m pytest -m invariant -q -p no:cacheprovider` | `outputs/tasks/T-078/runs/20261113T210344881Z_1c65c4_abbfabf0/stamp.json` |
| 2026-11-13T20:52:23Z | PASS (28 passed in 580.77s) | `abbfabf07f023efdc77f038cfe6111111a0a9cf3` (clean, 0 changed paths) | `python -m pytest tests/unit/test_validation_splitter_comparator.py tests/invariants/test_chronological_validation.py tests/unit/test_quant_research_inference.py tests/invariants/test_continuous_runner.py -v` | `outputs/tasks/T-078/runs/20261113T205223996Z_c8b784_abbfabf0/stamp.json` |
| 2026-11-13T20:31:25Z | PASS (10 passed) | `ac91a2b8` + pre-commit dirty `a81545` | `python -m pytest tests/unit/test_validation_splitter_comparator.py tests/invariants/test_chronological_validation.py -v` | `outputs/tasks/T-078/runs/20261113T203125364Z_a81545_ac91a2b8/stamp.json` |
| 2026-11-13T20:25:54Z | FAIL (4 failed — reproduction before fix) | `ac91a2b8` + dirty `8c237b` | `python -m pytest tests/unit/test_validation_splitter_comparator.py -v` | `outputs/tasks/T-078/runs/20261113T202554939Z_8d05df_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `abbfabf07f023efdc77f038cfe6111111a0a9cf3` | Read-only `research` subagent (`Model: pro`, conv `3302ac51`) | 0 blocking; 3 informational/non-blocking notes | **APPROVED** (`outputs/tasks/T-078/REVIEW_abbfabf.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`10ddc0dd`, detached Batch 3 PASS `4a4975` at `10ddc0dd`). Not pushed; keep worktrees until owner removes them.
