# T-055 — GS Quant optional provider (first slice) + capability map

Status: DONE (integrated locally 2026-11-09 at ff8b1df on the owner's "Yes, integrate both"; detached acceptance PASS; not pushed)
Writer: Qoder / session-default (requested model not stated), since 2026-11-07 21:44 Cairo
Integrator: Claude Code / Opus 5.5, named by the owner 2026-11-09 (bookkeeping edits only; no code change)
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
  clear unavailable message naming the package and install extra — proved by: FINAL stamp 20261108T034207483Z_7ccaf1
  (clean HEAD c7f60ed6, shared interpreter, package absent, 988 passed / 9 skipped over the four files)
- [x] With the package present, the provider runs through the normal workbench entry point (POST /api/v1/actions/
  quant-run and W.run_experiment) on synthetic and staged-admission panels; Goldman functions called directly; GS
  conventions preserved (vol annualized percent, drawdown negative ratio) — proved by: FINAL stamp
  20261108T034315110Z_4bea14 (clean HEAD c7f60ed6, isolated env T-055-env, 1008 passed / 1 skipped)
- [x] Input dates (session calendar, holiday gaps), units, missing/withheld data (no fills, no false one-session
  returns), offline operation (no session/network), saved-result provenance (provider, gs-quant version, engine
  version, implementation artifact) — proved by the same FINAL stamps (tests in tests/unit/test_quant_gsquant.py)
- [x] Capability map + TCA review delivered — observation, artifact docs/research/gs_quant_2.2.5_capability_map.md
  (commit fc5546f)
- [x] Independent read-only review of the final code commit recorded below (same-client Qoder subagent, verdict
  ACCEPT — see Review table; worker cannot mark own DONE, and the owner may still require a cross-client pass)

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
- 2026-11-09 "Yes, integrate both" — owner, Claude Code session, answering "Shall I integrate T-055 and T-056
  locally as the named integrator?" (names Claude Code / Opus 5.5 integrator of task/T-055 and task/T-056; local
  integration only, no push, no shared-install change)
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
The two FINAL stamps bind clean HEAD c7f60ed6 (0 changed paths) and are the acceptance evidence. Earlier stamps were
taken at HEAD 637aa85 with the implementation uncommitted (verify.ps1's dirty-digest hashes paths+status, not bytes —
review MINOR-1); that content is committed as fc5546f (map), 2be8ea5 (extra/lock), a9330e7 (engine/tests/provenance),
5fe9920 (review disclosure fix) and c7f60ed (carry-forward test). Isolated env =
C:\Users\mofah\Desktop\AQR-EGX-wt\T-055-env\Scripts\python.exe (gs-quant 2.2.5 present); shared = default egx-py312
(gs-quant absent). Four files = tests/unit/test_quant_gsquant.py tests/unit/test_api_quant.py
tests/unit/test_quant_core.py tests/unit/test_quant_composition_independent.py.

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-09 13:38 | PASS POST-INTEGRATION (1009 tests: 1008 passed, 1 skipped) | DETACHED merge ff8b1df9, 0 changed paths, isolated env T-055-env (gs-quant 2.2.5 present) | verify.ps1 -Task T-055 -ExpectBranch DETACHED -Python <T-055-env> -CommandLine "python -m pytest <four files> -q" (worktree T-055-check) | runs/20261109T133836094Z_743758_ff8b1df9 |
| 2026-11-09 13:37 | PASS POST-INTEGRATION (997 tests: 988 passed, 9 skipped) | DETACHED merge ff8b1df9, 0 changed paths, shared interpreter (gs-quant absent) | verify.ps1 -Task T-055 -ExpectBranch DETACHED -CommandLine "python -m pytest <four files> -q" (worktree T-055-check) | runs/20261109T133719472Z_40fec5_ff8b1df9 |
| 2026-11-08 03:43 | PASS (1008 passed, 1 skipped) FINAL | isolated env, four files, CLEAN HEAD c7f60ed6 | verify.ps1 -Task T-055 -Python <T-055-env> -CommandLine "python -m pytest <four files>" | runs/20261108T034315110Z_4bea14_c7f60ed6 |
| 2026-11-08 03:42 | PASS (988 passed, 9 skipped) FINAL | shared interpreter, four files, CLEAN HEAD c7f60ed6 | verify.ps1 -Task T-055 -CommandLine "python -m pytest <four files>" | runs/20261108T034207483Z_7ccaf1_c7f60ed6 |
| 2026-11-08 03:39 | PASS (10 passed, 1 skipped) | isolated env, test_quant_gsquant.py, HEAD 5fe9920 + carry-forward test (committed as c7f60ed) | verify.ps1 -Task T-055 -Python <T-055-env> -CommandLine "python -m pytest tests/unit/test_quant_gsquant.py" | runs/20261108T033923504Z_c610a9_5fe99204 |
| 2026-11-08 03:31 | PASS (1008 passed, 1 skipped) | isolated env, four files, CLEAN HEAD 5fe99204 | same as 03:43 | runs/20261108T033153567Z_11d104_5fe99204 |
| 2026-11-07 22:55 | PASS (988 passed, 9 skipped) | shared interpreter, four files, CLEAN HEAD 5fe99204 | same as 03:42 | runs/20261107T225505656Z_d9870f_5fe99204 |
| 2026-11-07 22:53 | PASS (10 passed, 1 skipped) | isolated env, test_quant_gsquant.py, HEAD 181a2bf + review fixes (committed as 5fe9920) | same as 03:39 | runs/20261107T225322757Z_4530bd_181a2bf7 |
| 2026-11-07 22:21 | PASS (1008 passed, 1 skipped, 212s) | isolated env, four files, gs-quant present (dirty at 637aa85) | same as 03:43 | runs/20261107T222157998Z_62aa4b_637aa85a |
| 2026-11-07 22:17 | PASS (988 passed, 9 skipped, 153s) | shared interpreter, four files, gs-quant absent (dirty at 637aa85) | same as 03:42 | runs/20261107T221734874Z_d9d9fb_637aa85a |
| 2026-11-07 22:08 | FAIL (1 failed: ghost stub test asserted unavailable == [ghost] while gsquant legitimately absent) | shared interpreter, four files | same as 03:42 | runs/20261107T220840121Z_b099ab_637aa85a |
| 2026-11-07 22:06 | PASS (10 passed, 1 skipped, 29s) | isolated env, test_quant_gsquant.py only | same as 03:39 | runs/20261107T220650025Z_1cfddc_637aa85a |
| 2026-11-07 22:03 | FAIL (1 failed: test expected NaN drawdown at a missing-close session; GS rolling min skips NaN — test corrected to preserve the GS convention, engine unchanged) | isolated env, test_quant_gsquant.py only | same as 03:39 | runs/20261107T220350010Z_7fb862_637aa85a |
| 2026-11-07 21:45 | PASS baseline (986 tests, 456s, before any implementation edit) | shared interpreter, core/api/composition | verify.ps1 -Task T-055 -CommandLine "python -m pytest tests/unit/test_quant_core.py tests/unit/test_api_quant.py tests/unit/test_quant_composition_independent.py" | runs/20261107T214553562Z_c138fb_637aa85a |

