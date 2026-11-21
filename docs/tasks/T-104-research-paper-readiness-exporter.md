# T-104 — Deterministic Research-Paper Readiness Exporter, Verifier, CLI & Read-Only API

Status: **DONE (review-ready, not integrated, not pushed)**
Writer: Antigravity / Gemini 4 Neon (Medium), resumed 2026-11-21 Cairo from Antigravity / Orchestrator (Neon) 2026-11-20 Cairo handoff
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-104`   Branch: `task/T-104`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)   Code HEAD: `3e67a8c3`
Resources: isolated throwaway `demo` stores & synthetic Quant fixtures (never touches shared `outputs/egx_collection_v1` or peer worktree `T-097`).

## Scope

- Implement `src/egxlab/research/paper_readiness.py` (`build_paper_packet`, `export_paper_packet`, `verify_paper_packet`) assembling deterministic methods inventory, origin-separated lineage counts (`DEMO`/`SYNTHETIC`/`FIXTURE`/`HYPOTHETICAL_INPUTS` vs `MANUAL` vs `STAGED_RESEARCH` vs `REAL`), append-only `registry.RetirementRecord` + `retired_at` exclusion on active real approvals, experiment/trial/packet/scorecard summaries, disclosed limitations, and canonical SHA-256 verification rejecting duplicate/unexpected `MANIFEST.sha256` entries and non-object JSON roots.
- Add `egxlab research paper-packet [--out-dir] [--verify]` in `src/egxlab/cli.py` using `Store.open_readonly`.
- Add read-only `GET /api/v1/research/paper-readiness` in `src/egxlab/api/{contracts.py,service.py,app.py}` (including `manual_records_count` and empty-home HTTP 200 handling without creating a DB file) and document it in `docs/API.md` (alongside reconciling pre-existing `6ea1b60` undocumented `/research/scorecards`, `/research/numeric-facts`, `/actions/numeric-fact-verify` and updating the stale write-count pin in `tests/unit/test_quant_composition_independent.py` from `14/13` to `15/14` for T-092's `numeric-fact-verify`).
- Add regression tests `tests/unit/test_paper_readiness.py` covering deterministic scorecard selection ordering, `RetirementRecord` + `retired_at` retirement, `MANUAL` separation, duplicate/unexpected manifest & non-object JSON tampering, empty-home HTTP 200, DB SHA-256 preservation, and narrowly scoped Starlette `httpx` deprecation warning filtering.

## Remaining Non-Blocking Limitations

- `NON_EQUIVALENCE_STATEMENT` prose mentions `HYPOTHETICAL_COMPETITION_SHORTING` while the counter groups `HYPOTHETICAL_INPUTS` (aligning the prose label is a future minor cleanup).
- `default_code_revision()` does not specify a subprocess `timeout` or catch `OSError`/`FileNotFoundError` if `git` is absent from PATH.
- `campaigns_count` is tracked in `data_lineage` while `origin_counts` aggregates hypotheses, trials, packets, approvals, scorecards, and quant experiments (not `ResearchCampaign`).
- CLI `egxlab research paper-packet` intentionally exits with a message when `db_path` does not exist yet (matching `cmd_library`), whereas `GET /api/v1/research/paper-readiness` returns HTTP 200 on an empty home.
- Software verification only; `real_market_validated` remains `False` without admitted REAL data and active owner approvals.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-21T15:58:58Z | PASS (`CLI_SMOKE_OK`, `db_sha256_preserved: true`) | `HEAD 3e67a8c3` (`0` changed paths, `extWarn: []`) | `python C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-104\verify_cli_smoke.py` | `outputs/tasks/T-104/runs/20261121T155858520Z_05df80_3e67a8c3/stamp.json` |
| 2026-11-21T15:55:48Z | PASS (`1020 passed`, `0 warnings`) | `HEAD 3e67a8c3` (`0` changed paths, `extWarn: []`) | `python -m pytest tests/unit/test_paper_readiness.py tests/unit/test_quant_composition_independent.py tests/unit/test_default_suite_isolation.py tests/unit/test_api_app.py` | `outputs/tasks/T-104/runs/20261121T155547128Z_3d9313_3e67a8c3/stamp.json` |
| 2026-11-21T15:54:31Z | PASS (`28 passed`, `0 warnings`, pre-commit) | `HEAD 6ea1b607` + dirty | `python -m pytest tests/unit/test_paper_readiness.py tests/unit/test_default_suite_isolation.py -v` | `outputs/tasks/T-104/runs/20261121T155431143Z_4d5876_6ea1b607/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `3e67a8c3` | Antigravity `research` subagent (`Model: pro`, conv `0d00f3bd-a796-411e-9915-f7b9ebc98938`, read-only; `outputs/tasks/T-104/REVIEW_3e67a8c.md`) | Verified all 5 hardening requirements, clean tree, clean-SHA stamp `3d9313` (`1020 passed`, `0 warnings`), read-only DB access, canonical hashing, and route docs. 0 blocking findings; 4 non-blocking notes recorded above. | **APPROVE** |

## Next action

Queue `task/T-104` (code `3e67a8c3` + DONE bookkeeping commit) in the local integration packet for owner review. When integrating alongside `T-100` and `T-101`, reconcile shared `docs/API.md`, `src/egxlab/api/{app.py,contracts.py,service.py}`, and set the combined write-route assertion in `tests/unit/test_quant_composition_independent.py` to `17/16`.

## Log (newest first)

- 2026-11-21 Cairo Antigravity / Gemini 4 Neon (Medium): Completed all 5 hardening items, committed scoped code at `3e67a8c3`, obtained clean-SHA PASS stamps (`3d9313` 1020 passed / 0 warnings; `05df80` CLI smoke PASS), received independent read-only Pro review **APPROVE** (`REVIEW_3e67a8c.md`), and marked `T-104` `DONE (review-ready, not integrated, not pushed)`.
- 2026-11-20 Cairo Antigravity / Orchestrator (Neon): Initial implementation across 9 uncommitted files before Plan-mode tool block handoff.
