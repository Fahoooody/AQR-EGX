# The daily collection as a cloud job

The daily market collection runs at **19:30 Africa/Cairo**. It used to run only while the owner's PC was on, from the
Windows task `\EGX-Research-Collector-v1`. This document describes the same run as a Cloud Run job: what it does, what
it needs, how it is piloted, how it is cut over, and how to undo it.

Everything below is prepared and tested locally. **Nothing has been deployed.** The pilot, the schedule and the
cutover are owner decisions, collected in the approval packet in
`docs/tasks/T-094-cloud-daily-collection-job.md`.

## What runs, in order

| # | Step | Required | What it does |
|---|---|---|---|
| 1 | `egx-market-observation` | yes | one whole-market snapshot for the evening phase (5 pages, 1 capture per Cairo day) |
| 2 | `egx-history-refresh` | yes | one bounded full-history capture each for `COMI.CA`, `INFI.CA`, `ARAB.CA` |
| 3 | `yahoo-history` | yes | up to 10 tasks; `--daily` only when that source has no pending backfill |
| 4 | `egx-history` | yes | the same for the EGX route |
| 5 | `public-document-sample` | **no** | the public document sample; its failure degrades the run, it does not fail it |
| 6 | `status` | yes | the collector's own persistent accounting |
| 7 | `collection-report` | yes | the human-readable collection report |
| 8 | `market-pipeline` | yes | `python -m egxlab.cli market build --allow-partial`: assembles and publishes one snapshot |

The order, the arguments and the classification are the Windows launcher's, reproduced step for step. The limits are
the collector's own and are passed explicitly: 2 s between calls, 25 calls per Cairo day, the 24 h cooldown on
401/403/429, at most two network attempts per task per day, one snapshot capture per phase per day.

## The verdict

The run ends with exactly one of these, and the process exit code is the same number:

| Outcome | Exit | Meaning |
|---|---|---|
| `HEALTHY` | 0 | every required step exited 0 and the build did not report PARTIAL |
| `CRITICAL` | 1 | a required step failed, or the build reported FAILED / EMPTY / UNAVAILABLE |
| `DEGRADED_OPTIONAL_SOURCE` | 2 | an optional source failed; required collection succeeded |
| `DEGRADED_MARKET_OUTPUT` | 3 | the build published PARTIAL, or its verdict could not be read |
| `ERROR` | 4 | the launcher could not report at all (no state, lease held, store unreachable) |

A nonzero code is never converted to success. A `PARTIAL` build stops being invisible; it does not stop being PARTIAL.

## State: where it lives and why it is shaped this way

The job's disk is empty at the start of every execution, so all state lives in one private bucket:

```
state/db/manifest-<run>.sqlite     a consistent copy of the collector's SQLite, one per run, seven kept
state/db/last_good.json            the newest copy that verified, whatever the run's outcome
state/db/last_healthy.json         the newest copy from a run that was not CRITICAL or ERROR
state/tree/...                     captures, raw payloads, runs, documents, archives, mapping (append-only)
state/market/...                   published snapshots, their histories, the index
state/runs/<run>/...               the run record and every step's stdout and stderr
state/lock.json                    the lease: one writer at a time
```

Three rules make this safe:

1. **SQLite is restored to local disk before it is opened**, and what travels is a copy made with SQLite's own backup
   API — never a byte copy of a live database and never its `-wal`/`-shm` files. A copy is verified
   (`PRAGMA integrity_check` plus the six tables the run depends on) before it is uploaded, and never published if it
   fails.
2. **Two executions cannot write at once.** The collector's own file lock protects one machine; two Cloud Run
   executions are two machines, so the job takes a lease object created with a generation precondition, with a
   three-hour TTL. A second execution is refused with exit 4 and a record saying so.
3. **A failed run cannot destroy the last good state.** Every backup is a new object, pointers are written only after
   verification, and pruning never removes an object a pointer names.
4. **The scheduled restore is bounded.** The job sets `AQR_RESTORE_PROFILE=bounded`: the database, manifest, mapping,
   document state, run records, the 60 newest capture folders and the market index are restored within 256 MiB. The
   `raw/`, `archives/` and older capture objects stay untouched in the private bucket, so the job's memory and disk do
   not grow with the archive. A full local recovery still reads everything with `--profile full`.

