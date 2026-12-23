"""Read-only lakehouse routes for the terminal grids (T-149 B18): status, Arrow tables and file exports.

An allow-list of views and fixed server-side filters only; the browser never sends SQL. The lakehouse is opened read only
and nothing is written or fetched. Every answer is RESEARCH_ONLY and names the snapshot it came from. Configure with env
``EGXLAB_LAKEHOUSE`` (default: the owner's lakehouse_v2 output).
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import threading
from collections import OrderedDict
from collections.abc import Sequence
from contextlib import closing
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR
import time
from hashlib import sha256
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.ipc as paipc
import pyarrow.parquet as pq
import polars as pl
from skfolio import RiskMeasure
from skfolio.optimization import HierarchicalRiskParity

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api.service import NotFound, ReadService
from egxlab.config import ROOT
from egxlab.lakehouse import Lakehouse, SCHEMAS, SCHEMA_VERSION
from egxlab.lakehouse.sources.bars_tv import last_egx_session, sessions_behind
from egxlab.lakehouse.daily_background import background_note
from egxlab.research.alpha_replay import resolve_fee_fn, rolling_since_break, run_causal_alpha_replay, share_break_flag
from egxlab.lakehouse.pit import NoFundamentals
from egxlab.research.shariah import screen_lake

DEFAULT_HOME = "C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2"
LABEL = "RESEARCH_ONLY"
MAX_LIMIT = 500_000
MAX_ISINS = 50
# stored tables the grids may read, each with the column the from/to filters apply to
RAW = {"securities": "available_at", "fundamentals": "fiscal_period_end", "insider_trades": "session_date",
       "text_sentiment": "published_at", "index_levels": "trade_date", "macro_series": "period_date"}
# views over the latest completed research snapshot (materialised by the snapshot build, never computed per request)
RESEARCH = {"research_consensus": "trade_date", "research_returns": "trade_date"}
VIEWS = {**RAW, **RESEARCH}
ISIN = re.compile(r"^[A-Z0-9]{6,16}$")
FORMATS = {"csv": "text/csv", "parquet": "application/vnd.apache.parquet"}
ARROW = "application/vnd.apache.arrow.stream"


class Unavailable(Exception):
    """No lakehouse at the configured home (served as 503)."""


class ShariahUnavailable(Unavailable):
    """The filings-based Shariah check failed; a "Shariah only" list is refused rather than filled from the weaker proxy."""


def home(*, mode: str = "real", home_dir: Path | None = None) -> Path:
    env_lake = (os.environ.get("EGXLAB_LAKEHOUSE") or "").strip()
    if mode != "real":
        if env_lake:
            cand = Path(env_lake)
            if cand.resolve() != Path(DEFAULT_HOME).resolve() and (cand / "lake.duckdb").exists():
                return cand
        if home_dir is not None:
            demo_lake = Path(home_dir) / "lakehouse"
            if (demo_lake / "lake.duckdb").exists():
                return demo_lake
        raise Unavailable(
            "Lakehouse is isolated in demo mode. Switch to real mode or set EGXLAB_LAKEHOUSE to a dedicated demo lakehouse."
        )
    h = Path(env_lake or DEFAULT_HOME)
    if not (h / "lake.duckdb").exists():
        raise Unavailable(f"No lakehouse at {h}. Build one (egxlab lakehouse build) or set EGXLAB_LAKEHOUSE to its folder.")
    return h


def _snapshot(h: Path) -> dict | None:
    """The manifest of the latest completed research snapshot (the one the research views read), or None."""
    snap = Lakehouse(h)._latest_snapshot()
    return json.loads((snap / "manifest.json").read_text(encoding="utf-8")) if snap else None


def _batches(h: Path) -> tuple[str, int, list[dict]]:
    """Id, batch count and exclusions of the stored tables' visible batches (what the raw views read): the id is a hash
    over every non-excluded batch's own sha256."""
    excl = Lakehouse(h).excluded_batches()
    rows = []
    for m in sorted((h / "manifests").glob("*.json")):
        info = json.loads(m.read_text(encoding="utf-8"))
        if info["batch_id"] not in excl:
            rows.append(f"{info['table']}:{info['batch_id']}:{info['batch_sha256']}")
    return f"lake-{sha256(chr(10).join(rows).encode()).hexdigest()[:12]}", len(rows), [
        {"batch_id": k, "reason": str(v.get("reason", "")), "excluded_at": str(v.get("excluded_at", ""))} for k, v in excl.items()]


def status(*, mode: str = "real", home_dir: Path | None = None) -> A.LakehouseStatus:
    h = home(mode=mode, home_dir=home_dir)
    m = _snapshot(h) or {}
    _, n, excl = _batches(h)
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        tables = [A.LakehouseTable(name=t, rows=con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]) for t in SCHEMAS]
    sums = sorted((h / "reports").glob("consensus_summary_*.json"))
    summary = json.loads(sums[-1].read_text(encoding="utf-8")) if sums else None
    return A.LakehouseStatus(
        label=LABEL, home=h.name, schema_version=SCHEMA_VERSION, tables=tables, views=sorted(VIEWS),
        snapshot_id=m.get("snapshot_id"), snapshot_sha256=m.get("snapshot_sha256"), knowledge_ts=m.get("knowledge_ts"),
        batches=n, exclusions=[A.LakehouseExclusion(**e) for e in excl],
        excluded_batches=[A.LakehouseSnapshotExclusion(batch_id=e["batch_id"], reason=str(e.get("reason", ""))) for e in m.get("excluded_batches", [])],
        ex_post_columns=m.get("ex_post_columns", []), consensus_summary=summary)


def _day(v: str | None, name: str) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ValueError(f"{name} must be a date such as 2026-03-31") from None


def _viewer(types: dict[str, str]) -> dict[str, str]:
    """Select expressions for the grid: DECIMAL as DOUBLE and timezone timestamps as ISO text (display only)."""
    out = {}
    for c, t in types.items():
        q = '"' + c.replace('"', '""') + '"'
        out[c] = f"CAST({q} AS DOUBLE) AS {q}" if t.startswith("DECIMAL") else \
            f"CAST({q} AS VARCHAR) AS {q}" if "TIME ZONE" in t else q
    return out


def table(name: str, q: dict[str, str], *, viewer: bool, mode: str = "real", home_dir: Path | None = None) -> tuple[pa.Table, str]:
    """The allow-listed view `name` filtered by q (isin, from, to, columns, limit); returns it with the snapshot id."""
    if name not in VIEWS:
        raise NotFound(f"No such lakehouse view {name!r}. Available: {', '.join(sorted(VIEWS))}.")
    h = home(mode=mode, home_dir=home_dir)
    isins = [x.strip().upper() for x in (q.get("isin") or "").split(",") if x.strip()]
    if len(isins) > MAX_ISINS or any(not ISIN.match(x) for x in isins):
        raise ValueError(f"isin must be up to {MAX_ISINS} comma-separated ISIN codes")
    a, b = _day(q.get("from"), "from"), _day(q.get("to"), "to")
    try:
        limit = int(q.get("limit") or MAX_LIMIT)
    except ValueError:
        raise ValueError("limit must be a whole number") from None
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    want = [c for c in (q.get("columns") or "").split(",") if c]
    m = _snapshot(h)
    if name in RESEARCH and not m:
        raise Unavailable("no research snapshot yet")
    snap = m["snapshot_id"] if name in RESEARCH else _batches(h)[0]   # raw views name the batches they read
    col = VIEWS[name]
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        types = {r[0]: r[1] for r in con.execute(f"DESCRIBE {name}").fetchall()}
        known = list(types)
        bad = [c for c in want if c not in known]
        if bad:
            raise ValueError(f"unknown column(s) for {name}: {', '.join(bad)}")
        if isins and "isin" not in types:
            raise ValueError(f"{name} has no isin column")
        sel = _viewer(types) if viewer else {c: '"' + c + '"' for c in types}
        where, par = [], []
        if isins:
            where.append(f"isin IN ({', '.join('?' * len(isins))})")
            par += isins
        for op, v in ((">=", a), ("<=", b)):
            if v:
                where.append(f"CAST({col} AS DATE) {op} ?")
                par.append(v)
        sql = (f"SELECT {', '.join(sel[c] for c in (want or known))} FROM {name}"
               + (f" WHERE {' AND '.join(where)}" if where else "") + f" LIMIT {limit}")
        return con.execute(sql, par).to_arrow_table(), snap


def arrow_bytes(t: pa.Table) -> bytes:
    sink = io.BytesIO()
    with paipc.new_stream(sink, t.schema) as w:
        w.write_table(t)
    return sink.getvalue()


def export_bytes(t: pa.Table, fmt: str) -> bytes:
    if fmt not in FORMATS:
        raise ValueError("format must be csv or parquet")
    sink = io.BytesIO()
    pacsv.write_csv(t, sink) if fmt == "csv" else pq.write_table(t, sink)
    return sink.getvalue()


DEFAULT_ENRICHMENT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/enrichment_v1")
_CACHE_LOCK = threading.RLock()
_ALPHA_CACHE: OrderedDict[tuple[Any, ...], A.LakehouseAlphaScanner] = OrderedDict()
_BACKTEST_CACHE: OrderedDict[tuple[Any, ...], A.LakehouseAlphaBacktest] = OrderedDict()
_CACHE_MAX = 32


def _cache_get(cache: OrderedDict[tuple[Any, ...], Any], key: tuple[Any, ...]) -> Any:
    with _CACHE_LOCK:
        if key not in cache:
            return None
        if hasattr(cache, "move_to_end"):
            cache.move_to_end(key)
        return cache[key]


def _cache_put(cache: OrderedDict[tuple[Any, ...], Any], key: tuple[Any, ...], val: Any) -> None:
    with _CACHE_LOCK:
        cache[key] = val
        if hasattr(cache, "move_to_end"):
            cache.move_to_end(key)
            while len(cache) > _CACHE_MAX:
                cache.popitem(last=False)
        elif len(cache) > _CACHE_MAX:
            cache.pop(next(iter(cache)))


def _zscore_cs(s: pd.Series) -> pd.Series:
    valid = s.dropna()
    if len(valid) < 3 or float(valid.std(ddof=1)) == 0.0:
        return pd.Series(0.0, index=s.index)
    return ((s - float(valid.mean())) / float(valid.std(ddof=1))).clip(-3.0, 3.0).fillna(0.0)


def _parse_kt_iso(raw: Any) -> datetime | None:
    if not raw:
        return None
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def _load_tv_ratios_with_ts(
    enrichment_home: Path | None,
    *,
    mode: str = "real",
    knowledge_ts: datetime | None = None,
) -> tuple[dict[str, dict[str, Any]], datetime | None]:
    if mode != "real":
        if enrichment_home is None:
            return {}, None
        base: Path | None = Path(enrichment_home)
        if base.resolve() == DEFAULT_ENRICHMENT.resolve():
            return {}, None
    else:
        base = Path(enrichment_home) if enrichment_home is not None else (DEFAULT_ENRICHMENT if DEFAULT_ENRICHMENT.exists() else None)
    if base is None:
        return {}, None

    def _parse_tv_file(fp: Path) -> tuple[dict[str, dict[str, Any]], datetime]:
        raw = json.loads(fp.read_text(encoding="utf-8"))
        fetched_dt = _parse_kt_iso(raw.get("fetched_at_utc") or raw.get("fetched_at") or raw.get("as_of_utc"))
        if fetched_dt is None:
            fetched_dt = datetime.fromtimestamp(fp.stat().st_mtime, tz=timezone.utc)
        out: dict[str, dict[str, Any]] = {}
        for r in raw.get("rows", []):
            sym = str(r.get("symbol") or "").upper()
            if sym:
                out[sym] = r
        return out, fetched_dt

    tv_path = base / "tradingview_egypt_fundamentals.json"
    if tv_path.is_file():
        try:
            out, fetched_dt = _parse_tv_file(tv_path)
            if knowledge_ts is None or fetched_dt <= knowledge_ts:
                return out, fetched_dt
        except Exception:
            pass
    if knowledge_ts is not None:
        snap_dir = base / "tv_snapshots"
        if snap_dir.is_dir():
            best_out: dict[str, dict[str, Any]] = {}
            best_dt: datetime | None = None
            for sp in sorted(snap_dir.glob("tv_egx_*.json"), reverse=True):
                try:
                    s_out, s_dt = _parse_tv_file(sp)
                except Exception:
                    continue
                if s_dt <= knowledge_ts and (best_dt is None or s_dt > best_dt):
                    best_out, best_dt = s_out, s_dt
            if best_dt is not None:
                return best_out, best_dt
    return {}, None


def _load_tv_ratios(enrichment_home: Path | None, *, mode: str = "real", knowledge_ts: datetime | None = None) -> dict[str, dict[str, Any]]:
    rows, _ = _load_tv_ratios_with_ts(enrichment_home, mode=mode, knowledge_ts=knowledge_ts)
    return rows


def _cap_sector_weights(weights: pd.Series, sectors: dict[str, str], max_sector_frac: float) -> pd.Series:
    """Cap each sector's aggregate weight at ``max_sector_frac`` and redistribute excess proportionally."""
    w = weights.clip(lower=0.0).copy()
    tot = float(w.sum())
    if w.empty or tot <= 0.0:
        return w
    w /= tot
    if max_sector_frac >= 0.999:
        return w
    sec_map = pd.Series({i: sectors.get(i) or "Unclassified" for i in w.index})
    # If too few distinct sectors exist to satisfy the cap (e.g. 2 sectors with 30% cap), lift effective cap only as needed
    n_secs = max(1, int(sec_map.nunique()))
    cap = max(max_sector_frac, (1.0 / n_secs) + 1e-6)
    for _ in range(25):
        sec_sums = w.groupby(sec_map).sum()
        over = sec_sums[sec_sums > cap + 1e-9]
        if over.empty:
            break
        excess = 0.0
        for s_name, s_val in over.items():
            idx = sec_map[sec_map == s_name].index
            w.loc[idx] *= cap / float(s_val)
            excess += float(s_val) - cap
        under_secs = sec_sums[sec_sums < cap - 1e-9].index
        under_idx = sec_map[sec_map.isin(under_secs)].index
        under_sum = float(w.loc[under_idx].sum())
        if under_sum > 0.0 and excess > 0.0:
            w.loc[under_idx] *= (under_sum + excess) / under_sum
        else:
            break
    tot_final = float(w.sum())
    return (w / tot_final) if tot_final > 0.0 else w


def _load_aer_held_tickers(*, mode: str = "real", home_dir: Path | None = None, holdings_path: Path | None = None) -> set[str]:
    if mode != "real" and holdings_path is None:
        p = default_portfolio_path_proxy(mode=mode, home_dir=home_dir)
    else:
        from egxlab.ledger.tracker import default_portfolio_path, maybe_migrate_legacy_portfolio

        p = default_portfolio_path(mode=mode, home_dir=home_dir, explicit=holdings_path)
        maybe_migrate_legacy_portfolio(p, mode=mode)
    if not p.is_file():
        return set()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        out = {str(t).upper() for t in d.get("portfolio", []) if t}
        out |= {str(t).upper() for t, q in (d.get("positions") or {}).items() if int(q or 0) > 0}
        return out
    except Exception:
        return set()


def default_portfolio_path_proxy(*, mode: str = "real", home_dir: Path | None = None, holdings_path: Path | None = None) -> Path:
    from egxlab.ledger.tracker import default_portfolio_path

    return default_portfolio_path(mode="real" if mode == "real" else "demo", home_dir=home_dir, explicit=holdings_path)


def load_scanner_portfolio(
    holdings_path: Path | None = None,
    *,
    mode: str = "real",
    home_dir: Path | None = None,
) -> A.ScannerPortfolioOut:
    """Read complete portfolio tracker state using Decimal validation and outside-Git runtime storage."""
    from egxlab.ledger.tracker import default_portfolio_path, load_portfolio

    p = default_portfolio_path(mode="real" if mode == "real" else "demo", home_dir=home_dir, explicit=holdings_path)
    return load_portfolio(p, mode="real" if mode == "real" else "demo")


