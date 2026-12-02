#!/usr/bin/env bash
# Cut the daily collection over to the cloud schedule (T-094). Run this only after the pilot has passed.
#
# This is deliberately a different script from `deploy.sh`, because it is a different decision. `deploy.sh` creates a job
# that never fires by itself. This one creates the only thing that makes it fire — and it refuses to run until two facts
# are recorded on disk:
#
#   1. the pilot passed            (one live collection plus one offline restore, both bound to one image digest)
#   2. the Windows task is disabled (cloud/deploy/record-windows-task.ps1 writes this)
#
# The second gate exists because two active schedulers is the one failure mode that corrupts the record: both would
# capture the same evening into two different state directories, and the second one would look like a duplicate day.
#
#   --plan   print every command (default)
#   --apply  grant the invoker role, create the scheduler, and verify exactly one is active
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"

PROJECT="${AQR_PROJECT:-}"
REGION="${AQR_REGION:-europe-west1}"
JOB="${AQR_JOB:-aqr-daily-collector}"
SA_NAME="${AQR_SA_NAME:-aqr-daily-collector}"
SCHEDULER="${AQR_SCHEDULER:-aqr-daily-collection}"
WINDOWS_TASK="${AQR_WINDOWS_TASK:-EGX-Research-Collector-v1}"
MODE=plan
PILOT_EVIDENCE=""
WINDOWS_EVIDENCE=""

for arg in "$@"; do
  case "$arg" in
    --plan) MODE=plan ;;
    --apply) MODE=apply ;;
    --pilot-evidence=*) PILOT_EVIDENCE="${arg#*=}" ;;
    --windows-evidence=*) WINDOWS_EVIDENCE="${arg#*=}" ;;
    --help|-h) sed -n '2,19p' "$0"; exit 0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

