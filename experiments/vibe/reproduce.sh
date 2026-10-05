#!/usr/bin/env bash
# Recreate the Vibe comparison from scratch. Needs: git, python3.11, uv (for the egxlab side), network via the configured proxy
# for the git fetch and pip downloads. No API keys, no servers, no upstream install script is run.
#   WORK=/tmp/vibe_repro experiments/vibe/reproduce.sh          (set SKIP_INSTALL=1 to reuse $WORK/venv)
set -euo pipefail
SHA=251b094320c1f97d1486626d3618113526914d4c
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd)
WORK=${WORK:-/tmp/vibe_repro}; mkdir -p "$WORK"

# 1. pinned checkouts: untouched (default) and patched (adapted)
if [ ! -d "$WORK/pin/.git" ]; then
  git init -q "$WORK/pin"; git -C "$WORK/pin" remote add origin https://github.com/HKUDS/Vibe-Trading.git
  git -C "$WORK/pin" fetch -q --depth 1 origin "$SHA"; git -C "$WORK/pin" checkout -q FETCH_HEAD
fi
[ "$(git -C "$WORK/pin" rev-parse HEAD)" = "$SHA" ] || { echo "pinned checkout is not $SHA"; exit 1; }
rm -rf "$WORK/adapted"; cp -r "$WORK/pin" "$WORK/adapted"
git -C "$WORK/adapted" apply "$HERE"/patches/0001-egx-adapter.patch
LOC=$(git -C "$WORK/adapted" add -N . && git -C "$WORK/adapted" diff --numstat | awk '{a+=$1;d+=$2;n++} END{printf "%d added / %d deleted lines in %d files", a, d, n}')

# 2. venv from the hash-locked requirements (pip only)
if [ -z "${SKIP_INSTALL:-}" ]; then
  rm -rf "$WORK/venv"; python3.11 -m venv "$WORK/venv"; s=$(date +%s)
  "$WORK/venv/bin/pip" install -q --require-hashes -r "$WORK/pin/requirements-lock.txt"
  echo "venv install: $(( $(date +%s) - s )) s, $(du -sm "$WORK/venv" | cut -f1) MB" | tee "$WORK/install.txt"
fi

# 3. egxlab side (expected + Path B), twice for determinism
cd "$ROOT"
uv run python "$HERE/run_egxlab.py" "$WORK/egxlab.json" >/dev/null;  sha256sum "$WORK/egxlab.json" > "$WORK/egxlab.sha"
uv run python "$HERE/run_egxlab.py" "$WORK/egxlab2.json" >/dev/null; sha256sum "$WORK/egxlab2.json" | sed 's#egxlab2#egxlab#' > "$WORK/egxlab2.sha"

# 4. Vibe side, default and adapted (each factor pass / backtest runs twice inside)
for L in default adapted; do
  CK=$WORK/pin; [ $L = adapted ] && CK=$WORK/adapted
  (cd /tmp && "$WORK/venv/bin/python" "$HERE/run_vibe.py" --checkout "$CK" --label $L --work "$WORK" --out "$WORK/vibe_$L.json")
done

# 5. join -> experiments/vibe/results.json and docs/evidence/vibe_comparison.md
uv run python "$HERE/compare.py" "$WORK" "$SHA" "$LOC"
