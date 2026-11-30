# AER (Egyptian Equities Research) — Project Rules & Invariants

This repository implements the local-first, \$0-cost **AER** research terminal for EGX equities, corporate dividend events, and financial news.

## Strict Architectural Constraints

1. **Zero Financial Math in LLMs:** Never use `gemini-4-hydrogen` to calculate, round, convert, or pass through stock prices, dividend amounts, yields, ratios, or dates. All numerical fields and ISO-8601 Cairo dates (`Africa/Cairo`) must be extracted, converted (including the piastres-to-EGP `/ 100` guard), and quantized (`Decimal` / `DECIMAL(10,4)`) deterministically in `pipeline/refinery.py`.
2. **Hydrogen Model & Quotas:** Use the official `google-genai` SDK (`>=3.2.0` Interactions API) with `model="gemini-4-hydrogen"`, `temperature=0.0`, `store=False`, and strict Pydantic `response_format` (`mime_type="application/json"`).
   - Use `thinking_level="low"` for batched news/headline classification + 2-sentence takeaways.
   - Use `thinking_level="medium"` for native `application/pdf` EGX disclosures (handling scanned Arabic/English forms directly without local OCR dependencies).
   - Do **not** enable Google Search grounding (`tools` must remain unset).
3. **DuckDB Concurrency Safety:** Only `pipeline/sync.py` may open a read-write connection to `data/aer.duckdb`. `app/terminal.py` must connect strictly with `read_only=True` inside `@st.cache_data(ttl=30)` helpers so UI queries never hit lock contention.
4. **Idempotency (`sha256`):** Hash all incoming news items (`article_hash`) and disclosure PDFs (`pdf_sha256`) before calling `pipeline/hydrogen_brain.py`. Already-processed records are skipped at zero token cost.
5. **Lightweight Discovery First:** Use `tradingview-screener` (`exchange == "EGX"`, `set_markets("egypt")`) for bulk EGX equities and `httpx` + `BeautifulSoup` (never heavy headless browsers) for Mubasher/EGX news and disclosure link discovery.
