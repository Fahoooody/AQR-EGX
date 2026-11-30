# AER Architecture Rules

Follow these hard invariants on every edit in this repository:

- **No LLM financial math:** LLM outputs in `pipeline/hydrogen_brain.py` may contain qualitative classifications (`sentiment`, `is_material`, `takeaway`, `canonical_ticker`, `event_category`, `qualitative_notes`) ONLY. Never place prices, dividend payouts, yields, percentages, or dates in any LLM Pydantic schema, and never let LLM output overwrite `events.amount_egp` or `events.event_date`.
- **Interactions API (`gemini-4-hydrogen`):** Always set `model="gemini-4-hydrogen"`, `generation_config={"temperature": 0.0, "thinking_level": "low" | "medium"}`, `response_format={"type": "text", "mime_type": "application/json", "schema": ...}`, `store=False`, and zero grounding tools.
- **DuckDB single-writer vs. read-only UI:** Only `pipeline/sync.py` opens `data/aer.duckdb` read-write. `app/terminal.py` must use `duckdb.connect(..., read_only=True)` wrapped in `@st.cache_data(ttl=30)`.
- **SHA-256 deduplication:** Check existing `article_hash` / `pdf_sha256` rows in DuckDB before sending any item to `pipeline/hydrogen_brain.py`.
- **Lightweight HTTP discovery:** Keep `pipeline/radar.py` on `tradingview-screener` + `httpx` + `BeautifulSoup`.
