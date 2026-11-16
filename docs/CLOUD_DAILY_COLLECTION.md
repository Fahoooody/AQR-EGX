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

## The pilot (owner approval required)

1. **Decide**: project, billing account, region. `europe-west1` is the prepared default (Tier 1, same region as the
   bucket, so state transfer is not billed as egress). `cloud/deploy/cost.md` has the estimate: **$0.00/month** inside
   the free allowances, **≈$0.50/month** if they are unavailable.
2. **Prepare** (creates the bucket, service account, image, job and schedule):
   ```bash
   AQR_PROJECT=<project> AQR_BUCKET=<bucket> bash cloud/deploy/deploy.sh            # prints every command, changes nothing
   AQR_PROJECT=<project> AQR_BUCKET=<bucket> bash cloud/deploy/deploy.sh --apply    # creates them
   ```
   The scheduler is created paused in spirit: pause it immediately after creation, before the first 19:30.
3. **One manual execution**:
   ```bash
   gcloud run jobs execute aqr-daily-collector --region=europe-west1 --wait
   ```
   Then verify, in this order:
   * **source access** — step 1 exited 0, and the capture exists (`state/tree/captures/...`);
   * **end-to-end snapshot** — step 8 printed `Market snapshot … -> …` and the document is in `state/market/`;
   * **persistent state across two executions** — run it a second time and confirm `restore.db_object` names the first
     run's backup and `db_counts.securities` is unchanged;
   * **visible failure reporting** — the run record in `state/runs/<run>/run.json` names every failing step with its
     exit code, and Cloud Logging shows the same exit code as the execution status.

   If a source rejects the cloud connection, that is a result to record, not to work around: the run record keeps the
   HTTP status and the cooldown, and the source's access limits are preserved unchanged.

## Cutover (owner approval required)

The two schedulers must never both be active. The order that fails safe:

1. **Before 19:30 Cairo on the chosen day**, disable the Windows task — it is disabled, never deleted:
   ```powershell
   Disable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'
   ```
2. Resume the cloud schedule:
   ```bash
   gcloud scheduler jobs resume aqr-daily-collection --region=europe-west1
   ```
3. **Verify exactly one scheduler is active**: the task above reports `Disabled`, and
   `gcloud scheduler jobs list --region=europe-west1` reports one `ENABLED` job at `30 19 * * *` `Africa/Cairo`.
4. **Check the first normal cloud run** the next morning: one `state/runs/<run>/run.json`, the expected outcome, and a
   new snapshot. Not "the job ran" — the record.
5. Keep `cloud/deploy/rollback.md` with the checkpoint for at least a week.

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
