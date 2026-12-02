# Local MCP server (T-149 B14)

A stdio MCP server over the research lakehouse and the analysis tools. Read-only and offline: the lakehouse is opened
with `read_only=True`, no tool writes or fetches anything, every result is labelled `RESEARCH_ONLY` and capped at
5,000 rows with a `truncated` flag. Nothing here is investment validation.

Needs the `mcp` package (installed in the research venv only). Lakehouse location: env `EGXLAB_LAKEHOUSE` (default
`C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2`).

## Register it in Claude Code (owner step; nothing registers it automatically)

```
claude mcp add egxlab -e EGXLAB_LAKEHOUSE=C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2 -- C:\Users\mofah\AppData\Local\egx-research-py312\Scripts\python.exe -m egxlab.mcp_server
```

Run from a checkout whose `src` the venv imports (or set `PYTHONPATH=<checkout>\src`).

## Tools

| Tool | What it does |
| --- | --- |
| `list_tables()` | tables with row counts and columns |
| `query(sql)` | one SELECT/WITH over the lakehouse tables; files, table functions, system tables, qualified names and every other statement type are refused |
| `security(ticker_or_isin)` | master row, latest 5 consensus bars (tier, flags), sources |
| `bars(isin, start, end, knowledge_ts=None)` | consensus bars as known at `knowledge_ts` (ISO, timezone-aware; default now) |
| `fundamentals(isin, knowledge_ts=None)` | point-in-time facts with document sha256, page, source label; refuses when none |
| `valuation(method, inputs)` | dcf / ddm / relative / residual_income / justified_pb on the caller's hypothetical inputs |
| `shariah(isin, knowledge_ts=None)`, `nine_checks(isin, knowledge_ts=None)` | point-in-time results with reasons |
| `pair(isin_a, isin_b, start, end)` | pair-lab summary known by the end of `end` (`start` is validated, not applied) |
| `fees(mode, params)` | fee simulator, OWNER_SUPPLIED scenario; an UNKNOWN commission is refused unless `commission_rate` is given |
| `insider_trades(isin=None, since=None)`, `sentiment(isin=None, since=None)` | rows known now |
