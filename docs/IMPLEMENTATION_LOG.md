# Implementation log

Development sessions are recorded here: delegation, model routing, call limits and verification.

## 2026-10-05 — session 1 (lead: Claude Code on `claude-opus-5-5`)

**Inputs.** The owner's handoff v6 was read from Google Drive (`START_HERE.md` and the selection/architecture
report). The Windows path in the request is unreachable from the cloud container. AQR-EGX was an empty repository.

**Environment.** Linux container, 4 vCPU, 15 GB RAM, no GPU, Python 3.11, uv 0.8. PyPI and GitHub are reachable.
EGX, World Bank, FRED, GDELT, Yahoo and Stooq are blocked by network policy, so no live source could be certified.

**Implementation sequence.** (1) Lead writes the shared contracts, store, config and as-of data API. (2) Four bounded
workers run in parallel on exclusive paths. (3) The lead integrates the vertical slice, daily pipeline and CLI.
(4) A second wave covers the Qlib comparison, the dashboard, the research runner and restore/forward operation.
(5) Lead review, full test run, readiness report.

### Worker roster (explicit `model` set on every Agent call; spawn depth capped at 1)

| Worker | Model requested → verified | Scope (exclusive) | Limit |
|---|---|---|---|
| W-A ledger + execution replay | `opus` → `claude-opus-5-5` | `src/egxlab/ledger/`, `src/egxlab/execution/`, ledger/execution invariants, DR-003 | ~70 tool calls |
| W-B validation stats + baselines | `opus` → `claude-opus-5-5` | `research/{validation,stats,scoring}.py`, `forecast/`, DR-004 | ~70 tool calls |
| W-C ingest, identity, extraction, demo | `sonnet` → `claude-sonnet-5-5` | `identity/`, `ingest/`, `extract/`, `fixtures/`, `templates/`, `docs/schemas/` | ~80 tool calls |
| W-E Vibe reuse experiment + features | `sonnet` → `claude-sonnet-5-5` | `third_party/vibe_trading/`, `features/`, `experiments/vibe/`, DR-002 | ~80 tool calls |

Verification method: the `"model"` field in each worker's transcript metadata (grep of the transcript, not the worker's
self-report). Opus workers were used only for accounting/execution and statistical validation, as the policy asks.
Usage counters per worker are not exposed in this environment beyond the transcript, so they are recorded as **unknown**.
| W-Q Qlib vs narrow replay | `sonnet` → `claude-sonnet-5-5` | `experiments/qlib/`, DR-005 | ~60 tool calls |
| W-B (resumed) research runner | `opus` → `claude-opus-5-5` | `research/runner.py`, DR-006 | ~70 tool calls |
| W-UI Streamlit dashboard | `sonnet` → `claude-sonnet-5-5` | `src/egxlab/ui/`, `docs/DASHBOARD.md`, screenshots | ~70 tool calls |

### Worker usage reported by the harness (task notifications)

| Worker | Tokens | Tool calls | Wall time |
|---|---|---|---|
| W-A ledger + replay (Opus) | 139,733 | 16 | 11.0 min |
| W-B validation + baselines (Opus) | 108,818 | 25 | 7.4 min |
| W-B resumed: research runner (Opus) | 200,040 (cumulative, same context) | 28 | 9.8 min |
| W-C ingest/identity/demo (Sonnet) | 166,949 | 23 | 10.4 min |
| W-E Vibe reuse + features (Sonnet) | 144,130 | 34 | 9.0 min |
| W-Q Qlib experiment (Sonnet) | 137,911 | 29 | 12.0 min |
| W-UI dashboard (Sonnet) | 168,901 | 42 | 6.9 min |

Dollar cost was not exposed, so it is **unknown**. The lead's own usage was not exposed either. No retries were needed, and no worker
exceeded its call limit. All workers stayed within their edit scopes. One lead commit picked up in-progress worker files as a
WIP checkpoint; those were superseded by the reviewed versions.

### Integration decisions by the lead
- Rule value keys were unified (`MAX_PARTICIPATION {"cap"}`). The demo gained labelled EXCHANGE_FEE/TAX assumptions, because strict costing refuses missing rules.
- `ForecastDistribution` gained `effective_sample_size` and `target_session`, quantile-key and abstain validators. `Hypothesis` gained `origin`.
- Confidence is computed from matured forecasts with an effective count of n/h, and falls back to 50% coverage when the model only supports quartiles.
- Real mode filters identity, bars, rules and approvals by origin. A leak (demo securities in the real universe) was caught by `test_real_mode_never_uses_demo_data` and fixed.
- Real mode accepts only VERIFIED rules with a `primary_source`.
- Forced reruns get a distinct run id (re-issue, never mutation). Interrupted runs resume with the same run id and issue time.
- A retrospective "available-clock" replay is DEMO-only and labelled, so maturity, confidence and paper fills can be demonstrated.

### Verification commands and results (final)
```
uv run pytest                    -> 231 passed
uv run pytest -m invariant       -> 96 passed
uv run egxlab --mode demo demo --replay 60   -> COMPLETE report; verify_report == []
uv run egxlab --mode real daily  (empty DB)  -> report with NO_REAL_PRICE_DATA, COST_RULES_UNKNOWN; no synthetic fallback
uv run egxlab --mode demo research run ...   -> 3 trials, packet, gates failed, approval refused
uv run egxlab --mode demo scheduled          -> idempotent reuse, coherent backup, checkpoint verified
```
