#!/usr/bin/env bash
# Record the evidence the cutover gate reads: one live collection plus one offline restore, both from the exact image
# the job actually runs. This reads the cloud and writes only a local evidence file; it never changes cloud state.
#
# The pilot is deliberately not two live collections. A fresh state publishes PARTIAL because Mubasher is excluded, so
# the live execution's honest exit code is 3 (DEGRADED_MARKET_OUTPUT) and Cloud Run reports it as failed. Accepting that
# result is a separate, stricter judgement: the whole-market capture must have succeeded, a snapshot must have been
# published, and the only missing component must be Mubasher. The second execution makes no source request; it restores
# the first execution's database and compares its object generation and SHA-256.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"

PROJECT="${AQR_PROJECT:-}"
REGION="${AQR_REGION:-europe-west1}"
JOB="${AQR_JOB:-aqr-daily-collector}"
BUCKET="${AQR_BUCKET:-}"
EVIDENCE_DIR="${AQR_EVIDENCE_DIR:-$ROOT/.aqr-evidence}"

die() { echo "error: $*" >&2; exit 1; }
say() { printf '%s\n' "$*"; }

[ -n "$PROJECT" ] || die "set AQR_PROJECT"
[ -n "$BUCKET" ] || die "set AQR_BUCKET"
command -v gcloud >/dev/null || die "gcloud is not on PATH"

PYTHON="${AQR_PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then PYTHON=python; fi
command -v "$PYTHON" >/dev/null || die "python3 is needed to evaluate the run records"

TMP=$(mktemp -d "${TMPDIR:-/tmp}/aqr-pilot-XXXXXX")
cleanup() { rm -rf "$TMP" 2>/dev/null || true; }
trap cleanup EXIT

say "reading the image, the last two executions and the published run records"
JOB_IMAGE=$(gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" \
              --format='value(spec.template.spec.containers[0].image)')
IMAGE_DIGEST="${JOB_IMAGE#*@}"
case "$IMAGE_DIGEST" in
  sha256:*) ;;
  *) die "the job image ${JOB_IMAGE} is not pinned to a sha256 digest; the pilot cannot be bound to it" ;;
esac

# List more than two so a rerun cannot hide behind --limit=2. The verifier then requires exactly two in total; the
# records are matched to executions by their recorded execution name, not by this list's newest-first position.
gcloud run jobs executions list --job="$JOB" --project="$PROJECT" --region="$REGION" \
       --limit=100 --sort-by='~metadata.creationTimestamp' \
       --format='value(metadata.name,status.succeededCount,status.failedCount)' > "$TMP/executions.tsv"
[ "$(grep -c . "$TMP/executions.tsv" || true)" -eq 2 ] \
  || die "expected exactly two executions in total (one live, one offline restore); found more"

RUN_IDS=$(gcloud storage ls "gs://${BUCKET}/state/runs/" 2>/dev/null \
            | sed 's#.*/runs/##; s#/$##' | grep . | sort -u || true)
for run_id in $RUN_IDS; do
  gcloud storage cat "gs://${BUCKET}/state/runs/${run_id}/run.json" 2>/dev/null \
    > "$TMP/live-${run_id}.json" || true
  gcloud storage cat "gs://${BUCKET}/state/runs/${run_id}/offline-restore.json" 2>/dev/null \
    > "$TMP/offline-${run_id}.json" || true
done

LIVE_FILES=()
OFFLINE_FILES=()
for path in "$TMP"/live-*.json "$TMP"/offline-*.json; do
  [ -s "$path" ] || continue
  case "$(basename "$path")" in
    live-*) LIVE_FILES+=(--live-file="$path") ;;
    offline-*) OFFLINE_FILES+=(--offline-file="$path") ;;
  esac
done
[ "${#LIVE_FILES[@]}" -gt 0 ] || die "no live run records were found in ${BUCKET}"
[ "${#OFFLINE_FILES[@]}" -gt 0 ] || die "no offline restore records were found in ${BUCKET}"

set +e
BODY=$("$PYTHON" "$ROOT/cloud/deploy/pilot-evidence.py" \
        --executions="$TMP/executions.tsv" \
        "${LIVE_FILES[@]}" "${OFFLINE_FILES[@]}" \
        --image-digest="$IMAGE_DIGEST" --image="$JOB_IMAGE" \
        --job="$JOB" --region="$REGION" --bucket="$BUCKET" 2>"$TMP/evaluate.err")
RC=$?
set -e
[ ! -s "$TMP/evaluate.err" ] || cat "$TMP/evaluate.err" >&2

mkdir -p "$EVIDENCE_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FILE="$EVIDENCE_DIR/pilot-evidence-${STAMP}.txt"
{
  printf '# T-094 pilot evidence, read from the cloud on %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'one live collection and one offline restore; exit codes are preserved, not relabelled\n'
  printf '%s\n' "$BODY"
} > "$FILE"

VERDICT=$(printf '%s\n' "$BODY" | sed -n 's/^verdict=//p' | head -1)
say
say "image digest ${IMAGE_DIGEST}"
say "verdict      ${VERDICT:-FAIL}"
say "evidence     ${FILE}"
[ "$RC" -eq 0 ] || die "the pilot has not passed; do not cut over"
