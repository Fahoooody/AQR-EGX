#!/usr/bin/env bash
# Path A install measurement: pinned lockfile (hash-checked) into a throwaway venv. No upstream script is executed,
# no servers are started, no credentials are used. Usage: measure_path_a.sh <vibe checkout> [venv dir]
set -u
SRC=${1:?vibe checkout at the pinned revision}; VENV=${2:-/tmp/venvA}
rm -rf "$VENV"; python3.11 -m venv "$VENV"
s=$(date +%s)
timeout 900 "$VENV/bin/pip" install --require-hashes -r "$SRC/requirements-lock.txt" > "$VENV.install.log" 2>&1; rc=$?
e=$(date +%s)
echo "pip_rc=$rc wall_s=$((e-s)) disk_mb=$(du -sm "$VENV" | cut -f1) packages=$("$VENV/bin/pip" list 2>/dev/null | tail -n +3 | wc -l)"
"$VENV/bin/pip" check | tail -1
# optional: upstream's own look-ahead sentinel (pure computation, no network)
"$VENV/bin/pip" install -q pytest && (cd "$SRC/agent" && time "$VENV/bin/python" -m pytest tests/factors/test_lookahead.py -q -p no:cacheprovider | tail -1)
