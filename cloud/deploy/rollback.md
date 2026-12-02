# Rollback (T-094)

Two situations, and they are not the same. During the **pilot** nothing can fire by itself — the job exists and no
scheduler does — so undoing it is deleting resources. After **cutover** a schedule exists, so the first move is always to
stop it. Neither situation touches the owner's data on the PC.

## During the pilot: no schedule exists

Nothing is running on a timer, so there is nothing to stop. Delete what was created, in this order:

```bash
gcloud run jobs delete aqr-daily-collector --project="$AQR_PROJECT" --region=europe-west1
gcloud artifacts repositories delete aqr --project="$AQR_PROJECT" --location=europe-west1 --quiet
gcloud iam service-accounts delete aqr-daily-collector@"$AQR_PROJECT".iam.gserviceaccount.com --project="$AQR_PROJECT" --quiet
```

The bucket is left alone on purpose. It holds whatever the pilot collected, and deleting it is a separate decision:

```bash
# only when the evidence is no longer wanted — this destroys the pilot's captures and database copies
gcloud storage rm --recursive "gs://$AQR_BUCKET/state"
```

## After cutover: stop the schedule first

The scheduler is the only thing that makes the job run on its own. Pause it before anything else — before touching the
job, before re-enabling the Windows task:

```bash
gcloud scheduler jobs pause aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1
```

Then put the Windows schedule back. It was only ever *disabled*, never deleted:

```powershell
Get-ScheduledTask -TaskName 'EGX-Research-Collector-v1' | Select-Object TaskName, State
Enable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'
```

Then confirm that **exactly one** scheduler is active — one, not two:

```powershell
Get-ScheduledTask -TaskName 'EGX-Research-Collector-v1' | Select-Object State, @{n='Next';e={(Get-ScheduledTaskInfo $_).NextRunTime}}
gcloud scheduler jobs describe aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1 --format='value(state,schedule,timeZone)'
```

If both are somehow active, pause the cloud one first: it is the newer of the two, and its state can be rebuilt from the
PC's, not the other way round. A paused scheduler still counts as a job for billing, so delete it if the pilot is
abandoned rather than paused:

```bash
gcloud scheduler jobs delete aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1
```

Then the resources, as in the pilot section above.

## If the bounded restore is the reason

Cutover is refused unless the pilot used `AQR_RESTORE_PROFILE=bounded`, stayed inside its byte bound and left the raw
archive unchanged. If a scheduled run later exceeds that bound, pause the scheduler first as above, then reduce the
restore profile in a rebuilt image (the 60-capture window and 256 MiB limit are in `state.py`) and repeat the **offline**
execution before enabling the schedule again. Do not "fix" it by deleting raw objects from the bucket: the archive is
the point of preserving them, and a full local recovery needs them.

A full recovery, run from the operator's machine rather than the memory-limited job, can still read everything:

```bash
AQR_STATE_BUCKET="$AQR_BUCKET" python -m egxlab.ops.cloudjob verify-state --restore --profile full
```

## What rollback never has to do

* **No data has to be moved back.** The job only ever *read* the PC's collector state, and only if the owner approved a
  seed. The PC's `outputs/egx_collection_v1` was never written to by this work.
* **The published snapshots stay readable.** A pulled snapshot sits in the local market home as a normal file that the
  app serves; stopping the cloud does not remove it, and the app falls back to whatever is newest locally.
* **The last good state is not lost.** `state/db/last_healthy.json` names the newest database copy from a run that was not
  CRITICAL, and pruning never removes it. To recover by hand:

  ```bash
  gcloud storage ls "gs://$AQR_BUCKET/state/db/"
  gcloud storage cat "gs://$AQR_BUCKET/state/db/last_healthy.json"
  gcloud storage cp "gs://$AQR_BUCKET/state/db/manifest-<run>.sqlite" ./manifest.sqlite
  python -m egxlab.ops.cloudjob verify-state --restore   # checks integrity and the required tables
  ```

## The one thing that cannot be rolled back

If the owner approves seeding the cloud with a copy of the PC's existing collector state, that copy exists in the bucket
from then on. Deleting it is possible (`gcloud storage rm`), but it must be an explicit decision, because at that point it
is the only copy of the cloud's own history.
