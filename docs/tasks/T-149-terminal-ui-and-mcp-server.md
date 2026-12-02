# T-149 — Phase 7: terminal UI over the lakehouse (Perspective, screener, AR/EN, glossary, exports) and local MCP server

Status: DONE (on task/T-149 + follow-ups on task/T-150; not integrated, not pushed)
Writer: Claude Code / claude-opus-5-5 (lead), since 2026-12-02 Cairo
Worktrees: C:/Users/mofah/Desktop/AQR-EGX-wt/T-149 (task/T-149), T-149b (task/T-149b); final wiring on task/T-150
Base: task/T-146 e3d8239 (lakehouse, Phase 2 and 4)
Resources: test-home; frontend `npm ci` in each worktree's web/; research venv for the MCP server.

## What was built

- B14 (Sonnet, 7480638, task/T-149b) `src/egxlab/mcp_server.py` + `docs/MCP.md`: local stdio MCP server (mcp 2.3.0 in
  the research venv only), 12 read-only tools (list_tables, query, security, bars, fundamentals, valuation, shariah,
  nine_checks, pair, fees, insider_trades, sentiment), rows capped at 5,000; `query` accepts one SELECT only and
  rejects table functions, non-lakehouse tables, schema qualifiers and file/env functions (23 rejection tests);
  read-only DuckDB connection; not registered in any client config. Lead stdio smoke test against lakehouse_v2: PASS.
- B18 (Sonnet, 74aee13, task/T-149): GET `/api/v1/lakehouse/status|table/{name}|export/{name}` (allow-listed views,
  Arrow IPC, CSV/Parquet export, no browser SQL), Perspective 3.8.0 panels (Universe & data quality, Returns explorer,
  Screener, Fundamentals & filings, Insider dealings, Sentiment) lazy-loaded in their own chunk, AR/EN toggle (`dir`,
  `lang`, persisted), accessible glossary popovers, RESEARCH_ONLY + snapshot labels on every panel.
- Follow-ups on task/T-150 (Sonnet, cbef849, 6488bcf): research views read the materialised snapshot (no per-request
  computation, ISIN optional), status shows snapshot id/sha/knowledge_ts, ex-post columns and the lake batch count and
  exclusions; raw views keep the batch-digest provenance header; Arabic strings for the new labels.

## Owner decision needed

- CSP widened from DR-008's strict policy to `script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:` so
  Perspective's WebAssembly and Blob worker run. No other origin is allowed. Accept, or drop Perspective.

## Checks

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-12-02 09:43 | PASS | `cbef8496` + follow-up (committed 6488bcf) | frontend typecheck + tests + build | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T094328454Z_cfcf19_cbef8496/stamp.json>) |
| 2026-12-02 09:43 | PASS | `cbef8496` + follow-up | test_api_lakehouse, test_api_app, test_lakehouse_snapshot, route coverage | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-150/runs/20261202T094302688Z_ea7247_cbef8496/stamp.json>) |
| 2026-12-02 05:33 | PASS | `74806382` + B18 (committed 74aee13) | pytest api/lakehouse/route coverage (66) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-149/runs/20261202T053358418Z_0f7a5c_74806382/stamp.json>) |
| 2026-12-02 05:31 | PASS | `74806382` + B18 | Vitest 53 files / 747 tests | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-149/runs/20261202T053141174Z_9a8aca_74806382/stamp.json>) |
| 2026-12-02 05:09 | PASS | `74806382` | MCP stdio smoke test on lakehouse_v2 | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-149/runs/20261202T050948723Z_f2aa2a_74806382/stamp.json>) |
| 2026-12-02 05:01 | PASS | `e3d82392` + B14 (committed 7480638) | test_mcp_server.py (33) | [Stamp](<C:/Users/mofah/Documents/ChatGPT/AQR/outputs/tasks/T-149/runs/20261202T050131607Z_ee3041_e3d82392/stamp.json>) |

## Limitations

- Perspective was checked in headless Chromium only (rows load under the real CSP); the Arabic layout and the screener
  in a live grid were not checked by a person. Page bodies outside the new panels stay English.
- `test_mcp_server.py` needs the research venv (mcp is not in the shared interpreter).

## Next action

Owner: review the CSP change, then integrate with the rest of the T-143..T-150 stack.
