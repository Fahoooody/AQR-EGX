#!/bin/sh
# The container's entry point. One execution of the job is one daily run.
#
# Cloud Run sends no arguments, so the default is `run`: take the lease, restore the state, run the steps, publish, and
# exit with the run's own code (0 healthy, 1 critical, 2 degraded optional source, 3 degraded market output, 4 error).
# The exit code is the job execution's status, so a failed run is visible in the console and in Cloud Logging without
# anyone reading a file.
#
# Any arguments are passed through, which is how the pilot's read-only checks are run in the same image:
#   python -m egxlab.ops.cloudjob plan
#   python -m egxlab.ops.cloudjob status
#   python -m egxlab.ops.cloudjob verify-state --restore
#   python -m egxlab.ops.cloudjob offline-restore --expected-run-id=<the first execution's run id>
# The offline restore is the pilot's second execution. It makes no source request, exits 0 only when it restored the
# exact database published by the first execution, and leaves that first execution's exit code untouched.
set -eu

if [ -z "${AQR_STATE_BUCKET:-}" ] && [ -z "${AQR_STATE_DIR:-}" ]; then
    echo '{"error": "no durable state configured: set AQR_STATE_BUCKET", "admission": "RESEARCH_ONLY"}' >&2
    exit 4
fi

if [ "$#" -gt 0 ]; then
    exec python3 -m egxlab.ops.cloudjob "$@"
fi

exec python3 -m egxlab.ops.cloudjob run
