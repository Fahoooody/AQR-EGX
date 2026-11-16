# T-094 — Daily market collection as a private cloud job (portable entry point, durable state, bounded pilot)

Status: **REVIEW-READY** — built and verified locally; push, deployment, live capture and cutover are in the approval
packet below and have **not** been done.
Writer: WorkBuddy AI / Tencent Hunyuan Hy, 2026-11-16 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-094`   Branch: `task/T-094`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: test-home fixtures, offline stub steps, and read-only copies of the collector's state directory. No live
market request, no scheduler change, no cloud resource, no push.

## Why

The daily collection runs from `\EGX-Research-Collector-v1` on the owner's PC at 19:30 Africa/Cairo. It cannot run
while the PC is off, and `StartWhenAvailable=False` means a missed window is not caught up (checkpoint 13 Nov: 30 Oct,
8/11/12 Nov missed). The owner asked for the same daily run on a private cloud job (Cloud Run Jobs + Cloud Scheduler
as the first candidate), private GitHub for source control, and the website kept as a separate decision.

## Evidence read at start (2026-11-16 03:15 Cairo)

- Branch `claude/egx-quant-lab-build-xrej1s` @ `6ea1b60`, clean, 650 commits ahead of `origin` (not pushed).
  Remote `https://github.com/Fahoooody/AQR-EGX.git`, repository visibility **PRIVATE** (verified with `gh repo view`).
- Scheduler `\EGX-Research-Collector-v1`: `State=Ready`, daily 19:30 Cairo (`StartBoundary 2026-10-26T19:30:00+02:00`,
  `EndBoundary 2026-12-04`), `LastRunTime 2026-11-15 19:30:01`, `LastTaskResult 1`, `NextRunTime 2026-11-16 19:30`,
  `StartWhenAvailable=False`, `WakeToRun=False`, `MultipleInstances=IgnoreNew`, `ExecutionTimeLimit=PT2H30M`.
  Action: `powershell -File ...\egx_collection_v1\Run-Collection.ps1 -BatchSize 10 -SnapshotPhase Evening
  -ThenScript ...\AQR-EGX\scripts\Run-Market-Pipeline.ps1 -ThenScriptTimeoutSeconds 1800`.
- Latest scheduled run `data/runs/20261115T173003345Z`: `outcome.state=CRITICAL`, exit 1; steps
  `egx-market-observation=1` (stderr `ValueError: Circular reference detected`), `public-document-sample=1`,
  `market-pipeline=0` with `PARTIAL (exit 2); published`; capture `20261115T173005759272Z_759` holds only
  `interruption.json`.
- **T-093 live validation is still PENDING, and the 15 Nov run is not evidence either way.** Installed `collect.py`
  SHA-256 `5A2D8611A7031D3F3F698099DF2ED42123D91D598772592083ED9D549283C821` (the reviewed candidate, byte-identical),
  rollback copy `collect.py.pre_T-093_EE6AD44F.bak` (`EE6AD44F…`). The install preserved the candidate's mtime
  (`2026-11-15 18:09:58 +02:00` = 16:09 UTC) while the rollback directory was created `2026-11-16 00:58`, so the
  install happened **after** the 17:30 UTC run: the crash came from the pre-patch file. The first run that can
  exercise the fix is `2026-11-16 19:30` Cairo. **Not claimed as passed.**
- Collector state: `data/manifest.sqlite` 5.3 MB (WAL, `-wal` empty), 643 captures, 222 current securities, one
  mapping `data/mapping/3f2c9285….csv`. `data/collector.lock` is a stale lock body (pid 17292, 2026-11-15T17:32:14Z);
  harmless by design — `ProcessLock` uses an OS lock, the body is informational.

## What the run actually needs (dependency inventory)

| Component | Lives today | Needed by | Disposition |
|---|---|---|---|
| `collect.py` (T-093 fixed), `inspect_data.py`, `collect_documents.py`, `build_report.py` | `outputs/egx_collection_v1` | every step | copied verbatim to `cloud/collector/`, hashes in `PROVENANCE.md` |
| `data/mapping/3f2c9285….csv` (222 rows, public EGX identity) | same | `plan` / `collect` | copied to `cloud/mapping/egx_current_mapping.csv`, byte-exact |
| `Run-Collection.ps1` | same | orchestration | reimplemented in `egxlab.ops.cloudjob` |
| `scripts/Run-Market-Pipeline.ps1` | this repo | market build | reimplemented as one step calling `python -m egxlab.cli market build` |
| Mubasher service package (`antigravity_independent_data_service_20261008/package`, own `.venv`) | outside both repos | optional component | **excluded from the pilot**; the build reports that component UNAVAILABLE, which is its existing behaviour |
| `market_home` (snapshots, `history/`, `index.json`) | outside both repos | published output | durable state, restored and backed up with the collector state |

