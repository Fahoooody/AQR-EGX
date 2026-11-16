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
- **Rechecked during this pass:** Windows task `State=Ready`, `LastRunTime=2026-11-15 19:30:01`,
  `LastTaskResult=1`, `NextRunTime=2026-11-16 19:30`. No 2026-11-16 run directory has landed (latest is still
  `20261115T173003345Z`), so there is no new evidence about T-093. The Windows schedule was left active; nothing in
  this pass disabled, paused or changed it.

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
  (`last_good`, `last_healthy`), pruning that never removes an object a pointer names, and the **bounded restore
  profile** (database, manifest, mapping, document state, run records, the 60 newest capture folders and the market
  index within 256 MiB; `raw/`, `archives/` and older captures stay in the bucket).
- `pilot.py` — the separate acceptance rules. It never rewrites an exit code; it says whether an honest `PARTIAL` is the
  one scoped failure the pilot was allowed to produce, and whether the offline restore matched the first run's database
  object, generation and SHA-256 without making a source request.
- `cli.py` — `run`, `offline-restore`, `plan`, `pull`, `verify-state`, `status`. Both pilot records carry the exact
  image digest and the Cloud Run execution name.

**`cloud/`** — the packaged inputs and the pilot: `collector/` (four files + `PROVENANCE.md` with hashes), `mapping/`,
`Dockerfile`, `entrypoint.sh`, `requirements.txt`, and `deploy/`:
`deploy.sh` (the pilot, three modes, no scheduler), `cutover.sh` (the schedule, gated on evidence), `record-pilot.sh`
and `record-windows-task.ps1` (which write that evidence), `verify-plan.py` (the offline check), `cost.md`,
`rollback.md`.

**`docs/CLOUD_DAILY_COLLECTION.md`** — the operator runbook: steps, verdicts, state layout, pilot, cutover, retrieval,
local dry run, and what it deliberately does not do.

**Tests** — eight new files, 82 tests in the final local run: plan parity, the verdict matrix (including the machine-
readable component states), the lease and the SQLite round trip, the pilot acceptance rules, bounded restore, the
packaged collector against offline fixtures, two consecutive end-to-end executions plus an offline restore, retrieval,
and the deployment plan itself.

## Findings from the inspection of what would be pushed

Recorded without printing any value:

1. **Repository is private.** `gh repo view Fahoooody/AQR-EGX --json visibility` → `PRIVATE`. The push target is a
   private remote, which is what the owner asked for.
2. **No secrets in the proposed change.** All 34 files scanned for private-key blocks, AWS/GCP/GitHub/Slack token
   shapes, JWTs, hard-coded `api_key`/`secret`/`password`/`token` assignments, bearer literals, database connection
   strings and Egyptian mobile numbers: **no findings**. One email-shaped match, recorded rather than waved away:
   `…-compute@developer.gserviceaccount.com` in `cloud/deploy/deploy.sh` — a Google service-account template built from
   the project number, not a personal address.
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

The earlier runs were made through `scripts\verify.ps1`, in the mandated form, in this worktree. The final runs were
made directly against the same virtual-environment interpreter because `verify.ps1` began failing silently here; no
stamp is claimed for a run that could not be stamped.

| Check | Result | Stamp |
|---|---|---|
| The six new test files (59 tests) | PASS | `20261116T013559718Z_a09730_21497917` |
| Market build / watch / API / publication / outcome / status / collector bridge / outcome contract (186 passed, 24 deselected) | PASS | `20261116T013655465Z_011f44_21497917` |
| `-m invariant` partition (567 passed, 3 skipped, 4396 deselected) | PASS | `20261116T013739319Z_c1a7ab_21497917` |
| The seven files above plus `test_cloud_deploy_plan.py` (63 tests) | PASS | `20261116T061638293Z_13c08b_1e5992cf` |
| Final eight-file T-094 set (82 tests, including pilot acceptance, bounded restore and the offline execution) | PASS | direct run; no stamp |

### The deployment plan, verified without a cloud project

`cloud/deploy/verify-plan.py` (and `tests/unit/test_cloud_deploy_plan.py`) check the plan offline. Output recorded at
`outputs/tasks/T-094/deploy/verify-plan.txt`:

```
ok   scripts parse
ok   10 commands, one build mode, every flag belongs to its command
ok   the pilot creates no scheduler
ok   manifest 185 files / 3468972 bytes from 0c80d1adb87f
ok   the image only needs files that are in the manifest
ok   the cutover refuses to run until the pilot passed and the task is disabled
```