## The pilot (owner approval required)

The pilot is **manual**: its setup creates the job and nothing that can fire it. No Cloud Scheduler job exists until the
cutover procedure runs, which is why a failed pilot costs one execution rather than a night of them.

1. **Decide**: project, billing account, region. `europe-west1` is the prepared default (Tier 1, same region as the
   bucket, so state transfer is not billed as egress). `cloud/deploy/cost.md` has the itemised estimate: **about
   $0.02/month** while the standard Jobs allowance remains (Google's Belgium example prices a comparable job at $0.00),
   or **about $0.54/month** if the billing account has already used its allowance, of which $0.52 is compute.
2. **Read the plan** — no cloud credentials needed, nothing is created:
   ```bash
   AQR_PROJECT=<project> AQR_BUCKET=<bucket> bash cloud/deploy/deploy.sh --plan --verbose
   ```
   It stages the upload tree from one commit and prints the manifest: every path, its size and its SHA-256. Nothing
   outside that list is uploaded.
3. **Check the project** (read-only): `bash cloud/deploy/deploy.sh --check` reports which APIs, the bucket, the service
   account, the repository and the job already exist.
4. **Prepare** — creates the bucket, the service account, the Artifact Registry repository, the image and the job:
   ```bash
   AQR_PROJECT=<project> AQR_BUCKET=<bucket> bash cloud/deploy/deploy.sh --apply
   ```
   The image is built with `gcloud builds submit --tag` (Dockerfile mode) from the staged tree. The build account is
   granted `roles/artifactregistry.writer` and the Cloud Run service agent `roles/artifactregistry.reader` first, because
   without them the build fails at the push with an error that reads like a network problem.
5. **One permitted live collection**:
   ```bash
   gcloud run jobs execute aqr-daily-collector --project=<project> --region=europe-west1 --wait
   ```
   This is the only execution allowed to make a source request. A fresh cloud state is expected to publish `PARTIAL`
   because Mubasher is deliberately not packaged, so the honest process exit is **3 (`DEGRADED_MARKET_OUTPUT`)** and
   Cloud Run reports the execution as failed. Do not rerun it to make that number zero.

   An expected `PARTIAL` is accepted **only** when all of these hold: `egx-market-observation` exited 0 without a
   401/403/429 refusal; the build said `PARTIAL` and published a snapshot; `egx_whole_market` and `egx_price_history`
   are `OK`; the only unhealthy component is `mubasher`; the database was published for the next execution; and the
   record still reports `exit_code=3`. The `pilot_acceptance` block in `state/runs/<run>/run.json` says which checks
   passed. If a source refuses the cloud connection, record it; do not work around its access limits.
6. **One offline restore execution** of the same digest:
   ```bash
   gcloud run jobs execute aqr-daily-collector --project=<project> --region=europe-west1 --wait \
     --args="offline-restore,--expected-run-id=<the live run id>"
   ```
   It makes **no source request**. It restores the first run's published database and compares the object's generation
   and SHA-256, checks the exact image digest, uses the bounded profile within its byte limit, and confirms that the raw
   archive remains in the bucket. A pass exits 0; a mismatch exits 4. The collector's exit code from step 5 is untouched.
7. **Record the result** — this writes the evidence the cutover gate reads:
   ```bash
   AQR_PROJECT=<project> AQR_BUCKET=<bucket> bash cloud/deploy/record-pilot.sh
   ```
   Both records must name the same `image_digest` pinned by the job; cutover refuses a mutable tag or a changed image.

## Cutover (owner approval required)

Cutover is a separate procedure with two recorded preconditions, because two active schedulers is the one failure that
corrupts the record: both would capture the same evening into two different state directories.

1. **Disable the Windows task** — disabled, never deleted, and record it:
   ```powershell
   Disable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'
   powershell -NoProfile -ExecutionPolicy Bypass -File cloud\deploy\record-windows-task.ps1
   ```
2. **Run the cutover**, which refuses without both evidence files:
   ```bash
   bash cloud/deploy/cutover.sh --plan \
     --pilot-evidence=.aqr-evidence/pilot-evidence-<stamp>.txt \
     --windows-evidence=.aqr-evidence/windows-task-evidence-<stamp>.txt
   bash cloud/deploy/cutover.sh --apply --pilot-evidence=... --windows-evidence=...
   ```
   It grants `roles/run.invoker` on this one job to the job's service account, creates the schedule at `30 19 * * *`
   `Africa/Cairo` with no retry, and then **asserts that exactly one scheduler targets the job**.
3. **Check the first normal cloud run** the next morning: one `state/runs/<run>/run.json`, the expected outcome, and a
   new snapshot. Not "the job ran" — the record.
4. Keep `cloud/deploy/rollback.md` with the checkpoint for at least a week.

## Checking the plan without a cloud project

`gcloud` is not installed on the machine this was prepared on, and installing it would not prove much: the useful check is
whether the *plan* is well formed. `cloud/deploy/verify-plan.py` does that offline, and runs in the test suite
(`tests/unit/test_cloud_deploy_plan.py`):

* every command the plan prints is parsed, and its flags are checked against the flags that command actually accepts;
* exactly one build mode is used — `--tag` and `--config` together are rejected, which is the defect this check exists
  for;
* the manifest is recomputed from the commit: same paths, same sizes, same SHA-256, nothing outside the allowlist;
* each container path in the code is resolved back through the Dockerfile's `COPY` instructions, so a wrong
  `AQR_COLLECTOR_DIR` fails here instead of at 19:30;
* the pilot is one live collection plus one offline restore, both bound to the job's exact image digest, and the offline
  record proves the first run's database generation and hash were restored;
* the cutover refuses a missing, failed or enabled-Windows evidence file, any unscoped `PARTIAL`, a digest mismatch, or
  a restore that was not bounded within its byte limit.

The image itself was built and exercised locally with Docker, which proves the Dockerfile, the entry point's exit code 4
when no state is configured, the non-root user, the Cairo timezone database, and the `plan` command's eight steps.

What still needs a real project, and therefore cannot be checked here: whether the project has billing enabled, whether
the caller may create service accounts and grant IAM roles, whether Cloud Build can push to Artifact Registry in that
project, whether the sources accept a European Cloud IP under the existing caps, and what the region's actual latency is
against a 600-second budget.

## Getting the snapshot back to the PC

The local app serves whatever `latest_snapshot` finds in its market home: files listed in `index.json` **and** files
present but missing from it, ranked by each snapshot's own build time. So retrieval only has to put a servable
snapshot and the histories it references into that folder:

```powershell
$env:AQR_STATE_BUCKET='<bucket>'
python -m egxlab.ops.cloudjob pull --market-home "C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_market_data_foundation_20261025\market_home"
```

* It picks the newest **servable** snapshot: a FAILED or EMPTY build is skipped and the previous good one is taken.
* Every byte is verified: the snapshot against the hash recorded when it was uploaded, each history file against its
  own content hash (a history file is named by its hash).
* It leaves `.cloud_pull.json` in the market home: what was pulled, from which run, when, and how many history files.
* It does not touch the local `index.json`, so the local snapshots the app already serves are unaffected.

## Local dry run (no cloud, no network)

```bash
AQR_STATE_DIR=/tmp/state python -m egxlab.ops.cloudjob run      # a directory stands in for the bucket
python -m egxlab.ops.cloudjob plan                              # print the step plan, make no request
python -m egxlab.ops.cloudjob verify-state --restore            # summarise the store and verify a restored copy
```

## What this does not do

* It does not collect the Mubasher component: that package lives outside both repositories with its own virtual
  environment, and the build reports the component as unavailable when no capture is supplied — which is what it
  already does today when the service is down.
* It does not transfer the existing collector state. A fresh start begins from the packaged mapping and rebuilds
  history under the same caps as any other run. Seeding from the PC is a separate, explicit owner decision.
* It does not touch the website. That is a separate decision, as the owner asked.