Dependency weight, measured rather than assumed: the collector is standard library only, and `market build` imports
`egxlab.cli` → `egxlab.contracts`/`egxlab.config` (pydantic) → `egxlab.market.*` → `egxlab.staging.collector_bridge`
(pydantic). pandas, numpy, scipy, streamlit and the rest of `pyproject.toml` are **not** imported on this path, so the
image installs pydantic, `google-cloud-storage` and tzdata and nothing else.

## What was built

**`src/egxlab/ops/cloudjob/`** — the portable job (standard library only):

- `plan.py` — the Windows launcher's step plan: same order, same arguments, same single optional step, with the
  collector's own bounds (limit 1–25, interval 2–60 s, cap 1–25) validated before any request. `pending_backfills`
  reads `manifest.json`, never the database, and **fails closed** when the manifest is absent instead of silently
  switching every batch to `--daily`.
- `runner.py` — executes the plan, keeps every step's stdout, stderr and exit code as evidence, treats a timeout as
  124, refuses to report success when a child exit code could not be read, and computes the outcome exactly as
  `Run-Collection.ps1` does (`HEALTHY` 0 / `CRITICAL` 1 / `DEGRADED_OPTIONAL_SOURCE` 2 / `DEGRADED_MARKET_OUTPUT` 3 /
  `ERROR` 4). The build's verdict is read from its summary lines, with the launcher's three-way fallback so a stray
  line cannot turn "no verdict" into "healthy".
- `store.py` — get/put/delete/stat/list over an object store, with the one subtlety that matters: a conditional put on
  the object's generation. GCS implementation imports lazily; a directory implementation is used by the tests.
- `state.py` — the lease (create-only, three-hour TTL, takeover only by deleting the generation that was read), the
  SQLite round trip (backup API → `integrity_check` + six required tables → upload only if verified), the two pointers
  (`last_good`, `last_healthy`), and pruning that never removes an object a pointer names.
- `cli.py` — `run`, `plan`, `pull`, `verify-state`, `status`.

**`cloud/`** — the packaged inputs and the pilot: `collector/` (four files + `PROVENANCE.md` with hashes),
`mapping/`, `Dockerfile`, `entrypoint.sh`, `requirements.txt`, `deploy/{deploy.sh,cost.md,rollback.md}`.

**`docs/CLOUD_DAILY_COLLECTION.md`** — the operator runbook: steps, verdicts, state layout, pilot, cutover, retrieval,
local dry run, and what it deliberately does not do.

**Tests** — six new files, 59 tests: plan parity, the verdict matrix, the lease and the SQLite round trip, the packaged
collector against offline fixtures, two consecutive end-to-end executions, and retrieval.

## Findings from the inspection of what would be pushed

Recorded without printing any value:

1. **Repository is private.** `gh repo view Fahoooody/AQR-EGX --json visibility` → `PRIVATE`. The push target is a
   private remote, which is what the owner asked for.
2. **No secrets in the proposed change.** 10 files scanned for private-key blocks, AWS/GCP/GitHub/Slack token shapes,
   JWTs, hard-coded `api_key`/`secret`/`password`/`token` assignments, bearer literals, database connection strings and
   Egyptian mobile numbers: **no findings**.
3. **No secrets in the unpushed range either.** 259 files added across the 650 unpushed commits: no `.env`, `.pem`,
   `.key`, `.p12`, `.sqlite`, `.db`, keystore, credential, cookie or service-account filename; no file above 1.5 MB
   (the largest blob in the range is `uv.lock`, 618 KB); the same content scan found **nothing**.
4. **The mapping is public reference data, not personal data.** 222 rows, one source (`EGX_PUBLIC_BETA`), admission
   `RESEARCH_ONLY`, zero email addresses, columns limited to ISIN, provider token, company name (English and Arabic),
   sector, currency, market code and provenance.
5. **Absolute personal paths appear in the new documentation** (`C:\Users\mofah\…`) — 5 occurrences, all in prose.
   This is the repository's existing convention in `docs/tasks/**` and is not a secret, but it is a personal
   identifier; it is recorded here rather than silently copied.
