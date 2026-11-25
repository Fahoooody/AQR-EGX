# T-108 — EGX Price Status Evidence Matrix vs `T-106`

Status: IN_PROGRESS
Writer: Antigravity / Gemini 4 Argon (High), assigned 2026-11-25 Cairo (read-only evidence track)
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-108`   Branch: `task/T-108`   Base: `b2350a6eab5498c216bf14cb231bd2a109741d1c`
Resources: Read-only inspection of saved calendar notices, saved market snapshots, saved disclosures/bulletins, `T-106` code, and `outputs\egx_collection_v1` accessed strictly read-only via `egxlab.staging.collector_bridge.snapshot` (temporary copies outside repo under `outputs\tasks\T-108\scratch\`). Zero live collector requests.
Frontend checks: not needed (no `src/` or `web/` edits).

## Goal
Close the evidence gap behind EGX price status by inspecting saved calendar notices, market snapshots, and collector provenance through approved read-only paths; finding dated official notices or bulletins (where available) supporting examples of suspension/trading halt, no trades, and exchange closure; documenting what each source proves about instrument, session, and availability time; and building a case matrix comparing those evidentiary states against `T-106`'s behavior when a quote is stale or collection fails.

## Scope
Editable:
- `docs/tasks/T-108-egx-price-status-evidence-matrix.md` (this file)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\**` (case matrix, evidence notes, scratch read-only SQLite snapshots)

Read only / Untouched:
- `src/**`, `web/**`, `tests/**`, `fixtures/**`, `C:\Users\mofah\Desktop\AQR-EGX`, `data/`, `outputs/egx_collection_v1` (accessed ONLY via `collector_bridge.snapshot`), shared vault files (`Active Work and Next Steps.md`, `Completion Checklist.md`, `CHECKPOINT.md`), `docs/WORKER_RULES.md`.

Out of scope:
- Live requests to the collector, running collector scripts, canonical data admission, app code edits (record any code proposal for coordinator scheduling), or pushing branches.

## Acceptance
- [ ] **Approved read-only inspection:** Inspected saved calendar notices (`docs/evidence/`, `T-062`), saved market snapshots (`outputs\aqr_market_data_foundation_20261025\market_home`, `outputs\egx_collection_v1\data\market_home` / `runs` via read-only copy or `collector_bridge.snapshot`), and `T-106` (`src/egxlab/api/market_view.py`, `contracts.py`).
- [ ] **Official notice examples:** Identified dated official notices or bulletins (locally saved or bounded public-source references; clearly recording any unavailable/unretained cases) for examples of (1) suspension/trading halt, (2) no trades, and (3) exchange closure/holiday.
- [ ] **Evidentiary proof & clocks:** For each source, documented what it proves about instrument, session, and time of availability (`available_at` vs `recorded_at`, timezone certification) vs what stays unknown.
- [ ] **Case matrix vs `T-106`:** Produced `outputs\tasks\T-108\EGX_PRICE_STATUS_EVIDENCE_MATRIX.md` with exact sources, expected AQR labels, comparison with `T-106` stale/lag/conflict/missing/quarantined/capture-failure cases, and explicit proof that a missing price or failed capture never proves a suspension or no-trade session.
- [ ] **Independent read-only review:** Spot-check of consequential source claims returns `APPROVE`.

## Owner decisions
- 2026-11-25 Swarm dispatch: Reserved `T-108` cleanly on `b2350a6e`; assigned to `price-evidence` (`Gemini 4 Argon (High)`). Strictly read-only on app code, canonical data, and live collector.

## Bookkeeping-only paths
This file (`docs/tasks/T-108-egx-price-status-evidence-matrix.md`) and external files under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-108\`.

## Review
*(Pending independent read-only review)*

## Next action
`price-evidence` to inspect saved notices, snapshots, collector provenance via `collector_bridge.snapshot`, and `T-106` logic, write `outputs\tasks\T-108\EGX_PRICE_STATUS_EVIDENCE_MATRIX.md`, update this task file, commit on `task/T-108`, and report to `@coordinator`.
