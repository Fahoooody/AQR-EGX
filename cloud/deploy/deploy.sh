#!/usr/bin/env bash
# Prepare the bounded cloud pilot for the daily collection (T-094).
#
# Three modes, none of which is the default by accident:
#
#   --plan   (default) print every command, stage the upload tree, write the upload manifest. No network call.
#   --check  read the project's current state and report which prerequisites exist. Read-only.
#   --apply  execute the plan. Creates exactly the five things listed below, and nothing else.
#
# What --apply creates:
#   1. one private Cloud Storage bucket in the job's region (uniform access, public access prevention);
#   2. one service account whose only project-level permission is object administration on that bucket;
#   3. one Artifact Registry repository for the image;
#   4. one image, built by Cloud Build from a staged tree of one commit (Dockerfile build mode);
#   5. one Cloud Run job: 1 task, 1 vCPU, 2 GiB, 1 h timeout, no automatic retry.
#
# What it deliberately does not create: a Cloud Scheduler job. The pilot is manual. Nothing may fire on its own until the
# pilot has passed and the Windows task is confirmed disabled; that is `cutover.sh`, a separate procedure with its own
# preconditions. This script ends by asserting that no scheduler exists for this job.
#
# It never: enables billing, makes anything public, touches the owner's PC, reads the existing collector state, or uploads
# anything that is not in the manifest it prints.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"

PROJECT="${AQR_PROJECT:-}"
REGION="${AQR_REGION:-europe-west1}"
JOB="${AQR_JOB:-aqr-daily-collector}"
BUCKET="${AQR_BUCKET:-}"
SA_NAME="${AQR_SA_NAME:-aqr-daily-collector}"
REPO="${AQR_REPO:-aqr}"
COMMIT="${AQR_COMMIT:-}"
TAG="${AQR_TAG:-}"
EVIDENCE_DIR="${AQR_EVIDENCE_DIR:-$ROOT/.aqr-evidence}"
MODE=plan
VERBOSE=0

for arg in "$@"; do
  case "$arg" in
    --plan) MODE=plan ;;
    --check) MODE=check ;;
    --apply) MODE=apply ;;
    --verbose|-v) VERBOSE=1 ;;
    --help|-h) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

