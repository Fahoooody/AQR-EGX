"""Unified DuckDB synchronization orchestrator with lock-free network/LLM phases.

Keeps DuckDB write transactions strictly brief while running external HTTP & Gemini calls
outside locks, and deduplicates corporate events on canonical ``(ticker, event_type, event_date)``
preferring official EGX disclosures over TradingView estimates.
"""
from __future__ import annotations

import argparse
import faulthandler
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timezone
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Iterator

import duckdb
import pandas as pd

from egxlab.config import ROOT
from egxlab.market.live_feed import default_aer_db_path, llm as hydrogen_brain, radar, refinery

log = logging.getLogger(__name__)

DEFAULT_DB_PATH = default_aer_db_path(ROOT)
DEFAULT_PDF_DIR = ROOT / "aer" / "data" / "disclosures"

OFFLINE_TAKEAWAY = "Offline ingest (configure GEMINI_API_KEY for Hydrogen qualitative analysis)."
PENDING_HYDROGEN_TAKEAWAY = "Pending Hydrogen analysis."
# every placeholder that means "no analysis yet", including the wording older versions stored
_UNREAD_PREFIXES = ("Pending Hydrogen analysis", "Pending Gemini 4 Hydrogen classification", "Offline ingest (")
_UNREAD_SQL = "(news.takeaway IS NULL OR " + " OR ".join(f"starts_with(news.takeaway, '{p}')" for p in _UNREAD_PREFIXES) + ")"
MAX_NEWS_RETRIES_PER_RUN = 60

_SYNC_PROCESS_LOCK = threading.RLock()


MAX_PDFS_PER_RUN = 15


@contextmanager
def _aer_write_lock(db_path: Path, timeout_s: float = 30.0) -> Iterator[None]:
    """Serialize multi-thread / multi-process RW commits cleanly around ``db_path``."""
    lock_path = db_path.with_suffix(".duckdb.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with _SYNC_PROCESS_LOCK:
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, f"{os.getpid()}".encode("ascii"))
                finally:
                    os.close(fd)
                break
            except FileExistsError:
                try:
                    if time.time() - lock_path.stat().st_mtime > 120.0:
                        lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Timed out waiting for AER DB lock {lock_path}")
                time.sleep(0.05)
        try:
            yield
        finally:
            try:
                lock_path.unlink(missing_ok=True)
            except OSError:
                pass


def init_schema(con: duckdb.DuckDBPyConnection) -> None:
    """Create the exact analytical feed tables if they do not exist."""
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
    rows = con.execute("SELECT DISTINCT ticker FROM quotes WHERE ticker IS NOT NULL").fetchall()
    return {str(r[0]).strip().upper() for r in rows if r and r[0]}


def _is_official_event(notes: str) -> bool:
    low = (notes or "").lower()
    return "official egx" in low or "pdf extraction" in low


_VENDOR_AMOUNT_NOTE = "(amount from TradingView; the notice states no clear EGP amount)"