Stamps live under C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-055\runs\<stamp>\stamp.json.

## Observations
| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-11-07 | gs-quant 2.2.5 released 2026-11-06 on PyPI, Apache-2.0, requires Python >=3.10; offline functions live in gs_quant.timeseries (econometrics/statistics); realized_volatility() in measures.py is credential-gated, offline equivalent is volatility(); issue #375 (GenericDataSource look-ahead with datetime.date indexes) confirmed still present in 2.2.5 data_sources.py | Qoder research subagent (PyPI JSON + 2.2.5 sdist + GitHub) | docs/research/gs_quant_2.2.5_capability_map.md (committed with this task) |
| 2026-11-07 | GS max_drawdown is a rolling-window statistic (min_periods=0, skips NaN): at a missing-close session it carries the window's worst drawdown (0.0 in the fixture), not NaN. Returns still honor the gap/mask contract (NaN, no one-session bridge). Test corrected to assert the GS convention; engine unchanged | Qoder (FAIL stamp 20261107T220350010Z, then PASS 20261107T220650025Z) | tests/unit/test_quant_gsquant.py::test_missing_close_never_becomes_a_return_and_gs_window_conventions_hold |
| 2026-11-07 | Package-absent run exposed one more strict-equality assertion (ghost stub test expected unavailable == [ghost]); now tolerates only the legitimate gsquant absence alongside ghost. No other exact-equality assertions on the unavailable list remain | Qoder (FAIL stamp 20261107T220840121Z, then PASS 20261107T221734874Z) | tests/unit/test_quant_core.py::test_a_declared_engine_that_cannot_import_is_recorded_not_silently_skipped |
| 2026-11-08 | Review MAJOR-1: GS max_drawdown consumes RAW closes, so a withheld split/spike stays in the price path and can dominate the reported drawdown (spike fixture: 12/1000-1). Convention kept (GS called directly, no adjusted-close contract in the panel); disclosure added to the persisted spec limitations and the provider artifact, with tests proving both and the carry-forward wording | Qoder review subagent + worker fix 5fe9920, follow-up ACCEPT | src/egxlab/quant/gsquant.py; tests/unit/test_quant_gsquant.py |