die() { echo "error: $*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

if [ "$MODE" != plan ] && { [ -z "$PROJECT" ] || [ -z "$BUCKET" ]; }; then
  die "${MODE} needs AQR_PROJECT and AQR_BUCKET"
fi

# ---------------------------------------------------------------------------------------------------------------------
# The upload list. This is the whole of what Cloud Build receives: no `.git`, no tests, no deploy documents, no local
# databases, no captures. Everything else in the repository stays on the PC.
# ---------------------------------------------------------------------------------------------------------------------
FIXED_PATHS=(
  cloud/Dockerfile
  cloud/entrypoint.sh
  cloud/requirements.txt
  cloud/collector/collect.py
  cloud/collector/inspect_data.py
  cloud/collector/collect_documents.py
  cloud/collector/build_report.py
  cloud/collector/PROVENANCE.md
  cloud/mapping/egx_current_mapping.csv
  config/mubasher_units.json
)

[ -n "$COMMIT" ] || COMMIT=$(git rev-parse HEAD)
git rev-parse --verify --quiet "${COMMIT}^{commit}" >/dev/null || die "not a commit: $COMMIT"
SHORT=$(git rev-parse --short=12 "$COMMIT")

# `src/` is copied into the image wholesale, so it is enumerated from the commit rather than from the working tree: what
# is listed here is what is uploaded, and nothing untracked can slip in.
PATHS=("${FIXED_PATHS[@]}")
while IFS= read -r path; do
  [ -n "$path" ] && PATHS+=("$path")
done < <(git ls-tree -r --name-only "$COMMIT" -- src)

for path in "${PATHS[@]}"; do
  git cat-file -e "${COMMIT}:${path}" 2>/dev/null || die "missing at $SHORT: $path"
done

DIRTY=$(git status --porcelain --untracked-files=no -- "${PATHS[@]}" || true)
[ -z "$DIRTY" ] || die "the worktree differs from the commit for files in the upload list:
$DIRTY
Commit them first, so the manifest describes bytes that exist in history."

[ -n "$TAG" ] || TAG="$SHORT"
# The job is deployed by digest, never by a mutable tag. In --apply this is replaced by the digest Cloud Build reports;
# in a plan it is an explicit placeholder so the printed command is still the shape of what will run.
IMAGE_DIGEST="sha256:<resolved-at-apply>"

PLACEHOLDER=0
if [ -z "$PROJECT" ]; then PROJECT="<project-id>"; PLACEHOLDER=1; fi
if [ -z "$BUCKET" ]; then BUCKET="<bucket-name>"; PLACEHOLDER=1; fi
PROJECT_NUMBER="${AQR_PROJECT_NUMBER:-<project-number>}"
SA_EMAIL="${SA_NAME}@${PROJECT}.iam.gserviceaccount.com"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/${REPO}/${JOB}:${TAG}"

# ---------------------------------------------------------------------------------------------------------------------
# Staging: the explicit list, extracted from the commit, plus the Dockerfile at the context root.
#
# Cloud Build's Dockerfile mode is the single build mode used here (`gcloud builds submit --tag`). It reads `Dockerfile`
# from the root of the uploaded source, so the reviewed `cloud/Dockerfile` is copied there byte for byte and the manifest
# records both copies with the same hash. The alternative — `--config` — cannot be combined with `--tag`, and the previous
# draft of this script passed both, which gcloud rejects outright.
# ---------------------------------------------------------------------------------------------------------------------
STAGE=$(mktemp -d "${TMPDIR:-/tmp}/aqr-build-XXXXXX")
# A failed cleanup must not turn a successful plan into a failed one.
cleanup() { rm -rf "$STAGE" 2>/dev/null || true; }
trap cleanup EXIT

git archive --format=tar "$COMMIT" -- "${PATHS[@]}" | tar -xf - -C "$STAGE"
cp "$STAGE/cloud/Dockerfile" "$STAGE/Dockerfile"

mkdir -p "$EVIDENCE_DIR"
MANIFEST="$EVIDENCE_DIR/upload-manifest-${SHORT}.tsv"
{
  printf '# upload manifest for T-094\n'
  printf '# commit\t%s\n' "$(git rev-parse "$COMMIT")"
  printf '# generated\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf '# build mode\tDockerfile (gcloud builds submit --tag); staged root Dockerfile copied from cloud/Dockerfile\n'
  printf '# path\tbytes\tsha256\n'
  for path in "${PATHS[@]}"; do
    bytes=$(git cat-file -s "${COMMIT}:${path}")
    digest=$(git cat-file blob "${COMMIT}:${path}" | sha256sum | cut -d' ' -f1)
    printf '%s\t%s\t%s\n' "$path" "$bytes" "$digest"
  done
  root_bytes=$(git cat-file -s "${COMMIT}:cloud/Dockerfile")
  root_digest=$(git cat-file blob "${COMMIT}:cloud/Dockerfile" | sha256sum | cut -d' ' -f1)
  printf '%s\t%s\t%s\n' "Dockerfile" "$root_bytes" "$root_digest"
} > "$MANIFEST"

FILE_COUNT=$(grep -v '^#' "$MANIFEST" | grep -vc '^Dockerfile	' || true)
TOTAL_BYTES=$(awk -F'\t' '!/^#/ && $1 != "Dockerfile" {sum += $2} END {printf "%d", sum}' "$MANIFEST")
MANIFEST_SHA=$(sha256sum "$MANIFEST" | cut -d' ' -f1)

say "T-094 cloud pilot"
say "  mode         ${MODE}"
say "  commit       ${SHORT} ($(git rev-parse "$COMMIT"))"
say "  project      ${PROJECT}"
say "  region       ${REGION}  (job, bucket and image repository all here, so nothing crosses a region)"
say "  bucket       gs://${BUCKET}"
say "  job          ${JOB}"
say "  image        ${IMAGE} (the job is deployed as ${IMAGE}@${IMAGE_DIGEST})"
say "  scheduler    none — the pilot is manual; see cloud/deploy/cutover.sh"
say
say "  upload       ${FILE_COUNT} files, ${TOTAL_BYTES} bytes"
say "               plus the staged root Dockerfile (a byte-identical copy of cloud/Dockerfile, which Dockerfile mode"
say "               requires at the root of the build context); the manifest lists it too"
say "  manifest     ${MANIFEST}"
say "  manifest sha ${MANIFEST_SHA}"
if [ "$VERBOSE" -eq 1 ]; then
  grep -v '^#' "$MANIFEST" | awk -F'\t' '{printf "    %8d  %s\n", $2, $1}'
else
  say "    (run with --verbose to print all ${FILE_COUNT} paths)"
fi
say

# What a scheduler would have to point at to fire this job. Matching the target rather than the scheduler's own name is
# the only check that means anything: `aqr-daily-collection` does not contain `aqr-daily-collector`, so a name match
# silently reports "none" forever.
scheduler_uris() {
  gcloud scheduler jobs list --project="$PROJECT" --location="$REGION" \
      --format='value(httpTarget.uri)' --quiet 2>/dev/null
}
JOB_TARGET="/jobs/${JOB}:run"

if [ "$MODE" = check ]; then
  command -v gcloud >/dev/null || die "--check needs gcloud on PATH"
  probe() {
    local label="$1"; shift
    if "$@" >/dev/null 2>&1; then printf '  %-34s present\n' "$label"; else printf '  %-34s MISSING\n' "$label"; fi
  }
  say "current state of ${PROJECT}:"
  probe "project" gcloud projects describe "$PROJECT"
  for api in run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
             storage.googleapis.com iam.googleapis.com logging.googleapis.com; do
    if gcloud services list --enabled --project="$PROJECT" --format='value(config.name)' 2>/dev/null | grep -qx "$api"; then
      printf '  %-34s enabled\n' "$api"
    else
      printf '  %-34s NOT ENABLED\n' "$api"
    fi
  done
  probe "bucket gs://${BUCKET}" gcloud storage buckets describe "gs://${BUCKET}" --project="$PROJECT"
  probe "service account ${SA_NAME}" gcloud iam service-accounts describe "$SA_EMAIL" --project="$PROJECT"
  probe "artifact repository ${REPO}" gcloud artifacts repositories describe "$REPO" --project="$PROJECT" --location="$REGION"
  probe "cloud run job ${JOB}" gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION"
  say
  say "schedulers in ${REGION} that target ${JOB} (must be none during the pilot):"
  if URIS=$(scheduler_uris); then
    if printf '%s\n' "$URIS" | grep -qF "$JOB_TARGET"; then
      printf '%s\n' "$URIS" | grep -F "$JOB_TARGET"
    else
      say "  none"
    fi
  else
    say "  cannot list schedulers — the Cloud Scheduler API is probably not enabled, which also means no scheduler can"
    say "  fire this job. The pilot never enables that API."
  fi
  exit 0
fi

# Print a command the way a shell would receive it, so the plan can be read, copied and run unchanged. Only tokens with
# whitespace or quotes need it — without it the display name would print as four separate arguments, and the plan would
# not be the command that executes. Backslashes are left alone on purpose: `\,` inside --set-env-vars is gcloud's own
# escaping of a comma, not the shell's, and doubling it would make the line unreadable without making it more correct.
quote() {
  local out=() token
  for token in "$@"; do
    case "$token" in
      *[[:space:]]*|*[\"\']*) out+=("$(printf '%q' "$token")") ;;
      *) out+=("$token") ;;
    esac
  done
  printf '%s' "${out[*]}"
}

run() {
  if [ "$MODE" = apply ]; then
    say "+ $(quote "$@")"
    "$@"
  else
    say "  $(quote "$@")"
  fi
}

# 1. The APIs the pilot uses. Cloud Scheduler is not among them: nothing in the pilot may schedule anything.
say "1. APIs"
run gcloud services enable --project="$PROJECT" \
    cloudbuild.googleapis.com artifactregistry.googleapis.com run.googleapis.com \
    storage.googleapis.com iam.googleapis.com logging.googleapis.com
say

# 2. The bucket. Same region as the job, so moving state between them is not billed as egress. Created only when absent,
#    so a second --apply repairs rather than fails.
say "2. private bucket"
if [ "$MODE" = apply ] && gcloud storage buckets describe "gs://${BUCKET}" --project="$PROJECT" >/dev/null 2>&1; then
  say "  gs://${BUCKET} already exists"
else
  run gcloud storage buckets create "gs://${BUCKET}" --project="$PROJECT" --location="$REGION" \
      --uniform-bucket-level-access --public-access-prevention
fi
say

# 3. The service account the job runs as. Its only project-level grant is on this bucket.
say "3. service account"
if [ "$MODE" = apply ] && gcloud iam service-accounts describe "$SA_EMAIL" --project="$PROJECT" >/dev/null 2>&1; then
  say "  ${SA_NAME} already exists"
else
  run gcloud iam service-accounts create "$SA_NAME" --project="$PROJECT" \
      --display-name="AQR daily market collection"
fi
run gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" --project="$PROJECT" \
    --member="serviceAccount:${SA_EMAIL}" --role="roles/storage.objectUser"
say

# 4. The image repository, and the two identities that must be able to write to it and read from it. Without these the
#    build fails at push time with a permission error that reads like a network problem.
if [ "$MODE" = apply ] && [ "$PROJECT_NUMBER" = "<project-number>" ]; then
  PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
  case "$PROJECT_NUMBER" in
    ''|*[!0-9]*) die "could not resolve the numeric project number for ${PROJECT}" ;;
  esac
