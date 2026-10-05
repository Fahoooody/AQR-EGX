#!/usr/bin/env bash
# Recreates the pinned Qlib venv (outside the repo) and runs every fixture in default and adapted configurations.
#   QLIB_VENV=/tmp/qlibenv_repro  PYTHON=python3.11  NARROW_PYTHON=<repo>/.venv/bin/python  ./reproduce.sh
# Needs network for pip. Linux x86_64 / CPython 3.11 (the lock pins manylinux wheels). Never touches the project .venv, pyproject.toml or uv.lock.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
VENV="${QLIB_VENV:-/tmp/qlibenv_repro}"
PY="${PYTHON:-python3.11}"
WHEEL_SHA256=f74d6344984dce6e774a90dc0b8ef7ff78d85036aba81b4bdc7bfa9e9184ecae   # pyqlib-0.9.7 cp311 manylinux2014_x86_64 (PyPI)
[ -d "$VENV" ] || "$PY" -m venv "$VENV"
"$VENV/bin/pip" install -q -r "$HERE/requirements-qlib.lock.txt"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
"$VENV/bin/pip" download pyqlib==0.9.7 --no-deps -d "$tmp" -q
got="$(sha256sum "$tmp"/pyqlib-0.9.7-*.whl | cut -d' ' -f1)"
[ "$got" = "$WHEEL_SHA256" ] || { echo "pyqlib wheel sha256 mismatch: $got (expected $WHEEL_SHA256)" >&2; exit 1; }
"$VENV/bin/pip" check
MLFLOW_DISABLE_AGENT_HINT=1 "$VENV/bin/python" "$HERE/reproduce.py"