## Review
| Reviewed commit | Reviewer (client / model) | Findings | Disposition |
| --- | --- | --- | --- |
| a9330e7 (initial) | Qoder subagent "AQR Auditor" — SAME client, session-default model; NOT a different-client/model review (none available in this session; owner may require a cross-client pass before DONE) | MAJOR-1: raw-close max_drawdown input undisclosed in saved results; MINOR-1: dirty-tree stamps don't bind content bytes; MINOR-2: carry-forward absent from persisted conventions; MINOR-3: experiment id ignores gs-quant version; NIT-1 overselling test name; NIT-2 uv-sync hint; NIT-3 offline test guards call only. Verdict REWORK (narrow) | MAJOR-1 + MINOR-2 fixed in 5fe9920 (spec limitation persisted in every record, provider conventions keys, non-vacuous withheld-spike drawdown test); MINOR-1 closed by clean-HEAD re-stamps; NIT-1 renamed; MINOR-3 accepted (consistent with the lab's id scheme for all libraries; version_matches_pin + mismatch limitation mitigate); NIT-2 kept (owner-facing install guidance; the AGENTS.md prohibition governs worker execution, and a test asserts the hint); NIT-3 accepted as documented |
| c7f60ed (final code; record tip f7a7792) | Codex — DIFFERENT client, cross-client read-only review, 2026-11-08 | ACCEPT_WITH_NOTES within the pinned optional research-provider scope. Notes: (1) the 5fe9920 disclosure edit changes the GS Quant source digest, and this integration changes shared workbench.py, which is in every quant engine's source digest, so a repeated request after integration can create a new experiment ID for an existing engine (old records stay addressable by their old IDs); (2) the experiment ID does not include the library version, and a cached result can be returned before the version-mismatch warning is computed, so keep 2.2.5 pinned and review any upgrade separately; (3) 252-session annualisation, no EGX fees, financing or borrow; AQR rule profiles stay the source of costs. No tests rerun by the reviewer; both FINAL stamps checked | Recorded by the integrator 2026-11-09. Notes accepted as integration notes, no code change. Review: C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_handoff_followups_20261108\T055_REVIEW.md |
| 5fe9920 (follow-up) | same reviewer, read-only (diff, files, both stamp.json + junit + run.log) | All findings CLOSED; no new defects; one non-blocking proposal: falsify the carry-forward wording on a falling path. Verdict ACCEPT | Proposal implemented test-only in c7f60ed (dd at the gap session must equal the prior running worst -0.1); FINAL stamps re-taken at clean c7f60ed6. Reviewer caveat noted: records saved pre-5fe9920 under identical eids lack the new limitation (worktree scratch only; no frozen artifact affected) |

## Log (newest first)
- 2026-11-09 Claude Code / Opus 5.5 (integrator): owner said "Yes, integrate both". Codex review recorded; merged --no-ff
  into claude/egx-quant-lab-build-xrej1s as ff8b1df (code identical to c7f60ed); detached T-055-check acceptance PASS
  with the package absent (988 passed / 9 skipped) and present (1008 passed / 1 skipped), matching the FINAL stamps.
- 2026-11-08 Qoder: review cycle complete. Initial review of a9330e7 (same-client Qoder "AQR Auditor" subagent)
  returned REWORK (narrow): MAJOR-1 raw-close drawdown disclosure. Fixed in 5fe9920; follow-up review verdict ACCEPT
  with all findings CLOSED. Reviewer's non-blocking carry-forward test proposal implemented in c7f60ed. FINAL stamps
  at clean HEAD c7f60ed6: package-absent PASS 20261108T034207483Z_7ccaf1 (988 passed/9 skipped), package-present
  isolated PASS 20261108T034315110Z_4bea14 (1008 passed/1 skipped). Status stays REVIEW: worker cannot mark own
  consequential task DONE; review was same-client, so a cross-client pass remains an owner option.
- 2026-11-08 Qoder: implementation committed in green steps fc5546f (capability map), 2be8ea5 (extra + lock),
  a9330e7 (engine, registry declaration, tests, provenance). Two FAILs encountered and fixed are recorded in
  Checks/Observations (both were test assertions, not engine behavior; GS conventions preserved per the charter).
- 2026-11-07 21:44 Qoder: task created; worktree task/T-055 at base 869e88e; T-055 verified free; no overlapping
  GS Quant work found; capability research done (2.2.5 pinned as target).

## Next action
Owner decisions only: whether to push the integration branch (D5), whether to enable the extra in the shared install
(`uv sync --extra gsquant`, an owner step), and whether worktrees T-055, T-055-check and the venv T-055-env are removed.
Integration note (Codex note 1): this merge changes shared workbench.py, so repeated quant requests can get new
experiment IDs; earlier records stay addressable by their old IDs.