fi
say "4. artifact registry and its two identities"
if [ "$MODE" = apply ] && \
   gcloud artifacts repositories describe "$REPO" --project="$PROJECT" --location="$REGION" >/dev/null 2>&1; then
  say "  repository ${REPO} already exists"
else
  run gcloud artifacts repositories create "$REPO" --project="$PROJECT" --location="$REGION" \
      --repository-format=docker --description="AQR daily collection images"
fi
# Both default identities get writer: a project uses one or the other depending on when it was created, and binding only
# the modern one leaves the build failing at push with a permission error that reads like a network problem. Binding a
# principal that does not exist is harmless.
run gcloud artifacts repositories add-iam-policy-binding "$REPO" --project="$PROJECT" --location="$REGION" \
    --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
    --role="roles/artifactregistry.writer"
run gcloud artifacts repositories add-iam-policy-binding "$REPO" --project="$PROJECT" --location="$REGION" \
    --member="serviceAccount:${PROJECT_NUMBER}@cloudbuild.gserviceaccount.com" \
    --role="roles/artifactregistry.writer"
run gcloud artifacts repositories add-iam-policy-binding "$REPO" --project="$PROJECT" --location="$REGION" \
    --member="serviceAccount:service-${PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com" \
    --role="roles/artifactregistry.reader"