die() { echo "error: $*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

[ -n "$PROJECT" ] || die "set AQR_PROJECT"
SA_EMAIL="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"

# ---------------------------------------------------------------------------------------------------------------------
# Gate 1: the pilot. The evidence file records what the operator observed; this checks that it was recorded and that it
# says what a passing pilot says. It cannot prove the observations were true — the owner's approval is the real gate.
# ---------------------------------------------------------------------------------------------------------------------
[ -n "$PILOT_EVIDENCE" ] || die "pass --pilot-evidence=<file> (written by cloud/deploy/record-pilot.sh)"
[ -f "$PILOT_EVIDENCE" ] || die "no such file: $PILOT_EVIDENCE"
require_line() {
  local file="$1" pattern="$2" why="$3"
  grep -qx -- "$pattern" "$file" || die "$(basename "$file"): expected '$pattern' — $why"
}
require_line "$PILOT_EVIDENCE" "job=${JOB}" "the pilot evidence is for a different job"
require_line "$PILOT_EVIDENCE" "region=${REGION}" "the pilot evidence is for a different region"
require_line "$PILOT_EVIDENCE" "pilot_mode=one-live-one-offline" "the pilot must be one live run and one offline restore"
require_line "$PILOT_EVIDENCE" "executions_found=2" "the pilot must have exactly two executions"
require_line "$PILOT_EVIDENCE" "live_collections=1" "the pilot needs exactly one live collection"
require_line "$PILOT_EVIDENCE" "offline_restores=1" "the pilot needs exactly one offline restore"
require_line "$PILOT_EVIDENCE" "live_execution_counts_expected=yes" \
  "the live execution must keep its nonzero PARTIAL exit code"
require_line "$PILOT_EVIDENCE" "offline_execution_counts_expected=yes" \
  "the offline restore must be the successful execution"
require_line "$PILOT_EVIDENCE" "live_pilot_accepted=yes" \
  "the expected PARTIAL was not scoped to the EGX capture and the published snapshot"
require_line "$PILOT_EVIDENCE" "offline_pilot_accepted=yes" \
  "the offline execution did not verify the published database"
require_line "$PILOT_EVIDENCE" "restored_db_generation_match=yes" \
  "the second execution did not restore the database generation published by the first"
require_line "$PILOT_EVIDENCE" "restored_db_sha256_match=yes" \
  "the second execution did not restore the database hash published by the first"
require_line "$PILOT_EVIDENCE" "restore_profile=bounded" \
  "the job is not using the bounded restore profile required at cutover"
require_line "$PILOT_EVIDENCE" "restore_within_limit=yes" \
  "the restore exceeded the byte limit planned for the job's memory and disk"
require_line "$PILOT_EVIDENCE" "raw_archive_preserved=yes" \
  "the bounded restore changed the raw archive in the bucket"
require_line "$PILOT_EVIDENCE" "raw_archive_skipped=yes" \
  "the restore did not skip the raw archive; boundedness is unproven"
require_line "$PILOT_EVIDENCE" "state_persisted=yes" "the pilot did not show state surviving between executions"
require_line "$PILOT_EVIDENCE" "verdict=PASS" "the recorded pilot verdict is not PASS"
grep -q "^image=${REGION}-docker\.pkg\.dev/${PROJECT}/" "$PILOT_EVIDENCE" \
  || die "$(basename "$PILOT_EVIDENCE"): no image in ${REGION}-docker.pkg.dev/${PROJECT}/ — the evidence does not name
     an image this project could have run"
EXPECTED_DIGEST=$(sed -n 's/^image_digest=//p' "$PILOT_EVIDENCE" | head -1)
[[ "$EXPECTED_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] \
  || die "$(basename "$PILOT_EVIDENCE"): no exact sha256 image digest — a mutable tag cannot bind the pilot"
if [ "$MODE" = apply ]; then
  CURRENT_IMAGE=$(gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" \
                    --format='value(spec.template.spec.containers[0].image)')
  CURRENT_DIGEST="${CURRENT_IMAGE#*@}"
  [ "$CURRENT_DIGEST" = "$EXPECTED_DIGEST" ] \
    || die "the job now runs ${CURRENT_IMAGE}, not the pilot's ${EXPECTED_DIGEST}; do not cut over"
fi

# ---------------------------------------------------------------------------------------------------------------------
# Gate 2: the Windows task. Same caveat: the file records a query of the real task, and this checks its value.
# ---------------------------------------------------------------------------------------------------------------------
[ -n "$WINDOWS_EVIDENCE" ] || die "pass --windows-evidence=<file> (written by cloud/deploy/record-windows-task.ps1)"
[ -f "$WINDOWS_EVIDENCE" ] || die "no such file: $WINDOWS_EVIDENCE"
require_line "$WINDOWS_EVIDENCE" "task=${WINDOWS_TASK}" "the evidence is for a different scheduled task"
require_line "$WINDOWS_EVIDENCE" "state=Disabled" "the Windows task is not disabled; disable it before cutover"
require_line "$WINDOWS_EVIDENCE" "next_run=none" "the Windows task still has a next run time"

say "T-094 cutover"
say "  mode         ${MODE}"
say "  project      ${PROJECT}"
say "  region       ${REGION}"
say "  job          ${JOB}"
say "  scheduler    ${SCHEDULER} at 19:30 Africa/Cairo"
say "  pilot        $(grep -m1 '^recorded_at_utc=' "$PILOT_EVIDENCE" || true)"
say "  windows      $(grep -m1 '^recorded_at_utc=' "$WINDOWS_EVIDENCE" || true)"
say

run() {
  if [ "$MODE" = apply ]; then
    say "+ $*"
    "$@"
  else
    say "  $*"
  fi
}

# 1. The scheduler calls the job as this service account, so it needs permission to invoke that one job — not the project.
say "1. invoker role on this job only"
run gcloud run jobs add-iam-policy-binding "$JOB" --project="$PROJECT" --region="$REGION" \
    --member="serviceAccount:${SA_EMAIL}" --role="roles/run.invoker"
say

# 2. The schedule. Africa/Cairo so the local time survives the DST change; no retry, because a retry cannot tell "the
#    source is down" from "the process crashed" and the collector already retries inside one run.
say "2. the schedule (the only thing that makes the job fire by itself)"
if [ "$MODE" = apply ] && \
   gcloud scheduler jobs describe "$SCHEDULER" --project="$PROJECT" --location="$REGION" >/dev/null 2>&1; then
  say "  ${SCHEDULER} already exists; updating it in place"
  run gcloud scheduler jobs update http "$SCHEDULER" --project="$PROJECT" --location="$REGION" \
      --schedule="30 19 * * *" --time-zone="Africa/Cairo" \
      --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run" \
      --http-method=POST --oauth-service-account-email="$SA_EMAIL" \
      --attempt-deadline=1800s --max-retry-attempts=0
else
  run gcloud scheduler jobs create http "$SCHEDULER" --project="$PROJECT" --location="$REGION" \
      --schedule="30 19 * * *" --time-zone="Africa/Cairo" \
      --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run" \
      --http-method=POST --oauth-service-account-email="$SA_EMAIL" \
      --attempt-deadline=1800s --max-retry-attempts=0
fi
say

# 3. Exactly one scheduler, and it must point at this job. Counting schedulers by name would be wrong: the schedule is
#    `aqr-daily-collection` and the job is `aqr-daily-collector`, so a name match finds nothing and would pass a check
#    that was supposed to fail. The target URI is the thing that matters.
if [ "$MODE" = apply ]; then
  say "3. verifying that exactly one scheduler targets ${JOB}"
  MATCHES=$(gcloud scheduler jobs list --project="$PROJECT" --location="$REGION" \
              --format='value(httpTarget.uri)' --quiet \
              | grep -cF "/jobs/${JOB}:run" || true)
  [ "$MATCHES" -eq 1 ] || die "expected exactly one scheduler targeting ${JOB}, found ${MATCHES}"
  gcloud scheduler jobs describe "$SCHEDULER" --project="$PROJECT" --location="$REGION" \
      --format='value(state,schedule,timeZone,lastAttemptTime,nextRunTime)'
  say "   one scheduler, as required."
  say
fi

cat <<EOF
After the first scheduled run, check the same three things the pilot checked, and keep them in the checkpoint:
  gcloud scheduler jobs describe ${SCHEDULER} --project=${PROJECT} --location=${REGION} \
      --format='value(state,lastAttemptTime,nextRunTime)'
  gcloud run jobs executions list --job=${JOB} --project=${PROJECT} --region=${REGION} --limit=3
  gcloud storage cat "gs://\${AQR_BUCKET}/state/db/last_good.json"

Rollback, in this order: pause the scheduler, then re-enable the Windows task, then confirm one of each is running.
  cloud/deploy/rollback.md
EOF
