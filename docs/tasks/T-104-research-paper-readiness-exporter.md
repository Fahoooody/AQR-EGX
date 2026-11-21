# T-104 — Deterministic Research-Paper Readiness Exporter, Verifier, CLI & Read-Only API

Status: **IN_PROGRESS**
Writer: Antigravity / Orchestrator (Neon), 2026-11-20 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-104`   Branch: `task/T-104`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: isolated throwaway `demo` stores & synthetic Quant fixtures (never touches shared `outputs/egx_collection_v1` or peer worktree `T-097`).

## Scope

- Implement `src/egxlab/research/paper_readiness.py` (`build_paper_packet`, `export_paper_packet`, `verify_paper_packet`) assembling deterministic methods inventory, origin-separated lineage counts (`DEMO`/`SYNTHETIC`/`FIXTURE` vs `STAGED_RESEARCH` vs `REAL`), experiment/trial/packet/scorecard summaries, disclosed limitations, and canonical SHA-256 verification.
- Add `egxlab research paper-packet [--out-dir] [--verify]` in `src/egxlab/cli.py` using `Store.open_readonly`.
- Add read-only `GET /api/v1/research/paper-readiness` in `src/egxlab/api/{contracts.py,service.py,app.py}` and document it in `docs/API.md` (alongside reconciling pre-existing `6ea1b60` undocumented `/research/scorecards`, `/research/numeric-facts`, `/actions/numeric-fact-verify` and updating the stale write-count pin in `tests/unit/test_quant_composition_independent.py` from `14/13` to `15/14` for T-092's `numeric-fact-verify`).
- Add regression tests `tests/unit/test_paper_readiness.py`.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
