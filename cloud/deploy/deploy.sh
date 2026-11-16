#!/usr/bin/env bash
# Prepare the bounded cloud pilot for the daily collection (T-094).
#
# Nothing here runs by itself. Without `--apply` this script prints every command it would run and changes nothing, so
# the owner can read the exact surface — project, region, bucket, service account, permissions, job, schedule — before
# any billing resource exists. Creating a project, enabling billing, or granting a permission are all owner decisions.
#
# What it creates, and nothing else:
#   1. one Cloud Storage bucket, uniform access, public access prevention enforced, in the job's region;
#   2. one service account whose only permission is object administration on that bucket;
#   3. one container image in Artifact Registry;
#   4. one Cloud Run job: 1 task, 1 vCPU, 2 GiB, 1 h timeout, no automatic retry;
#   5. one Cloud Scheduler job at 19:30 Africa/Cairo, authenticated with that service account.
#
# It never: enables billing, makes anything public, touches the owner's PC, or reads the existing collector state.
set -euo pipefail

PROJECT="${AQR_PROJECT:-}"
REGION="${AQR_REGION:-europe-west1}"
JOB="${AQR_JOB:-aqr-daily-collector}"
BUCKET="${AQR_BUCKET:-}"
SA_NAME="${AQR_SA_NAME:-aqr-daily-collector}"
SCHEDULER="${AQR_SCHEDULER:-aqr-daily-collection}"
REPO="${AQR_REPO:-aqr}"
TAG="${AQR_TAG:-$(date -u +%Y%m%dT%H%M%SZ)}"
APPLY=0

for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=1 ;;
    --help|-h) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

die() { echo "error: $*" >&2; exit 1; }

[ -n "$PROJECT" ] || die "set AQR_PROJECT to the Google Cloud project id (it must already exist and have billing enabled)"
[ -n "$BUCKET" ] || die "set AQR_BUCKET to the private bucket name, for example aqr-egx-state-\${PROJECT}"
SA_EMAIL="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/${REPO}/${JOB}:${TAG}"

run() {
  if [ "$APPLY" -eq 1 ]; then
    echo "+ $*"
    "$@"
  else
    echo "  $*"
  fi
}

echo "project      ${PROJECT}"
echo "region       ${REGION}"
echo "bucket       gs://${BUCKET}"
echo "job          ${JOB}"
echo "image        ${IMAGE}"
echo "scheduler    ${SCHEDULER} at 19:30 Africa/Cairo"
echo "mode         $([ "$APPLY" -eq 1 ] && echo APPLY || echo DRY-RUN)"
echo

# 1. The bucket. Same region as the job, so moving state between them is not billed as egress.
if [ "$APPLY" -eq 1 ]; then
  gcloud storage buckets describe "gs://${BUCKET}" >/dev/null 2>&1 || \
    run gcloud storage buckets create "gs://${BUCKET}" --project="$PROJECT" --location="$REGION" \
        --uniform-bucket-level-access --public-access-prevention
else
  run gcloud storage buckets create "gs://${BUCKET}" --project="$PROJECT" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
fi

# 2. The service account: object administration on this bucket, and nothing else. No project-wide role.
if [ "$APPLY" -eq 1 ]; then
  gcloud iam service-accounts describe "$SA_EMAIL" --project="$PROJECT" >/dev/null 2>&1 || \
    run gcloud iam service-accounts create "$SA_NAME" --project="$PROJECT" \
        --display-name="AQR daily market collection"
fi
run gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" --project="$PROJECT" \
    --member="serviceAccount:${SA_EMAIL}" --role="roles/storage.objectAdmin"

# 3. The image. Built from cloud/Dockerfile at the repository root.
run gcloud builds submit --project="$PROJECT" --tag="$IMAGE" \
    --config=/dev/stdin . <<'YAML'
steps:
  - name: gcr.io/cloud-builders/docker
    args: ['build', '-f', 'cloud/Dockerfile', '-t', '$TAG_NAME', '.']
images: ['$TAG_NAME']
YAML

# 4. The job. One task, one vCPU, no automatic retry: a retry cannot tell "the source is down" from "the process
#    crashed", and the collector already performs bounded per-task retries inside one run. A failed execution stays
#    failed and is visible; the next day's run resumes from the published state.
run gcloud run jobs create "$JOB" --project="$PROJECT" --region="$REGION" \
    --image="$IMAGE" --tasks=1 --parallelism=1 --max-retries=0 \
    --cpu=1 --memory=2Gi --task-timeout=3600 \
    --service-account="$SA_EMAIL" \
    --set-env-vars="AQR_STATE_BUCKET=${BUCKET},AQR_WORK_DIR=/state,AQR_COLLECTOR_DIR=/app/collector,AQR_APP_ROOT=/app,AQR_MAPPING=/app/cloud/mapping/egx_current_mapping.csv,AQR_SNAPSHOT_PHASE=evening,AQR_BATCH_SIZE=10,AQR_INTERVAL=2,AQR_DAILY_CALL_CAP=25,AQR_REFRESH_SYMBOLS=COMI.CA\,INFI.CA\,ARAB.CA"

# 5. The schedule. Africa/Cairo, so the job keeps firing at the same local time across the DST change.
run gcloud scheduler jobs create http "$SCHEDULER" --project="$PROJECT" --location="$REGION" \
    --schedule="30 19 * * *" --time-zone="Africa/Cairo" \
    --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run" \
    --http-method=POST --oauth-service-account-email="$SA_EMAIL" \
    --attempt-deadline=1800s --max-retry-attempts=0

cat <<EOF

Next, in this order, each one an owner decision:
  1. run one manual execution and read its record:
       gcloud run jobs execute ${JOB} --project=${PROJECT} --region=${REGION} --wait
       gcloud logging read 'resource.labels.job_name="${JOB}"' --project=${PROJECT} --limit=50
  2. verify the state it published:
       gcloud run jobs execute ${JOB} --project=${PROJECT} --region=${REGION} --args=status --wait
  3. only then pause the scheduler until the cutover is approved:
       gcloud scheduler jobs pause ${SCHEDULER} --project=${PROJECT} --location=${REGION}

Rollback: cloud/deploy/rollback.md
EOF
