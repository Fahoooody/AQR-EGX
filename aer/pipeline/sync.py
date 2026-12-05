"""Single-writer orchestrator for AER DuckDB synchronization (`data/aer.duckdb`)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import logging
from pathlib import Path
import re
from typing import Any

import duckdb
import pandas as pd

from pipeline import hydrogen_brain, radar, refinery

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "aer.duckdb"
DEFAULT_PDF_DIR = ROOT / "data" / "raw_pdfs"

OFFLINE_TAKEAWAY = "Discovered locally; run sync with GEMINI_API_KEY set for Hydrogen classification."
PENDING_HYDROGEN_TAKEAWAY = (
    "Pending Gemini 4 Hydrogen classification (temporary upstream 503 high demand — click Sync live data to retry)."
)

_EGX_ISSUER_ALIASES: tuple[tuple[str, str], ...] = (
    ("COMMERCIAL INTERNATIONAL", "COMI"),
    ("CIB", "COMI"),
    ("TALAAT MOUSTAFA", "TMGH"),
    ("TMG", "TMGH"),
    ("FAWRY", "FWRY"),
    ("E-FINANCE", "EFIH"),
    ("EFINANCE", "EFIH"),
    ("ELSEWEDY", "SWDY"),
    ("EL SEWEDY", "SWDY"),
    ("ALEXANDRIA CONTAINER", "ALCN"),
    ("ORASCOM CONSTRUCTION", "ORAS"),
    ("QNB EGYPT", "QNBA"),
    ("QNB ALAHLI", "QNBA"),
    ("ABU QIR", "ABUK"),
    ("EASTERN", "EAST"),
    ("TELECOM EGYPT", "ETEL"),
    ("CANAL SHIPPING", "CSAG"),
    ("EFG", "HRHO"),
)


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    """Create the exact AER analytical tables if they do not exist."""
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS quotes (
            ticker VARCHAR PRIMARY KEY,
            name VARCHAR,
            sector VARCHAR,
            close DOUBLE,
            change_pct DOUBLE,
            volume BIGINT,
            market_cap DOUBLE,
            pe_ttm DOUBLE,
            div_yield DOUBLE,
            updated_at TIMESTAMPTZ,
            source_id VARCHAR,
            session_date DATE,
            confidence VARCHAR,
            observed_at TIMESTAMPTZ
        )
        """
    )
    for col_def in (
        "source_id VARCHAR",
        "session_date DATE",
        "confidence VARCHAR",
        "observed_at TIMESTAMPTZ",
    ):
        con.execute(f"ALTER TABLE quotes ADD COLUMN IF NOT EXISTS {col_def}")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS events (
            event_id VARCHAR PRIMARY KEY,
            ticker VARCHAR,
            company_name VARCHAR,
            event_type VARCHAR,
            event_date DATE,
            amount_egp DECIMAL(10,4),
            notes VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS news (
            article_hash VARCHAR PRIMARY KEY,
            published_at TIMESTAMPTZ,
            source VARCHAR,
            ticker VARCHAR,
            headline VARCHAR,
            sentiment VARCHAR,
            is_material BOOLEAN,
            takeaway VARCHAR,
            url VARCHAR
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS processed_pdfs (
            pdf_sha256 VARCHAR PRIMARY KEY,
            source_url VARCHAR,
            processed_at TIMESTAMPTZ
        )
        """
    )


def _known_tickers(con: duckdb.DuckDBPyConnection) -> set[str]:
    rows = con.execute("SELECT ticker FROM quotes").fetchall()
    return {str(r[0]).strip().upper() for r in rows if r and r[0]}


def _upsert_events(con: duckdb.DuckDBPyConnection, events: list[refinery.DeterministicEvent], *, notes_override: str | None = None) -> int:
    written = 0
    for ev in events:
        note = notes_override if notes_override else ev.notes
        con.execute(
            """
            INSERT OR REPLACE INTO events
            (event_id, ticker, company_name, event_type, event_date, amount_egp, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [ev.event_id, ev.ticker, ev.company_name, ev.event_type, ev.event_date, ev.amount_egp, note],
        )
        written += 1
    return written


def sync_quotes(con: duckdb.DuckDBPyConnection, *, raw_df: pd.DataFrame | None = None) -> int:
    df = radar.fetch_egx_quotes() if raw_df is None else raw_df
    refined = refinery.refine_quotes(df)
    if refined.empty:
        return 0
    con.register("tmp_quotes", refined)
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO quotes
            (ticker, name, sector, close, change_pct, volume, market_cap, pe_ttm, div_yield, updated_at, source_id, session_date, confidence, observed_at)
            SELECT ticker, name, sector, close, change_pct, volume, market_cap, pe_ttm, div_yield, updated_at, source_id, session_date, confidence, observed_at
            FROM tmp_quotes
            """
        )
    finally:
        con.unregister("tmp_quotes")
    return len(refined)


def sync_tv_dividend_events(con: duckdb.DuckDBPyConnection, *, raw_df: pd.DataFrame | None = None) -> int:
    df = radar.fetch_egx_quotes() if raw_df is None else raw_df
    events = refinery.extract_tv_dividend_events(df)
    return _upsert_events(con, events)


def _infer_fallback_ticker(
    headline: str,
    body_text: str,
    known: set[str],
    quote_names: list[tuple[str, str]],
) -> str | None:
    """Deterministic keyword fallback linking headlines to known EGX tickers when LLM is pending."""
    text_up = f"{headline} {body_text[:400]}".upper()
    for alias, sym in _EGX_ISSUER_ALIASES:
        if sym in known or not known:
            if re.search(rf"\b{re.escape(alias)}\b", text_up):
                return sym
    for ticker, name in quote_names:
        if len(ticker) >= 3 and re.search(rf"\b{re.escape(ticker)}\b", text_up):
            return ticker
        clean_name = re.sub(r"[^A-Z0-9\s]", " ", name.upper()).strip()
        if len(clean_name) >= 8 and clean_name in text_up:
            return ticker
    return None


def sync_news(
    con: duckdb.DuckDBPyConnection,
    *,
    raw_items: list[radar.RawNewsItem] | None = None,
    llm_client: Any | None = None,
) -> int:
    discovered = radar.discover_news() if raw_items is None else raw_items
    if not discovered:
        return 0

    existing_map = {
        r[0]: r[1]
        for r in con.execute("SELECT article_hash, takeaway FROM news").fetchall()
    }
    known = _known_tickers(con)
    quote_names = [
        (str(r[0]).strip().upper(), str(r[1] or "").strip())
        for r in con.execute("SELECT ticker, name FROM quotes").fetchall()
        if r and r[0]
    ]

    unseen_rows: list[tuple[str, radar.RawNewsItem]] = []
    batch_inputs: list[hydrogen_brain.NewsPromptInput] = []
    for item in discovered:
        ahash = refinery.compute_article_hash(item.source, item.url, item.headline)
        prev_takeaway = existing_map.get(ahash)
        already_classified = prev_takeaway is not None and prev_takeaway not in {
            OFFLINE_TAKEAWAY,
            PENDING_HYDROGEN_TAKEAWAY,
        }
        if already_classified or any(h == ahash for h, _ in unseen_rows):
            continue
        unseen_rows.append((ahash, item))
        batch_inputs.append(
            hydrogen_brain.NewsPromptInput(
                article_hash=ahash,
                source=item.source,
                headline=item.headline,
                body_text=item.body_text or item.headline,
            )
        )

    if not unseen_rows:
        return 0

    classified = hydrogen_brain.classify_news_batch(batch_inputs, known, client=llm_client)
    has_key = llm_client is not None or hydrogen_brain.is_configured()
    now_cairo = datetime.now(timezone.utc).astimezone(refinery.CAIRO_TZ)
    written = 0

    for ahash, item in unseen_rows:
        cls = classified.get(ahash)
        if ahash in existing_map and cls is None:
            continue

        published_ts = refinery.normalize_cairo_timestamp(item.published_at_raw) or now_cairo
        hint_ticker = refinery.canonicalize_ticker(item.ticker_hint) or None
        if hint_ticker and known and hint_ticker not in known:
            hint_ticker = None
        if cls and cls.canonical_ticker:
            ticker = cls.canonical_ticker
        elif hint_ticker:
            ticker = hint_ticker
        else:
            ticker = _infer_fallback_ticker(item.headline, item.body_text, known, quote_names)

        sentiment = cls.sentiment if cls else "Neutral"
        is_material = bool(cls.is_material) if cls else False
        takeaway = (
            cls.takeaway
            if cls
            else (PENDING_HYDROGEN_TAKEAWAY if has_key else OFFLINE_TAKEAWAY)
        )
        con.execute(
            """
            INSERT OR REPLACE INTO news
            (article_hash, published_at, source, ticker, headline, sentiment, is_material, takeaway, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [ahash, published_ts, item.source, ticker, item.headline, sentiment, is_material, takeaway, item.url],
        )
        written += 1
    return written


def sync_disclosures(
    con: duckdb.DuckDBPyConnection,
    *,
    pdf_dir: Path = DEFAULT_PDF_DIR,
    disclosures: list[tuple[radar.RawDisclosureLink, bytes]] | None = None,
    llm_client: Any | None = None,
) -> int:
    pdf_dir.mkdir(parents=True, exist_ok=True)
    seen_pdfs = {r[0] for r in con.execute("SELECT pdf_sha256 FROM processed_pdfs").fetchall()}
    known = _known_tickers(con)
    events_written = 0

    loaded: list[tuple[radar.RawDisclosureLink, bytes]] = []
    if disclosures is not None:
        loaded = disclosures
    else:
        # 1. Deterministic cash dividend events directly from official EGX public BFF notices
        egx_discs = radar.discover_egx_disclosures(limit=50, days=21)
        egx_events = refinery.extract_egx_disclosure_dividend_events(
            egx_discs,
            known_tickers=known or None,
        )
        events_written += _upsert_events(con, egx_events)

        # 2. Downloadable disclosure PDFs + local PDFs in data/raw_pdfs/
        for disc in egx_discs:
            if disc.ticker_hint is None or "securitization" in disc.heading.lower():
                continue
            for pdf_url in disc.pdf_urls[:1]:
                raw = radar.download_pdf_bytes(pdf_url)
                if raw:
                    loaded.append(
                        (
                            radar.RawDisclosureLink(
                                source="EGX Disclosure",
                                title=disc.heading or pdf_url.rsplit("/", 1)[-1],
                                url=pdf_url,
                                ticker_hint=disc.ticker_hint,
                                published_at_raw=disc.published_at_raw,
                            ),
                            raw,
                        )
                    )
                if len(loaded) >= 15:
                    break
            if len(loaded) >= 15:
                break

        for local_link, local_bytes in radar.discover_local_pdfs(pdf_dir):
            local_sha = refinery.compute_bytes_sha256(local_bytes)
            if local_sha not in seen_pdfs:
                loaded.append((local_link, local_bytes))

    for link, raw_bytes in loaded:
        sha = refinery.compute_bytes_sha256(raw_bytes)
        archive_path = pdf_dir / f"{sha}.pdf"
        if not archive_path.exists():
            archive_path.write_bytes(raw_bytes)
        if sha in seen_pdfs:
            continue

        # Qualitative-only summary (never supplies dates or EGP payout numbers)
        summary = hydrogen_brain.summarize_disclosure_pdf(raw_bytes, known, client=llm_client)
        fallback_ticker = (
            (summary.canonical_ticker if summary else None)
            or refinery.canonicalize_ticker(link.ticker_hint)
            or None
        )
        fallback_company = (summary.company_name if summary else None) or link.title

        parsed_events = refinery.extract_pdf_dividend_events(
            raw_bytes,
            pdf_sha256=sha,
            fallback_ticker=fallback_ticker,
            fallback_company=fallback_company,
        )
        qual_note = summary.qualitative_notes if summary and summary.qualitative_notes else None
        events_written += _upsert_events(con, parsed_events, notes_override=qual_note)

        con.execute(
            "INSERT OR REPLACE INTO processed_pdfs (pdf_sha256, source_url, processed_at) VALUES (?, ?, ?)",
            [sha, link.url, datetime.now(timezone.utc).astimezone(refinery.CAIRO_TZ)],
        )
        seen_pdfs.add(sha)

    return events_written


def sync_all(
    *,
    db_path: Path = DEFAULT_DB_PATH,
    pdf_dir: Path = DEFAULT_PDF_DIR,
    quotes_only: bool = False,
    news_only: bool = False,
    disclosures_only: bool = False,
) -> dict[str, int]:
    """Single-writer entrypoint populating data/aer.duckdb safely."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"quotes": 0, "news": 0, "events": 0}
    with duckdb.connect(str(db_path), read_only=False) as con:
        init_schema(con)
        if quotes_only:
            counts["quotes"] = sync_quotes(con)
            return counts
        if news_only:
            counts["news"] = sync_news(con)
            return counts
        if disclosures_only:
            tv_ev = sync_tv_dividend_events(con)
            disc_ev = sync_disclosures(con, pdf_dir=pdf_dir)
            counts["events"] = tv_ev + disc_ev
            return counts

        raw_df = radar.fetch_egx_quotes()
        counts["quotes"] = sync_quotes(con, raw_df=raw_df)
        counts["news"] = sync_news(con)
        tv_ev = sync_tv_dividend_events(con, raw_df=raw_df)
        disc_ev = sync_disclosures(con, pdf_dir=pdf_dir)
        counts["events"] = tv_ev + disc_ev
    return counts


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="AER single-writer DuckDB sync pipeline.")
    parser.add_argument("--quotes-only", action="store_true", help="Sync only live EGX quotes into DuckDB.")
    parser.add_argument("--news-only", action="store_true", help="Sync only EGX news into DuckDB.")
    parser.add_argument("--disclosures-only", action="store_true", help="Sync only EGX dividend events & disclosure PDFs into DuckDB.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Optional DuckDB path override.")
    args = parser.parse_args(argv)

    counts = sync_all(
        db_path=args.db,
        quotes_only=args.quotes_only,
        news_only=args.news_only,
        disclosures_only=args.disclosures_only,
    )
    print(f"AER sync complete -> db={args.db} quotes={counts['quotes']} news={counts['news']} events={counts['events']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
