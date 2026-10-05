# Vibe-Trading reuse experiment: raw measurements (2026-10-05)

Pinned revision `251b094320c1f97d1486626d3618113526914d4c` (worktree at /tmp/vibe_pin; clone HEAD was 41376e3d...).

## Path A (`measure_path_a.sh`)
| item | result |
|---|---|
| install | `pip install --require-hashes -r requirements-lock.txt`, python3.11 venv: rc=0, wall 109 s |
| disk | 1023 MB (`du -sm`) |
| packages | 187 installed; lock pins 191 requirement entries |
| conflicts | `pip check`: "No broken requirements found." |
| upstream lookahead test | 457 passed, 5 skipped, 90.7 s (pytest added to the venv) |
| direct requirements | 48 (`agent/requirements.txt`) |
| keys/services | LLM provider key for the agent; per-loader tokens (e.g. tushare); none started |
| EGX data path | no EGX loader; ~40 loader modules for other markets; `Market` enum lacks Egypt |
| generated code | executed in a network-capable local subprocess guarded by an AST denylist (SECURITY.md, `backtest/runner.py`) |
| not measured | server start, UI flows, memory, determinism on fixtures, loader replacement effort |

## Path B (`path_b_bench.py 250 500`)
Synthetic FIXTURE data, 125,000 bars: load 2.9-4.2 s, `compute_snapshots` 3.6-4.5 s, peak RSS ~465 MB.
Tests: `uv run pytest tests/unit/test_features_* tests/invariants/test_causal_features_*` -> 69 passed.