def _upsert_events(
    con: duckdb.DuckDBPyConnection,
    events: list[refinery.DeterministicEvent],
    *,
    notes_override: str | None = None,
) -> int:
    if not events:
        return 0

    # Deduplicate batch on canonical (ticker, event_type, event_date); official EGX outranks TV.
    deduped: dict[tuple[str, str, str], refinery.DeterministicEvent] = {}
    for ev in events:
        key = refinery.canonical_event_dedup_key(ev)
        prev = deduped.get(key)
        if prev is None or (_is_official_event(ev.notes) and not _is_official_event(prev.notes)):
            deduped[key] = ev

    existing_rows = con.execute(
        "SELECT event_id, ticker, event_type, event_date, notes, amount_egp FROM events WHERE ticker IS NOT NULL AND event_type IS NOT NULL"
    ).fetchall()
    existing_by_key: dict[tuple[str, str, str], list[tuple[str, bool, Any, bool]]] = {}
    for eid, tkr, etype, edate, enotes, eamount in existing_rows:
        dt_s = edate.isoformat() if isinstance(edate, date) else str(edate or "")[:10]
        k = (str(tkr).upper().strip(), str(etype).upper().strip(), dt_s)
        existing_by_key.setdefault(k, []).append(
            (str(eid), _is_official_event(str(enotes or "")), eamount, _VENDOR_AMOUNT_NOTE in str(enotes or "")))

    written = 0
    for key, ev in deduped.items():
        official_in = _is_official_event(ev.notes)
        existing_matches = existing_by_key.get(key, [])
        if not official_in and any(is_off and eid != ev.event_id for eid, is_off, _, _ in existing_matches):
            if ev.amount_egp is not None:           # a borrowed vendor amount follows the vendor's later revision
                for eid in (e for e, _, _, kept in existing_matches if kept):
                    con.execute("UPDATE events SET amount_egp = ? WHERE event_id = ?", [ev.amount_egp, eid])
            continue
        if official_in:
            # the notice and its PDF describe one payment: keep one row, and never swap a known amount for a blank.
            # "MARKET" rows have no known company, so two of them are not the same payment.
            twins = [(e, off, amt) for e, off, amt, _ in existing_matches if e != ev.event_id and not (off and key[0] == "MARKET")]
            if ev.amount_egp is None:
                if any(off and amt is not None for _, off, amt in twins) or any(e == ev.event_id and kept for e, _, _, kept in existing_matches):
                    continue
                vendor = next((amt for _, _, amt in twins if amt is not None), None)
                if vendor is not None:
                    ev = replace(ev, amount_egp=vendor, notes=f"{ev.notes} {_VENDOR_AMOUNT_NOTE}")
            for old_eid, _, _ in twins:
                con.execute("DELETE FROM events WHERE event_id = ?", [old_eid])

        notes_val = f"{ev.notes} {notes_override}".strip() if notes_override else ev.notes
        con.execute(
            """
            INSERT OR REPLACE INTO events
            (event_id, ticker, company_name, event_type, event_date, amount_egp, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ev.event_id,
                ev.ticker,
                ev.company_name,
                ev.event_type,
                ev.event_date,
                ev.amount_egp,
                notes_val,
            ],
        )
        written += 1
    return written


def sync_quotes(con: duckdb.DuckDBPyConnection, *, raw_df: pd.DataFrame | None = None) -> int:
    """Refresh TradingView EGX quotes + observe structured EGX calendar metadata."""
    raw = raw_df if raw_df is not None else radar.fetch_egx_quotes()
    df = refinery.refine_quotes(raw)
    if df.empty:
        return 0
    con.register("_tmp_quotes", df)
    try:
        con.execute(
            """
            INSERT OR REPLACE INTO quotes
            (ticker, name, sector, close, change_pct, volume, market_cap, pe_ttm, div_yield,
             updated_at, source_id, session_date, confidence, observed_at)
            SELECT ticker, name, sector, close, change_pct, volume, market_cap, pe_ttm, div_yield,
                   updated_at, source_id, session_date, confidence, observed_at
            FROM _tmp_quotes
            """
        )
    finally:
        con.unregister("_tmp_quotes")
    return len(df)


def _drop_moved_tv_events(
    con: duckdb.DuckDBPyConnection, raw_df: pd.DataFrame, current: list[refinery.DeterministicEvent]
) -> None:
    """Remove a future vendor date the vendor no longer shows for a stock it still lists (the date was moved)."""
    listed = sorted({refinery.canonicalize_ticker(str(t)) for t in raw_df["ticker"].tolist() if t}) if "ticker" in raw_df else []
    if listed and current:                          # no dates at all is a broken answer, not proof that every date moved
        con.execute(
            "DELETE FROM events WHERE notes LIKE 'Deterministic TradingView%' AND event_date >= ? "
            "AND list_contains(?, ticker) AND NOT list_contains(?, event_id)",
            [datetime.now(refinery.CAIRO_TZ).date(), listed, [e.event_id for e in current] or [""]],
        )


def sync_tv_dividend_events(con: duckdb.DuckDBPyConnection, *, raw_df: pd.DataFrame | None = None) -> int:
    raw = raw_df if raw_df is not None else radar.fetch_egx_quotes()
    events = refinery.extract_tv_dividend_events(raw)
    _drop_moved_tv_events(con, raw, events)
    return _upsert_events(con, events)


def _infer_fallback_ticker(
    headline: str,
    body_text: str,
    known: set[str],
    quote_names: list[tuple[str, str]],
) -> str:
    upper_blob = f"{headline} {body_text}".upper()
    for token in refinery._TICKER_RE.findall(upper_blob):
        if token in known:
            return token
    low_blob = f"{headline} {body_text}".lower()
    first = [(tkr, next((w for w in name.lower().replace(".", " ").split() if len(w) >= 4), "")) for tkr, name in quote_names]
    for tkr, word in first:
        if word and word in low_blob and sum(w == word for _, w in first) == 1:     # "Egyptian" starts many names
            return tkr
    return "MARKET"


def _connect(db_path: Path, *, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open the feed database, waiting a few seconds while the app or another job briefly holds it."""
    for attempt in range(6):
        try:
            return duckdb.connect(str(db_path), read_only=read_only)
        except duckdb.IOException:
            if attempt == 5:
                raise
            time.sleep(1.0)
    raise AssertionError("unreachable")


def _fetch_ro_snapshot(db_path: Path) -> tuple[set[str], list[tuple[str, str]], dict[str, str], set[str]]:
    """What is already stored. A database that exists but cannot be read stops the sync: treating it as empty would
    re-classify and overwrite every stored article."""
    if not db_path.exists():
        return set(), [], {}, set()

    def rows(sql: str) -> list[tuple[Any, ...]]:
        try:
            return ro.execute(sql).fetchall()
        except duckdb.CatalogException:             # a new database without this table yet
            return []

    with _connect(db_path, read_only=True) as ro:
        quotes = rows("SELECT ticker, name FROM quotes WHERE ticker IS NOT NULL")
        qnames = [(str(t).strip().upper(), str(n or "").strip()) for t, n in quotes if t]
        news_map = dict(rows("SELECT article_hash, takeaway FROM news"))
        seen_pdfs = {r[0] for r in rows("SELECT pdf_sha256 FROM processed_pdfs")}
        return {t for t, _ in qnames}, qnames, news_map, seen_pdfs


def _unread_news(db_path: Path) -> list[radar.RawNewsItem]:
    """Stored articles nobody has analysed yet, newest first, so a night without the model is made up for later."""
    if not db_path.exists():
        return []
    with _connect(db_path, read_only=True) as ro:
        try:
            rows = ro.execute(f"SELECT source, headline, url, published_at, ticker FROM news WHERE {_UNREAD_SQL} "
                              "ORDER BY published_at DESC LIMIT ?", [MAX_NEWS_RETRIES_PER_RUN]).fetchall()
        except duckdb.CatalogException:
            return []
    return [radar.RawNewsItem(source=s, headline=h, url=u, body_text=h, published_at_raw=p.isoformat() if p else "",
                              ticker_hint=t if s == "EGX Disclosure" and t != "MARKET" else None) for s, h, u, p, t in rows]


def _upsert_news(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]) -> None:
    """Store articles; one that already carries an analysis is never replaced."""
    for r in rows:
        con.execute(
            """
            INSERT INTO news
            (article_hash, published_at, source, ticker, headline, sentiment, is_material, takeaway, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (article_hash) DO UPDATE SET
                published_at = excluded.published_at, source = excluded.source,
                ticker = CASE WHEN excluded.ticker = 'MARKET' THEN COALESCE(news.ticker, 'MARKET') ELSE excluded.ticker END,
                headline = excluded.headline, sentiment = excluded.sentiment, is_material = excluded.is_material,
                takeaway = excluded.takeaway, url = excluded.url
            WHERE """ + _UNREAD_SQL,
            [r["article_hash"], r["published_at"], r["source"], r["ticker"], r["headline"],
             r["sentiment"], r["is_material"], r["takeaway"], r["url"]],
        )


