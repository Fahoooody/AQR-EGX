"""Read-only API views and controlled single-writer sync action for AER (DuckDB)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import duckdb

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api.service import ReadService
from egxlab.config import ROOT
from egxlab.market.live_feed import default_aer_db_path

CAIRO_TZ = ZoneInfo("Africa/Cairo")
DEFAULT_AER_DIR = ROOT / "aer"
DEFAULT_AER_DB = DEFAULT_AER_DIR / "data" / "aer.duckdb"
DEFAULT_AER_HOLDINGS = DEFAULT_AER_DIR / "config" / "holdings.json"

_SYNC_SUMMARY_RE = re.compile(r"quotes=(\d+)\s+news=(\d+)\s+events=(\d+)")
_ORIG_SUBPROCESS_RUN = subprocess.run


class AerQuoteRow(A.Model):
    ticker: str
    name: str
    sector: str | None = None
    close: float | None = None
    change_pct: float | None = None
    volume: int | None = None
    market_cap: float | None = None
    pe_ttm: float | None = None
    div_yield: float | None = None
    updated_at: str | None = None
    source_id: str | None = None
    session_date: str | None = None
    confidence: str | None = None
    observed_at: str | None = None
    obsidian_uri: str


class AerEventRow(A.Model):
    event_id: str
    ticker: str
    company_name: str
    event_type: str
    event_date: str | None = None
    amount_egp: str | None = None
    notes: str = ""
    obsidian_uri: str


class AerNewsRow(A.Model):
    article_hash: str
    published_at: str | None = None
    source: str
    ticker: str | None = None
    headline: str
    sentiment: str
    is_material: bool = False
    takeaway: str = ""
    url: str = ""
    obsidian_uri: str | None = None


class AerHoldingsPayload(A.Model):
    portfolio: list[str] = []
    watchlist: list[str] = []
    portfolio_source: str = "aer_config"


class AerOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    production_eligible: bool = False
    db_path: str | None = None
    updated_at: str | None = None
    vault_name: str = "AER"
    uri_scheme: str = "obsidian"
    holdings: AerHoldingsPayload = AerHoldingsPayload()
    quotes: list[AerQuoteRow] = []
    events: list[AerEventRow] = []
    news: list[AerNewsRow] = []


class AerSyncIn(A.Model):
    quotes_only: bool = False
    news_only: bool = False
    disclosures_only: bool = False


class AerSyncResult(A.Model):
    ok: bool
    message: str
    quotes: int = 0
    news: int = 0
    events: int = 0


def _canonical_ticker(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw).strip().upper()
    if ":" in s:
        s = s.split(":", 1)[1]
    for suffix in (".CA", ".EGX"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
    return s.strip()


def _clean_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _clean_int(val: Any) -> int | None:
    if val is None:
        return None
    try:
        num = int(val)
    except (TypeError, ValueError):
        return None
    return num


def _to_iso_cairo(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=timezone.utc)
        return dt.astimezone(CAIRO_TZ).isoformat()
    return str(val)


def _read_aer_env_settings(aer_dir: Path = DEFAULT_AER_DIR) -> tuple[str, str]:
    env_vals: dict[str, str] = {}
    env_file = aer_dir / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v:
                env_vals[k] = v
    vault = (os.environ.get("AER_VAULT_NAME") or env_vals.get("AER_VAULT_NAME") or "AER").strip() or "AER"
    scheme = (os.environ.get("AER_URI_SCHEME") or env_vals.get("AER_URI_SCHEME") or "obsidian").strip().lower() or "obsidian"
    return vault, scheme


def build_ticker_uri(ticker: str, *, vault: str = "AER", scheme: str = "obsidian") -> str:
    """Construct deep-link URI (Obsidian default, Logseq optional) for an EGX ticker."""
    clean_ticker = _canonical_ticker(ticker)
    if scheme == "logseq":
        return f"logseq://graph/{quote(vault)}?page={quote(f'tickers/{clean_ticker}')}"
    return f"obsidian://open?vault={quote(vault)}&file={quote(f'tickers/{clean_ticker}', safe='/')}"


def _read_fallback_holdings(holdings_path: Path) -> tuple[list[str], list[str]]:
    if not holdings_path.is_file():
        return [], []
    try:
        data = json.loads(holdings_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], []
    portfolio = [_canonical_ticker(t) for t in data.get("portfolio", []) if _canonical_ticker(t)]
    watchlist = [_canonical_ticker(t) for t in data.get("watchlist", []) if _canonical_ticker(t)]
    return portfolio, watchlist


def _resolve_holdings(svc: ReadService, holdings_path: Path | None) -> AerHoldingsPayload:
    if svc.mode != "real":
        return AerHoldingsPayload(
            portfolio=[],
            watchlist=[],
            portfolio_source="demo_isolated",
        )
    fallback_portfolio, watchlist = _read_fallback_holdings(holdings_path) if holdings_path is not None else ([], [])

    aqr_tickers: list[str] = []
    try:
        from egxlab.ledger.book import read_audited_book

        with svc.store() as s:
            vis, _ = svc._visible(s)
            latest = vis[0] if vis else None
            cards = list(latest.body.get("cards") or ()) if latest else ()
            book = latest.body.get("book") if latest else None
            audited = read_audited_book(
                s,
                account_id=svc.settings.account_id,
                origins=svc.origins,
                mode=svc.mode,
                fallback_cards=cards,
                fallback_book=book,
            )
            aqr_tickers = [
                t for t in (_canonical_ticker(k) for k in audited.get("positions", {}))
                if t
            ]
    except Exception:  # noqa: BLE001 - missing home DB must degrade cleanly to fallback config
        pass

    if aqr_tickers:
        return AerHoldingsPayload(
            portfolio=aqr_tickers,
            watchlist=watchlist,
            portfolio_source="aqr_portfolio",
        )
    return AerHoldingsPayload(
        portfolio=fallback_portfolio,
        watchlist=watchlist,
        portfolio_source="aer_config",
    )


def aer_overview(
    svc: ReadService,
    *,
    aer_db_path: Path | None = None,
    holdings_path: Path | None = None,
) -> A.Envelope[AerOverviewPayload]:
    """Read AER DuckDB tables strictly ``read_only=True`` in ``real`` mode."""
    vault, scheme = _read_aer_env_settings()
    if svc.mode != "real":
        return A.Envelope[AerOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AerOverviewPayload(
                status="UNAVAILABLE",
                db_path=None,
                vault_name=vault,
                uri_scheme=scheme,
                holdings=AerHoldingsPayload(portfolio=[], watchlist=[], portfolio_source="demo_isolated"),
            ),
        )
    from egxlab.ledger.tracker import default_portfolio_path

    eff_holdings = holdings_path or default_portfolio_path(settings=svc.settings, mode="real")
    resolved_holdings = _resolve_holdings(svc, eff_holdings)
    db_path = aer_db_path or default_aer_db_path(ROOT, mode=svc.mode, home_dir=svc.settings.home)

    if not db_path.is_file():
        return A.Envelope[AerOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AerOverviewPayload(
                status="UNAVAILABLE",
                db_path=str(db_path) if svc.mode == "real" else None,
                vault_name=vault,
                uri_scheme=scheme,
                holdings=resolved_holdings,
            ),
        )

    try:
        with duckdb.connect(str(db_path), read_only=True) as con:
            q_info = con.execute("PRAGMA table_info('quotes')").fetchall()
            q_cols = {str(r[1]).lower() for r in q_info if len(r) > 1}
            opt_cols = [c for c in ("source_id", "session_date", "confidence", "observed_at") if c in q_cols]
            select_cols = ", ".join(["ticker", "name", "sector", "close", "change_pct", "volume", "market_cap", "pe_ttm", "div_yield", "updated_at", *opt_cols])
            q_rows = con.execute(
                f"""
                SELECT {select_cols}
                FROM quotes
                ORDER BY market_cap DESC NULLS LAST, ticker ASC
                """
            ).fetchall()
            e_rows = con.execute(
                """
                SELECT event_id, ticker, company_name, event_type, event_date,
                       CAST(amount_egp AS VARCHAR) AS amount_egp_str, notes
                FROM events
                ORDER BY event_date ASC NULLS LAST, ticker ASC
                """
            ).fetchall()
            n_rows = con.execute(
                """
                SELECT article_hash, published_at, source, ticker, headline, sentiment, is_material, takeaway, url
                FROM news
                ORDER BY published_at DESC NULLS LAST, is_material DESC
                LIMIT 100
                """
            ).fetchall()
    except (duckdb.Error, OSError):
        return A.Envelope[AerOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AerOverviewPayload(
                status="UNAVAILABLE",
                db_path=str(db_path),
                vault_name=vault,
                uri_scheme=scheme,
                holdings=resolved_holdings,
            ),
        )

    quotes: list[AerQuoteRow] = []
    latest_dt: datetime | None = None
    opt_index = {col: 10 + i for i, col in enumerate(opt_cols)}
    for row in q_rows:
        tkr = _canonical_ticker(row[0])
        upd_iso = _to_iso_cairo(row[9])
        if isinstance(row[9], datetime):
            dt = row[9] if row[9].tzinfo is not None else row[9].replace(tzinfo=timezone.utc)
            if latest_dt is None or dt > latest_dt:
                latest_dt = dt
        src_val = row[opt_index["source_id"]] if "source_id" in opt_index else None
        sess_val = row[opt_index["session_date"]] if "session_date" in opt_index else None
        conf_val = row[opt_index["confidence"]] if "confidence" in opt_index else None
        obs_val = row[opt_index["observed_at"]] if "observed_at" in opt_index else None
        quotes.append(
            AerQuoteRow(
                ticker=tkr,
                name=str(row[1] or tkr),
                sector=str(row[2]) if row[2] is not None else None,
                close=_clean_float(row[3]),
                change_pct=_clean_float(row[4]),
                volume=_clean_int(row[5]),
                market_cap=_clean_float(row[6]),
                pe_ttm=_clean_float(row[7]),
                div_yield=_clean_float(row[8]),
                updated_at=upd_iso,
                source_id=str(src_val) if src_val is not None else None,
                session_date=str(sess_val)[:10] if sess_val is not None else None,
                confidence=str(conf_val) if conf_val is not None else None,
                observed_at=_to_iso_cairo(obs_val) if obs_val is not None else None,
                obsidian_uri=build_ticker_uri(tkr, vault=vault, scheme=scheme),
            )
        )

    events: list[AerEventRow] = []
    for row in e_rows:
        tkr = _canonical_ticker(row[1])
        events.append(
            AerEventRow(
                event_id=str(row[0]),
                ticker=tkr,
                company_name=str(row[2] or tkr),
                event_type=str(row[3] or "Event"),
                event_date=str(row[4])[:10] if row[4] is not None else None,
                amount_egp=str(row[5]) if row[5] is not None else None,
                notes=str(row[6] or ""),
                obsidian_uri=build_ticker_uri(tkr, vault=vault, scheme=scheme),
            )
        )

    news: list[AerNewsRow] = []
    for row in n_rows:
        tkr = _canonical_ticker(row[3]) or None
        news.append(
            AerNewsRow(
                article_hash=str(row[0]),
                published_at=_to_iso_cairo(row[1]),
                source=str(row[2] or "EGX"),
                ticker=tkr,
                headline=str(row[4] or ""),
                sentiment=str(row[5] or "Neutral"),
                is_material=bool(row[6]),
                takeaway=str(row[7] or ""),
                url=str(row[8] or ""),
                obsidian_uri=build_ticker_uri(tkr, vault=vault, scheme=scheme) if tkr else None,
            )
        )

    return A.Envelope[AerOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=AerOverviewPayload(
            status="AVAILABLE",
            db_path=str(db_path),
            updated_at=latest_dt.astimezone(CAIRO_TZ).isoformat() if latest_dt else None,
            vault_name=vault,
            uri_scheme=scheme,
            holdings=resolved_holdings,
            quotes=quotes,
            events=events,
            news=news,
        ),
    )


def _aer_python_executable(aer_dir: Path = DEFAULT_AER_DIR) -> str:
    for candidate in (
        aer_dir / ".venv" / "Scripts" / "python.exe",
        aer_dir / ".venv" / "bin" / "python",
    ):
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def run_aer_sync(
    svc: ReadService,
    payload: AerSyncIn,
    *,
    aer_db_path: Path | None = None,
) -> A.Envelope[AerSyncResult]:
    """Run unified live-feed synchronization (in-process unless subprocess.run is patched)."""
    if svc.mode != "real":
        return A.Envelope[AerSyncResult](
            meta=svc.meta("RESEARCH"),
            data=AerSyncResult(ok=False, message="Refused: market live sync is unavailable in demo mode."),
        )

    from egxlab.ledger.tracker import default_portfolio_path, maybe_migrate_legacy_portfolio
    from egxlab.market.live_feed.sync import sync_all

    eff_holdings = default_portfolio_path(settings=svc.settings, mode="real")
    maybe_migrate_legacy_portfolio(eff_holdings, mode="real", legacy_path=DEFAULT_AER_HOLDINGS)
    db_path = aer_db_path or default_aer_db_path(ROOT, mode=svc.mode, home_dir=svc.settings.home, migrate=True)

    if subprocess.run is not _ORIG_SUBPROCESS_RUN:
        aer_dir = DEFAULT_AER_DIR
        cmd = [_aer_python_executable(aer_dir), "-m", "pipeline.sync"]
        if payload.quotes_only:
            cmd.append("--quotes-only")
        elif payload.news_only:
            cmd.append("--news-only")
        elif payload.disclosures_only:
            cmd.append("--disclosures-only")
        if aer_db_path is not None:
            cmd.extend(["--db", str(aer_db_path)])

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(aer_dir),
                capture_output=True,
                text=True,
                timeout=180,
            )
        except subprocess.TimeoutExpired:
            return A.Envelope[AerSyncResult](
                meta=svc.meta("RESEARCH"),
                data=AerSyncResult(ok=False, message="Live sync timed out after 180 seconds."),
            )
        except OSError as exc:
            return A.Envelope[AerSyncResult](
                meta=svc.meta("RESEARCH"),
                data=AerSyncResult(ok=False, message=f"Failed to start live sync: {exc}"),
            )

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
            return A.Envelope[AerSyncResult](
                meta=svc.meta("RESEARCH"),
                data=AerSyncResult(ok=False, message=err[-400:]),
            )

        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
        summary = lines[-1] if lines else "Live market sync completed."
        m = _SYNC_SUMMARY_RE.search(summary)
        return A.Envelope[AerSyncResult](
            meta=svc.meta("RESEARCH"),
            data=AerSyncResult(
                ok=True,
                message=summary,
                quotes=int(m.group(1)) if m else 0,
                news=int(m.group(2)) if m else 0,
                events=int(m.group(3)) if m else 0,
            ),
        )

    try:
        stats = sync_all(
            db_path=db_path,
            quotes_only=payload.quotes_only,
            news_only=payload.news_only,
            disclosures_only=payload.disclosures_only,
        )
    except Exception as exc:  # noqa: BLE001
        return A.Envelope[AerSyncResult](
            meta=svc.meta("RESEARCH"),
            data=AerSyncResult(ok=False, message=f"Live market sync failed: {exc}"),
        )

    q_cnt = int(stats.get("quotes", 0))
    n_cnt = int(stats.get("news", 0))
    e_cnt = int(stats.get("events", 0))
    return A.Envelope[AerSyncResult](
        meta=svc.meta("RESEARCH"),
        data=AerSyncResult(
            ok=True,
            message=f"Live market sync complete: quotes={q_cnt} news={n_cnt} events={e_cnt}",
            quotes=q_cnt,
            news=n_cnt,
            events=e_cnt,
        ),
    )


__all__ = [
    "AerEventRow",
    "AerHoldingsPayload",
    "AerNewsRow",
    "AerOverviewPayload",
    "AerQuoteRow",
    "AerSyncIn",
    "AerSyncResult",
    "aer_overview",
    "build_ticker_uri",
    "run_aer_sync",
]