The 185/3,468,972 line is the verifier's total including the staged root `Dockerfile`; the deployment packet's
184/3,466,863 excludes that byte-identical duplicate. It parses every command the plan prints, checks each flag against
the command it belongs to, rejects `--tag` together with `--config`, requires the job to be deployed by digest with
`AQR_IMAGE_DIGEST` and `AQR_RESTORE_PROFILE=bounded`, recomputes the manifest from the commit, resolves each container
path back through the Dockerfile's `COPY` instructions, and exercises the cutover gate with good, failed, digest-
mismatched, unscoped-`PARTIAL`, unbounded and still-enabled evidence. Negative tests prove it can fail: reintroducing
`--config` beside `--tag`, reverting the scheduler check to name matching, and changing any new gate all make it exit 1
with the specific reason.

### The image, built and run locally

Docker was available, so the container was built from the reviewed Dockerfile (274 MB) and exercised:

| Check | Result |
|---|---|
| Build from `cloud/Dockerfile` | succeeds |
| Runs as non-root (`uid=10001(aqr)`) | yes |
| `/app/cloud/entrypoint.sh` is `-rwxr-xr-x` inside the image | yes |
| `Africa/Cairo` resolves from the image's tz database | yes |
| `pydantic` 2.14.3 and `google-cloud-storage` import | yes |
| No state configured → exit **4** with the JSON error on stderr | yes, as designed |
| `plan` with `AQR_STATE_DIR` → eight steps, `collector_dir=/app/cloud/collector` | yes |