def _prepare_news_stage(
    discovered: list[radar.RawNewsItem],
    known: set[str],
    qnames: list[tuple[str, str]],
    existing_map: dict[str, str],
    *,
    llm_client: Any | None = None,
) -> list[dict[str, Any]]:
    if not discovered:
        return []
    unseen_rows: list[tuple[str, radar.RawNewsItem]] = []
    batch_inputs: list[hydrogen_brain.NewsPromptInput] = []
    for item in discovered:
        ahash = refinery.compute_article_hash(item.source, item.url, item.headline)
        prev_takeaway = existing_map.get(ahash)
        already_classified = prev_takeaway is not None and not prev_takeaway.startswith(_UNREAD_PREFIXES)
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
        return []

    classified = hydrogen_brain.classify_news_batch(batch_inputs, known, client=llm_client)
    has_key = llm_client is not None or hydrogen_brain.is_configured()
    now_cairo = datetime.now(timezone.utc).astimezone(refinery.CAIRO_TZ)
    rows_out: list[dict[str, Any]] = []
    for ahash, item in unseen_rows:
        cls = classified.get(ahash)
        if ahash in existing_map and cls is None:
            continue
        published_ts = refinery.normalize_cairo_timestamp(item.published_at_raw) or now_cairo
        hint_ticker = refinery.canonicalize_ticker(item.ticker_hint) or None
        if hint_ticker and known and hint_ticker not in known:
            hint_ticker = None
        if hint_ticker:                             # the exchange's own code outranks the model's guess
            ticker = hint_ticker
        elif cls and cls.canonical_ticker:
            ticker = cls.canonical_ticker
        else:
            ticker = _infer_fallback_ticker(item.headline, item.body_text, known, qnames)

        sentiment = cls.sentiment if cls else "Neutral"
        is_material = bool(cls.is_material) if cls else False
        takeaway = (
            cls.takeaway
            if cls
            else (PENDING_HYDROGEN_TAKEAWAY if has_key else OFFLINE_TAKEAWAY)
        )
        rows_out.append({
            "article_hash": ahash,
            "published_at": published_ts,
            "source": item.source,
            "ticker": ticker,
            "headline": item.headline,
            "sentiment": sentiment,
            "is_material": is_material,
            "takeaway": takeaway,
            "url": item.url,
        })
    return rows_out


