# T-094 — Daily market collection as a private cloud job (portable entry point, durable state, bounded pilot)

Status: IN_PROGRESS
Writer: WorkBuddy AI / Tencent Hunyuan Hy, 2026-11-16 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-094`   Branch: `task/T-094`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home fixtures, offline stub steps, and read-only copies of the collector's state directory. No live
market request, no scheduler change, no cloud resource, no push without the owner's approval in the packet.

## Why

The daily collection runs from `\EGX-Research-Collector-v1` on the owner's PC at 19:30 Africa/Cairo. It cannot run
when the PC is off, and `StartWhenAvailable=False` means a missed window is not caught up (checkpoint 13 Nov: 30 Oct,
8/11/12 Nov missed). The owner asked for the same daily run on a private cloud job (Cloud Run Jobs + Cloud Scheduler
as the first candidate), private GitHub for source control, and the website kept as a separate decision.

## Goal

1. Package the collector and the market pipeline, including what lives outside this repository, as the smallest
   reviewable change, with a secret/data inspection of exactly what would be pushed.
2. A Linux entry point that reproduces today's run: same steps, same caps, cooldowns, same-day reuse, evidence
   timestamps and the same honest outcome vocabulary.
3. Durable private state: restore SQLite to local job storage before opening it, save a consistent backup after,
   refuse overlapping writers, and leave the last good state recoverable when a run fails.
4. A bounded pilot configuration with region, cost estimate and rollback, plus one manual pilot once approved.
5. A cutover that leaves exactly one scheduler active, prepared but not applied.

## Scope

Editable (this branch):
- `docs/tasks/T-094-cloud-daily-collection-job.md` (this file)
- `src/egxlab/ops/cloudjob/**` (new: portable runner, state, store, CLI)
- `cloud/**` (new: packaged collector copy, mapping, Dockerfile, entrypoint, deploy configs, docs)
- `tests/unit/test_cloudjob_*.py` (new)
- `docs/CLOUD_DAILY_COLLECTION.md` (new: operator runbook)

Read-only / untouched:
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (the owner's live collector; copied, never edited)
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home` (live snapshots)
- `\EGX-Research-Collector-v1` (live scheduler; retirement is prepared, not applied)
- `C:\Users\mofah\Desktop\AQR-EGX` (integration checkout), `data/`, `newsdoc/*`, `T-037`
- The website (`web/`): explicitly a separate decision, not touched here

## Evidence read at start (2026-11-16 03:15 Cairo)

- Branch `claude/egx-quant-lab-build-xrej1s` @ `6ea1b60`, clean, 650 commits ahead of `origin` (not pushed).
  Remote `https://github.com/Fahoooody/AQR-EGX.git`, repository visibility **PRIVATE** (verified with `gh`).
- Scheduler `\EGX-Research-Collector-v1`: `State=Ready`, daily 19:30 Cairo (`StartBoundary 2026-10-26T19:30:00+02:00`,
  `EndBoundary 2026-12-04`), `LastRunTime 2026-11-15 19:30:01`, `LastTaskResult 1`, `NextRunTime 2026-11-16 19:30`,
  `StartWhenAvailable=False`, `WakeToRun=False`, `MultipleInstances=IgnoreNew`, `ExecutionTimeLimit=PT2H30M`.
  Action: `powershell -File ...\egx_collection_v1\Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening
  -ThenScript ...\AQR-EGX\scripts\Run-Market-Pipeline.ps1 -ThenScriptTimeoutSeconds 1800`.
- Latest scheduled run `data/runs/20261115T173003345Z`: `outcome.state=CRITICAL`, exit 1, steps
  `egx-market-observation=1` (stderr `ValueError: Circular reference detected`), `public-document-sample=1`,
  `market-pipeline=0` with `PARTIAL (exit 2); published`; capture `20261115T173005759272Z_759` holds only
  `interruption.json`.
- **T-093 live validation is still PENDING, and the 15 Nov run does not count as evidence for or against the fix.**
  Installed `collect.py` SHA-256 `5A2D8611A7031D3F3F698099DF2ED42123D91D598772592083ED9D549283C821` (the reviewed
  candidate, byte-identical), rollback copy `collect.py.pre_T-093_EE6AD44F.bak` (`EE6AD44F…`). The install preserved
  the candidate's mtime (`2026-11-15 18:09:58 +02:00` = 16:09 UTC) while the rollback directory was created
  `2026-11-16 00:58`, i.e. the install happened **after** the 17:30 UTC run. So the 15 Nov crash was produced by the
  pre-patch file, and the first run that can exercise the fix is `2026-11-16 19:30` Cairo. Not claimed as passed.
- Collector state: `data/manifest.sqlite` 5.3 MB (WAL mode, `-wal` empty, `-shm` present), 643 captures, 222 current
  securities, one mapping `data/mapping/3f2c9285….csv`. `data/collector.lock` is a stale lock body (pid 17292,
  2026-11-15T17:32:14Z); harmless by design (`ProcessLock` uses an OS lock, the file body is informational).

## What the run actually needs (dependency inventory)

| Component | Lives today | Needed by | Disposition |
|---|---|---|---|
| `collect.py` (T-093 fixed), `inspect_data.py`, `collect_documents.py`, `build_report.py` | `outputs/egx_collection_v1` | every step | copied verbatim into `cloud/collector/` with hashes |
| `data/mapping/3f2c9285….csv` (222 rows, public EGX identity) | same | `plan`/`collect` | copied into `cloud/mapping/` |
| `Run-Collection.ps1` | same | orchestration | reimplemented as `egxlab.ops.cloudjob` (portable) |
| `scripts/Run-Market-Pipeline.ps1` | this repo | market build | reimplemented as one step calling `python -m egxlab.cli market build` |
| Mubasher service package (`antigravity_independent_data_service_20261008/package`, own `.venv`) | outside both repos | optional component | **excluded from the pilot**; the build then reports that component as unavailable, which is its existing honest behaviour |
| `market_home` (snapshots + `history/` + `index.json`) | outside both repos | published output | durable state, restored/backed up with the collector state |

## Acceptance

- [ ] Portable runner produces the same step plan, timeouts and outcome vocabulary as `Run-Collection.ps1`, and the
      same process exit codes (0/2/3/1/4).
- [ ] Collector source permissions preserved: `--limit 1` snapshot, `--limit 10` history, refresh of the three named
      symbols, 2 s interval, 25-call daily cap, 24 h cooldown on 401/403/429, same-day reuse.
- [ ] Offline tests cover the T-093 fetch failure, an interrupted run recovered on the next open, and a resume after
      restart that does not re-spend the daily cap.
- [ ] SQLite is restored to local storage before opening and a consistent backup is verified (`integrity_check`) and
      uploaded only on success; a failed run leaves the previous generation intact and pointed at.
- [ ] Overlapping writers refused by a lease in durable storage, with a TTL, not only by the local file lock.
- [ ] Local retrieval of the newest approved snapshot is defined and tested.
- [ ] Deployment configs, region, cost estimate and rollback steps written; free-allowance check recorded.
- [ ] Cutover prepared (enable cloud schedule, retire the Windows task) but not applied.

## Owner decisions (approval packet)

1. Push `task/T-094` and the integration branch to the private GitHub remote.
2. GCP project/billing/region for the pilot, and permission for the cloud source to fetch EGX/Mubasher.
3. One manual pilot execution, then the cutover (enable scheduler, retire `\EGX-Research-Collector-v1`).
4. Any transfer of existing collector data into cloud storage (not done without explicit approval).

## Checks

(filled as stamps are produced)

## Next action

Build the portable runner and the state layer, run the offline fixtures, then write the packet.
