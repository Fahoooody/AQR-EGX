# T-055 — GS Quant optional provider (first slice) + capability map

Status: REVIEW
Writer: Qoder / session-default (requested model not stated), since 2026-11-07 21:44 Cairo
Worktree: C:\Users\mofah\Desktop\AQR-EGX-wt\T-055   Branch: task/T-055   Base: 869e88e035517d29470a70f764ab0ee31bba93cc
Resources: test-home
Frontend checks: not needed (the quant panel renders the engine catalogue, parameter grids and the unavailable note
generically from the API — web/src/terminal/panels/quant.tsx:185-191, 632-635; no web/ change in this task)

## Goal
Add an optional GS Quant provider to the quant Research workbench: returns, realized volatility, drawdown and rolling
statistics on AQR-supplied panels, calling Goldman's open-source functions directly and preserving their conventions,
with provider + package version in saved results. Map gs-quant capabilities (offline / adapter / credentials) and review
its transaction-cost components for the separate Engine Settings work.

## Scope
Editable:
- docs/tasks/T-055-gsquant-provider.md (this file)
- src/egxlab/quant/gsquant.py (new engine module)
- src/egxlab/quant/workbench.py (ENGINE_MODULES declaration + gs-quant in implementation() library versions)
- tests/unit/test_quant_gsquant.py (new)
- tests/unit/test_api_quant.py, tests/unit/test_quant_core.py, tests/unit/test_quant_composition_independent.py
  (catalogue-integrity assertions only: an optional engine legitimately absent must be reported, not treated as a
  defect; every other engine keeps the existing clean-load requirement)