def save_scanner_portfolio(
    payload: A.ScannerPortfolioIn,
    holdings_path: Path | None = None,
    *,
    mode: str = "real",
    home_dir: Path | None = None,
) -> A.ScannerPortfolioOut:
    """Validate and atomically persist portfolio tracker state using Decimal arithmetic."""
    from egxlab.ledger.tracker import default_portfolio_path, save_portfolio

    p = default_portfolio_path(mode="real" if mode == "real" else "demo", home_dir=home_dir, explicit=holdings_path)
    return save_portfolio(payload, p, mode="real" if mode == "real" else "demo")


def read_ledger_book(svc: ReadService) -> dict[str, Any]:
    """Read-only audited ledger book reduction via ``ledger.book.read_audited_book()``."""
    from egxlab.ledger.book import read_audited_book

    if not svc.settings.db_path.is_file():
        return {
            "has_ledger_events": False,
            "positions": {},
            "avg_costs": {},
            "cash_settled": 0.0,
            "cash_available": 0.0,
            "realized_pnl_egp": 0.0,
            "fees_paid_egp": 0.0,
            "sid_to_ticker": {},
            "warnings": [],
        }
    with svc.store() as s:
        vis, _ = svc._visible(s)
        latest = vis[0] if vis else None
        cards = (latest.body.get("cards") or []) if latest else []
        fb_book = (latest.body.get("book") or {}) if latest else None
        return read_audited_book(
            s,
            account_id=svc.settings.account_id,
            origins=svc.origins,
            mode=svc.mode,
            fallback_cards=cards,
            fallback_book=fb_book,
        )


def effective_book(bk: dict[str, Any], sp: A.ScannerPortfolioOut) -> dict[str, Any]:
    """The one book the scanner and the brief size against: the audited ledger when it holds anything, else the tracker.
    Cash is what can still be spent: settled cash less buys that have not settled yet."""
    warnings = [f"Ledger: {w}" for w in bk["warnings"][:5]]
    if bk["has_ledger_events"] or bk["positions"]:
        full = bk["has_ledger_events"]
        return {
            "ledger_positions": bk["positions"], "ledger_cash_egp": max(0.0, float(bk["cash_available"])), "ledger_source": "ledger",
            "avg_costs": bk["avg_costs"] if full else None,
            "realized_pnl_egp": float(bk["realized_pnl_egp"]) if full else 0.0,
            "fees_paid_egp": float(bk["fees_paid_egp"]) if full else 0.0, "ledger_warnings": warnings,
        }
    return {
        "ledger_positions": sp.positions, "ledger_cash_egp": sp.cash_egp, "ledger_source": "scanner_portfolio",
        "avg_costs": sp.avg_costs, "realized_pnl_egp": sp.realized_pnl_egp, "fees_paid_egp": sp.total_fees_egp,
        "ledger_warnings": warnings,
    }


def _lake_db_sig(h: Path) -> tuple[Any, ...]:
    excl_p = Path(h) / "exclusions.jsonl"
    excl_sig = f"{excl_p.stat().st_mtime_ns}:{excl_p.stat().st_size}" if excl_p.is_file() else ""
    try:
        with closing(Lakehouse(h).connect(read_only=True)) as con:
            row = con.execute(
                "SELECT "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM securities), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM fundamentals_snapshot), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM fundamentals), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM insider_trades), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM text_sentiment), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM macro_series), "
                "(SELECT COALESCE(MAX(CAST(recorded_at AS VARCHAR)), '') || ':' || COUNT(*) FROM bars_raw)"
            ).fetchone()
            return (*(row or ()), excl_sig)
    except Exception:  # noqa: BLE001
        return (excl_sig,)