6. **Nothing sensitive is packaged.** The collector's `data/` (1.1 GB: 643 captures, raw payloads, the SQLite
   manifest), `data/staging/` (322 MB of another tool's derived staging), `RESULTS.md`, `verification/`, the
   collector's own tests and fixtures are **not** copied. `cloud/collector/PROVENANCE.md` says so and says why.
7. **The packaged collector contains no credential.** Its only non-standard header is `x-egx-bff-request: 1`, which
   the code itself documents as a public website client header rather than a credential. There are no cookies, no
   authorization headers, no API keys.
8. **Line endings are pinned for the verbatim copies.** `.gitattributes` gained `cloud/collector/*.py -text`,
   `cloud/mapping/*.csv -text` and `cloud/entrypoint.sh text eol=lf`; without the first two, `core.autocrlf=true`
   would re-encode the mapping and break the hash recorded in `PROVENANCE.md`; without the third, a CRLF shebang would
   break the container's entry point. Verified: `git show HEAD:cloud/mapping/egx_current_mapping.csv | sha256sum`
   equals `3f2c9285…`.

## Checks (stamps under `outputs/tasks/T-094/runs/`)

All through `scripts\verify.ps1`, in the mandated form, in this worktree.

| Check | Result | Stamp |
|---|---|---|
| The six new test files (59 tests) | PASS | `20261116T013559718Z_a09730_21497917` |
| Market build / watch / API / publication / outcome / status / collector bridge / outcome contract (186 passed, 24 deselected) | PASS | `20261116T013655465Z_011f44_21497917` |
| `-m invariant` partition (567 passed, 3 skipped, 4396 deselected) | PASS | `20261116T013739319Z_c1a7ab_21497917` |

Earlier PASS stamps on intermediate states: `20261116T012641886Z_2597e2` (collector), `20261116T012601587Z_049164`
(state), `20261116T012432227Z_d51d6a` (runner), `20261116T012903095Z_b17f3d` (end-to-end),
`20261116T013048373Z_8f331c` (whole new suite). Interrupted or superseded runs are not claimed.

**Defect reproduced before the fix was trusted.** The packaged collector's T-093 behaviour was checked against the
pre-patch file (`outputs/tasks/T-093/rollback/collect.py.pre_T-093_EE6AD44F.bak`) in a scratch copy: with the same
scripted `URLError`, the pre-patch collector raises `ValueError: Circular reference detected`, leaves the attempt
`running` and the capture empty — the 14 and 15 November failure exactly. The packaged copy writes `provenance.json`,
marks the attempt `failed`, keeps the error and exits cleanly. `test_cloudjob_collector.py` asserts the fixed
behaviour and guards against the buggy line returning.

## Limitations (stated, not hidden)

- **The pilot has not been run.** There is no Google Cloud SDK on this machine (`gcloud: command not found`), no
  project, no billing account attached and no bucket. Everything that needs a cloud was prepared and refused to
  proceed: `deploy.sh` prints its commands and changes nothing unless `--apply` is given.
- **T-093's live validation remains pending.** It needs the 19:30 Cairo run of 2026-11-16. Nothing here claims it
  passed, and the cloud job does not depend on that run having happened — but the same collector code is what it will
  execute, so the first cloud pilot run is also its first live exercise.
- **A fresh cloud state starts from the packaged mapping** (a 2026-10-05 snapshot of 222 securities baked into the
  image). History rebuilds under the ordinary caps, so the first evenings will publish `PARTIAL` rather than
  `COMPLETE`, and the mapping only changes when a new image is built. Seeding from the PC is a separate decision.
- **Mubasher is excluded**, so the snapshot's Mubasher component is `UNAVAILABLE` on every cloud run until that
  package is packaged too. The build already reports this honestly.
- **No automatic retry** (`maxRetries=0`). A retry cannot tell "the source is down" from "the process crashed", and
  the collector already performs bounded per-task retries inside a run; a failed execution stays failed and visible,
  and the next day's run resumes from the published state. This is a deliberate trade, not an oversight.
- **The full unfiltered `pytest` was not run.** The invariant partition and the market/collector regression were; the
  pre-existing slow Monte-Carlo tests take 20+ minutes on their own and this change edits no existing module.
- **Light theme, the website and the local app's UI were not touched** — the website is a separate decision.

---

# Approval packet

One place for every decision that is waiting on the owner. Nothing below has been executed.

## A. Push to the private remote

**What:** push `task/T-094` (3 commits on top of `6ea1b60`) and, separately, the integration branch
`claude/egx-quant-lab-build-xrej1s` (650 unpushed commits, the campaign's existing backlog).

**Why it is safe:** the remote is private (verified); the 259 files added across the unpushed range and the 10 files in
this change contain no secret, no key, no database, no raw capture and no personal record (findings 2–7 above).

**Commands, on approval:**

```bash
git -C "C:/Users/mofah/Desktop/AQR-EGX-wt/T-094" push -u origin task/T-094
git -C "C:/Users/mofah/Desktop/AQR-EGX" push origin claude/egx-quant-lab-build-xrej1s
```

**Decision needed:** push `task/T-094` only, both, or neither. Nothing is pushed until then.

## B. Cloud deployment (billing resources)

**What:** create, in a project the owner names, one private bucket, one service account scoped to that bucket, one
image, one Cloud Run job (1 task, 1 vCPU, 2 GiB, 1 h, no retry) and one Cloud Scheduler job at 19:30 Africa/Cairo.

**Where:** `europe-west1` is the prepared default — Tier 1, the same region as the bucket so state transfer is not
billed as egress. `me-central1` is the alternative if the source turns out to be closer to Doha; it is Tier 2 and
costs more per vCPU-second.

**Cost:** $0.00/month inside the free allowances; ≈$0.50/month if they are unavailable. Full working, with sources and
the one line that grows (restore reads, ~$0.02/month after a year), in `cloud/deploy/cost.md`.

**Commands, on approval:** `AQR_PROJECT=… AQR_BUCKET=… bash cloud/deploy/deploy.sh --apply` (without `--apply` it
prints every command and creates nothing). Rollback: `cloud/deploy/rollback.md`.

**Decision needed:** the project id, confirmation that its billing account is the intended one, and the region.

## C. Live capture from the cloud

**What:** permission for the cloud job to make the same public requests the PC makes today — EGX `market-watch` and
`price-volume-points`, Yahoo chart, the public document sample — from a Google Cloud IP, under the unchanged caps
(2 s interval, 25 calls per Cairo day, 24 h cooldown on 401/403/429, two network attempts per task per day).

**If a source refuses the cloud connection:** the run records the HTTP status, the collector sets its cooldown, the
step's log keeps the body, and the outcome is `CRITICAL` (required) or `DEGRADED_OPTIONAL_SOURCE` (documents). The
result is written to the run record and to this task file; the source's access limits are not worked around, no
retry is added, and no proxy or user-agent change is attempted.

**Decision needed:** permission for one manual pilot execution, in the chosen region.

## D. Scheduler cutover

**What:** exactly two changes, and never both schedulers active at once.

1. Disable the Windows task (disable, not delete): `Disable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'`.
2. Resume the cloud schedule: `gcloud scheduler jobs resume aqr-daily-collection --region=europe-west1`.

**Then verify, and record the verification:** the Windows task reports `Disabled`; `gcloud scheduler jobs list
--region=europe-west1` reports exactly one `ENABLED` job at `30 19 * * *` `Africa/Cairo`; and the first normal cloud
run's `state/runs/<run>/run.json` is read the next morning — the record, not "the job ran".

**Decision needed:** the cutover date, and confirmation of the order above (Windows first, so the two cannot both fire
on the same evening).

## E. Explicitly not requested, and not done

- **Billing changes**: no billing account is created, attached or modified; no paid API is enabled.
- **Public publishing**: nothing is made public — the bucket enforces public access prevention, and the repository is
  private.
- **Transfer of existing data**: the collector's 1.1 GB state is not copied anywhere. Seeding the cloud from the PC is
  a separate decision, and `rollback.md` says what it would mean.
- **The website**: untouched, as a separate decision.
- **The owner's live collector**: read only. `outputs/egx_collection_v1` was not written to, and neither was
  `\EGX-Research-Collector-v1`.

---

## Next action

Owner: answer A–D in the packet (push, project/billing/region, pilot execution, cutover date). On approval I push the
branch, run `deploy.sh --apply`, execute one pilot and report its record, then perform the cutover and verify that
exactly one scheduler is active. Independent of those answers, the next local step is the 2026-11-16 19:30 Cairo
scheduled run, which is the first live exercise of the installed T-093 fix and should be read before the cutover.
