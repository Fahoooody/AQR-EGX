# DR-002 Vibe-Trading reuse: selective modules (Path B) over full fork (Path A)

Status: proposed (worker) · Code: `third_party/vibe_trading/`, `src/egxlab/features/` · Notes: `experiments/vibe/`
Upstream revision measured: `251b094320c1f97d1486626d3618113526914d4c` (the design report's pin; fetched OK). MIT.

## Measured facts (this session, Linux, Python 3.11.15, pip)
Path A (install and static inspection only):
- `pip install --require-hashes -r requirements-lock.txt` into a fresh venv: **success, 109 s wall, 1023 MB, 187 packages,
  `pip check` clean, no conflicts.** 48 direct requirements (`agent/requirements.txt`): langchain/langgraph, fastapi, fastmcp,
  scikit-learn, weasyprint, ccxt, tushare, akshare, yfinance, document readers, etc. Egxlab today: 14 direct dependencies.
- Upstream's own `tests/factors/test_lookahead.py` in that venv: **457 passed, 5 skipped, 91 s.**
- Code size: 1102 non-test `.py` files (agent), 772 test files, 212 frontend files. ~40 market-data loader modules
  (tushare, akshare, yfinance, ccxt, longbridge, futu, ...); none for EGX. `Market` enum has no Egypt entry.
- The agent needs an LLM provider key (`LANGCHAIN_PROVIDER` + API key in `.env.example`) to run; data loaders may need tokens
  (e.g. TUSHARE_TOKEN). Not started by us (no credentials used).
- SECURITY.md: backtests execute generated Python locally in a subprocess that is "still network-capable"; protection is an
  AST denylist the code itself calls "defense-in-depth, not a kernel-level guarantee". Conflicts with WORKER_RULES 11.
- Adaptation attempt (follow-up, see `docs/evidence/vibe_comparison.md`, `experiments/vibe/reproduce.sh`): unpatched, `.EG` codes silently
  route to the China-A engine (100-share lots, 0.1% slippage, A-share fees), no settled-cash rule, raw-price splits halve equity,
  the factor registry rejects an Egypt universe. A 6-file / 76-line patch (new EGX engine class from config rules, routing, loader, registry)
  reproduced Path B fills exactly for next-session fill, suspension skip, commission minimum and settled-cash buying on a hand fixture.
  Corporate actions stayed unsolved (back-adjusted data only mitigates). Vibe runs were deterministic across two runs. Baseline features
  agree with Path B to <2e-13 once the registry accepts the universe.
- NOT measured: UI/API flows, memory, long suspensions, price limits, dividends, upstream-merge cost; so Path A is still not a full prototype.

Path B (built and tested):
- Vendored 2 pure pandas/numpy files (402 + 102 lines) + licence/notices; 1 line modified (`PROVENANCE.md`). No new dependency.
- `src/egxlab/features/` (~470 lines): JSON expression tree, 22 whitelisted operators, 6 fields, window/depth/node/lookback bounds,
  `baseline_feature_set()` (11 features), `compute_snapshots()` with input hashes and coverage flags.
- 69 tests pass (`tests/unit/test_features_*`, `tests/invariants/test_causal_features_*`); the invariant sentinel poisons all rows
  after a probe row for every operator and was verified to catch an injected centred-window leak. Upstream poisons from
  probe+10, which cannot catch leaks shorter than 10 rows; ours poisons from probe+1.
- Baseline snapshots, 250 securities x 500 sessions (125k bars, synthetic FIXTURE): ~3.6-4.5 s, ~470 MB peak RSS (mostly `bars_asof`).

## Decision
Path B. The platform brings 187 installed packages (1 GB), an LLM-key-centred agent and a generated-code runner that rules 11 forbids, while
EGX identity, corporate actions, settlement and PIT stores are absent either way; Path B retained the useful operator maths
and the sentinel idea at ~500 lines with no dependency growth. The upstream factor zoo (alpha101/gtja191/qlib158) is not
vendored: its formulas assume vwap/amount/CN-US conventions and nothing needs it before the baseline is validated.
Local changes vs upstream: bottleneck/settings backend removed; missing operators re-implemented; no registry/importlib loading.
Operators with no upstream equivalent (drawdown, missing/zero ratios, log return) are local. `safe_div` deliberately not used.

## Reversal criterion
Decision unchanged by the adaptation attempt: it shows Path A is feasible for narrow rules but the identity, corporate-action and
ledger layers would still be ours. Revisit Path A if a prototype on the shared EGX fixtures shows (a) the retained UI/workflow runs fully offline with a local
EGX loader and no LLM key, (b) generated-code execution can be disabled without patching more than a few files, and (c) fewer
changed files than Path B's ongoing upkeep. Re-check Path B if more than ~3 upstream operators get re-implemented locally
(then vendor `registry.py` + zoo with the qlib158 Apache notices already stored here).

## Caveats
`third_party/` is loaded by file path, so a wheel build would not include it (move it under `src/` if packaging matters).
Window counts in snapshots are panel sessions of the data, not calendar days; suspension inside a window yields NaN by design.