Two defects were found this way and fixed in the same branch: `DEFAULT_COLLECTOR_DIR` pointed at `/app/collector` while
the Dockerfile copies the collector to `/app/cloud/collector` (the first cloud run would have failed to find
`collect.py`), and the entry point had no executable bit in the image (the job would have failed with "permission
denied" before running anything).

### Independent review

A separate reviewer, with no part in writing the change, examined the deployment diff against seven categories
(command correctness, the no-scheduler guarantee, staging, shell robustness, secrets, the cutover gate, the cost model)
and found two blockers and five should-fix items. All were fixed in `03f5409` and `357ad3a`:

* **Blocker:** both scripts identified schedulers by name, but the schedule is `aqr-daily-collection` and the job is
  `aqr-daily-collector` — the name never matches, so the "no scheduler" assertion could never fire and the cutover would
  have created a schedule and then failed on its own verification, leaving a live 19:30 job behind a failing exit code.
  Both now match the target URI, and the verifier fails if that regresses.
* **Blocker:** the same defect made `--check` report "none" unconditionally.
* The build identity was a guess (one of two defaults); both are now bound. The plan lost its quoting on the way to the
  terminal (the display name printed as four arguments). "Cannot list schedulers" was indistinguishable from "no
  schedulers". The pilot evidence was not bound to an image. `state_persisted` counted `ls` lines rather than distinct
  runs. Class B reads were understated tenfold in the cost model, and the bucket role was wider than needed
  (`objectAdmin` → `objectUser`).

A second independent review of the digest/bounded-restore revision found one blocker and two should-fix items, all fixed
in `0c80d1a`: the execution list is newest-first, so positional mapping swapped the live record with the offline one and
would have failed a correct pilot; it now matches by the execution name recorded inside each record, and the list no
longer hides a third execution behind `--limit=2`. `raw_archive_preserved` was only comparing bucket listings before and
after a read-only restore, which could never fail; the restore now records `skipped_raw_objects`/`skipped_raw_bytes`, the
offline record must prove raw objects were skipped, and cutover refuses evidence without that proof. The reviewer also
noted that the negative evidence set no longer exercised the `verdict=PASS` gate; it does again.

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
- **What therefore remains unverified, and cannot be verified here:** whether the project has billing enabled; whether
  the caller may create service accounts and grant IAM roles; whether Cloud Build can push to Artifact Registry in that
  project with the roles `deploy.sh` binds; whether the sources accept a European Cloud IP under the existing caps; and
  the region's real latency against the 600-second budget the cost model assumes. The plan, the manifest, the image and
  the cutover gate are verified; the cloud is not.
- **T-093's live validation remains pending.** The 2026-11-16 19:30 Cairo run had not landed when this pass ended: the
  task still reported `Ready`, `LastRunTime=2026-11-15 19:30:01`, `LastTaskResult=1`, `NextRunTime=2026-11-16 19:30`, and
  the newest run directory was `20261115T173003345Z`. Nothing here claims the fix passed; the first cloud pilot run is
  still its first live exercise.
- **The bounded restore is a cutover requirement, not a speed tweak.** It is tested against a synthetic raw archive and
  a 62-capture fixture, but the byte count in a real project is still a planning value. Cutover refuses an unbounded or
  over-limit pilot, and the offline record reports the actual downloaded bytes. Older captures and raw payloads remain
  in the bucket; a full local recovery uses `--profile full`.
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

**What:** push `task/T-094`, which contains the reviewed deployment commit `0c80d1a` and the final approval-packet
commit, and, separately, the integration branch `claude/egx-quant-lab-build-xrej1s` (650 unpushed commits, the
campaign's existing backlog).

**Why it is safe:** the remote is private (verified); the 259 files added across the unpushed range and the 34 files in
this change contain no secret, no key, no database, no raw capture and no personal record (findings 2–7 above). The
upload list that goes to Cloud Build is a subset of these files and is enumerated in section B.

**Commands, on approval:**

```bash
git -C "C:/Users/mofah/Desktop/AQR-EGX-wt/T-094" push -u origin task/T-094
git -C "C:/Users/mofah/Desktop/AQR-EGX" push origin claude/egx-quant-lab-build-xrej1s
```

**Decision needed:** push `task/T-094` only, both, or neither. Nothing is pushed until then.

## B. Cloud deployment (billing resources)

**What:** create, in a project the owner names, one private bucket, one service account scoped to that bucket, one
Artifact Registry repository, one image, and one Cloud Run job (1 task, 1 vCPU, 2 GiB, 1 h, no retry).

**What it does not create: a Cloud Scheduler job.** The pilot is manual by construction — `deploy.sh` contains no
`scheduler jobs create`, does not enable the Cloud Scheduler API, and ends by asserting that no scheduler targets the
job. The schedule is created by `cutover.sh` in section D, after the pilot passes and the Windows task is recorded as
disabled. A failed pilot therefore costs one permitted live collection plus one read-only execution, instead of a night
of live runs.

**Where:** `europe-west1` is the prepared default — Tier 1, and the same region as the bucket, the image repository and
the job, so nothing crosses a region boundary. `me-central1` remains the alternative if the sources turn out to be
closer to Doha; it is Tier 2 and costs more per vCPU-second.

**Cost, recalculated for standard Cloud Run jobs in `europe-west1`:** about **$0.02/month** while the standard Jobs
allowance remains, or about **$0.54/month** if the billing account has already used it ($0.52 compute plus ~$0.02
storage and operations). Google's Belgium example — 730 one-minute executions in `europe-west1`, 1 vCPU and 512 MiB —
is priced at **$0.00**, or **$0.45 without the free tier**. Our 18,000 vCPU-seconds and 36,000 GiB-seconds per month use
about 5% of the 342,857 vCPU-second and 642,857 GiB-second allowances. `cloud/deploy/cost.md` itemises build, image
storage, state storage, bounded restore operations, logs and network, and corrects the two earlier mistakes: jobs do get
the allowance, but the Cloud Storage free tier is **US-only**, so a `europe-west1` bucket is not free. The bounded
profile also stops the Class B read line from growing with history.

**The exact upload.** The image is built from one commit, not from the worktree:

| | |
|---|---|
| Commit | `0c80d1adb87f90f5e697519350a77dd724a0ba8b` |
| Files | 184, plus the staged root `Dockerfile` |
| Bytes | 3,466,863 |
| Manifest | `outputs/tasks/T-094/deploy/upload-manifest-0c80d1adb87f.tsv` (path, size and SHA-256 per file) |

The list is explicit: `cloud/Dockerfile`, `cloud/entrypoint.sh`, `cloud/requirements.txt`, the four collector scripts,
`cloud/collector/PROVENANCE.md`, `cloud/mapping/egx_current_mapping.csv`, `config/mubasher_units.json`, and every file
under `src/` enumerated from the commit. `git archive` extracts exactly those paths into a temporary tree; the reviewed
`cloud/Dockerfile` is copied to the root of that tree because Dockerfile mode requires it there, and the manifest records
both copies with the same hash. Nothing else — no `.git`, no tests, no deploy documents, no databases, no captures — is
uploaded.

**Commands, on approval:** `AQR_PROJECT=… AQR_BUCKET=… bash cloud/deploy/deploy.sh --apply`. Without `--apply` it prints
every command, stages the tree and writes the manifest, and creates nothing; `--check` reports which prerequisites
already exist, read-only.

**Prerequisites it creates or verifies, in order:** the six APIs (not Cloud Scheduler); the bucket with uniform access
and public access prevention; the service account with `roles/storage.objectUser` on that bucket only; the Artifact
Registry repository; `roles/artifactregistry.writer` for **both** default Cloud Build identities (a project uses one or
the other, and binding only the modern one leaves the push failing like a network error) and
`roles/artifactregistry.reader` for the Cloud Run service agent; then the build and the job. The build's **sha256 digest
is resolved after the push**; the job is deployed by digest, not by tag, and receives `AQR_IMAGE_DIGEST` plus
`AQR_RESTORE_PROFILE=bounded`. Every pilot record therefore names the same immutable image, and the scheduled restore
keeps the raw archive in the bucket.

**Rollback:** `cloud/deploy/rollback.md`. During the pilot there is nothing to stop — delete the job, the repository and
the service account, and leave the bucket unless its evidence is also unwanted.

**Decision needed:** the project id, confirmation that its billing account is the intended one, and the region.

## C. Live capture from the cloud

**What:** permission for the cloud job to make the same public requests the PC makes today — EGX `market-watch` and
`price-volume-points`, Yahoo chart, the public document sample — from a Google Cloud IP, under the unchanged caps
(2 s interval, 25 calls per Cairo day, 24 h cooldown on 401/403/429, two network attempts per task per day).

**If a source refuses the cloud connection:** the run records the HTTP status, the collector sets its cooldown, the
step's log keeps the body, and the outcome is `CRITICAL` (required) or `DEGRADED_OPTIONAL_SOURCE` (documents). The
result is written to the run record and to this task file; the source's access limits are not worked around, no
retry is added, and no proxy or user-agent change is attempted.

**Decision needed:** permission for **one** manual live collection in the chosen region, followed by **one** offline
restore execution of the same image. The live collection is expected to exit 3 with a scoped `PARTIAL`; do not approve a
second live run to make that number zero.

## D. Scheduler cutover

**What:** two recorded preconditions, then one script that creates the only thing able to fire the job by itself.

1. Disable the Windows task (disable, not delete) and record it:
   `Disable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'`, then
   `powershell -NoProfile -ExecutionPolicy Bypass -File cloud\deploy\record-windows-task.ps1`.
2. Record the pilot: `bash cloud/deploy/record-pilot.sh` reads **all** executions (requiring exactly two in total),
   matches each run record to its execution by name, and writes one evidence file. The live execution is expected to be
   the failed one; the offline restore is expected to be the successful one.
3. Run `bash cloud/deploy/cutover.sh --apply --pilot-evidence=… --windows-evidence=…`. It first checks that the job's
   current image digest is still the digest in the pilot evidence, then grants `roles/run.invoker` on this one job,
   creates the schedule at `30 19 * * *` `Africa/Cairo` with no retry, and finally asserts that **exactly one scheduler
   targets the job**.

**What the gate actually checks:** exactly one live collection and one offline restore; one exact `sha256` digest shared
by both records and the job; the live execution kept its nonzero exit 3 and its `PARTIAL` was scoped to `mubasher`
after the required EGX capture succeeded and a snapshot was published; the offline execution made no source request and
restored the first run's database object with the same generation and SHA-256; the restore was bounded within its byte
limit and skipped the raw archive; state persisted and the verdict is `PASS`; and the Windows task reports `Disabled`
with no next run. It cannot prove those observations were true — the owner's approval is the real gate — but it refuses
a missing, mismatched, unscoped, unbounded or still-enabled record.

**Then verify, and record the verification:** `gcloud scheduler jobs describe aqr-daily-collection …` shows `ENABLED`
at `30 19 * * *` `Africa/Cairo`; the Windows task shows `Disabled`; and the first normal cloud run's
`state/runs/<run>/run.json` is read the next morning — the record, not "the job ran".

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

Owner: answer A–D in the packet (push, project/billing/region, one live collection plus one offline restore, cutover
date). On approval I push the branch, run `deploy.sh --apply`, execute the two pilot runs and report their records, then
perform the cutover and verify that exactly one scheduler is active. Independent of those answers, the next local step
is still the 2026-11-16 19:30 Cairo scheduled run, which had not landed at the end of this pass and is the first live
exercise of the installed T-093 fix.

**State of this packet.** Five things are pending, and none has been done: the push (A), the cloud resources and billing
(B), the one live collection plus one offline restore (C), the data transfer (E), and the scheduler change (D). The
Windows task was read only and remains `Ready`/active. Everything else is finished and recorded: the deployment commit
is `0c80d1adb87f90f5e697519350a77dd724a0ba8b`, its upload manifest is
`outputs/tasks/T-094/deploy/upload-manifest-0c80d1adb87f.tsv` (184 files / 3,466,863 bytes, plus the staged root
`Dockerfile`), the plan output is `deploy-plan.txt` beside it, and the offline verification is `verify-plan.txt`. The
packet commit after that one changes only documentation and campaign evidence; nothing in it changes what would be
uploaded.
