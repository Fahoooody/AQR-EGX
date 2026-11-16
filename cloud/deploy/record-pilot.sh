#!/usr/bin/env bash
# Record the evidence the cutover gate reads: did the pilot actually pass, twice, with state surviving?
#
# Run this after the two manual executions. It reads the job's executions and the bucket's state pointers, and writes a
# small evidence file. It never writes to the cloud.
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

say "reading the last two executions of ${JOB} in ${REGION}"
EXECUTIONS=$(gcloud run jobs executions list --job="$JOB" --project="$PROJECT" --region="$REGION" \
               --limit=2 --sort-by='~metadata.creationTimestamp' \
               --format='value(metadata.name,status.succeededCount,status.failedCount)')

say "$EXECUTIONS"

OK=0
COUNT=0
while read -r name succeeded failed; do
  [ -n "${name:-}" ] || continue
  COUNT=$((COUNT + 1))
  if [ "${succeeded:-0}" = "1" ] && [ "${failed:-0}" = "0" ]; then
    OK=$((OK + 1))
  else
    say "  ${name}: succeeded=${succeeded:-?} failed=${failed:-?} — not a pass"
  fi
done <<< "$EXECUTIONS"

PERSISTED=no
RUNS=0
if [ "$OK" -eq 2 ]; then
  # Distinct run ids under state/runs/, not the line count of `ls`: a stray object beside the prefixes would inflate a
  # plain line count, and "state persisted" is the claim the cutover depends on.
  RUNS=$(gcloud storage ls "gs://${BUCKET}/state/runs/" 2>/dev/null \
           | sed 's#.*/runs/##; s#/$##' | grep . | sort -u | wc -l | tr -d ' ')
  if [ "${RUNS:-0}" -ge 2 ] && gcloud storage cat "gs://${BUCKET}/state/db/last_good.json" >/dev/null 2>&1; then
    PERSISTED=yes
  fi
fi

IMAGE=$(gcloud run jobs describe "$JOB" --project="$PROJECT" --region="$REGION" \
          --format='value(spec.template.spec.containers[0].image)' 2>/dev/null || true)

VERDICT=FAIL
[ "$OK" -eq 2 ] && [ "$PERSISTED" = yes ] && VERDICT=PASS

mkdir -p "$EVIDENCE_DIR"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FILE="$EVIDENCE_DIR/pilot-evidence-${STAMP}.txt"
{
  printf '# T-094 pilot evidence, read from the cloud on %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'job=%s\n' "$JOB"
  printf 'region=%s\n' "$REGION"
  printf 'image=%s\n' "$IMAGE"
  printf 'executions_found=%s\n' "$COUNT"
  printf 'executions_succeeded=%s\n' "$OK"
  printf 'run_ids=%s\n' "${RUNS:-0}"
  printf 'state_persisted=%s\n' "$PERSISTED"
  printf 'verdict=%s\n' "$VERDICT"
  printf 'recorded_at_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$FILE"

say
say "verdict      ${VERDICT}"
say "evidence     ${FILE}"
[ "$VERDICT" = PASS ] || die "the pilot has not passed; do not cut over"
