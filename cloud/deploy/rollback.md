# Rollback (T-094)

Three separate things can need undoing. They are listed from the least to the most invasive, and none of them touches
the owner's data on the PC.

## 1. Undo the schedule (30 seconds, no data risk)

The scheduler is the only thing that makes the cloud job run on its own.

```bash
gcloud scheduler jobs pause  aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1   # stop firing
gcloud scheduler jobs resume aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1   # start again
```

A paused job still counts as a scheduler job for billing ($0.10/month beyond the three free), so if the pilot is
abandoned rather than paused, delete it:

```bash
gcloud scheduler jobs delete aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1
```

## 2. Put the Windows schedule back (the PC)

The Windows task was only ever *disabled* at cutover, never deleted, so restoring it is one command on the PC:

```powershell
Get-ScheduledTask -TaskName 'EGX-Research-Collector-v1' | Select-Object TaskName, State
Enable-ScheduledTask -TaskName 'EGX-Research-Collector-v1'
```

Then confirm that exactly one scheduler is active:

```powershell
Get-ScheduledTask -TaskName 'EGX-Research-Collector-v1' | Select-Object State, @{n='Next';e={(Get-ScheduledTaskInfo $_).NextRunTime}}
gcloud scheduler jobs describe aqr-daily-collection --project="$AQR_PROJECT" --location=europe-west1 --format='value(state,schedule,timeZone)'
```

Two active schedulers is the failure mode to avoid: both would capture the same evening into two different state
directories. If both are active by accident, pause the cloud one first — it is the newer of the two and its state is
the one that can be rebuilt from the PC's.

## 3. Remove the cloud resources

In this order. Deleting the bucket is last and is a separate decision: it destroys the cloud's collected evidence.

```bash
gcloud run jobs delete aqr-daily-collector --project="$AQR_PROJECT" --region=europe-west1
gcloud artifacts repositories delete aqr --project="$AQR_PROJECT" --location=europe-west1 --quiet
gcloud iam service-accounts delete aqr-daily-collector@"$AQR_PROJECT".iam.gserviceaccount.com --project="$AQR_PROJECT" --quiet
# only when the evidence is no longer wanted:
gcloud storage rm --recursive "gs://$AQR_BUCKET/state"
```

## What rollback never has to do

* **No data has to be moved back.** The job only ever *read* the PC's collector state, and only if the owner approved a
  seed. The PC's `outputs/egx_collection_v1` was never written to by this work.
* **The published snapshots stay readable.** A pulled snapshot sits in the local market home as a normal file that the
  app serves; stopping the cloud does not remove it, and the app falls back to whatever is newest locally.
* **The last good state is not lost.** `state/db/last_healthy.json` names the newest database copy from a run that was
  not CRITICAL, and pruning never removes it. To recover by hand:

  ```bash
  gcloud storage ls "gs://$AQR_BUCKET/state/db/"
  gcloud storage cat "gs://$AQR_BUCKET/state/db/last_healthy.json"
  gcloud storage cp "gs://$AQR_BUCKET/state/db/manifest-<run>.sqlite" ./manifest.sqlite
  python -m egxlab.ops.cloudjob verify-state --restore   # checks integrity and the required tables
  ```

## The one thing that cannot be rolled back

If the owner approves seeding the cloud with a copy of the PC's existing collector state, that copy exists in the
bucket from then on. Deleting it is possible (`gcloud storage rm`), but it must be an explicit decision, because it is
the only copy of the cloud's own history at that point.