say

# 5. The build. One mode, one explicit source directory, one tag.
say "5. build (Dockerfile mode: --tag only, never combined with --config)"
run gcloud builds submit --project="$PROJECT" --tag="$IMAGE" --machine-type=e2-standard-2 --timeout=1200 "$STAGE"
say

# The digest is read from the image that was just built, not guessed from the source commit. Both pilot records carry
# it in AQR_IMAGE_DIGEST, and cutover.sh refuses a job whose current digest differs from the one the pilot recorded.
if [ "$MODE" = apply ]; then
  IMAGE_DIGEST=$(gcloud artifacts docker images describe "$IMAGE" --project="$PROJECT" \
                   --format='value(image_summary.digest)')
  [[ "$IMAGE_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]] \
    || die "Cloud Build did not report a valid sha256 digest for ${IMAGE}: ${IMAGE_DIGEST}"
  say "  resolved image digest ${IMAGE_DIGEST}"
  say
fi
DEPLOY_IMAGE="${IMAGE}@${IMAGE_DIGEST}"

# 6. The job. `deploy` is create-or-update, so a second run repairs the job instead of failing on an existing name.
say "6. cloud run job (manual; no trigger attached)"
run gcloud run jobs deploy "$JOB" --project="$PROJECT" --region="$REGION" \
    --image="$DEPLOY_IMAGE" --tasks=1 --parallelism=1 --max-retries=0 \
    --cpu=1 --memory=2Gi --task-timeout=3600 \
    --service-account="$SA_EMAIL" \
    --set-env-vars="AQR_STATE_BUCKET=${BUCKET},AQR_WORK_DIR=/state,AQR_COLLECTOR_DIR=/app/cloud/collector,AQR_APP_ROOT=/app,AQR_MAPPING=/app/cloud/mapping/egx_current_mapping.csv,AQR_SNAPSHOT_PHASE=evening,AQR_BATCH_SIZE=10,AQR_INTERVAL=2,AQR_DAILY_CALL_CAP=25,AQR_REFRESH_SYMBOLS=COMI.CA\,INFI.CA\,ARAB.CA,AQR_RESTORE_PROFILE=bounded,AQR_IMAGE_DIGEST=${IMAGE_DIGEST}"
say

if [ "$MODE" = apply ]; then
  say "7. verifying that this run created no scheduler"
  if URIS=$(scheduler_uris); then
    if printf '%s\n' "$URIS" | grep -qF "$JOB_TARGET"; then
      die "a scheduler targets ${JOB}. The pilot is manual: pause or delete it before executing anything, or the manual
     run and a scheduled run can overlap. Nothing was deleted."
    fi
    say "   none. The job will only run when you execute it by hand."
  else
    say "   the Cloud Scheduler API is not enabled in ${PROJECT}, so no scheduler can fire this job."
    say "   The pilot never enables it; cutover.sh is what does."
  fi
  say
fi

cat <<EOF
Pilot, in this order. Only the first execution is allowed to make a source request:

  1. one manual live collection (expected exit 3, DEGRADED_MARKET_OUTPUT — do not rerun it to make the number zero):
       gcloud run jobs execute ${JOB} --project=${PROJECT} --region=${REGION} --wait
  2. read its run_id and its verdict from the record, not only from the console:
       gcloud storage ls "gs://${BUCKET}/state/runs/"
       gcloud storage cat "gs://${BUCKET}/state/runs/<live-run-id>/run.json"
     The accepted PARTIAL requires: the egx-market-observation step exited 0 without a 401/403/429, the build said
     PARTIAL and published a snapshot, egx_whole_market and egx_price_history were OK, and the only unhealthy component
     was mubasher. The process still exits 3; the exit code is not relabelled.
  3. one manual offline restore in the same image. It makes no source request and must restore the database published
     in step 1, matching both its generation and its SHA-256:
       gcloud run jobs execute ${JOB} --project=${PROJECT} --region=${REGION} --wait \\
         --args="offline-restore,--expected-run-id=<live-run-id>"
  4. record the evidence from both executions and the pinned image digest:
       bash cloud/deploy/record-pilot.sh
  5. read the published state:
       gcloud storage cat "gs://${BUCKET}/state/db/last_good.json"

No scheduler exists at this point, so a failed pilot costs one live collection and one read-only execution. Nothing
repeats. The bounded restore profile is set on the job now: the raw archive stays in the bucket, while the job restores
only the manifest, mapping, recent capture folders, document state, run records and the market index within its byte
bound. Cutover refuses a pilot that did not use it.

Cutover is separate and needs two recorded facts first: the pilot passed, and the Windows task is disabled.
  cloud/deploy/cutover.sh --plan     # prints it
Rollback: cloud/deploy/rollback.md
EOF
