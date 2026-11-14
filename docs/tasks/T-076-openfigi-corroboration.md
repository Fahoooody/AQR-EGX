# T-076 — OpenFIGI Current Security Identity Corroboration Adapter

Status: DONE
Writer: Antigravity / Gemini 4 Hydrogen Medium (directed by Orchestrator Argon), since 2026-11-13 22:20 Cairo
Integrator: Antigravity / Orchestrator Argon & Gemini 4 Hydrogen Medium (authorized by owner 2026-11-14)
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-076   Branch: task/T-076   Base: ac91a2b8f5dfa1f1839b72576ea02af132d51bad
Resources: test-home (unit tests execute 100% offline using `httpx.MockTransport` and in-memory SQLite stores)
Frontend checks: not needed (backend identity module only)

## Goal
Implement an offline-testable OpenFIGI `/v3/mapping` corroboration adapter (`src/egxlab/identity/openfigi.py`) that records raw responses and SHA-256 digests alongside local dated security master comparisons while strictly prohibiting automatic writes to `security_versions`/`security_aliases` or false historical identity certification (`historical_identity_certified: Literal[False] = False`).

## Scope
Editable:
- `docs/tasks/T-076-openfigi-corroboration.md`
- `src/egxlab/identity/openfigi.py`
- `tests/unit/test_openfigi_corroboration.py`
Read only: everything else (including `master.py`, `contracts.py`, `store.py`).
Out of scope: network calls in tests, mutating dated security master tables, or integrating into main.

## Acceptance
- [x] Builds `/v3/mapping` payloads (`idType: "ID_ISIN"`, `exchCode: "EC"`) with optional `X-OPENFIGI-APIKEY`, preserves verbatim `raw_response_json`, `raw_response_sha256`, and timezone-aware UTC `retrieved_at` — proved by `4b23bd`.
- [x] Classifies matches into `EXACT`, `AMBIGUOUS` (multiple tickers/share classes), `MISSING`, and `ERROR`; compares against `master.resolve` / `master.version_on` without overwriting `security_versions` or `security_aliases` — proved by `4b23bd`.
- [x] Enforces `historical_identity_certified: Literal[False] = False`, persists batches strictly under `store.docs` (`OpenFIGICorroborationBatch`), and fails closed on naive timestamps or malformed payloads — proved by `4b23bd`.
- [x] Regression suites (`test_identity_master.py`, `test_saved_question_identity.py`, `test_identity_pit.py`, `test_dr009_audit_repairs.py`) pass cleanly (52 passed in 104.55s) and independent Pro review (`outputs/tasks/T-076/REVIEW_4ffa749.md`) approved.

## Owner decisions
- 2026-11-13 "Follow the checklist for OpenFIGI..." — Completion Checklist Section 10.
- ID verification 2026-11-13: `T-076` verified free before claiming.

## Bookkeeping-only paths
This file (`docs/tasks/T-076-openfigi-corroboration.md`) and `outputs/tasks/T-076/REVIEW_4ffa749.md`. Any future change to code or tests invalidates clean-SHA stamps and requires a new verification stamp and review.

## Checks (stamps only, newest first)
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-14T01:08:32Z | PASS (104 passed — detached Batch 3 acceptance) | `10ddc0dd` (`T-078-check`, `-ExpectBranch DETACHED`, merged `T-076` @ `5215d4a0`, `T-077` @ `44d21b3a`, `T-078` @ `10ddc0dd`) | `python -m pytest tests/unit/test_openfigi_corroboration.py tests/unit/test_identity_master.py tests/unit/test_quant_pairs_fixed_income_contract.py tests/unit/test_quant_pairs.py tests/unit/test_quant_fixed_income.py tests/unit/test_validation_splitter_comparator.py tests/invariants/test_chronological_validation.py -v` | `outputs/tasks/T-078/runs/20261114T010817363Z_4a4975_10ddc0dd/stamp.json` |
| 2026-11-13T20:35:19Z | PASS (52 passed in 104.55s) | `4ffa7497ed82d97596af8b4aaa8d6505d280837e` (clean, 0 changed paths) | `python -m pytest tests/unit/test_openfigi_corroboration.py tests/unit/test_identity_master.py tests/unit/test_saved_question_identity.py tests/unit/test_identity_pit.py tests/unit/test_dr009_audit_repairs.py -v` | `outputs/tasks/T-076/runs/20261113T203519027Z_4b23bd_4ffa7497/stamp.json` |
| 2026-11-13T20:27:35Z | PASS | `ac91a2b8` + pre-commit dirty `2ce3c5` | `python -m pytest tests/unit/test_openfigi_corroboration.py tests/unit/test_identity_master.py tests/unit/test_saved_question_identity.py tests/unit/test_identity_pit.py tests/unit/test_dr009_audit_repairs.py -v` | `outputs/tasks/T-076/runs/20261113T202735267Z_2ce3c5_ac91a2b8/stamp.json` |
| 2026-11-13T20:23:56Z | FAIL (reproduction before implementation) | `ac91a2b8` + dirty `d1f7b0` | `python -m pytest tests/unit/test_openfigi_corroboration.py -v` | `outputs/tasks/T-076/runs/20261113T202356766Z_d1f7b0_ac91a2b8/stamp.json` |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| `4ffa7497ed82d97596af8b4aaa8d6505d280837e` | Read-only `research` subagent (`Model: pro`, conv `dd85a64e`) | 0 blocking; 2 minor operational notes (batch chunking <=10/100 for full universe callers, HTTP 429 retry backoff on caller client) | **APPROVED** (`outputs/tasks/T-076/REVIEW_4ffa749.md`) |

## Next action
Done and locally integrated into `claude/egx-quant-lab-build-xrej1s` (`5215d4a0`, detached Batch 3 PASS `4a4975` at `10ddc0dd`). Not pushed; keep worktrees until owner removes them.
