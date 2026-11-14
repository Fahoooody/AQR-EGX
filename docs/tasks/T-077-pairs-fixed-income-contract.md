# T-077 — Quant Pairs & Fixed-Income Contract Alignment and Yield Bounds

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 22:22 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-077   Branch: task/T-077   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline synthetic/QuantLib unit fixtures)
Frontend checks: not needed (backend quant module contract & validation updates only)

## Goal
Align `src/egxlab/quant/pairs.py` parameter disclosures (`exit_z` signed crossing, `max_hold` signal-to-next-session fill timing) with simulation logic, and harden `src/egxlab/quant/fixed_income.py` yield domain checks (`-1.0 < y <= MAX_YIELD`) plus settlement/curve-extrapolation disclosures.

## Scope
Editable:
- `docs/tasks/T-077-pairs-fixed-income-contract.md`
- `src/egxlab/quant/pairs.py`
- `src/egxlab/quant/fixed_income.py`
- `tests/unit/test_quant_pairs_fixed_income_contract.py`
Read only: everything else.
Out of scope: altering live long-only execution policy (Rule 7 preserved) or integrating into main.

## Acceptance
- [x] `pairs.py` docstrings, `SPEC.params`, and `SPEC.limitations` accurately disclose signed `exit_z` crossings and `max_hold` signal close -> next-session fill timing while keeping `SPEC.version == "pairs-backtester/3"` and `production_data_eligible == "NO"` — proved by `9b6f3e`.
- [x] `fixed_income.py` enforces `-1.0 < y <= MAX_YIELD` in `_check_yield` and filters out-of-domain points in `price_yield_grid`, while documenting the 2-day `settlement_days` assumption and flat zero-curve extrapolation before the first tenor node — proved by `9b6f3e`.
- [x] All 118 contract and regression tests across `pairs`, `fixed_income`, and `api_quant` pass on clean commit `8e48458a` — proved by `9b6f3e`.
- [x] Independent read-only Pro review approved and saved at `outputs/tasks/T-077/REVIEW_8e48458.md`.

## Owner decisions
- 2026-11-13 Quantitative contract alignment and numerical boundary hardening across engines (Completion Checklist Section 6).
- ID verification 2026-11-13: `T-077` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-077-pairs-fixed-income-contract.md`) and `outputs/tasks/T-077/REVIEW_8e48458.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:08:32Z | PASS (104 passed — detached Batch 3 acceptance) | `10ddc0dd` (`T-078-check`, `-ExpectBranch DETACHED`, merged `T-076` @ `5215d4a0`, `T-077` @ `44d21b3a`, `T-078` @ `10ddc0dd`) | `python -m pytest tests/unit/test_openfigi_corroboration.py tests/unit/test_identity_master.py tests/unit/test_quant_pairs_fixed_income_contract.py tests/unit/test_quant_pairs.py tests/unit/test_quant_fixed_income.py tests/unit/test_validation_splitter_comparator.py tests/invariants/test_chronological_validation.py -v` | `outputs/tasks/T-078/runs/20261114T010817363Z_4a4975_10ddc0dd/stamp.json` |
| 2026-11-13T20:37:56Z | PASS (118 passed in 64.84s) | `8e48458a45e85a5c08e64bbb0b629a9184128489` (clean, 0 changed paths) | `python -m pytest tests/unit/test_quant_pairs_fixed_income_contract.py tests/unit/test_quant_pairs.py tests/unit/test_quant_pairs_disclosure.py tests/unit/test_quant_pairs_independent.py tests/unit/test_quant_fixed_income.py tests/unit/test_api_quant.py -v` | `outputs/tasks/T-077/runs/20261113T203756648Z_9b6f3e_8e48458a/stamp.json` |
| 2026-11-13T20:32:07Z | PASS (112 passed) | `ac91a2b8` + pre-commit dirty `7ca816` | `python -m pytest ... -v` | `outputs/tasks/T-077/runs/20261113T203207614Z_7ca816_ac91a2b8/stamp.json` |
| 2026-11-13T20:25:06Z | FAIL (reproduction before fix) | `ac91a2b8` + dirty `d573ef` | `python -m pytest tests/unit/test_quant_pairs_fixed_income_contract.py -v` | `outputs/tasks/T-077/runs/20261113T202506248Z_d573ef_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `8e48458a45e85a5c08e64bbb0b629a9184128489` | Read-only `research` subagent (`Model: pro`, conv `097c8587`) | 0 blocking; 0 non-blocking findings | **APPROVED** (`outputs/tasks/T-077/REVIEW_8e48458.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`44d21b3a`, detached Batch 3 PASS `4a4975` at `10ddc0dd`). Not pushed; keep worktrees until owner removes them.
