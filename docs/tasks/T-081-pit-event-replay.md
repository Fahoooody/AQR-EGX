# T-081 — Bounded Offline Dual-Clock Point-in-Time Event Replay

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 23:19 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-081   Branch: task/T-081   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (100% offline synthetic market/disclosure event fixtures; optional `csp` detection)
Frontend checks: not needed (backend research replay module only)

## Goal
Implement a bounded offline point-in-time event replay engine (`src/egxlab/research/pit_replay.py`) modeling late-arriving disclosures and restatements across explicit `event_timestamp` and `known_from` clocks, proving historical cutoff snapshot invariance (`verify_cutoff_invariance`) and detecting optional Point72 `csp` availability (`detect_csp_runtime`) with a deterministic native fallback (`native_monotonic_pit_engine`).

## Scope
Editable:
- `docs/tasks/T-081-pit-event-replay.md`
- `src/egxlab/research/pit_replay.py`
- `tests/unit/test_pit_replay.py`
Read only: everything else.
Out of scope: installing `csp` into the shared Python environment or reading live feeds.

## Acceptance
- [x] Naive timestamps and `known_from < event_timestamp` fail closed with `ValueError` — proved by `d9de9b`.
- [x] Late arrivals stay excluded at earlier cutoffs, record exact `late_arrival_lag_seconds` upon visibility, and later restatements (`revision_number`, `supersedes_event_id`) leave earlier cutoff SHA-256 `snapshot_digest`s identical (`verify_cutoff_invariance`) — proved by `d9de9b`.
- [x] `detect_csp_runtime()` selects `native_monotonic_pit_engine` cleanly without mutating state when `csp` is absent — proved by `d9de9b`.
- [x] Focused + chronological invariant suite (`8 passed in 3.00s`, `0 changed paths`, `external_protected_changed_warning: []`) passes on clean commit `3003ca6f`; independent read-only Pro review (`outputs/tasks/T-081/REVIEW_3003ca6.md`) approved.

## Owner decisions
- 2026-11-13 "Run one bounded Point72 CSP offline replay with late and corrected events and prove earlier results remain accurate at their original cutoffs." — Completion Checklist Section 8 / Mission priorities.
- Shared environment install of `csp` remains gated behind owner approval; native monotonic engine provides exact offline replay in the interim.

## Bookkeeping-only paths
This file (`docs/tasks/T-081-pit-event-replay.md`) and `outputs/tasks/T-081/REVIEW_3003ca6.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:11:06Z | PASS (58 passed — detached Batch 4 acceptance) | `f0598a4c` (`T-082-check`, `-ExpectBranch DETACHED`, merged `T-075` @ `65407a1a`, `T-080` @ `0259be92`, `T-081` @ `437a6ffc`, `T-082` @ `f0598a4c`) | `python -m pytest tests/unit/test_extract_structured.py tests/unit/test_numeric_gate.py tests/unit/test_extract_docs.py tests/unit/test_dtale_inspect.py tests/unit/test_pit_replay.py tests/invariants/test_chronological_validation.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-082/runs/20261114T011043861Z_91feb1_f0598a4c/stamp.json` |
| 2026-11-13T21:27:44Z | PASS (8 passed in 3.00s) | `3003ca6fbe11e43e5218ee676e547842189f9b61` (clean, 0 changed paths) | `python -m pytest tests/unit/test_pit_replay.py tests/invariants/test_chronological_validation.py -v` | `outputs/tasks/T-081/runs/20261113T212744567Z_d9de9b_3003ca6f/stamp.json` |
| 2026-11-13T21:24:33Z | PASS (2 passed in 0.82s) | `ac91a2b8` + pre-commit dirty `b54daa` | `python -m pytest tests/unit/test_pit_replay.py -v` | `outputs/tasks/T-081/runs/20261113T212433201Z_b54daa_ac91a2b8/stamp.json` |
| 2026-11-13T21:20:18Z | FAIL (exit 2 — reproduction before fix) | `ac91a2b8` + dirty `b7731e` | `python -m pytest tests/unit/test_pit_replay.py -v` | `outputs/tasks/T-081/runs/20261113T212018120Z_b7731e_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `3003ca6fbe11e43e5218ee676e547842189f9b61` | Read-only `research` subagent (`Model: pro`, conv `8ddf39d8`) | 0 blocking; 3 non-blocking/informational notes | **APPROVED** (`outputs/tasks/T-081/REVIEW_3003ca6.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`437a6ffc`, detached Batch 4 PASS `91feb1` at `f0598a4c`). Not pushed; keep worktrees until owner removes them.
