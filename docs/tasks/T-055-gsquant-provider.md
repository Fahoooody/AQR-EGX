# T-055 — GS Quant optional provider (first slice) + capability map

Status: IN_PROGRESS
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
- [ ] gs-quant pinned to public release 2.2.5 as optional extra; app and full registry stay usable without it, with a
  clear unavailable message naming the package and install extra — proved by: verify.ps1 -CommandLine
  "python -m pytest tests/unit/test_quant_gsquant.py tests/unit/test_api_quant.py tests/unit/test_quant_core.py
  tests/unit/test_quant_composition_independent.py" (shared interpreter, package absent)
- [ ] With the package present, the provider runs through the normal workbench entry point (POST /api/v1/actions/
  quant-run and W.run_experiment) on synthetic and staged-admission panels; Goldman functions called directly; GS
  conventions preserved (vol annualized percent, drawdown negative ratio) — proved by: verify.ps1 -Python <isolated
  env> -CommandLine "python -m pytest tests/unit/test_quant_gsquant.py tests/unit/test_api_quant.py"
- [ ] Input dates (session calendar, holiday gaps), units, missing/withheld data (no fills, no false one-session
  returns), offline operation (no session/network), saved-result provenance (provider, gs-quant version, engine
  version, implementation artifact) — proved by the same two stamps
- [ ] Capability map + TCA review delivered — observation, artifact docs/research/gs_quant_2.2.5_capability_map.md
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
| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 | gs-quant 2.2.5 released 2026-11-06 on PyPI, Apache-2.0, requires Python >=3.10; offline functions live in gs_quant.timeseries (econometrics/statistics); realized_volatility() in measures.py is credential-gated, offline equivalent is volatility(); issue #375 (GenericDataSource look-ahead with datetime.date indexes) confirmed still present in 2.2.5 data_sources.py | Qoder research subagent (PyPI JSON + 2.2.5 sdist + GitHub) | docs/research/gs_quant_2.2.5_capability_map.md (committed with this task) |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |

## Log (newest first)
- 2026-11-07 21:44 Qoder: task created; worktree task/T-055 at base 869e88e; T-055 verified free; no overlapping
  GS Quant work found; capability research done (2.2.5 pinned as target).

## Next action
Run the baseline stamp: from this worktree, verify.ps1 -Task T-055 -CommandLine "python -m pytest
tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_composition_independent.py" with the
shared interpreter, then implement src/egxlab/quant/gsquant.py.