- pyproject.toml, uv.lock (new optional extra `gsquant = ["gs-quant==2.2.5"]`, Apache-2.0)
- PROVENANCE.md (admitted-library row)
- docs/research/gs_quant_2.2.5_capability_map.md (new: capability map, TCA review, issue #375 note)

Read only: everything else, including docs/evidence/, the main checkout, its data\ and the collector output.
Out of scope: authenticated GS services (GsSession, Marquee data/risk APIs); gs_quant.backtests (local backtest path
implicated by goldmansachs/gs-quant#375 — GenericDataSource look-ahead on datetime.date indexes, still present in
2.2.5); applied fees, borrow rules and EGX execution policy (stay under AQR's existing costs/MarketRuleVersion rules
and the separate Engine Settings work); re-deriving or benchmarking Goldman's formulas; any web/ change.

## Acceptance
- [x] gs-quant pinned to public release 2.2.5 as optional extra; app and full registry stay usable without it, with a
  clear unavailable message naming the package and install extra — proved by: stamp 20261107T221734874Z_d9d9fb
  (shared interpreter, package absent, 988 passed / 9 skipped over the four files)
- [x] With the package present, the provider runs through the normal workbench entry point (POST /api/v1/actions/
  quant-run and W.run_experiment) on synthetic and staged-admission panels; Goldman functions called directly; GS
  conventions preserved (vol annualized percent, drawdown negative ratio) — proved by: stamps 20261107T220650025Z_1cfddc
  and 20261107T222157998Z_62aa4b (isolated env T-055-env; 10 passed/1 skipped and 1008 passed/1 skipped)
- [x] Input dates (session calendar, holiday gaps), units, missing/withheld data (no fills, no false one-session
  returns), offline operation (no session/network), saved-result provenance (provider, gs-quant version, engine
  version, implementation artifact) — proved by the same stamps (tests in tests/unit/test_quant_gsquant.py)
- [x] Capability map + TCA review delivered — observation, artifact docs/research/gs_quant_2.2.5_capability_map.md
  (commit fc5546f)
- [ ] Independent read-only review of the final code commit recorded below (worker cannot mark own DONE)

## Owner decisions
- 2026-11-07 "Integrate Goldman Sachs' open-source GS Quant into AQR Lab. ... create a new isolated task and worktree
  using a verified free ID." — owner request, Qoder session (this task's charter)
- 2026-11-07 "Use the official package from https://github.com/goldmansachs/gs-quant and pin the public release you
  use. ... Add an optional GS Quant provider to the existing Research workbench. Start with returns, realized
  volatility, drawdown, and applicable rolling statistics on AQR-supplied data. Call Goldman's functions directly and
  preserve their conventions. Show the provider and version in saved results. Use AQR's existing data admission and
  point-in-time rules. Keep the app usable when the optional package is absent, with a clear unavailable message for
  this provider." — owner request, Qoder session
- 2026-11-07 "Review Goldman's transaction-cost components for the separate Engine Settings work. Keep applied fees,
  borrow rules and EGX execution policy under AQR's existing rules. Leave authenticated services and the local
  backtest path implicated by GitHub issue #375 outside this first slice." — owner request, Qoder session
- 2026-11-07 "Verify the wiring through the normal workbench entry point in an isolated environment. Check input dates,
  units, missing data, offline operation, and saved-result provenance. Skip re-deriving or benchmarking Goldman's
  formulas." — owner request, Qoder session
- 2026-11-07 ID verification: no docs/tasks/T-055-*, no branch task/T-055, no worktree T-055 existed before creation;
  no "gs-quant"/"Goldman" overlap found in docs/tasks, docs/decisions, src or web/src (writer's check, this session).

## Environment decision (worker interpretation, recorded for review)
AGENTS.md forbids `uv run`, `uv sync` and `pip install` (protection of the shared interpreter and the locked install).
The owner's charter requires verification "in an isolated environment" with the package present. This task therefore:
- creates a task-local venv OUTSIDE the repository at C:\Users\mofah\Desktop\AQR-EGX-wt\T-055-env using `uv venv` and
  installs into it only with `uv pip install --python <that venv>` (none of the three forbidden commands; the shared
  interpreter C:\Users\mofah\AppData\Local\egx-py312 is never modified);
- runs verify.ps1 with `-Python <that venv>\Scripts\python.exe` for package-present checks (the stamp records the
  interpreter and distributions) and with the default shared interpreter for package-absent checks;
- updates uv.lock with `uv lock` (additive only; not a forbidden command) so the new extra stays consistent with the
  lockfile. If the owner reads the prohibition more broadly, the remedy is to drop the isolated-env stamps and rerun
  after an owner-sanctioned install; no shared state was touched either way.

## Bookkeeping-only paths
This file. Every other change needs a new stamp.

## Checks (stamps only, newest first)
All stamps below were taken at HEAD 637aa85 with the implementation uncommitted in the working tree; that exact
content is now committed as fc5546f (map), 2be8ea5 (extra/lock) and a9330e7 (engine/tests/provenance). Isolated env =
C:\Users\mofah\Desktop\AQR-EGX-wt\T-055-env\Scripts\python.exe (gs-quant 2.2.5 present); shared = default egx-py312
(gs-quant absent). Four files = tests/unit/test_quant_gsquant.py tests/unit/test_api_quant.py
tests/unit/test_quant_core.py tests/unit/test_quant_composition_independent.py.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-07 22:21 | PASS (1008 passed, 1 skipped, 212s) | isolated env, four files, gs-quant present | verify.ps1 -Task T-055 -Python <T-055-env> -CommandLine "python -m pytest <four files>" | runs/20261107T222157998Z_62aa4b_637aa85a |
| 2026-11-07 22:17 | PASS (988 passed, 9 skipped, 153s) | shared interpreter, four files, gs-quant absent | verify.ps1 -Task T-055 -CommandLine "python -m pytest <four files>" | runs/20261107T221734874Z_d9d9fb_637aa85a |
| 2026-11-07 22:08 | FAIL (1 failed: ghost stub test asserted unavailable == [ghost] while gsquant legitimately absent) | shared interpreter, four files | same as 22:17 | runs/20261107T220840121Z_b099ab_637aa85a |
| 2026-11-07 22:06 | PASS (10 passed, 1 skipped, 29s) | isolated env, test_quant_gsquant.py only | verify.ps1 -Task T-055 -Python <T-055-env> -CommandLine "python -m pytest tests/unit/test_quant_gsquant.py" | runs/20261107T220650025Z_1cfddc_637aa85a |
| 2026-11-07 22:03 | FAIL (1 failed: test expected NaN drawdown at a missing-close session; GS rolling min skips NaN — test corrected to preserve the GS convention, engine unchanged) | isolated env, test_quant_gsquant.py only | same as 22:06 | runs/20261107T220350010Z_7fb862_637aa85a |
| 2026-11-07 21:45 | PASS baseline (986 tests, 456s, before any implementation edit) | shared interpreter, core/api/composition | verify.ps1 -Task T-055 -CommandLine "python -m pytest tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_composition_independent.py" | runs/20261107T214553562Z_c138fb_637aa85a |

Stamps live under C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-055\runs\<stamp>\stamp.json.

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 | gs-quant 2.2.5 released 2026-11-06 on PyPI, Apache-2.0, requires Python >=3.10; offline functions live in gs_quant.timeseries (econometrics/statistics); realized_volatility() in measures.py is credential-gated, offline equivalent is volatility(); issue #375 (GenericDataSource look-ahead with datetime.date indexes) confirmed still present in 2.2.5 data_sources.py | Qoder research subagent (PyPI JSON + 2.2.5 sdist + GitHub) | docs/research/gs_quant_2.2.5_capability_map.md (committed with this task) |
| 2026-11-07 | GS max_drawdown is a rolling-window statistic (min_periods=0, skips NaN): at a missing-close session it carries the window's worst drawdown (0.0 in the fixture), not NaN. Returns still honor the gap/mask contract (NaN, no one-session bridge). Test corrected to assert the GS convention; engine unchanged | Qoder (FAIL stamp 20261107T220350010Z, then PASS 20261107T220650025Z) | tests/unit/test_quant_gsquant.py::test_missing_close_stays_missing_in_every_artifact |
| 2026-11-07 | Package-absent run exposed one more strict-equality assertion (ghost stub test expected unavailable == [ghost]); now tolerates only the legitimate gsquant absence alongside ghost. No other exact-equality assertions on the unavailable list remain | Qoder (FAIL stamp 20261107T220840121Z, then PASS 20261107T221734874Z) | tests/unit/test_quant_core.py::test_a_declared_engine_that_cannot_import_is_recorded_not_silently_skipped |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-08 Qoder: implementation committed in green steps fc5546f (capability map), 2be8ea5 (extra + lock),
  a9330e7 (engine, registry declaration, tests, provenance). All verification green: package-absent PASS
  (988 passed) and package-present isolated PASS (1008 passed). Status -> REVIEW; dispatching independent read-only
  review of a9330e7. Two FAILs encountered and fixed are recorded in Checks/Observations (both were test assertions,
  not engine behavior; GS conventions preserved per the charter).
- 2026-11-07 21:44 Qoder: task created; worktree task/T-055 at base 869e88e; T-055 verified free; no overlapping
  GS Quant work found; capability research done (2.2.5 pinned as target).

## Next action
Independent read-only review of commit a9330e7 (engine + tests + provenance; with 2be8ea5 extra/lock and fc5546f map
as context) against the Acceptance list, recorded in the Review table. Worker cannot mark own DONE. After review,
owner integrates task/T-055 into claude/egx-quant-lab-build-xrej1s; Engine Settings TCA decision remains separate
(GS transaction models are user-parameterized, no data-driven estimator — AQR costs/MarketRuleVersion stay
authoritative, see capability map).