def sync_news(
    con: duckdb.DuckDBPyConnection,
    *,
    raw_items: list[radar.RawNewsItem] | None = None,
    llm_client: Any | None = None,
) -> int:
    discovered = radar.discover_news() if raw_items is None else raw_items
    existing_map = {r[0]: r[1] for r in con.execute("SELECT article_hash, takeaway FROM news").fetchall()}
    known = _known_tickers(con)
    qnames = [
        (str(r[0]).strip().upper(), str(r[1] or "").strip())
        for r in con.execute("SELECT ticker, name FROM quotes").fetchall()
        if r and r[0]
    ]
    rows_out = _prepare_news_stage(discovered, known, qnames, existing_map, llm_client=llm_client)
    _upsert_news(con, rows_out)
    return len(rows_out)


def _prepare_disclosures_stage(
    loaded: list[tuple[radar.RawDisclosureLink, bytes]],
    known: set[str],
    seen_pdfs: set[str],
    *,
    pdf_dir: Path,
    llm_client: Any | None = None,
) -> tuple[list[tuple[str, str, datetime]], list[tuple[list[refinery.DeterministicEvent], str | None]]]:
    pdf_dir.mkdir(parents=True, exist_ok=True)
    processed: list[tuple[str, str, datetime]] = []
    parsed_batches: list[tuple[list[refinery.DeterministicEvent], str | None]] = []
    local_seen = set(seen_pdfs)
    tried = 0
    for link, raw_bytes in loaded:
        sha = refinery.compute_bytes_sha256(raw_bytes)
        archive_path = pdf_dir / f"{sha}.pdf"
        if not archive_path.exists():
            archive_path.write_bytes(raw_bytes)
        if sha in local_seen:
            continue
        if tried >= MAX_PDFS_PER_RUN:                   # each one may cost a model call; the rest waits for the next run
            log.warning("More than %d new PDFs; the others wait for the next run.", MAX_PDFS_PER_RUN)
            break
        tried += 1
        local_seen.add(sha)

        try:
            has_text = bool(refinery._extract_pdf_text_chunks(raw_bytes).strip())
            summary = hydrogen_brain.summarize_disclosure_pdf(raw_bytes, known, client=llm_client)
        except Exception as exc:  # noqa: BLE001
            log.warning("Disclosure PDF %s could not be opened: %s", sha[:12], exc)
            has_text, summary = False, None         # a damaged file is not worth a model call
        fallback_ticker = (
            refinery.canonicalize_ticker(link.ticker_hint)      # the exchange's own code outranks the model's guess
            or (summary.canonical_ticker if summary else None)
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
        if parsed_events:
            parsed_batches.append((parsed_events, qual_note))
        if not (has_text or summary or parsed_events):      # nobody has read it yet: leave it for a later run
            log.warning("Disclosure PDF %s was not read; it will be tried again.", sha[:12])
            continue
        processed.append((sha, link.url, datetime.now(timezone.utc).astimezone(refinery.CAIRO_TZ)))
    return processed, parsed_batches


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
        egx_discs = radar.discover_egx_disclosures(limit=50, days=21)
        egx_events = refinery.extract_egx_disclosure_dividend_events(egx_discs, known_tickers=known or None)
        events_written += _upsert_events(con, egx_events)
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
            if refinery.compute_bytes_sha256(local_bytes) not in seen_pdfs:
                loaded.append((local_link, local_bytes))

    processed, parsed_batches = _prepare_disclosures_stage(loaded, known, seen_pdfs, pdf_dir=pdf_dir, llm_client=llm_client)
    for ev_list, qual_note in parsed_batches:
        events_written += _upsert_events(con, ev_list, notes_override=qual_note)
    for sha, src_url, proc_at in processed:
        con.execute(
            "INSERT OR REPLACE INTO processed_pdfs (pdf_sha256, source_url, processed_at) VALUES (?, ?, ?)",
            [sha, src_url, proc_at],
        )
    return events_written


def sync_all(
    *,
    db_path: Path = DEFAULT_DB_PATH,
    pdf_dir: Path = DEFAULT_PDF_DIR,
    quotes_only: bool = False,
    news_only: bool = False,
    disclosures_only: bool = False,
) -> dict[str, Any]:
    """Run lock-free acquisition/LLM first, then commit atomically in a single RW transaction."""
    resolved_db = Path(db_path)
    resolved_db.parent.mkdir(parents=True, exist_ok=True)
    run_all = not (quotes_only or news_only or disclosures_only)

    # Phase 1: Brief RO read for known tickers & hashes
    known, qnames, existing_news_map, seen_pdfs = _fetch_ro_snapshot(resolved_db)

    # Phase 2: All network & Gemini LLM work outside DuckDB locks
    raw_df = pd.DataFrame()
    tv_events: list[refinery.DeterministicEvent] = []
    egx_events: list[refinery.DeterministicEvent] = []
    news_rows: list[dict[str, Any]] = []
    processed_pdfs: list[tuple[str, str, datetime]] = []
    pdf_event_batches: list[tuple[list[refinery.DeterministicEvent], str | None]] = []
    pdf_counts = {"pdfs_tried": 0, "pdfs_downloaded": 0}

    if run_all or quotes_only:
        raw_df = radar.fetch_egx_quotes()
        if not raw_df.empty and "ticker" in raw_df.columns:
            known |= {refinery.canonicalize_ticker(t) for t in raw_df["ticker"].tolist() if t}
        tv_events = refinery.extract_tv_dividend_events(raw_df)

    if run_all or news_only:
        news_rows = _prepare_news_stage(radar.discover_news() + _unread_news(resolved_db), known, qnames, existing_news_map)

    if run_all or disclosures_only:
        egx_discs = radar.discover_egx_disclosures(limit=50, days=21)
        egx_events = refinery.extract_egx_disclosure_dividend_events(egx_discs, known_tickers=known or None)
        loaded: list[tuple[radar.RawDisclosureLink, bytes]] = []
        for disc in egx_discs:
            if disc.ticker_hint is None or "securitization" in disc.heading.lower():
                continue
            for pdf_url in disc.pdf_urls[:1]:
                raw = radar.download_pdf_bytes(pdf_url)
                pdf_counts["pdfs_tried"] += 1
                pdf_counts["pdfs_downloaded"] += bool(raw)
                if raw:
                    loaded.append((
                        radar.RawDisclosureLink(
                            source="EGX Disclosure",
                            title=disc.heading or pdf_url.rsplit("/", 1)[-1],
                            url=pdf_url,
                            ticker_hint=disc.ticker_hint,
                            published_at_raw=disc.published_at_raw,
                        ),
                        raw,
                    ))
                if len(loaded) >= 15:
                    break
            if len(loaded) >= 15:
                break
        for local_link, local_bytes in radar.discover_local_pdfs(pdf_dir):
            if refinery.compute_bytes_sha256(local_bytes) not in seen_pdfs:
                loaded.append((local_link, local_bytes))
        processed_pdfs, pdf_event_batches = _prepare_disclosures_stage(loaded, known, seen_pdfs, pdf_dir=pdf_dir)

    failed = list(radar.unreachable_sources()) if not quotes_only else []
    if (run_all or quotes_only) and raw_df.empty:
        failed.insert(0, "TradingView quotes")

    # Phase 3: Atomic RW batch upsert
    counts: dict[str, Any] = {"quotes": 0, "events": 0, "news": 0, "failed_sources": failed, **pdf_counts}
    with _aer_write_lock(resolved_db):
        with _connect(resolved_db) as con:
            init_schema(con)
            con.execute("BEGIN TRANSACTION")
            try:
                if run_all or quotes_only:
                    counts["quotes"] = sync_quotes(con, raw_df=raw_df)
                    _drop_moved_tv_events(con, raw_df, tv_events)
                    counts["events"] += _upsert_events(con, tv_events)
                if run_all or news_only:
                    _upsert_news(con, news_rows)
                    counts["news"] = len(news_rows)
                if run_all or disclosures_only:
                    counts["events"] += _upsert_events(con, egx_events)
                    for ev_list, qual_note in pdf_event_batches:
                        counts["events"] += _upsert_events(con, ev_list, notes_override=qual_note)
                    for sha, src_url, proc_at in processed_pdfs:
                        con.execute(
                            "INSERT OR REPLACE INTO processed_pdfs (pdf_sha256, source_url, processed_at) VALUES (?, ?, ?)",
                            [sha, src_url, proc_at],
                        )
                con.execute("COMMIT")
                counts["news_without_analysis"] = con.execute(f"SELECT count(*) FROM news WHERE {_UNREAD_SQL}").fetchone()[0]
            except Exception:
                con.execute("ROLLBACK")
                raise

    log.info("Unified live_feed sync complete: %s", counts)
    return counts


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    ap = argparse.ArgumentParser(description="Synchronize live EGX market feed into DuckDB.")
    ap.add_argument("--db", type=Path)
    ap.add_argument("--home", type=Path, help="the app's home folder: write the feed database the app itself reads")
    ap.add_argument("--pdf-dir", type=Path, default=DEFAULT_PDF_DIR)
    ap.add_argument("--quotes-only", action="store_true")
    ap.add_argument("--news-only", action="store_true")
    ap.add_argument("--disclosures-only", action="store_true")
    args = ap.parse_args(argv)
    db_path = args.db or (
        default_aer_db_path(mode="real", home_dir=args.home, migrate=True) if args.home else DEFAULT_DB_PATH
    )
    stats = sync_all(
        db_path=db_path,
        pdf_dir=args.pdf_dir,
        quotes_only=args.quotes_only,
        news_only=args.news_only,
        disclosures_only=args.disclosures_only,
    )
    if stats["failed_sources"]:
        print(f"Live feed sync INCOMPLETE, no answer from {', '.join(stats['failed_sources'])}: {stats}")
        return 1
    print(f"Live feed sync complete: {stats}")
    return 0


__all__ = [
    "DEFAULT_DB_PATH",
    "DEFAULT_PDF_DIR",
    "OFFLINE_TAKEAWAY",
    "PENDING_HYDROGEN_TAKEAWAY",
    "init_schema",
    "_known_tickers",
    "_upsert_events",
    "sync_quotes",
    "sync_tv_dividend_events",
    "_infer_fallback_ticker",
    "sync_news",
    "sync_disclosures",
    "sync_all",
    "main",
]

if __name__ == "__main__":
    faulthandler.dump_traceback_later(3600, exit=True)      # a hanging source must not block the nightly price refresh
    raise SystemExit(main())