def _load_aer_overlays(
    aer_db_path: Path | None,
    as_of: date,
    *,
    mode: str = "real",
    knowledge_ts: datetime | None = None,
    strict_pit: bool = False,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read upcoming events and recent material/directional news from AER DuckDB read-only (PIT-bounded)."""
    from egxlab.market.live_feed import default_aer_db_path

    default_db = default_aer_db_path(ROOT)
    if mode != "real":
        if aer_db_path is None or Path(aer_db_path).resolve() == default_db.resolve():
            return {}, {}
    db = Path(aer_db_path) if aer_db_path is not None else default_db
    if not db.is_file():
        return {}, {}
    ev_map: dict[str, dict[str, Any]] = {}
    news_map: dict[str, dict[str, Any]] = {}
    try:
        con = duckdb.connect(str(db), read_only=True)
        try:
            ev_horizon = as_of + timedelta(days=60)
            ev_cols = {str(r[1]).lower() for r in con.execute("PRAGMA table_info('events')").fetchall()}
            if strict_pit:
                if knowledge_ts is not None and "published_at" in ev_cols:
                    ev_rows = con.execute(
                        "SELECT UPPER(ticker), event_type, event_date, amount_egp "
                        "FROM events WHERE ticker IS NOT NULL AND event_date >= ? AND event_date <= ? "
                        "AND published_at IS NOT NULL AND published_at <= ? ORDER BY event_date ASC",
                        [as_of, ev_horizon, knowledge_ts],
                    ).fetchall()
                elif knowledge_ts is not None and "recorded_at" in ev_cols:
                    ev_rows = con.execute(
                        "SELECT UPPER(ticker), event_type, event_date, amount_egp "
                        "FROM events WHERE ticker IS NOT NULL AND event_date >= ? AND event_date <= ? "
                        "AND recorded_at IS NOT NULL AND recorded_at <= ? ORDER BY event_date ASC",
                        [as_of, ev_horizon, knowledge_ts],
                    ).fetchall()
                else:
                    # Without an announcement timestamp column, strict PIT restricts events to on/before as_of
                    ev_rows = con.execute(
                        "SELECT UPPER(ticker), event_type, event_date, amount_egp "
                        "FROM events WHERE ticker IS NOT NULL AND event_date = ? ORDER BY event_date ASC",
                        [as_of],
                    ).fetchall()
            else:
                ev_rows = con.execute(
                    "SELECT UPPER(ticker), event_type, event_date, amount_egp "
                    "FROM events WHERE ticker IS NOT NULL AND event_date >= ? AND event_date <= ? ORDER BY event_date ASC",
                    [as_of, ev_horizon],
                ).fetchall()
            for tkr, etype, edate, amt in ev_rows:
                t = str(tkr).strip().upper()
                d_str = str(edate)
                days = (date.fromisoformat(d_str) - as_of).days if len(d_str) >= 10 else 999
                amt_txt = f" ({float(amt):.2f} EGP)" if amt is not None else ""
                label = f"{etype} {d_str}{amt_txt}"
                prev = ev_map.get(t)
                if prev is None or (d_str == prev["date"] and "EX" in str(etype).upper() and "EX" not in str(prev["type"]).upper()):
                    ev_map[t] = {"label": label, "date": d_str, "type": str(etype), "days": days}

            if strict_pit and knowledge_ts is not None:
                n_rows = con.execute(
                    "SELECT UPPER(ticker), published_at, headline, sentiment, is_material "
                    "FROM news WHERE ticker IS NOT NULL AND published_at IS NOT NULL AND published_at <= ? "
                    "ORDER BY published_at DESC",
                    [knowledge_ts],
                ).fetchall()
            elif knowledge_ts is not None:
                n_rows = con.execute(
                    "SELECT UPPER(ticker), published_at, headline, sentiment, is_material "
                    "FROM news WHERE ticker IS NOT NULL AND (published_at IS NULL OR published_at <= ?) "
                    "ORDER BY published_at DESC NULLS LAST",
                    [knowledge_ts],
                ).fetchall()
            else:
                n_rows = con.execute(
                    "SELECT UPPER(ticker), published_at, headline, sentiment, is_material "
                    "FROM news WHERE ticker IS NOT NULL ORDER BY published_at DESC NULLS LAST"
                ).fetchall()
            latest_pub = as_of
            for _, pub_at, _, _, _ in n_rows:
                if isinstance(pub_at, datetime) and pub_at.date() > latest_pub:
                    latest_pub = pub_at.date()
            ref_date = min(knowledge_ts.date(), latest_pub) if knowledge_ts is not None else latest_pub
            cutoff_dt = ref_date - timedelta(days=21)
            for tkr, pub_at, headline, sentiment, is_mat in n_rows:
                pub_d = pub_at.date() if isinstance(pub_at, datetime) else None
                if strict_pit and pub_d is None:
                    continue
                if pub_d is not None and pub_d < cutoff_dt:
                    continue
                t = str(tkr).strip().upper()
                sent = str(sentiment or "Neutral").strip()
                sent_l = sent.lower()
                is_neg = sent_l in ("negative", "bearish")
                is_pos = sent_l in ("positive", "bullish")
                mat = bool(is_mat) or is_pos or is_neg
                entry = news_map.setdefault(t, {"count": 0, "headline": None, "sentiment": None, "has_neg": False})
                if mat:
                    entry["count"] += 1
                    if is_neg:
                        entry["has_neg"] = True
                if entry["headline"] is None and headline:
                    entry["headline"] = str(headline)
                    entry["sentiment"] = sent
        finally:
            con.close()
    except Exception:
        return {}, {}
    return ev_map, news_map


_EXCLUDED_SHARIAH_TERMS = (
    "bank", "insurance", "reinsurance", "tobacco", "alcohol", "gambling", "casino",
    "consumer finance", "investment banks", "finance/rental/leasing", "savings banks",
    "major banks", "regional banks", "financial conglomerates", "diversified financials",
)


def _shariah_proxy(tv_r: dict[str, Any]) -> tuple[str, float | None, float | None]:
    """Fast AAOIFI-style screening proxy from TradingView balance-sheet & sector metadata (VENDOR_TV_PROXY)."""
    sec = str(tv_r.get("sector") or "").lower()
    ind = str(tv_r.get("industry") or "").lower()
    mcap_raw = tv_r.get("market_cap_basic")
    debt_raw = tv_r.get("total_debt")
    cash_raw = tv_r.get("cash_n_short_term_invest_fq")
    mcap = float(mcap_raw) if mcap_raw is not None and pd.notna(mcap_raw) and math.isfinite(float(mcap_raw)) else None
    debt = float(debt_raw) if debt_raw is not None and pd.notna(debt_raw) and math.isfinite(float(debt_raw)) else None
    cash = float(cash_raw) if cash_raw is not None and pd.notna(cash_raw) and math.isfinite(float(cash_raw)) else None
    debt_pct = round((debt / mcap) * 100.0, 2) if mcap and mcap > 0 and debt is not None else None
    cash_pct = round((cash / mcap) * 100.0, 2) if mcap and mcap > 0 and cash is not None else None

    if any(term in ind for term in _EXCLUDED_SHARIAH_TERMS) or (
        "finance" in sec and "real estate" not in ind and "reit" not in ind
    ):
        return "FAIL_SECTOR", debt_pct, cash_pct
    if debt_pct is not None and debt_pct >= 30.0:
        return "FAIL_DEBT", debt_pct, cash_pct
    if cash_pct is not None and cash_pct >= 30.0:
        return "FAIL_CASH", debt_pct, cash_pct
    if debt_pct is not None and cash_pct is not None:
        return "PASS", debt_pct, cash_pct
    return "UNKNOWN", debt_pct, cash_pct


def _quality_score_4(tv_r: dict[str, Any]) -> int | None:
    """4-point Piotroski-style level/cash-flow quality check from TradingView FY/TTM figures."""
    checks: list[bool] = []
    ni = tv_r.get("net_income_fy")
    ta = tv_r.get("total_assets")
    cfo = tv_r.get("cash_f_operating_activities_ttm")
    cr = tv_r.get("current_ratio")
    if ni is not None and ta is not None and float(ta) > 0:
        checks.append(float(ni) > 0)
    if cfo is not None:
        checks.append(float(cfo) > 0)
    if cfo is not None and ni is not None:
        checks.append(float(cfo) > float(ni))
    if cr is not None:
        checks.append(float(cr) >= 1.0)
    return sum(int(c) for c in checks) if len(checks) >= 2 else None


def alpha_scanner(*, sort: str = "mf_hrp", top_n: int = 30, min_adv_egp: float = 500_000.0,
                  capital_egp: float = 100_000.0, exclude_insider_sell: bool = True,
                  exclude_thin_adv: bool = True, max_sector_pct: float = 30.0,
                  max_pe: float | None = None, min_roe: float | None = None,
                  mode: str = "target", min_trade_egp: float = 1000.0,
                  shariah_only: bool = False, ledger_positions: dict[str, int] | None = None,
                  ledger_cash_egp: float = 0.0, ledger_source: str = "ledger",
                  exclude_tickers: Sequence[str] | None = None,
                  avg_costs: dict[str, float] | None = None,
                  realized_pnl_egp: float = 0.0, fees_paid_egp: float = 0.0,
                  ledger_warnings: Sequence[str] = (),
                  alert_drawdown_52w_pct: float = 12.0, alert_stop_loss_pct: float = 10.0,
                  as_of_date: date | None = None, knowledge_ts: datetime | None = None,
                  fee_profile_id: str | None = None,
                  max_adv_participation_pct: float | None = None,
                  max_price_age_sessions: int = 5,
                  cash_buffer_pct: float = 0.0,
                  sectors: dict[str, str] | None = None,
                  aer_db_path: Path | None = None, enrichment_home: Path | None = None,
                  mode_env: str = "real", home_dir: Path | None = None,
                  holdings_path: Path | None = None,
                  allow_aer_held_lookup: bool = True) -> A.LakehouseAlphaScanner:
    """Live or PIT Multi-Factor / 52W-High+LowVol ranking + capped HRP + Decimal fee/liquidity/cash sizing."""
    if sort not in ("mf_hrp", "hdlv_hrp"):
        raise ValueError("sort must be 'mf_hrp' or 'hdlv_hrp'")
    if mode not in ("target", "rebalance"):
        raise ValueError("mode must be 'target' or 'rebalance'")
    if not 5 <= top_n <= 75:
        raise ValueError("top_n must be between 5 and 75")
    for fname, fval in (
        ("min_adv_egp", min_adv_egp),
        ("capital_egp", capital_egp),
        ("max_sector_pct", max_sector_pct),
        ("min_trade_egp", min_trade_egp),
        ("cash_buffer_pct", cash_buffer_pct),
    ):
        if isinstance(fval, bool) or not math.isfinite(float(fval)):
            raise ValueError(f"{fname} must be a finite number")
    for opt_name, opt_val in (("max_pe", max_pe), ("min_roe", min_roe), ("max_adv_participation_pct", max_adv_participation_pct)):
        if opt_val is not None and (isinstance(opt_val, bool) or not math.isfinite(float(opt_val))):
            raise ValueError(f"{opt_name} must be a finite number")
    if min_adv_egp < 0 or capital_egp < 0 or min_trade_egp < 0:
        raise ValueError("min_adv_egp, capital_egp, and min_trade_egp must be non-negative")
    if not 5.0 <= max_sector_pct <= 100.0:
        raise ValueError("max_sector_pct must be between 5 and 100")
    eff_adv_cap_pct = (
        float(max_adv_participation_pct)
        if max_adv_participation_pct is not None
        else (100.0 if (min_adv_egp == 0 and not exclude_thin_adv) else 10.0)
    )
    if not 0.0 < eff_adv_cap_pct <= 100.0:
        raise ValueError("max_adv_participation_pct must be between 0 and 100")
    if max_price_age_sessions < 0:
        raise ValueError("max_price_age_sessions must be non-negative")
    if not 0.0 <= cash_buffer_pct < 100.0:
        raise ValueError("cash_buffer_pct must be between 0 and 100")

    fee_fn, resolved_fee_profile = resolve_fee_fn(fee_profile_id)
    h = home(mode=mode_env, home_dir=home_dir)
    snap = Lakehouse(h)._latest_snapshot()
    if snap is None:
        raise Unavailable("no research snapshot yet")
    m = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    is_explicit_pit = (as_of_date is not None) or (knowledge_ts is not None)
    if knowledge_ts is not None:
        eff_kt = knowledge_ts if knowledge_ts.tzinfo is not None else knowledge_ts.replace(tzinfo=timezone.utc)
        if as_of_date is not None:
            eod_kt = datetime.combine(as_of_date, dt_time(23, 59, 59), tzinfo=timezone.utc)
            eff_kt = min(eff_kt, eod_kt)
    elif as_of_date is not None:
        eff_kt = datetime.combine(as_of_date, dt_time(23, 59, 59), tzinfo=timezone.utc)
    else:
        eff_kt = _parse_kt_iso(m.get("knowledge_ts")) or datetime.now(timezone.utc)

    eff_enrich = Path(enrichment_home) if enrichment_home is not None else (DEFAULT_ENRICHMENT if mode_env == "real" else None)
    tv_file = (eff_enrich / "tradingview_egypt_fundamentals.json") if eff_enrich is not None else None
    tv_mtime = tv_file.stat().st_mtime if (tv_file is not None and tv_file.is_file()) else 0.0
    held_path = default_portfolio_path_proxy(mode=mode_env, home_dir=home_dir, holdings_path=holdings_path)
    held_mtime = held_path.stat().st_mtime if held_path.is_file() else 0.0
    from egxlab.market.live_feed import default_aer_db_path

    aer_db = Path(aer_db_path) if aer_db_path is not None else (
        default_aer_db_path(ROOT, mode=mode_env, home_dir=home_dir) if mode_env == "real" else None
    )
    aer_mtime = aer_db.stat().st_mtime if (aer_db is not None and aer_db.is_file()) else 0.0
    led_pos = {str(k).upper(): int(v) for k, v in (ledger_positions or {}).items() if int(v) > 0}
    cost_map = {str(k).upper(): round(float(v), 4) for k, v in (avg_costs or {}).items() if v is not None and float(v) > 0}
    excl_list = sorted({str(t).strip().upper() for t in (exclude_tickers or ()) if str(t).strip()})
    excl_set = set(excl_list)
    is_live = mode_env == "real" and not is_explicit_pit
    newest_session = last_egx_session() if is_live else None
    db_sig = _lake_db_sig(h)
    sec_sig = tuple(sorted((sectors or {}).items()))
    cache_key = (
        mode_env, str(h), m["snapshot_id"], db_sig, newest_session, sort, top_n, float(min_adv_egp), float(capital_egp),
        bool(exclude_insider_sell), bool(exclude_thin_adv), float(max_sector_pct),
        max_pe, min_roe, mode, float(min_trade_egp), bool(shariah_only),
        tuple(sorted(led_pos.items())), round(float(ledger_cash_egp), 2), ledger_source,
        tuple(sorted(cost_map.items())), round(float(realized_pnl_egp), 2), round(float(fees_paid_egp), 2),
        round(float(alert_drawdown_52w_pct), 2), round(float(alert_stop_loss_pct), 2),
        str(as_of_date or ""), eff_kt.isoformat() if is_explicit_pit else "",
        resolved_fee_profile, round(eff_adv_cap_pct, 2), int(max_price_age_sessions),
        round(float(cash_buffer_pct), 2), sec_sig, bool(allow_aer_held_lookup),
        tuple(excl_list), str(eff_enrich or ""), tv_mtime, str(held_path), held_mtime, str(aer_db or ""), aer_mtime,
        tuple(ledger_warnings),
    )
    cached_alpha = _cache_get(_ALPHA_CACHE, cache_key)
    if cached_alpha is not None:
        return cached_alpha

    ret = pl.read_parquet(snap / "returns.parquet")
    ret = ret.select(
        "isin", pl.col("trade_date").cast(pl.Date), "close", "split_factor", "ret_nominal",
        share_break_flag(ret.columns),
    )
    con_pq = pl.read_parquet(snap / "consensus.parquet").select(["isin", "trade_date", "volume"]).with_columns(pl.col("trade_date").cast(pl.Date))
    bar_cutoff = as_of_date
    if knowledge_ts is not None:
        kt_d = eff_kt.date()
        bar_cutoff = min(bar_cutoff, kt_d) if bar_cutoff is not None else kt_d
    if bar_cutoff is not None:
        ret = ret.filter(pl.col("trade_date") <= bar_cutoff)
        con_pq = con_pq.filter(pl.col("trade_date") <= bar_cutoff)
    if is_explicit_pit:
        try:
            with closing(Lakehouse(h).connect(read_only=True)) as con_b:
                avail_pairs = con_b.execute(
                    "SELECT DISTINCT isin, CAST(trade_date AS DATE) AS trade_date FROM bars_raw WHERE available_at <= ?",
                    [eff_kt],
                ).pl()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"strict PIT bars_raw filter failed: {exc}") from exc
        if not avail_pairs.is_empty():
            ap = avail_pairs.with_columns(pl.col("trade_date").cast(pl.Date))
            ret = ret.join(ap, on=["isin", "trade_date"], how="semi")
            con_pq = con_pq.join(ap, on=["isin", "trade_date"], how="semi")
        else:
            ret = ret.head(0)
            con_pq = con_pq.head(0)
    if ret.is_empty():
        raise Unavailable(f"no bars in snapshot up to {bar_cutoff or eff_kt.date()}")

    df = ret.join(con_pq, on=["isin", "trade_date"], how="left").with_columns(
        pl.col("volume").fill_null(0.0),
        (pl.col("close") * pl.col("volume").fill_null(0.0)).alias("val_traded"),
        (((pl.col("ret_nominal").abs() > 0.28) & (pl.col("split_factor").fill_null(1.0) == 1.0))
         | (pl.col("ret_nominal") < -0.50) | (pl.col("ret_nominal") > 1.50)).alias("is_artifact"),
    ).with_columns(
        pl.when(pl.col("is_artifact")).then(None).otherwise(pl.col("ret_nominal")).alias("r_nom")
    ).sort(["isin", "trade_date"])

    # Keep ~21 months of sessions so 252d rolling windows + 12M-18M regime chart work smoothly
    max_d = df.select(pl.col("trade_date").max()).item()
    max_day = max_d.date() if isinstance(max_d, datetime) else max_d
    cutoff_day = max_day - timedelta(days=640)
    pdf = df.filter(pl.col("trade_date") >= cutoff_day).to_pandas()
    pdf["trade_date"] = pd.to_datetime(pdf["trade_date"])

    r_nom = pdf.pivot(index="trade_date", columns="isin", values="r_nom").sort_index()
    close = pdf.pivot(index="trade_date", columns="isin", values="close").sort_index()
    val = pdf.pivot(index="trade_date", columns="isin", values="val_traded").sort_index()
    sf_mat = (
        pdf.pivot(index="trade_date", columns="isin", values="split_factor").sort_index()
        if "split_factor" in pdf.columns
        else pd.DataFrame(1.0, index=close.index, columns=close.columns)
    )
    cum_sf = sf_mat.fillna(1.0).where(lambda x: x > 0.0, 1.0).cumprod(axis=0)
    fwd_adj = close * cum_sf

    log_r = np.log1p(r_nom)
    n_obs = len(r_nom)
    # Fixed causal rolling windows for multi-month snapshots; only shorten on synthetic <25 session fixtures
    if n_obs >= 25:
        w252, min252 = 252, 20
        w21, min21 = 21, 5
        w60, min60 = 60, 10
        min_v60 = 5
        w126, min126 = 126, 20
        min_obs_req = 20
    else:
        w252, min252 = max(3, n_obs - 1), max(2, min(3, n_obs // 2))
        w21, min21 = max(2, n_obs), min(5, max(2, n_obs))
        w60, min60 = max(2, n_obs), min(5, max(2, n_obs))
        min_v60 = min(3, max(1, n_obs))
        w126, min126 = max(2, n_obs), min(5, max(2, n_obs))
        min_obs_req = max(2, n_obs - 1)
    mom_12_1 = np.expm1(log_r.rolling(w252, min_periods=min252).sum() - log_r.rolling(w21, min_periods=min21).sum())
    share_break = pdf.pivot(index="trade_date", columns="isin", values="share_break").sort_index().eq(True)
    high_52w = fwd_adj / rolling_since_break(fwd_adj, share_break, w252, min252, "max")
    vol_60 = r_nom.rolling(w60, min_periods=min60).std()
    down_r = r_nom.where(r_nom < 0, 0.0)
    down_vol_60 = np.sqrt((down_r ** 2).rolling(w60, min_periods=min60).mean())
    med_val_60 = val.rolling(w60, min_periods=min_v60).median()
    obs_count_60 = r_nom.notna().rolling(w60).sum()
    sma_126 = rolling_since_break(fwd_adj, share_break, w126, min126, "mean") / cum_sf

    r_ff = r_nom.ffill(limit=5)
    c_ff = close.ffill(limit=5)
    m12_ff = mom_12_1.ffill(limit=5)
    h52_ff = high_52w.ffill(limit=5)
    v60_ff = vol_60.ffill(limit=5)
    dv60_ff = down_vol_60.ffill(limit=5)
    mv60_ff = med_val_60.ffill(limit=5)
    obs_ff = obs_count_60.ffill(limit=5)
    share_changes: dict[str, str] = {}              # last unknown share change per stock
    too_new: set[str] = set()                       # too few prices since then to rank the stock again
    for isin in share_break.columns[share_break.any()]:
        epoch = share_break[isin].cumsum()
        h52_ff[isin] = high_52w[isin].groupby(epoch).ffill(limit=5)
        share_changes[str(isin)] = str(share_break.index[share_break[isin]][-1].date())
        if int(fwd_adj[isin][epoch == epoch.iloc[-1]].notna().sum()) < min252:
            too_new.add(str(isin))

    t_live = r_nom.index.max()
    data_lag = sessions_behind(t_live.date())[0] if is_live else 0
    tv_map, _ = _load_tv_ratios_with_ts(enrichment_home, mode=mode_env, knowledge_ts=eff_kt if is_explicit_pit else None)
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        sec_all = con.execute(
            "SELECT isin, ticker, name, status, first_trade_date, last_trade_date, available_at, recorded_at "
            "FROM securities WHERE available_at <= ?",
            [eff_kt],
        ).df()
        if not sec_all.empty:
            sec_all["avail_dt"] = pd.to_datetime(sec_all["available_at"], utc=True)
            sec_all["rec_dt"] = pd.to_datetime(sec_all["recorded_at"], utc=True)
            sec_df = sec_all.sort_values(["avail_dt", "rec_dt"]).groupby("isin", as_index=False).last().set_index("isin")
        else:
            sec_df = sec_all

        mcap_df = con.execute(
            "SELECT isin, CAST(value AS DOUBLE) AS mcap FROM fundamentals_snapshot "
            "WHERE field='market_cap' AND available_at <= ? "
            "QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC) = 1",
            [eff_kt],
        ).df().set_index("isin")
        background = background_note(con, newest_session) if is_live else None
        ins_cutoff = t_live.date() - timedelta(days=90)
        ins_df = con.execute(
            "SELECT isin, SUM(CASE WHEN side='BUY' THEN CAST(shares AS DOUBLE) ELSE -CAST(shares AS DOUBLE) END) AS net_sh "
            "FROM insider_trades WHERE isin IS NOT NULL AND available_at <= ? AND CAST(session_date AS DATE) >= ? GROUP BY 1",
            [eff_kt, ins_cutoff],
        ).df().set_index("isin")
        sent_cutoff = eff_kt - timedelta(days=60)
        sent_df = con.execute(
            "SELECT isin, AVG(score_pos - score_neg) AS sent_tilt FROM text_sentiment "
            "WHERE isin IS NOT NULL AND available_at <= ? AND (published_at IS NULL OR published_at >= ?) GROUP BY 1",
            [eff_kt, sent_cutoff],
        ).df().set_index("isin")

        sec_hint_map: dict[str, str] = {}
        for isin in r_nom.columns:
            tkr = str(sec_df.at[isin, "ticker"]) if (not sec_df.empty and isin in sec_df.index) else isin
            if sectors and (isin in sectors or tkr.upper() in sectors):
                sec_hint_map[isin] = str(sectors.get(isin) or sectors.get(tkr.upper()) or "Unclassified")
            elif (tv_s := tv_map.get(tkr.upper(), {}).get("sector")):
                sec_hint_map[isin] = str(tv_s)

        pit_shariah_map: dict[str, str] = {}
        shariah_alert: list[str] = []
        try:
            sh_df = screen_lake(con, eff_kt, sectors=sec_hint_map or None)
            if not sh_df.empty:
                pit_shariah_map = {
                    str(r["isin"]): ("PASS" if r["status"] == "COMPLIANT" else "FAIL_LAKE" if r["status"] == "NON_COMPLIANT" else "UNKNOWN")
                    for _, r in sh_df.iterrows()
                }
        except NoFundamentals:
            pass                                    # no filings yet: every row is labelled from the vendor proxy
        except Exception as exc:  # noqa: BLE001
            if shariah_only:
                raise ShariahUnavailable(f"The Shariah check on company filings failed ({type(exc).__name__}: {exc}), so no filtered list is shown.") from exc
            shariah_alert = [f"Shariah: the check on company filings failed ({type(exc).__name__}); labels show the vendor proxy only."]

    def _valid_cols_at(day_d: date, kt_d: datetime) -> list[str]:
        if sec_all.empty:
            return list(r_nom.columns)
        sub = sec_all[sec_all["avail_dt"] <= kt_d]
        if sub.empty:
            return list(r_nom.columns)
        latest = sub.sort_values(["avail_dt", "rec_dt"]).groupby("isin", as_index=False).last()
        valid: list[str] = []
        for _, rw in latest.iterrows():
            isin = str(rw["isin"])
            if isin not in r_nom.columns:
                continue
            ftd = rw.get("first_trade_date")
            ltd = rw.get("last_trade_date")
            st_u = str(rw.get("status") or "").upper()
            if pd.notna(ftd) and pd.Timestamp(ftd).date() > day_d:
                continue
            if st_u in ("DELISTED", "INACTIVE") and pd.notna(ltd) and pd.Timestamp(ltd).date() < day_d:
                continue
            valid.append(isin)
        return valid

    pit_valid_cols = _valid_cols_at(t_live.date(), eff_kt)

    elig = (
        r_nom.columns.isin(pit_valid_cols)
        & (obs_ff.loc[t_live] >= min_obs_req)
        & (c_ff.loc[t_live] >= 0.25)
        & (mv60_ff.loc[t_live] >= float(min_adv_egp))
        & r_ff.loc[t_live].notna()
        & h52_ff.loc[t_live].notna()
        & v60_ff.loc[t_live].notna()
    )
    top75 = mv60_ff.loc[t_live].where(elig).dropna().nlargest(75).index
    if len(top75) == 0:
        return A.LakehouseAlphaScanner(
            label=LABEL, snapshot_id=m["snapshot_id"], snapshot_sha256=m["snapshot_sha256"],
            as_of_date=str(t_live.date()), universe_count=0, top_n=0, sort=sort,
            min_adv_egp=float(min_adv_egp), capital_egp=float(capital_egp),
            equity_budget_egp=float(capital_egp), residual_cash_egp=float(capital_egp),
            max_sector_pct=float(max_sector_pct), exclude_insider_sell=exclude_insider_sell,
            exclude_thin_adv=exclude_thin_adv, regime_note="Insufficient bars in snapshot.",
            insider_flagged_count=0, thin_adv_count=0, tv_matched_count=0,
            fee_profile_id=resolved_fee_profile, max_adv_participation_pct=round(eff_adv_cap_pct, 2),
            max_price_age_sessions=int(max_price_age_sessions), cash_buffer_pct=float(cash_buffer_pct),
            rows=[],
        )

    # Regime status: causal dynamic monthly top75 (evaluated with historical PIT securities & fixed windows)
    breadth_pct = float((c_ff.loc[t_live, top75] > sma_126.ffill(limit=5).loc[t_live, top75]).mean() * 100.0)
    month_ends = pd.Series(r_nom.index, index=r_nom.index).groupby(r_nom.index.to_period("M")).last().tolist()
    bm_above_10m: bool | None = None
    bm_sma_dist_pct: float | None = None
    regime_series: list[A.LakehouseRegimePoint] = []
    if len(month_ends) >= 2:
        eq_idx = [1.0]
        r_zero = r_nom.fillna(0.0)
        for a, b in zip(month_ends[:-1], month_ends[1:]):
            a_day = pd.Timestamp(a).date()
            kt_a = min(eff_kt, datetime.combine(a_day, dt_time(23, 59, 59), tzinfo=timezone.utc))
            valid_a = _valid_cols_at(a_day, kt_a)
            a_idx = r_nom.index.get_loc(a)
            min_obs_a = min(min_obs_req, max(3, int(a_idx))) if isinstance(a_idx, int) else min_obs_req
            elig_a = (
                r_nom.columns.isin(valid_a)
                & (obs_ff.loc[a] >= min_obs_a)
                & (c_ff.loc[a] >= 0.25)
                & (mv60_ff.loc[a] >= float(min_adv_egp))
                & r_ff.loc[a].notna()
                & h52_ff.loc[a].notna()
                & v60_ff.loc[a].notna()
            )
            top75_a = mv60_ff.loc[a].where(elig_a).dropna().nlargest(75).index
            if len(top75_a) == 0:
                m_ret = 0.0
            else:
                win = (r_nom.index > a) & (r_nom.index <= b)
                m_ret = float(((1.0 + r_zero.loc[win, top75_a]).prod(axis=0) - 1.0).mean())
            eq_idx.append(eq_idx[-1] * (1.0 + m_ret))
        for j, m_dt in enumerate(month_ends):
            val_idx = eq_idx[j]
            sma_pt: float | None = None
            dist_pt: float | None = None
            ron_pt: bool | None = None
            if j >= 9:
                sma_pt = float(np.mean(eq_idx[j - 9 : j + 1]))
                if sma_pt > 0:
                    dist_pt = round(((val_idx / sma_pt) - 1.0) * 100.0, 2)
                ron_pt = bool(val_idx >= sma_pt)
            regime_series.append(A.LakehouseRegimePoint(
                date=str(pd.Timestamp(m_dt).date()),
                bm_index=round(val_idx * 100.0, 2),
                sma_10m=round(sma_pt * 100.0, 2) if sma_pt is not None else None,
                dist_pct=dist_pt,
                risk_on=ron_pt,
            ))
        regime_series = regime_series[-18:]
        if len(month_ends) >= 10:
            sma10 = float(np.mean(eq_idx[-10:]))
            bm_above_10m = bool(eq_idx[-1] >= sma10)
            if sma10 > 0:
                bm_sma_dist_pct = round(((eq_idx[-1] / sma10) - 1.0) * 100.0, 2)
    regime_note = ("RISK-ON (Liquid benchmark >= 10M SMA: 100% Multi-Factor HRP)" if bm_above_10m
                   else "DEFENSIVE (Liquid benchmark < 10M SMA: 50/50 T-Bill + Gold hedge signaled)" if bm_above_10m is False
                   else "SHORT WINDOW (<10M monthly history for SMA regime check)")

    equity_budget = float(capital_egp) if bm_above_10m is not False else 0.0
    tbill_hedge = round(0.5 * float(capital_egp), 2) if bm_above_10m is False else 0.0
    gold_hedge = round(0.5 * float(capital_egp), 2) if bm_above_10m is False else 0.0

    z_m = _zscore_cs(m12_ff.loc[t_live, top75])
    z_h = _zscore_cs(h52_ff.loc[t_live, top75])
    z_v = _zscore_cs(-v60_ff.loc[t_live, top75])
    z_dv = _zscore_cs(-dv60_ff.loc[t_live, top75])
    mf_score = 0.45 * z_m + 0.30 * z_h + 0.25 * z_v
    hdlv_score = 0.50 * z_h + 0.50 * z_dv

    held_tickers = _load_aer_held_tickers(mode=mode_env, home_dir=home_dir, holdings_path=holdings_path) if (allow_aer_held_lookup and (mode_env == "real" or holdings_path is not None)) else set()
    aer_events, aer_news = _load_aer_overlays(aer_db_path, t_live.date(), mode=mode_env, knowledge_ts=eff_kt, strict_pit=is_explicit_pit)

    def _f(v: Any) -> float | None:
        if v is None or pd.isna(v):
            return None
        val_f = float(v)
        return val_f if math.isfinite(val_f) else None

    # Apply hygiene and optional Value/Quality/Shariah filters BEFORE Top-N + HRP allocation
    excluded_insider = 0
    excluded_thin = 0
    filtered_pool: list[str] = []
    sectors_map: dict[str, str] = {}

    def _screened_out(isin: str) -> str | None:
        tkr_u = str(sec_df.at[isin, "ticker"] if isin in sec_df.index else isin).upper()
        tv_r = tv_map.get(tkr_u, {})
        ins_net = _f(ins_df.at[isin, "net_sh"]) if isin in ins_df.index else None
        if exclude_insider_sell and ins_net is not None and ins_net < 0:
            return "insider"
        if exclude_thin_adv and float(mv60_ff.loc[t_live, isin]) / 1e6 < 2.0:
            return "thin"
        pe_val = _f(tv_r.get("price_earnings_ttm"))
        roe_val = _f(tv_r.get("return_on_equity"))
        if max_pe is not None and (pe_val is None or pe_val <= 0 or pe_val > max_pe):
            return "value"
        if min_roe is not None and (roe_val is None or roe_val < min_roe):
            return "quality"
        if shariah_only:
            lake_st = pit_shariah_map.get(isin, "UNKNOWN")
            if (lake_st if lake_st != "UNKNOWN" else _shariah_proxy(tv_r)[0] if tv_r else "UNKNOWN") != "PASS":
                return "shariah"
        return "excluded" if tkr_u in excl_set or isin.upper() in excl_set else None

    for isin in top75:
        tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else isin
        tv_r = tv_map.get(tkr.upper(), {})
        sectors_map[isin] = sec_hint_map.get(isin) or (str(tv_r["sector"]) if tv_r.get("sector") else "Unclassified")
        why = _screened_out(isin)
        excluded_insider += why == "insider"
        excluded_thin += why == "thin"
        if why:
            continue
        filtered_pool.append(isin)

    rank_col = (mf_score if sort == "mf_hrp" else hdlv_score).reindex(filtered_pool).dropna()
    selected = rank_col.nlargest(min(top_n, len(rank_col))).index
    if shariah_only:
        by_proxy = sum(pit_shariah_map.get(str(i)) != "PASS" for i in selected)
        if by_proxy:
            shariah_alert.append(f"Shariah: {by_proxy} of {len(selected)} listed stocks have no result from company filings; they pass on the vendor proxy only.")

    if len(selected) > 0:
        hist = r_nom.loc[:t_live, selected].tail(126).fillna(0.0)
        nz = hist.columns[hist.std() > 1e-6]
        if len(nz) >= 3:
            try:
                hrp = HierarchicalRiskParity(risk_measure=RiskMeasure.VARIANCE)
                hrp.fit(hist[nz].to_numpy())
                w_hrp = pd.Series(hrp.weights_, index=nz).clip(lower=0.0).reindex(selected).fillna(0.0)
                w_hrp /= float(w_hrp.sum()) if float(w_hrp.sum()) > 0 else 1.0
            except Exception:
                inv = (1.0 / v60_ff.loc[t_live, selected].clip(lower=1e-4)).fillna(1.0)
                w_hrp = inv / float(inv.sum())
        else:
            inv = (1.0 / v60_ff.loc[t_live, selected].clip(lower=1e-4)).fillna(1.0)
            w_hrp = inv / float(inv.sum())
        w_hrp = _cap_sector_weights(w_hrp, sectors_map, float(max_sector_pct) / 100.0)
    else:
        w_hrp = pd.Series(dtype=float)

    last_bar = pdf[(pdf["trade_date"] <= pd.Timestamp(t_live)) & pdf["close"].notna()].groupby("isin")["trade_date"].max().to_dict()
    session_idx_map = {pd.Timestamp(dt): idx for idx, dt in enumerate(r_nom.index)}
    t_live_idx = session_idx_map[pd.Timestamp(t_live)]
    t_live_d = t_live.date()
    out_rows: list[A.LakehouseAlphaRow] = []
    insider_flagged = 0
    thin_adv = 0
    tv_matched = 0
    shariah_pass_cnt = 0
    upcoming_events_cnt = 0
    mat_news_cnt = 0
    held_val_egp = 0.0
    seen_tickers: set[str] = set()
    stale_blocked_cnt = 0
    liq_capped_cnt = 0

    def _overlay_flags(tkr_u: str, flags_list: list[str]) -> tuple[str | None, str | None, int, str | None, str | None]:
        nonlocal upcoming_events_cnt, mat_news_cnt
        ev_info = aer_events.get(tkr_u)
        ev_label = ev_info["label"] if ev_info else None
        ev_date = ev_info["date"] if ev_info else None
        if ev_info and ev_info["days"] <= 30:
            flags_list.append("EX_DIV" if "EX" in ev_info["type"].upper() or "DIV" in ev_info["type"].upper() or "DIST" in ev_info["type"].upper() else "EVENT")
            upcoming_events_cnt += 1
        n_info = aer_news.get(tkr_u)
        n_cnt = int(n_info["count"]) if n_info else 0
        n_head = n_info["headline"] if n_info else None
        n_sent = n_info["sentiment"] if n_info else None
        if n_cnt > 0:
            flags_list.append("NEG_NEWS" if n_info and n_info["has_neg"] else "MAT_NEWS")
            mat_news_cnt += 1
        return ev_label, ev_date, n_cnt, n_head, n_sent

    adv_cap_frac = Decimal(str(eff_adv_cap_pct)) / Decimal("100")
    cash_buf_frac = Decimal(str(cash_buffer_pct)) / Decimal("100")
    tkr_to_isin_all = (
        {str(r["ticker"]).upper(): idx for idx, r in sec_df.iterrows() if r["ticker"]}
        if not sec_df.empty
        else {}
    )
    held_val_pre = 0.0
    if led_pos:
        for h_k, h_sh in led_pos.items():
            h_isin = h_k if h_k in sec_df.index else tkr_to_isin_all.get(h_k, h_k)
            h_px = (
                float(c_ff.at[t_live, h_isin])
                if (h_isin in c_ff.columns and pd.notna(c_ff.at[t_live, h_isin]))
                else (0.0 if is_explicit_pit else (_f(tv_map.get(h_k.upper(), {}).get("close")) or 0.0))
            )
            if h_px > 0 and h_sh > 0:
                held_val_pre += h_sh * h_px
    target_portfolio_budget = (
        max(float(capital_egp), held_val_pre + float(ledger_cash_egp))
        if (mode == "rebalance" and led_pos and (held_val_pre + float(ledger_cash_egp)) > 0)
        else equity_budget
    )
    if bm_above_10m is False and mode == "rebalance":
        target_portfolio_budget = 0.0
    spendable_target_dec = (Decimal(str(target_portfolio_budget)) * (Decimal("1") - cash_buf_frac)).quantize(Decimal("0.01"))
    min_trade_dec = Decimal(str(min_trade_egp))

    # Build initial target share sizing for selected names with STALE_PRICE and ADV participation caps
    sel_meta: list[dict[str, Any]] = []
    for isin in selected:
        tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else isin
        tkr_u = tkr.upper()
        seen_tickers.add(tkr_u)
        seen_tickers.add(isin.upper())
        name = str(sec_df.at[isin, "name"]) if isin in sec_df.index else tkr
        tv_r = tv_map.get(tkr_u, {})
        if tv_r:
            tv_matched += 1
        adv_egp_val = float(mv60_ff.loc[t_live, isin])
        adv_m = adv_egp_val / 1e6
        ins_net = _f(ins_df.at[isin, "net_sh"]) if isin in ins_df.index else None
        is_held = (tkr_u in held_tickers) or (tkr_u in led_pos) or (isin.upper() in led_pos)
        flags: list[str] = []
        if ins_net is not None and ins_net < 0:
            flags.append("INSIDER_SELL")
            insider_flagged += 1
        elif ins_net is not None and ins_net > 0:
            flags.append("INSIDER_BUY")
            insider_flagged += 1
        if adv_m < 2.0:
            flags.append("THIN_ADV")
            thin_adv += 1
        if is_held:
            flags.append("HELD")

        lb_ts = last_bar.get(isin)
        price_age = data_lag + max(0, t_live_idx - session_idx_map[pd.Timestamp(lb_ts)]) if lb_ts is not None and pd.Timestamp(lb_ts) in session_idx_map else 999
        is_stale = price_age > max_price_age_sessions
        if is_stale:
            flags.append("STALE_PRICE")
            stale_blocked_cnt += 1

        ev_label, ev_date, n_cnt, n_head, n_sent = _overlay_flags(tkr_u, flags)
        lake_st = pit_shariah_map.get(isin, "UNKNOWN")
        if lake_st == "PASS":
            sh_status, debt_pct, cash_pct = "PASS", None, None
        elif lake_st == "FAIL_LAKE":
            sh_status, debt_pct, cash_pct = "FAIL_LAKE", None, None
        elif tv_r:
            sh_status, debt_pct, cash_pct = _shariah_proxy(tv_r)
        else:
            sh_status, debt_pct, cash_pct = "UNKNOWN", None, None
        if sh_status == "PASS":
            shariah_pass_cnt += 1
        qual4 = _quality_score_4(tv_r)

        px = float(c_ff.loc[t_live, isin])
        px_dec = Decimal(str(px))
        wt_frac = float(w_hrp.get(isin, 0.0))
        sec_label = sectors_map.get(isin) or (str(tv_r["sector"]) if tv_r.get("sector") else "Unclassified")

        cur_sh = led_pos.get(tkr_u, led_pos.get(isin.upper(), 0))
        held_val_egp += cur_sh * px

        target_egp_dec = spendable_target_dec * Decimal(str(wt_frac))
        is_liq_capped = False
        if eff_adv_cap_pct < 99.999 and adv_egp_val > 0 and px_dec > Decimal("0"):
            max_ord_egp = Decimal(str(adv_egp_val)) * adv_cap_frac
            if mode == "target" and target_egp_dec > max_ord_egp:
                target_egp_dec = max_ord_egp
                is_liq_capped = True

        if px_dec > Decimal("0") and target_egp_dec >= px_dec and not (mode == "target" and is_stale):
            shares = int((target_egp_dec / px_dec).to_integral_value(rounding=ROUND_FLOOR))
            # Ensure target notional + fee respects per-row capped budget
            while shares > 0:
                notional_d = Decimal(shares) * px_dec
                if notional_d + fee_fn("BUY", shares, px_dec, t_live_d) <= target_egp_dec + Decimal("0.01"):
                    break
                shares -= 1
        else:
            shares = 0

        sel_meta.append({
            "isin": isin, "tkr": tkr, "tkr_u": tkr_u, "name": name, "tv_r": tv_r,
            "adv_egp_val": adv_egp_val, "adv_m": adv_m, "ins_net": ins_net, "flags": flags,
            "price_age": price_age, "is_stale": is_stale, "is_liq_capped": is_liq_capped,
            "ev_label": ev_label, "ev_date": ev_date, "n_cnt": n_cnt, "n_head": n_head, "n_sent": n_sent,
            "sh_status": sh_status, "debt_pct": debt_pct, "cash_pct": cash_pct, "qual4": qual4,
            "px": px, "px_dec": px_dec, "wt_frac": wt_frac, "sec_label": sec_label,
            "cur_sh": cur_sh, "shares": shares,
            "last_bar_date": str(pd.Timestamp(lb_ts if lb_ts is not None else t_live).date()),
        })

    # Post-rounding sector-cap enforcement and fee-inclusive budget feasibility in target mode
    if mode == "target" and sel_meta and spendable_target_dec > Decimal("0"):
        distinct_secs = {r["sec_label"] for r in sel_meta if r["shares"] > 0}
        if len(distinct_secs) > 1 and float(max_sector_pct) < 99.9:
            n_secs = len(distinct_secs)
            req_sec_frac = Decimal(str(max_sector_pct)) / Decimal("100")
            # When n_secs * max_sector_pct <= 100 (e.g. 3 sectors at 30%), exact integer trimming on shrinking tot_alloc
            # causes discrete share cascades; enforce fixed-budget cap using lifted floor (matching _cap_sector_weights).
            if req_sec_frac * Decimal(n_secs) <= Decimal("1.02"):
                max_sec_budget = max(req_sec_frac, (Decimal("1") / Decimal(n_secs)) + Decimal("1e-3")) * spendable_target_dec
                sec_totals_b: dict[str, Decimal] = {}
                for r in sel_meta:
                    if r["shares"] > 0:
                        sec_totals_b[r["sec_label"]] = sec_totals_b.get(r["sec_label"], Decimal("0")) + Decimal(r["shares"]) * r["px_dec"]
                for sec_k, val_s in sec_totals_b.items():
                    while val_s > max_sec_budget:
                        sec_cands = [r for r in sel_meta if r["sec_label"] == sec_k and r["shares"] > 0]
                        if not sec_cands:
                            break
                        cand = max(sec_cands, key=lambda r: Decimal(r["shares"]) * r["px_dec"])
                        cand["shares"] -= 1
                        val_s -= cand["px_dec"]
            else:
                max_iters = sum(r["shares"] for r in sel_meta) + 10
                for _ in range(max_iters):
                    tot_alloc = sum(Decimal(r["shares"]) * r["px_dec"] for r in sel_meta)
                    if tot_alloc <= Decimal("0"):
                        break
                    sec_totals: dict[str, Decimal] = {}
                    for r in sel_meta:
                        if r["shares"] > 0:
                            sec_totals[r["sec_label"]] = sec_totals.get(r["sec_label"], Decimal("0")) + Decimal(r["shares"]) * r["px_dec"]
                    breachers = [s for s, val_s in sec_totals.items() if (val_s / tot_alloc) > req_sec_frac + Decimal("1e-4")]
                    if not breachers:
                        break
                    worst_sec = max(breachers, key=lambda s: sec_totals[s])
                    cand = max(
                        [r for r in sel_meta if r["sec_label"] == worst_sec and r["shares"] > 0],
                        key=lambda r: Decimal(r["shares"]) * r["px_dec"],
                    )
                    excess_egp = sec_totals[worst_sec] - req_sec_frac * tot_alloc
                    step = max(1, min(cand["shares"], int((excess_egp / cand["px_dec"]).to_integral_value(rounding=ROUND_FLOOR)))) if cand["px_dec"] > Decimal("0") else 1
                    cand["shares"] -= step

        # Trim shares if total allocated + BUY fees exceed spendable_target_dec (proportional pre-scale then exact tail trim)
        tot_not = sum(Decimal(r["shares"]) * r["px_dec"] for r in sel_meta)
        tot_fee = sum(fee_fn("BUY", r["shares"], r["px_dec"], t_live_d) for r in sel_meta if r["shares"] > 0)
        if tot_not + tot_fee > spendable_target_dec and tot_not > Decimal("0"):
            scale = spendable_target_dec / (tot_not + tot_fee)
            for r in sel_meta:
                if r["shares"] > 0:
                    r["shares"] = int((Decimal(r["shares"]) * scale).to_integral_value(rounding=ROUND_FLOOR))
            for _ in range(len(sel_meta) * 10 + 50):
                tot_not = sum(Decimal(r["shares"]) * r["px_dec"] for r in sel_meta)
                tot_fee = sum(fee_fn("BUY", r["shares"], r["px_dec"], t_live_d) for r in sel_meta if r["shares"] > 0)
                if tot_not + tot_fee <= spendable_target_dec or tot_not <= Decimal("0"):
                    break
                cands = [r for r in sel_meta if r["shares"] > 0]
                if not cands:
                    break
                trim_r = max(cands, key=lambda r: Decimal(r["shares"]) * r["px_dec"])
                trim_r["shares"] -= 1

    allocated_dec = Decimal("0")
    total_fees_dec = Decimal("0")
    rebal_sell_dec = Decimal("0")
    rebal_sell_fees_dec = Decimal("0")
    rebal_buy_rows: list[tuple[dict[str, Any], int, Decimal]] = []

    for r in sel_meta:
        shares = r["shares"]
        px = r["px"]
        px_dec = r["px_dec"]
        cur_sh = r["cur_sh"]

        if mode == "rebalance":
            raw_delta = shares - cur_sh
            if raw_delta > 0 and r["is_stale"]:
                raw_delta = 0
            # Apply single-order ADV participation cap consistently on BOTH BUY and SELL
            if raw_delta != 0 and eff_adv_cap_pct < 99.999 and r["adv_egp_val"] > 0 and px_dec > Decimal("0"):
                max_delta_sh = int(((Decimal(str(r["adv_egp_val"])) * adv_cap_frac) / px_dec).to_integral_value(rounding=ROUND_FLOOR))
                if raw_delta > 0 and raw_delta > max_delta_sh:
                    raw_delta = max_delta_sh
                    r["is_liq_capped"] = True
                elif raw_delta < 0 and abs(raw_delta) > max_delta_sh:
                    raw_delta = -max_delta_sh
                    r["is_liq_capped"] = True

            raw_notional = Decimal(abs(raw_delta)) * px_dec
            if raw_delta == 0 or raw_notional < min_trade_dec:
                r["action"], r["delta_shares"], r["tr_notional"], r["tr_fee"] = "HOLD", 0, 0.0, 0.0
                r["shares"] = cur_sh
            elif raw_delta < 0:
                sell_fee_d = fee_fn("SELL", abs(raw_delta), px_dec, t_live_d)
                r["action"] = "SELL"
                r["delta_shares"] = raw_delta
                r["tr_notional"] = float(raw_notional.quantize(Decimal("0.01")))
                r["tr_fee"] = float(sell_fee_d)
                rebal_sell_dec += raw_notional
                rebal_sell_fees_dec += sell_fee_d
                r["shares"] = cur_sh + raw_delta
            else:
                r["action"] = "BUY"
                r["delta_shares"] = raw_delta
                rebal_buy_rows.append((r, raw_delta, px_dec))
        else:
            actual_dec = (Decimal(shares) * px_dec).quantize(Decimal("0.01"))
            est_fee_dec = fee_fn("BUY", shares, px_dec, t_live_d) if shares > 0 else Decimal("0")
            r["actual_egp"] = float(actual_dec)
            r["est_fee_egp"] = float(est_fee_dec)
            allocated_dec += actual_dec
            total_fees_dec += est_fee_dec
            r["action"], r["delta_shares"], r["tr_notional"], r["tr_fee"] = "TARGET", shares, float(actual_dec), float(est_fee_dec)
            if r["is_liq_capped"]:
                r["flags"].append("LIQUIDITY_CAPPED")
                liq_capped_cnt += 1

    # Also include held positions outside Selected Top-N (for EXIT sizing in rebalance AND accurate held_val_egp in target)
    exit_meta: list[dict[str, Any]] = []
    if led_pos:
        tkr_to_isin = {str(r["ticker"]).upper(): idx for idx, r in sec_df.iterrows() if r["ticker"]}
        for h_key, cur_sh in sorted(led_pos.items()):
            if h_key in seen_tickers:
                continue
            isin = h_key if h_key in sec_df.index else tkr_to_isin.get(h_key, h_key)
            tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else h_key
            tkr_u = tkr.upper()
            name = str(sec_df.at[isin, "name"]) if isin in sec_df.index else tkr
            tv_r = tv_map.get(tkr_u, {})
            px = (
                float(c_ff.at[t_live, isin])
                if (isin in c_ff.columns and pd.notna(c_ff.at[t_live, isin]))
                else (0.0 if is_explicit_pit else (_f(tv_r.get("close")) or 0.0))
            )
            px_dec = Decimal(str(px))
            held_not_dec = (Decimal(cur_sh) * px_dec).quantize(Decimal("0.01")) if px > 0 else Decimal("0")
            held_val_egp += float(held_not_dec)
            if mode != "rebalance":
                continue

            lb_ts = last_bar.get(isin)
            p_age = data_lag + max(0, t_live_idx - session_idx_map[pd.Timestamp(lb_ts)]) if lb_ts is not None and pd.Timestamp(lb_ts) in session_idx_map else 999
            ex_is_stale = p_age > max_price_age_sessions
            adv_val_e = float(mv60_ff.at[t_live, isin]) if (isin in mv60_ff.columns and pd.notna(mv60_ff.at[t_live, isin])) else 0.0
            wait_change = isin in too_new and _screened_out(isin) is None      # unrankable for now is not a reason to sell
            exit_sh = 0 if wait_change else cur_sh
            ex_liq_capped = False
            if eff_adv_cap_pct < 99.999 and adv_val_e > 0 and px_dec > Decimal("0"):
                max_exit_sh = int(((Decimal(str(adv_val_e)) * adv_cap_frac) / px_dec).to_integral_value(rounding=ROUND_FLOOR))
                if exit_sh > max_exit_sh:
                    exit_sh = max_exit_sh
                    ex_liq_capped = True

            tr_not_dec = (Decimal(exit_sh) * px_dec).quantize(Decimal("0.01")) if (px > 0 and exit_sh > 0) else Decimal("0")
            tr_fee_dec = fee_fn("SELL", exit_sh, px_dec, t_live_d) if tr_not_dec > 0 else Decimal("0")
            rebal_sell_dec += tr_not_dec
            rebal_sell_fees_dec += tr_fee_dec
            ex_flags = ["HELD", "SHARE_COUNT_CHANGED" if wait_change else "EXIT"]
            if ex_liq_capped:
                ex_flags.append("LIQUIDITY_CAPPED")
                liq_capped_cnt += 1
            ev_label, ev_date, n_cnt, n_head, n_sent = _overlay_flags(tkr_u, ex_flags)
            lake_st_e = pit_shariah_map.get(isin, "UNKNOWN")
            if lake_st_e == "PASS":
                sh_status, debt_pct, cash_pct = "PASS", None, None
            elif lake_st_e == "FAIL_LAKE":
                sh_status, debt_pct, cash_pct = "FAIL_LAKE", None, None
            elif tv_r:
                sh_status, debt_pct, cash_pct = _shariah_proxy(tv_r)
            else:
                sh_status, debt_pct, cash_pct = "UNKNOWN", None, None
            qual4 = _quality_score_4(tv_r)
            avg_c = cost_map.get(tkr_u) if cur_sh > 0 else None
            unrl_egp = round((px - avg_c) * cur_sh, 2) if avg_c is not None and cur_sh > 0 else None
            unrl_pct = round(((px / avg_c) - 1.0) * 100.0, 2) if avg_c is not None and avg_c > 0 and cur_sh > 0 else None
            exit_meta.append({
                "isin": isin, "tkr": tkr, "name": name, "last_bar_date": str(pd.Timestamp(lb_ts if lb_ts is not None else t_live).date()),
                "sector": str(tv_r["sector"]) if tv_r.get("sector") else None, "px": px,
                "pct52": round(float(h52_ff.at[t_live, isin]) * 100.0, 2) if (isin in h52_ff.columns and pd.notna(h52_ff.at[t_live, isin])) else 0.0,
                "m12": round(float(m12_ff.at[t_live, isin]) * 100.0, 2) if (isin in m12_ff.columns and pd.notna(m12_ff.at[t_live, isin])) else 0.0,
                "v60": round(float(v60_ff.at[t_live, isin]) * math.sqrt(252.0) * 100.0, 2) if (isin in v60_ff.columns and pd.notna(v60_ff.at[t_live, isin])) else 0.0,
                "dv60": round(float(dv60_ff.at[t_live, isin]) * math.sqrt(252.0) * 100.0, 2) if (isin in dv60_ff.columns and pd.notna(dv60_ff.at[t_live, isin])) else 0.0,
                "adv_m": round(adv_val_e / 1e6, 2), "tv_r": tv_r, "mf": round(float(mf_score.get(isin, 0.0)), 2),
                "hdlv": round(float(hdlv_score.get(isin, 0.0)), 2), "ex_flags": ex_flags, "cur_sh": cur_sh,
                "delta_sh": -exit_sh, "target_sh": cur_sh - exit_sh,
                "tr_not": float(tr_not_dec), "tr_fee": float(tr_fee_dec),
                "ev_label": ev_label, "ev_date": ev_date, "n_cnt": n_cnt, "n_head": n_head, "n_sent": n_sent,
                "sh_status": sh_status, "debt_pct": debt_pct, "cash_pct": cash_pct, "qual4": qual4,
                "avg_c": avg_c, "unrl_egp": unrl_egp, "unrl_pct": unrl_pct,
                "price_age": p_age, "is_stale": ex_is_stale, "ex_liq_capped": ex_liq_capped,
                "action": "HOLD" if wait_change else "EXIT",
            })

    # Rebalance cash-feasibility constraint: BUYs + fees <= settled cash + net executable SELL/EXIT proceeds - cash reserve
    rebal_buy_dec = Decimal("0")
    rebal_buy_fees_dec = Decimal("0")
    rebal_cash_budget_dec = Decimal("0")
    scanner_cash_constrained = False
    if mode == "rebalance":
        ledger_equity_for_buf = Decimal(str(held_val_egp)) + Decimal(str(ledger_cash_egp))
        cash_reserve_dec = (max(ledger_equity_for_buf, Decimal(str(capital_egp))) * cash_buf_frac).quantize(Decimal("0.01"))
        rebal_cash_budget_dec = max(
            Decimal("0"),
            Decimal(str(ledger_cash_egp)) + (rebal_sell_dec - rebal_sell_fees_dec) - cash_reserve_dec,
        )
        cur_buys = [(r, sh, px_d) for r, sh, px_d in rebal_buy_rows]
        tot_b = sum(Decimal(sh) * px_d for _, sh, px_d in cur_buys)
        tot_bf = sum(fee_fn("BUY", sh, px_d, t_live_d) for _, sh, px_d in cur_buys if sh > 0)
        if tot_b + tot_bf > rebal_cash_budget_dec and cur_buys:
            scanner_cash_constrained = True
            ratio = (rebal_cash_budget_dec / (tot_b + tot_bf)) if (tot_b + tot_bf) > Decimal("0") else Decimal("0")
            scaled_rows: list[list[Any]] = []
            for r, orig_sh, px_d in cur_buys:
                new_sh = int((Decimal(orig_sh) * ratio).to_integral_value(rounding=ROUND_FLOOR))
                r["cash_constrained"] = new_sh < orig_sh
                scaled_rows.append([r, new_sh, px_d])
            for _ in range(len(scaled_rows) * 10 + 50):
                b_not = sum(Decimal(x[1]) * x[2] for x in scaled_rows if x[1] > 0)
                b_fee = sum(fee_fn("BUY", x[1], x[2], t_live_d) for x in scaled_rows if x[1] > 0)
                if b_not + b_fee <= rebal_cash_budget_dec:
                    break
                cands = [x for x in scaled_rows if x[1] > 0]
                if not cands:
                    break
                heaviest = max(cands, key=lambda x: Decimal(x[1]) * x[2])
                heaviest[1] -= 1
                heaviest[0]["cash_constrained"] = True
            for r, new_sh, px_d in scaled_rows:
                not_d = (Decimal(new_sh) * px_d).quantize(Decimal("0.01"))
                if new_sh <= 0 or not_d < min_trade_dec:
                    r["action"], r["delta_shares"], r["tr_notional"], r["tr_fee"] = "HOLD", 0, 0.0, 0.0
                    r["shares"] = r["cur_sh"]
                    r["cash_constrained"] = True
                else:
                    fee_d = fee_fn("BUY", new_sh, px_d, t_live_d)
                    r["action"] = "BUY"
                    r["delta_shares"] = new_sh
                    r["tr_notional"] = float(not_d)
                    r["tr_fee"] = float(fee_d)
                    r["shares"] = r["cur_sh"] + new_sh
                    rebal_buy_dec += not_d
                    rebal_buy_fees_dec += fee_d
        else:
            for r, orig_sh, px_d in cur_buys:
                not_d = (Decimal(orig_sh) * px_d).quantize(Decimal("0.01"))
                fee_d = fee_fn("BUY", orig_sh, px_d, t_live_d)
                r["tr_notional"] = float(not_d)
                r["tr_fee"] = float(fee_d)
                r["shares"] = r["cur_sh"] + orig_sh
                rebal_buy_dec += not_d
                rebal_buy_fees_dec += fee_d

        allocated_dec = Decimal("0")
        total_fees_dec = rebal_buy_fees_dec + rebal_sell_fees_dec
        for r in sel_meta:
            actual_d = (Decimal(r["shares"]) * r["px_dec"]).quantize(Decimal("0.01"))
            r["actual_egp"] = float(actual_d)
            r["est_fee_egp"] = r["tr_fee"]
            allocated_dec += actual_d
            if r["is_liq_capped"]:
                r["flags"].append("LIQUIDITY_CAPPED")
                liq_capped_cnt += 1
            if r.get("cash_constrained"):
                r["flags"].append("CASH_CAPPED")

    # Assemble out_rows and sector weights from actual final shares
    sector_wt_acc: dict[str, float] = {}
    tot_final_pos_egp = sum(Decimal(r["shares"]) * r["px_dec"] for r in sel_meta if r["shares"] > 0)
    for r in sel_meta:
        isin = r["isin"]
        tkr_u = r["tkr_u"]
        tv_r = r["tv_r"]
        px = r["px"]
        cur_sh = r["cur_sh"]
        if tot_final_pos_egp > Decimal("0"):
            eff_wt_pct = float((Decimal(r["shares"]) * r["px_dec"] / tot_final_pos_egp) * Decimal("100"))
        else:
            eff_wt_pct = r["wt_frac"] * 100.0
        sector_wt_acc[r["sec_label"]] = round(sector_wt_acc.get(r["sec_label"], 0.0) + eff_wt_pct, 2)

        mcap_raw = _f(mcap_df.at[isin, "mcap"]) if isin in mcap_df.index else _f(tv_r.get("market_cap_basic"))
        mcap_b = round(mcap_raw / 1e9, 2) if mcap_raw is not None else None
        div_y = _f(tv_r.get("dividend_yield_recent"))
        roe = _f(tv_r.get("return_on_equity"))
        avg_c = cost_map.get(tkr_u) if cur_sh > 0 else None
        unrl_egp = round((px - avg_c) * cur_sh, 2) if avg_c is not None and cur_sh > 0 else None
        unrl_pct = round(((px / avg_c) - 1.0) * 100.0, 2) if avg_c is not None and avg_c > 0 and cur_sh > 0 else None
        out_rows.append(A.LakehouseAlphaRow(
            isin=isin, ticker=r["tkr"], name=r["name"],
            last_bar_date=r["last_bar_date"],
            sector=str(tv_r["sector"]) if tv_r.get("sector") else None,
            close=round(px, 2),
            pct_of_52w_high=round(float(h52_ff.loc[t_live, isin]) * 100.0, 2),
            mom_12_1_pct=round(float(m12_ff.loc[t_live, isin]) * 100.0 if pd.notna(m12_ff.loc[t_live, isin]) else 0.0, 2),
            vol_60d_ann_pct=round(float(v60_ff.loc[t_live, isin]) * math.sqrt(252.0) * 100.0, 2),
            down_vol_ann_pct=round(float(dv60_ff.loc[t_live, isin]) * math.sqrt(252.0) * 100.0, 2),
            med_adv_egp_m=round(r["adv_m"], 2),
            market_cap_egp_b=mcap_b,
            pe_ttm=round(_f(tv_r.get("price_earnings_ttm")), 2) if _f(tv_r.get("price_earnings_ttm")) is not None else None,
            pb_fq=round(_f(tv_r.get("price_book_fq")), 2) if _f(tv_r.get("price_book_fq")) is not None else None,
            roe_pct=round(roe, 2) if roe is not None else None,
            div_yield_pct=round(div_y, 2) if div_y is not None else None,
            mf_score=round(float(mf_score.loc[isin]), 2),
            hdlv_score=round(float(hdlv_score.loc[isin]), 2),
            hrp_weight_pct=round(eff_wt_pct, 2),
            insider_net_shares=round(r["ins_net"], 0) if r["ins_net"] is not None else None,
            sent_tilt=round(float(sent_df.at[isin, "sent_tilt"]), 3) if isin in sent_df.index and pd.notna(sent_df.at[isin, "sent_tilt"]) else None,
            flags=r["flags"],
            target_shares=r["shares"],
            actual_egp=r["actual_egp"],
            est_fee_egp=r["est_fee_egp"],
            held_in_aer=(tkr_u in held_tickers) or (tkr_u in led_pos) or (isin.upper() in led_pos),
            current_shares=cur_sh,
            delta_shares=r["delta_shares"],
            action=r["action"],
            trade_notional_egp=r["tr_notional"],
            trade_fee_egp=r["tr_fee"],
            upcoming_event=r["ev_label"],
            upcoming_event_date=r["ev_date"],
            material_news_count=r["n_cnt"],
            latest_news_headline=r["n_head"],
            latest_news_sentiment=r["n_sent"],
            debt_to_mcap_pct=r["debt_pct"],
            cash_to_mcap_pct=r["cash_pct"],
            shariah_proxy=r["sh_status"],
            quality_score_4=r["qual4"],
            avg_cost_egp=avg_c,
            unrealized_pnl_egp=unrl_egp,
            unrealized_pnl_pct=unrl_pct,
            price_age_sessions=r["price_age"],
            stale_blocked=r["is_stale"],
            liquidity_capped=r["is_liq_capped"],
            cash_constrained=bool(r.get("cash_constrained", False)),
        ))

    for ex in exit_meta:
        tv_r = ex["tv_r"]
        out_rows.append(A.LakehouseAlphaRow(
            isin=ex["isin"], ticker=ex["tkr"], name=ex["name"],
            last_bar_date=ex["last_bar_date"],
            sector=ex["sector"],
            close=round(ex["px"], 2),
            pct_of_52w_high=ex["pct52"],
            mom_12_1_pct=ex["m12"],
            vol_60d_ann_pct=ex["v60"],
            down_vol_ann_pct=ex["dv60"],
            med_adv_egp_m=ex["adv_m"],
            pe_ttm=round(_f(tv_r.get("price_earnings_ttm")), 2) if _f(tv_r.get("price_earnings_ttm")) is not None else None,
            pb_fq=round(_f(tv_r.get("price_book_fq")), 2) if _f(tv_r.get("price_book_fq")) is not None else None,
            roe_pct=round(_f(tv_r.get("return_on_equity")), 2) if _f(tv_r.get("return_on_equity")) is not None else None,
            div_yield_pct=round(_f(tv_r.get("dividend_yield_recent")), 2) if _f(tv_r.get("dividend_yield_recent")) is not None else None,
            mf_score=ex["mf"],
            hdlv_score=ex["hdlv"],
            hrp_weight_pct=0.0,
            flags=ex["ex_flags"],
            target_shares=ex.get("target_sh", 0),
            actual_egp=round(ex.get("target_sh", 0) * ex["px"], 2),
            est_fee_egp=ex["tr_fee"],
            held_in_aer=True,
            current_shares=ex["cur_sh"],
            delta_shares=ex.get("delta_sh", -ex["cur_sh"]),
            action=ex["action"],
            trade_notional_egp=ex["tr_not"],
            trade_fee_egp=ex["tr_fee"],
            upcoming_event=ex["ev_label"],
            upcoming_event_date=ex["ev_date"],
            material_news_count=ex["n_cnt"],
            latest_news_headline=ex["n_head"],
            latest_news_sentiment=ex["n_sent"],
            debt_to_mcap_pct=ex["debt_pct"],
            cash_to_mcap_pct=ex["cash_pct"],
            shariah_proxy=ex["sh_status"],
            quality_score_4=ex["qual4"],
            avg_cost_egp=ex["avg_c"],
            unrealized_pnl_egp=ex["unrl_egp"],
            unrealized_pnl_pct=ex["unrl_pct"],
            price_age_sessions=ex["price_age"],
            stale_blocked=ex["is_stale"],
            liquidity_capped=ex["ex_liq_capped"],
            cash_constrained=False,
        ))

    # Populate current_weight_pct, aggregate unrealized P&L, and held-stock risk alerts
    dd_min_high_pct = max(50.0, 100.0 - abs(float(alert_drawdown_52w_pct)))
    stop_loss_pct = -abs(float(alert_stop_loss_pct))
    tracker_unrl = 0.0
    old_data = [
        f"OLD DATA: the newest prices are from {t_live_d}, {data_lag} trading days behind {newest_session}. The regime, ranking and "
        f"order sizes may be wrong{'; BUYs are blocked' if data_lag > max_price_age_sessions else ''}. Refresh before acting (or the exchange was closed on days this app does not know)."
    ] if data_lag >= 2 else []                      # 1 is normal between the close and the nightly refresh
    risk_alerts: list[str] = [*old_data, *ledger_warnings, *shariah_alert]
    for row in out_rows:
        if row.current_shares > 0:
            if held_val_egp > 0:
                row.current_weight_pct = round((row.current_shares * row.close / held_val_egp) * 100.0, 2)
            if row.unrealized_pnl_egp is not None:
                tracker_unrl += row.unrealized_pnl_egp
            if row.isin in too_new:
                risk_alerts.append(f"{row.ticker}: its share count changed on {share_changes[row.isin]} (bonus, rights or split, ratio unknown). "
                                   "Check your shares and cost; the loss shown may not be real")
            elif row.unrealized_pnl_pct is not None and row.unrealized_pnl_pct <= stop_loss_pct:
                changed = f" (its share count changed on {share_changes[row.isin]}; check your shares and cost)" if row.isin in share_changes else ""
                risk_alerts.append(f"{row.ticker}: P&L {row.unrealized_pnl_pct:.1f}%{changed}")
            if 0 < row.pct_of_52w_high < dd_min_high_pct:
                risk_alerts.append(f"{row.ticker}: -{round(100.0 - row.pct_of_52w_high, 1)}% off 52W high")
            if row.action == "EXIT":
                risk_alerts.append(f"{row.ticker}: EXIT signal (dropped from Top-N)")
            if "INSIDER_SELL" in row.flags:
                risk_alerts.append(f"{row.ticker}: net insider selling")
            if "EX_DIV" in row.flags and row.upcoming_event:
                risk_alerts.append(f"{row.ticker}: upcoming {row.upcoming_event}")
        if row.stale_blocked and (data_lag <= max_price_age_sessions or row.price_age_sessions - data_lag > max_price_age_sessions):   # else OLD DATA says it
            risk_alerts.append(f"{row.ticker}: STALE_PRICE ({row.price_age_sessions} sessions old — BUYs blocked)")

    rebal_buy = float(rebal_buy_dec.quantize(Decimal("0.01")))
    rebal_sell = float(rebal_sell_dec.quantize(Decimal("0.01")))
    rebal_fees = float((rebal_buy_fees_dec + rebal_sell_fees_dec).quantize(Decimal("0.01")))
    allocated_egp_total = float(allocated_dec.quantize(Decimal("0.01")))
    total_fees_egp = float(total_fees_dec.quantize(Decimal("0.01")))
    ledger_equity = round(held_val_egp + float(ledger_cash_egp), 2)
    rebal_net_cash = round(rebal_sell - rebal_buy - rebal_fees, 2)
    denom = max(ledger_equity, float(capital_egp), 1.0)
    rebal_turnover = round(((rebal_buy + rebal_sell) / (2.0 * denom)) * 100.0, 2)
    ledger_note = (
        "No positions in Ledger or Portfolio Tracker — showing initial build orders from cash."
        if not led_pos
        else (
            f"Diffed against {len(led_pos)} Portfolio Tracker positions (cash {ledger_cash_egp:,.0f} EGP)."
            if ledger_source == "scanner_portfolio"
            else f"Diffed against {len(led_pos)} recorded ledger positions (cash {ledger_cash_egp:,.0f} EGP)."
        )
    )

    res = A.LakehouseAlphaScanner(
        label=LABEL, snapshot_id=m["snapshot_id"], snapshot_sha256=m["snapshot_sha256"],
        as_of_date=str(t_live.date()), universe_count=int(len(top75)), top_n=len(out_rows),
        sort=sort, min_adv_egp=float(min_adv_egp), capital_egp=round(float(capital_egp), 2),
        equity_budget_egp=round(equity_budget, 2), tbill_hedge_egp=tbill_hedge, gold_hedge_egp=gold_hedge,
        allocated_egp=allocated_egp_total,
        residual_cash_egp=round(max(0.0, equity_budget - allocated_egp_total - total_fees_egp), 2),
        est_total_fees_egp=total_fees_egp,
        max_sector_pct=float(max_sector_pct), exclude_insider_sell=exclude_insider_sell,
        exclude_thin_adv=exclude_thin_adv, excluded_insider_count=excluded_insider,
        excluded_thin_count=excluded_thin,
        sector_weights=dict(sorted(sector_wt_acc.items(), key=lambda kv: kv[1], reverse=True)),
        regime_bm_above_10m_sma=bm_above_10m, regime_bm_sma_dist_pct=bm_sma_dist_pct,
        regime_breadth_126_pct=round(breadth_pct, 1),
        regime_note=regime_note, insider_flagged_count=insider_flagged, thin_adv_count=thin_adv,
        tv_matched_count=tv_matched,
        mode=mode, min_trade_egp=float(min_trade_egp), shariah_only=bool(shariah_only),
        ledger_positions_count=len(led_pos), ledger_equity_egp=ledger_equity,
        ledger_cash_egp=round(float(ledger_cash_egp), 2), ledger_note=ledger_note,
        rebalance_buy_egp=rebal_buy, rebalance_sell_egp=rebal_sell,
        rebalance_net_cash_egp=rebal_net_cash, rebalance_fees_egp=rebal_fees,
        rebalance_turnover_pct=rebal_turnover,
        upcoming_events_count=upcoming_events_cnt, material_news_flagged_count=mat_news_cnt,
        shariah_pass_count=shariah_pass_cnt, excluded_tickers=excl_list,
        ledger_source=ledger_source, regime_series=regime_series,
        tracker_market_value_egp=round(held_val_egp, 2),
        tracker_unrealized_pnl_egp=round(tracker_unrl, 2),
        tracker_realized_pnl_egp=round(float(realized_pnl_egp), 2),
        tracker_fees_paid_egp=round(float(fees_paid_egp), 2),
        fee_profile_id=resolved_fee_profile,
        max_adv_participation_pct=round(eff_adv_cap_pct, 2),
        max_price_age_sessions=int(max_price_age_sessions),
        data_lag_sessions=data_lag, newest_session=str(newest_session) if newest_session else None, background_note=background,
        cash_buffer_pct=round(float(cash_buffer_pct), 2),
        rebalance_cash_budget_egp=round(float(rebal_cash_budget_dec), 2),
        cash_constrained=scanner_cash_constrained,
        stale_blocked_count=stale_blocked_cnt,
        liquidity_capped_count=liq_capped_cnt,
        risk_alerts=risk_alerts, rows=out_rows,
    )
    _cache_put(_ALPHA_CACHE, cache_key, res)
    return res


def alpha_csv(scanner: A.LakehouseAlphaScanner) -> bytes:
    cols = list(A.LakehouseAlphaRow.model_fields)
    df = pd.DataFrame([r.model_dump() for r in scanner.rows], columns=cols)
    if "flags" in df.columns:
        df["flags"] = df["flags"].apply(lambda fs: ";".join(fs) if fs else "")
    return df.to_csv(index=False).encode("utf-8")


def alpha_backtest_csv(bt: A.LakehouseAlphaBacktest) -> bytes:
    cols = list(A.BacktestCurvePoint.model_fields)
    df = pd.DataFrame([p.model_dump() for p in bt.curve], columns=cols)
    return df.to_csv(index=False).encode("utf-8")


def alpha_backtest(
    *,
    sort: str = "mf_hrp",
    top_n: int = 30,
    min_adv_egp: float = 500_000.0,
    max_sector_pct: float = 30.0,
    shariah_only: bool = False,
    hedge_mode: str = "sma10_50_50",
    rt_cost_bps: float = 100.0,
    fee_profile_id: str | None = None,
    slippage_bps: float = 0.0,
    max_adv_participation_pct: float = 10.0,
    capital_egp: float = 1_000_000.0,
    settlement_sessions: int = 2,
    fill_basis: str = "next_close",
    start_date: date | None = None,
    end_date: date | None = None,
    knowledge_ts: datetime | None = None,
    exclude_tickers: Sequence[str] | None = None,
    sectors: dict[str, str] | None = None,
    enrichment_home: Path | None = None,
    mode_env: str = "real",
    home_dir: Path | None = None,
) -> A.LakehouseAlphaBacktest:
    """Strictly causal execution-replay walk-forward backtest across Nominal / Real / USD."""
    if sort not in ("mf_hrp", "hdlv_hrp"):
        raise ValueError("sort must be 'mf_hrp' or 'hdlv_hrp'")
    if hedge_mode not in ("sma10_50_50", "none", "breadth50_tbill"):
        raise ValueError("hedge_mode must be 'sma10_50_50', 'none', or 'breadth50_tbill'")
    if not 5 <= top_n <= 75:
        raise ValueError("top_n must be between 5 and 75")
    if not 5.0 <= max_sector_pct <= 100.0:
        raise ValueError("max_sector_pct must be between 5 and 100")
    for fname, fval in (
        ("max_sector_pct", max_sector_pct),
        ("min_adv_egp", min_adv_egp),
        ("rt_cost_bps", rt_cost_bps),
        ("slippage_bps", slippage_bps),
        ("max_adv_participation_pct", max_adv_participation_pct),
        ("capital_egp", capital_egp),
    ):
        if isinstance(fval, bool) or not math.isfinite(float(fval)):
            raise ValueError(f"{fname} must be a finite number")

    _, resolved_profile = resolve_fee_fn(fee_profile_id, rt_cost_bps=rt_cost_bps if not fee_profile_id else None)
    eff_rt_cost_bps = float(rt_cost_bps) if resolved_profile == "custom_bps" else 0.0
    h = home(mode=mode_env, home_dir=home_dir)
    snap = Lakehouse(h)._latest_snapshot()
    if snap is None:
        raise Unavailable("no research snapshot yet")
    m = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    eff_kt = knowledge_ts
    if eff_kt is None and end_date is not None:
        eff_kt = datetime.combine(end_date, dt_time(23, 59, 59), tzinfo=timezone.utc)
    elif eff_kt is None:
        eff_kt = _parse_kt_iso(m.get("knowledge_ts"))

    excl_list = sorted({str(t).strip().upper() for t in (exclude_tickers or ()) if str(t).strip()})
    eff_enrich = Path(enrichment_home) if enrichment_home is not None else (DEFAULT_ENRICHMENT if mode_env == "real" else None)
    tv_file = (eff_enrich / "tradingview_egypt_fundamentals.json") if eff_enrich is not None else None
    tv_mtime = tv_file.stat().st_mtime if (tv_file is not None and tv_file.is_file()) else 0.0
    db_sig = _lake_db_sig(h)
    sec_sig = tuple(sorted((sectors or {}).items()))
    cache_key = (
        mode_env, str(h), m["snapshot_id"], db_sig, sort, top_n, float(min_adv_egp), float(max_sector_pct),
        bool(shariah_only), hedge_mode, float(rt_cost_bps), resolved_profile, float(slippage_bps),
        float(max_adv_participation_pct), float(capital_egp), int(settlement_sessions), fill_basis,
        str(start_date or ""), str(end_date or ""), eff_kt.isoformat() if eff_kt else "",
        sec_sig, tuple(excl_list), str(eff_enrich or ""), tv_mtime,
    )
    cached_bt = _cache_get(_BACKTEST_CACHE, cache_key)
    if cached_bt is not None:
        return cached_bt

    ret = pl.read_parquet(snap / "returns.parquet")
    ret = ret.select("isin", pl.col("trade_date").cast(pl.Date), "close", "split_factor", "dividend", "ret_nominal", share_break_flag(ret.columns))
    con_schema = pl.read_parquet_schema(snap / "consensus.parquet")
    con_cols = ["isin", "trade_date", "volume", *(["open"] if "open" in con_schema else [])]
    con_pq = pl.read_parquet(snap / "consensus.parquet").select(con_cols).with_columns(pl.col("trade_date").cast(pl.Date))
    df = ret.join(con_pq, on=["isin", "trade_date"], how="left").with_columns(
        pl.col("volume").fill_null(0.0),
        (pl.col("close") * pl.col("volume").fill_null(0.0)).alias("val_traded"),
        (((pl.col("ret_nominal").abs() > 0.28) & (pl.col("split_factor").fill_null(1.0) == 1.0))
         | (pl.col("ret_nominal") < -0.50) | (pl.col("ret_nominal") > 1.50)).alias("is_artifact"),
    ).with_columns(
        pl.when(pl.col("is_artifact")).then(None).otherwise(pl.col("ret_nominal")).alias("r_nom"),
    ).sort(["isin", "trade_date"])

    tv_map, tv_fetched_at = _load_tv_ratios_with_ts(enrichment_home, mode=mode_env, knowledge_ts=eff_kt)
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        rep = run_causal_alpha_replay(
            con=con,
            bars_df=df,
            sort=sort,
            top_n=top_n,
            min_adv_egp=min_adv_egp,
            max_sector_pct=max_sector_pct,
            shariah_only=shariah_only,
            hedge_mode=hedge_mode,
            rt_cost_bps=rt_cost_bps,
            fee_profile_id=fee_profile_id,
            slippage_bps=slippage_bps,
            max_adv_participation_pct=max_adv_participation_pct,
            capital_egp=capital_egp,
            settlement_sessions=settlement_sessions,
            fill_basis=fill_basis,
            start_date=start_date,
            end_date=end_date,
            knowledge_ts=eff_kt,
            exclude_tickers=excl_list,
            tv_map=tv_map,
            tv_fetched_at=tv_fetched_at,
            sectors=sectors,
            shariah_proxy_fn=_shariah_proxy,
        )

    out = A.LakehouseAlphaBacktest(
        label=LABEL,
        snapshot_id=m["snapshot_id"],
        start_date=rep.start_date,
        end_date=rep.end_date,
        months=rep.months,
        sort=sort,
        top_n=top_n,
        max_sector_pct=float(max_sector_pct),
        shariah_only=bool(shariah_only),
        hedge_mode=hedge_mode,
        rt_cost_bps=eff_rt_cost_bps,
        fee_profile_id=rep.fee_profile_id,
        slippage_bps=rep.slippage_bps,
        max_adv_participation_pct=rep.max_adv_participation_pct,
        settlement_sessions=rep.settlement_sessions,
        fill_basis=rep.fill_basis,
        total_fees_egp=rep.total_fees_egp,
        unfilled_orders_count=rep.unfilled_orders_count,
        liquidity_capped_orders_count=rep.liquidity_capped_orders_count,
        real_data_available=rep.real_data_available,
        usd_data_available=rep.usd_data_available,
        gold_data_available=rep.gold_data_available,
        tbill_data_available=rep.tbill_data_available,
        missing_cpi_months=rep.missing_cpi_months,
        missing_fx_months=rep.missing_fx_months,
        missing_gold_months=rep.missing_gold_months,
        missing_tbill_months=rep.missing_tbill_months,
        data_quality_warnings=rep.data_quality_warnings,
        avg_monthly_turnover_pct=rep.avg_monthly_turnover_pct,
        pct_months_hedged=rep.pct_months_hedged,
        nominal=A.BacktestMetricSet(**rep.nominal),
        real=A.BacktestMetricSet(**rep.real),
        usd=A.BacktestMetricSet(**rep.usd),
        benchmark_usd=A.BacktestMetricSet(**rep.benchmark_usd),
        curve=[
            A.BacktestCurvePoint(
                date=p.date, strat_nom=p.strat_nom, bm_nom=p.bm_nom,
                strat_real=p.strat_real, strat_usd=p.strat_usd, bm_usd=p.bm_usd,
                dd_usd_pct=p.dd_usd_pct, eq_weight=p.eq_weight,
            )
            for p in rep.curve
        ],
        annual_returns=[
            A.BacktestAnnualRow(
                year=a.year, months=a.months, strat_nom_pct=a.strat_nom_pct,
                bm_nom_pct=a.bm_nom_pct, strat_real_pct=a.strat_real_pct,
                strat_usd_pct=a.strat_usd_pct, bm_usd_pct=a.bm_usd_pct,
                alpha_usd_pct=a.alpha_usd_pct, pct_hedged=a.pct_hedged,
                real_complete=a.real_complete, usd_complete=a.usd_complete,
            )
            for a in rep.annual_returns
        ],
    )
    _cache_put(_BACKTEST_CACHE, cache_key, out)
    return out


def generate_daily_brief(
    *,
    ledger_positions: dict[str, int] | None = None,
    ledger_cash_egp: float = 0.0,
    ledger_source: str = "ledger",
    avg_costs: dict[str, float] | None = None,
    realized_pnl_egp: float = 0.0,
    fees_paid_egp: float = 0.0,
    ledger_warnings: Sequence[str] = (),
    enrichment_home: Path | None = None,
    aer_db_path: Path | None = None,
    holdings_path: Path | None = None,
    out_dir: Path | None = None,
    mode_env: str = "real",
    home_dir: Path | None = None,
    persist: bool = True,
) -> A.DailyActionBrief:
    """Generate and optionally persist a RESEARCH_ONLY markdown Daily Action Brief from the live scanner."""
    sp = load_scanner_portfolio(holdings_path, mode=mode_env, home_dir=home_dir)
    use_supplied = ledger_positions is not None
    pos = ledger_positions if use_supplied else sp.positions
    cash = ledger_cash_egp if use_supplied else sp.cash_egp
    src = ledger_source if use_supplied else "scanner_portfolio"
    costs = avg_costs if use_supplied else sp.avg_costs

    rebal = alpha_scanner(
        mode="rebalance", top_n=20, ledger_positions=pos, ledger_cash_egp=cash,
        ledger_source=src, exclude_tickers=sp.excluded_tickers, avg_costs=costs,
        realized_pnl_egp=realized_pnl_egp if use_supplied else sp.realized_pnl_egp,
        fees_paid_egp=fees_paid_egp if use_supplied else sp.total_fees_egp,
        ledger_warnings=ledger_warnings,
        alert_drawdown_52w_pct=sp.alert_drawdown_52w_pct,
        alert_stop_loss_pct=sp.alert_stop_loss_pct,
        aer_db_path=aer_db_path, enrichment_home=enrichment_home,
        mode_env=mode_env, home_dir=home_dir, holdings_path=holdings_path,
    )
    try:
        shariah = alpha_scanner(
            mode="target", top_n=15, shariah_only=True,
            exclude_tickers=sp.excluded_tickers, aer_db_path=aer_db_path, enrichment_home=enrichment_home,
            mode_env=mode_env, home_dir=home_dir, holdings_path=holdings_path,
        )
        shariah_rows = shariah.rows[:8]
        shariah_note = [f"- {a}" for a in shariah.risk_alerts if a.startswith("Shariah:")]
    except ShariahUnavailable as exc:
        shariah_rows, shariah_note = [], [f"- {exc}"]
    now_iso = datetime.now(timezone.utc).isoformat()
    buys = [r for r in rebal.rows if r.action == "BUY"][:8]
    sells = [r for r in rebal.rows if r.action in ("SELL", "EXIT")][:8]

    lines = [
        f"# EGX Quant Lab — Daily Action Brief ({rebal.as_of_date})",
        "",
        f"> **RESEARCH_ONLY** | Snapshot `{rebal.snapshot_id}` | Generated `{now_iso}`",
        "",
        "## Regime Cockpit",
        f"- **Signal:** {rebal.regime_note}",
        f"- **10M SMA Distance:** `{rebal.regime_bm_sma_dist_pct}%` | **126d Breadth:** `{rebal.regime_breadth_126_pct}%`",
        f"- **Tracker:** `{rebal.ledger_note or ''}` | Market Value `{rebal.tracker_market_value_egp:,.2f} EGP` | Unrl P&L `{rebal.tracker_unrealized_pnl_egp:,.2f} EGP`",
        "",
        "## Held Risk Alerts",
    ]
    lines += ([f"- {a}" for a in rebal.risk_alerts] if rebal.risk_alerts else ["- None"])
    if rebal.background_note:
        lines += ["", rebal.background_note]
    lines += ["", "## Rebalance Orders (Top Actionable)"]
    if buys or sells:
        for r in buys + sells:
            lines.append(f"- **{r.action} {r.delta_shares:+}** `{r.ticker}` @ `{r.close}` EGP (`{r.trade_notional_egp:,.2f}` EGP · HRP `{r.hrp_weight_pct}%` · Shariah `{r.shariah_proxy}`)")
    else:
        lines.append("- No actionable delta above threshold.")
    lines += ["", "## Top Shariah Proxy Picks (TradingView BS)"]
    lines += shariah_note
    for r in shariah_rows:
        ev = f" · Event: {r.upcoming_event}" if r.upcoming_event else ""
        lines.append(f"- `{r.ticker}` ({r.sector or '—'}) — Wt `{r.hrp_weight_pct}%` · Close `{r.close}` · Q4 `{r.quality_score_4 if r.quality_score_4 is not None else '—'}/4`{ev}")
    md = "\n".join(lines) + "\n"

    if out_dir is not None:
        target_dir = Path(out_dir)
    elif home_dir is not None:
        target_dir = Path(home_dir) / "reports"
    else:
        target_dir = default_portfolio_path_proxy(mode=mode_env, home_dir=home_dir, holdings_path=holdings_path).parent / "reports"
    brief_path: str | None = None
    fp = target_dir / "daily_action_brief.md"
    if persist:
        import tempfile

        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            with _CACHE_LOCK:
                with tempfile.NamedTemporaryFile(
                    "w", encoding="utf-8", dir=str(target_dir), prefix="daily_action_brief_", suffix=".md.tmp", delete=False
                ) as tf:
                    tf.write(md)
                    tmp_path = Path(tf.name)
                os.replace(tmp_path, fp)
            brief_path = str(fp)
        except Exception:
            brief_path = None
    elif fp.is_file():
        brief_path = str(fp)

    order_items = [
        A.BriefOrderItem(
            ticker=r.ticker,
            action=r.action,
            delta_shares=r.delta_shares,
            close=r.close,
            trade_notional_egp=r.trade_notional_egp,
            hrp_weight_pct=r.hrp_weight_pct,
            shariah_proxy=r.shariah_proxy,
        )
        for r in (buys + sells)
    ]
    pick_items = [
        A.BriefPickItem(
            ticker=r.ticker,
            sector=r.sector,
            hrp_weight_pct=r.hrp_weight_pct,
            close=r.close,
            quality_score_4=r.quality_score_4,
            upcoming_event=r.upcoming_event,
        )
        for r in shariah_rows
    ]

    return A.DailyActionBrief(
        generated_at=now_iso,
        as_of_date=rebal.as_of_date,
        snapshot_id=rebal.snapshot_id,
        regime_note=rebal.regime_note,
        regime_bm_sma_dist_pct=rebal.regime_bm_sma_dist_pct,
        regime_breadth_126_pct=rebal.regime_breadth_126_pct,
        data_lag_sessions=rebal.data_lag_sessions, newest_session=rebal.newest_session, background_note=rebal.background_note,
        tracker_note=rebal.ledger_note or "",
        tracker_market_value_egp=rebal.tracker_market_value_egp,
        tracker_unrealized_pnl_egp=rebal.tracker_unrealized_pnl_egp,
        risk_alerts=rebal.risk_alerts,
        rebalance_orders=order_items,
        shariah_picks=pick_items,
        markdown=md,
        file_path=brief_path,
    )


def home_daily_brief(home_dir: Path, *, enrichment_home: Path | None = None) -> A.DailyActionBrief:
    """The brief for one real home, from the same ledger, tracker and feed database the app reads there (nightly job)."""
    from egxlab.config import load_settings
    from egxlab.market.live_feed import default_aer_db_path

    settings = load_settings(home=str(home_dir), mode="real")
    sp = load_scanner_portfolio(None, mode="real", home_dir=settings.home)
    return generate_daily_brief(
        **effective_book(read_ledger_book(ReadService(settings)), sp),
        enrichment_home=enrichment_home, aer_db_path=default_aer_db_path(mode="real", home_dir=settings.home),
        mode_env="real", home_dir=settings.home,
    )


def run_eod_refresh(
    *,
    enrichment_home: Path | None = None,
    aer_db_path: Path | None = None,
    holdings_path: Path | None = None,
    mode_env: str = "real",
    home_dir: Path | None = None,
    book: dict[str, Any] | None = None,
) -> A.EodRefreshOut:
    """Refresh TradingView EOD bars, materialize a new research snapshot, clear caches, and emit Daily Action Brief."""
    if mode_env != "real":
        return A.EodRefreshOut(ok=False, message="Refused: EOD refresh is disabled in demo mode.")
    from egxlab.lakehouse.research_snapshot import build_research_snapshot
    from egxlab.lakehouse.sources.bars_tv import append_missing_tv_sessions, append_tv_eod_bars, refresh_tradingview_json
    from egxlab.staging.unified_refresh import DomainTaskResult, DuplicateRunError, UnifiedRefreshCoordinator

    t0 = time.perf_counter()
    h = home(mode=mode_env, home_dir=home_dir)
    enrich = Path(enrichment_home) if enrichment_home is not None else DEFAULT_ENRICHMENT
    coord = UnifiedRefreshCoordinator(enrich / "unified_refresh")
    state_holder: dict[str, Any] = {}

    def _prices_handler(dates: list[date], _ctx: dict[str, Any]) -> DomainTaskResult:
        now = datetime.now(timezone.utc)
        append_missing_tv_sessions(h, enrich / "tv_snapshots", recorded_at=now)
        saved = enrich / "tradingview_egypt_fundamentals.json"
        if saved.is_file():                         # the evening capture has the official closes, an earlier one may not
            append_tv_eod_bars(h, saved, recorded_at=now)
        tv_path, tv_rows, _ = refresh_tradingview_json(enrich)
        tv_eod = append_tv_eod_bars(h, tv_path, recorded_at=now)
        if tv_eod.get("skipped_intraday", 0) > 0 and tv_eod.get("matched_rows", 0) == 0:
            return DomainTaskResult(
                status="FAILED",
                processed_dates=(),
                source="tradingview",
                quota_used=1,
                error=f"INTRADAY_SKIPPED:{tv_eod.get('session_date')}:before_close",
                metadata={"tv_rows": int(tv_rows), "skipped_intraday": int(tv_eod["skipped_intraday"])},
            )
        snap = build_research_snapshot(h, knowledge_ts=datetime.now(timezone.utc))
        state_holder["tv_rows"] = tv_rows
        state_holder["tv_eod"] = tv_eod
        state_holder["snap"] = snap
        done_day = tv_eod.get("session_date") or (dates[-1].isoformat() if dates else now.date().isoformat())
        return DomainTaskResult(
            status="OK",
            processed_dates=(str(done_day),),
            source="tradingview",
            quota_used=1,
            snapshot_id=str(snap["snapshot_id"]),
            snapshot_dir=str(Path(h) / "derived" / str(snap["snapshot_id"])),
            metadata={"tv_rows": int(tv_rows), "matched_rows": int(tv_eod.get("matched_rows") or 0)},
        )

    try:
        summary = coord.run_cycle(
            {"prices": _prices_handler},
            domain_sources={"prices": "tradingview"},
            latest_snapshot_domains=("prices",),
        )
    except DuplicateRunError as exc:
        lkg = coord.recover_last_known_good()
        snap_id = (lkg.get("lkg_snapshot") or {}).get("snapshot_id") or ""
        return A.EodRefreshOut(ok=False, message=f"Refused: duplicate EOD refresh already running ({exc}).", snapshot_id=snap_id)

    dom_res = (summary.get("domains") or {}).get("prices") or {}
    if dom_res.get("status") != "OK" or "snap" not in state_holder:
        lkg = coord.recover_last_known_good()
        snap_id = (lkg.get("lkg_snapshot") or {}).get("snapshot_id") or ""
        err = dom_res.get("error") or dom_res.get("status") or "Refresh failed"
        return A.EodRefreshOut(
            ok=False,
            message=f"EOD refresh failed ({err}); last-known-good snapshot preserved ({snap_id or 'none'}).",
            snapshot_id=snap_id,
        )

    tv_rows = int(state_holder["tv_rows"])
    tv_eod = state_holder["tv_eod"]
    snap = state_holder["snap"]
    with _CACHE_LOCK:
        _ALPHA_CACHE.clear()
        _BACKTEST_CACHE.clear()
    brief = generate_daily_brief(**(book or {}), enrichment_home=enrich, aer_db_path=aer_db_path, holdings_path=holdings_path,
                                 mode_env=mode_env, home_dir=home_dir)
    elapsed = round(time.perf_counter() - t0, 2)
    return A.EodRefreshOut(
        ok=True,
        message=f"EOD refreshed in {elapsed}s: {tv_rows} TV rows, {tv_eod['matched_rows']} TRADINGVIEW_EOD bars ({tv_eod['session_date']}), snapshot {snap['snapshot_id']}.",
        tv_rows=tv_rows,
        tv_eod_bars=int(tv_eod["matched_rows"]),
        snapshot_id=snap["snapshot_id"],
        as_of_date=brief.as_of_date,
        regime_note=brief.regime_note,
        elapsed_s=elapsed,
    )


def tracker_performance(
    *,
    holdings_path: Path | None = None,
    mode_env: str = "real",
    home_dir: Path | None = None,
) -> A.TrackerPerformanceOut:
    """Compute chronological per-ticker attribution, closed-fill stats, TWRR, and NAV curve from Portfolio Tracker."""
    from egxlab.ledger.performance import reconstruct_tracker_performance

    sp = load_scanner_portfolio(holdings_path, mode=mode_env, home_dir=home_dir)
    as_of_str = ""
    closes_by_tkr: dict[str, float] = {}
    closes_by_date: dict[date, dict[str, Decimal]] = {}
    bm_returns_by_date: dict[date, Decimal] = {}
    all_dates: list[date] = []

    try:
        h = home(mode=mode_env, home_dir=home_dir)
        snap = Lakehouse(h)._latest_snapshot()
    except Exception:
        snap = None

    if snap is not None and (snap / "returns.parquet").is_file():
        con = Lakehouse(h).connect(read_only=True)
        try:
            sec_df = con.execute(
                "SELECT isin, ticker FROM securities WHERE isin IS NOT NULL AND ticker IS NOT NULL "
                "QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC, recorded_at DESC NULLS LAST) = 1"
            ).df()
        finally:
            con.close()
        tkr_to_isin = {str(r.ticker).strip().upper(): str(r.isin).strip() for r in sec_df.itertuples(index=False)}
        isin_to_tkr = {v: k for k, v in tkr_to_isin.items()}

        ret_df = (
            pl.read_parquet(snap / "returns.parquet")
            .select(["isin", "trade_date", "close", "ret_nominal"])
            .with_columns(pl.col("trade_date").cast(pl.Date))
        )
        if not ret_df.is_empty():
            max_d = ret_df.select(pl.col("trade_date").max()).item()
            max_day = max_d.date() if isinstance(max_d, datetime) else max_d
            as_of_str = str(max_day)

            latest_df = (
                ret_df.sort(["isin", "trade_date"])
                .group_by("isin")
                .agg(pl.col("close").last().alias("close"))
            )
            for row in latest_df.iter_rows(named=True):
                tkr = isin_to_tkr.get(str(row["isin"]))
                cval = row["close"]
                if tkr and cval is not None and math.isfinite(float(cval)) and float(cval) > 0:
                    closes_by_tkr[tkr] = float(cval)

            relevant_tkrs = set(sp.positions) | {str(tr.ticker).strip().upper() for tr in sp.trades}
            relevant_isins = {tkr_to_isin[t] for t in relevant_tkrs if t in tkr_to_isin}
            bm_daily_df = (
                ret_df.group_by("trade_date")
                .agg(pl.col("ret_nominal").clip(-0.25, 0.25).mean().alias("bm_ret"))
                .sort("trade_date")
            )
            for row in bm_daily_df.iter_rows(named=True):
                td = row["trade_date"]
                d_key = td.date() if isinstance(td, datetime) else td
                all_dates.append(d_key)
                rv = row["bm_ret"]
                if rv is not None and math.isfinite(float(rv)):
                    bm_returns_by_date[d_key] = Decimal(str(rv))

            if relevant_isins:
                px_sub = ret_df.filter(pl.col("isin").is_in(list(relevant_isins)))
                for row in px_sub.iter_rows(named=True):
                    tkr = isin_to_tkr.get(str(row["isin"]))
                    cval = row["close"]
                    if not tkr or cval is None or not math.isfinite(float(cval)) or float(cval) <= 0:
                        continue
                    td = row["trade_date"]
                    d_key = td.date() if isinstance(td, datetime) else td
                    closes_by_date.setdefault(d_key, {})[tkr] = Decimal(str(cval))

    latest_dec = {k: Decimal(str(v)) for k, v in closes_by_tkr.items()}
    curve, perf_meta = reconstruct_tracker_performance(
        sp=sp,
        as_of_date=as_of_str,
        dates=all_dates,
        closes_by_date=closes_by_date,
        bm_returns_by_date=bm_returns_by_date,
        latest_closes=latest_dec,
    )

    by_tkr_rz: dict[str, Decimal] = {}
    by_tkr_fee: dict[str, Decimal] = {}
    by_tkr_div: dict[str, Decimal] = {}
    by_tkr_cnt: dict[str, int] = {}
    for tr in sp.trades:
        if tr.side in ("DEPOSIT", "WITHDRAWAL"):
            continue
        tkr = tr.ticker.strip().upper()
        if tr.side == "DIVIDEND":
            if tkr != "CASH":
                cd_d = Decimal(str(tr.cash_delta if tr.cash_delta is not None else tr.price))
                by_tkr_div[tkr] = by_tkr_div.get(tkr, Decimal("0")) + cd_d
                by_tkr_fee[tkr] = by_tkr_fee.get(tkr, Decimal("0")) + Decimal(str(tr.fees or 0))
            continue
        if tr.side == "SPLIT":
            continue
        by_tkr_cnt[tkr] = by_tkr_cnt.get(tkr, 0) + 1
        by_tkr_fee[tkr] = by_tkr_fee.get(tkr, Decimal("0")) + Decimal(str(tr.fees or 0))
        if tr.realized_pnl is not None:
            by_tkr_rz[tkr] = by_tkr_rz.get(tkr, Decimal("0")) + Decimal(str(tr.realized_pnl))

    all_tkrs = sorted(set(sp.positions) | set(by_tkr_cnt) | set(by_tkr_div))
    mv_tot = Decimal("0")
    unrl_tot = Decimal("0")
    prelim_rows: list[A.TrackerAttributionRow] = []
    for tkr in all_tkrs:
        qty = int(sp.positions.get(tkr, 0))
        avg_c = sp.avg_costs.get(tkr)
        last_c = closes_by_tkr.get(tkr)
        px_eff = Decimal(str(last_c)) if last_c is not None else (Decimal(str(avg_c)) if avg_c is not None else None)
        mv_d = (Decimal(qty) * px_eff) if (qty > 0 and px_eff is not None) else Decimal("0")
        unrl_d = ((Decimal(str(last_c)) - Decimal(str(avg_c))) * Decimal(qty)) if (qty > 0 and last_c is not None and avg_c is not None) else Decimal("0")
        unrl_pct = round(((last_c / avg_c) - 1.0) * 100.0, 2) if (qty > 0 and last_c is not None and avg_c and avg_c > 0) else None
        rz_d = by_tkr_rz.get(tkr, Decimal("0"))
        div_d = by_tkr_div.get(tkr, Decimal("0"))
        fees_d = by_tkr_fee.get(tkr, Decimal("0"))
        mv_tot += mv_d
        unrl_tot += unrl_d
        prelim_rows.append(A.TrackerAttributionRow(
            ticker=tkr,
            shares=qty,
            avg_cost_egp=avg_c,
            last_close=round(last_c, 2) if last_c is not None else None,
            market_value_egp=float(round(mv_d, 2)),
            unrealized_pnl_egp=float(round(unrl_d, 2)),
            unrealized_pnl_pct=unrl_pct,
            realized_pnl_egp=float(round(rz_d, 2)),
            fees_egp=float(round(fees_d, 2)),
            total_pnl_egp=float(round(unrl_d + rz_d + div_d, 2)),
            trades_count=by_tkr_cnt.get(tkr, 0),
        ))

    tot_eq = round(float(Decimal(str(sp.cash_egp)) + mv_tot), 2)
    mv_tot_f = float(round(mv_tot, 2))
    unrl_tot_f = float(round(unrl_tot, 2))
    denom_w = mv_tot_f if mv_tot_f > 0 else 1.0
    for r in prelim_rows:
        if r.market_value_egp > 0:
            r.weight_pct = round((r.market_value_egp / denom_w) * 100.0, 2)
    prelim_rows.sort(key=lambda r: (r.market_value_egp, abs(r.total_pnl_egp)), reverse=True)

    sell_rzn = [float(tr.realized_pnl) for tr in sp.trades if tr.side == "SELL" and tr.realized_pnl is not None]
    wins = [x for x in sell_rzn if x > 0]
    losses = [x for x in sell_rzn if x <= 0]

    return A.TrackerPerformanceOut(
        as_of_date=as_of_str,
        cash_egp=round(sp.cash_egp, 2),
        market_value_egp=mv_tot_f,
        total_equity_egp=tot_eq,
        unrealized_pnl_egp=unrl_tot_f,
        realized_pnl_egp=round(sp.realized_pnl_egp, 2),
        total_pnl_egp=round(unrl_tot_f + sp.realized_pnl_egp + float(perf_meta["dividends_received_egp"]), 2),
        total_fees_egp=round(sp.total_fees_egp, 2),
        dividends_received_egp=float(perf_meta["dividends_received_egp"]),
        net_contributions_egp=float(perf_meta["net_contributions_egp"]),
        twrr_pct=perf_meta["twrr_pct"],  # type: ignore[arg-type]
        performance_basis=perf_meta["performance_basis"],  # type: ignore[arg-type]
        inception_date=perf_meta["inception_date"],  # type: ignore[arg-type]
        methodology_note=str(perf_meta["methodology_note"]),
        trades_count=len(sp.trades),
        closed_trades_count=len(sell_rzn),
        win_rate_pct=round((len(wins) / len(sell_rzn)) * 100.0, 1) if sell_rzn else None,
        avg_win_egp=round(sum(wins) / len(wins), 2) if wins else None,
        avg_loss_egp=round(sum(losses) / len(losses), 2) if losses else None,
        rows=prelim_rows,
        equity_curve=curve,
        trades=list(reversed(sp.trades)),
    )


def tracker_trades_csv(perf: A.TrackerPerformanceOut) -> bytes:
    cols = ["ts", "side", "ticker", "shares", "price", "fees", "realized_pnl", "note"]
    df = pd.DataFrame([t.model_dump() for t in perf.trades], columns=cols)
    return df.to_csv(index=False).encode("utf-8")

