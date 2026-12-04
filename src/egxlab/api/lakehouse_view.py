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
from collections.abc import Sequence
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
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
from egxlab.execution.fee_simulator import order_fee
from egxlab.lakehouse import Lakehouse, SCHEMAS, SCHEMA_VERSION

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


def home() -> Path:
    h = Path(os.environ.get("EGXLAB_LAKEHOUSE", DEFAULT_HOME))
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


def status() -> A.LakehouseStatus:
    h = home()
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


def table(name: str, q: dict[str, str], *, viewer: bool) -> tuple[pa.Table, str]:
    """The allow-listed view `name` filtered by q (isin, from, to, columns, limit); returns it with the snapshot id."""
    if name not in VIEWS:
        raise NotFound(f"No such lakehouse view {name!r}. Available: {', '.join(sorted(VIEWS))}.")
    h = home()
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
_ALPHA_CACHE: dict[tuple[Any, ...], A.LakehouseAlphaScanner] = {}


def _zscore_cs(s: pd.Series) -> pd.Series:
    valid = s.dropna()
    if len(valid) < 3 or float(valid.std(ddof=1)) == 0.0:
        return pd.Series(0.0, index=s.index)
    return ((s - float(valid.mean())) / float(valid.std(ddof=1))).clip(-3.0, 3.0).fillna(0.0)


def _load_tv_ratios(enrichment_home: Path | None) -> dict[str, dict[str, Any]]:
    base = Path(enrichment_home) if enrichment_home is not None else (DEFAULT_ENRICHMENT if DEFAULT_ENRICHMENT.exists() else None)
    if base is None:
        return {}
    tv_path = base / "tradingview_egypt_fundamentals.json"
    if not tv_path.is_file():
        return {}
    try:
        raw = json.loads(tv_path.read_text(encoding="utf-8"))
        out: dict[str, dict[str, Any]] = {}
        for r in raw.get("rows", []):
            sym = str(r.get("symbol") or "").upper()
            if sym:
                out[sym] = r
        return out
    except Exception:
        return {}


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


def _load_aer_held_tickers() -> set[str]:
    p = ROOT / "aer" / "config" / "holdings.json"
    if not p.is_file():
        return set()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        out = {str(t).upper() for t in d.get("portfolio", []) if t}
        out |= {str(t).upper() for t, q in (d.get("positions") or {}).items() if int(q or 0) > 0}
        return out
    except Exception:
        return set()


def load_scanner_portfolio(holdings_path: Path | None = None) -> A.ScannerPortfolioOut:
    """Read saved share positions, settled cash, and excluded tickers from holdings config (read-only)."""
    p = Path(holdings_path) if holdings_path is not None else (ROOT / "aer" / "config" / "holdings.json")
    if not p.is_file():
        return A.ScannerPortfolioOut(ok=True, message="No portfolio tracker file yet.")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return A.ScannerPortfolioOut(ok=True, message="Could not read portfolio tracker file.")
    raw_pos = d.get("positions") or {}
    clean_pos = {str(k).strip().upper(): int(v) for k, v in raw_pos.items() if str(k).strip() and int(v or 0) > 0}
    try:
        cash = round(max(0.0, float(d.get("cash_egp") or 0.0)), 2)
    except (TypeError, ValueError):
        cash = 0.0
    excl = sorted({str(x).strip().upper() for x in (d.get("excluded_tickers") or []) if str(x).strip()})
    return A.ScannerPortfolioOut(ok=True, message=f"{len(clean_pos)} tracked positions · {len(excl)} excluded", positions=clean_pos, cash_egp=cash, excluded_tickers=excl)


def save_scanner_portfolio(payload: A.ScannerPortfolioIn, holdings_path: Path | None = None) -> A.ScannerPortfolioOut:
    """Persist scanner portfolio tracker & excluded tickers atomically, preserving legacy portfolio/watchlist keys."""
    p = Path(holdings_path) if holdings_path is not None else (ROOT / "aer" / "config" / "holdings.json")
    p.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if p.is_file():
        try:
            existing = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            existing = {}
    clean_pos = {str(k).strip().upper(): int(v) for k, v in payload.positions.items() if str(k).strip() and int(v or 0) > 0}
    cash = round(max(0.0, float(payload.cash_egp)), 2)
    excl = sorted({str(x).strip().upper() for x in payload.excluded_tickers if str(x).strip()})
    merged = {
        **existing,
        "portfolio": existing.get("portfolio") or sorted(clean_pos),
        "watchlist": existing.get("watchlist") or [],
        "positions": clean_pos,
        "cash_egp": cash,
        "excluded_tickers": excl,
    }
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    return A.ScannerPortfolioOut(ok=True, message=f"Saved {len(clean_pos)} positions, {cash:,.0f} EGP cash, {len(excl)} excluded tickers.", positions=clean_pos, cash_egp=cash, excluded_tickers=excl)


def read_ledger_positions(svc: ReadService) -> tuple[dict[str, int], float]:
    """Read-only net shares per ticker and settled cash from the owner's actual ledger / latest report."""
    from egxlab.ledger.writer import events as ledger_events

    positions: dict[str, int] = {}
    cash_settled = 0.0
    try:
        with svc.store() as s:
            vis, _ = svc._visible(s)
            sid_to_ticker: dict[str, str] = {}
            if vis:
                latest = vis[0]
                cash_settled = float((latest.body.get("book") or {}).get("cash_settled") or 0.0)
                for c in (latest.body.get("cards") or []):
                    sid = str(c.get("security_id") or "")
                    tkr = str(c.get("ticker") or sid).strip().upper()
                    if sid and tkr:
                        sid_to_ticker[sid] = tkr
            evs = [e for e in ledger_events(s, C.Lane.ACTUAL, svc.settings.account_id) if e.origin in svc.origins]
            if evs:
                corrected = {
                    e.reference_id for e in evs
                    if e.event_type == C.LedgerEventType.CORRECTION and e.reference_id
                }
                qty_by_sid: dict[str, Decimal] = {}
                for e in evs:
                    if e.event_id in corrected or e.event_type == C.LedgerEventType.CORRECTION or not e.security_id:
                        continue
                    q = e.quantity or Decimal("0")
                    if e.event_type in (
                        C.LedgerEventType.OPENING_POSITION,
                        C.LedgerEventType.BUY_FILL,
                        C.LedgerEventType.RIGHTS_SUBSCRIPTION,
                        C.LedgerEventType.SHARE_ADJUSTMENT,
                    ):
                        qty_by_sid[e.security_id] = qty_by_sid.get(e.security_id, Decimal("0")) + q
                    elif e.event_type == C.LedgerEventType.SELL_FILL:
                        qty_by_sid[e.security_id] = qty_by_sid.get(e.security_id, Decimal("0")) - q
                for sid, net_q in qty_by_sid.items():
                    if net_q > 0:
                        tkr = sid_to_ticker.get(sid) or str(sid).strip().upper()
                        positions[tkr] = positions.get(tkr, 0) + int(net_q)
            elif vis:
                for sid, qty in ((vis[0].body.get("book") or {}).get("positions") or {}).items():
                    try:
                        q_int = int(Decimal(str(qty)))
                    except Exception:
                        q_int = 0
                    if q_int > 0:
                        tkr = sid_to_ticker.get(sid) or str(sid).strip().upper()
                        positions[tkr] = positions.get(tkr, 0) + q_int
    except Exception:  # noqa: BLE001
        return {}, 0.0
    return positions, cash_settled


def _load_aer_overlays(aer_db_path: Path | None, as_of: date) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read upcoming events and recent material/directional news from AER DuckDB read-only."""
    db = Path(aer_db_path) if aer_db_path is not None else (ROOT / "aer" / "data" / "aer.duckdb")
    if not db.is_file():
        return {}, {}
    ev_map: dict[str, dict[str, Any]] = {}
    news_map: dict[str, dict[str, Any]] = {}
    try:
        con = duckdb.connect(str(db), read_only=True)
        try:
            ev_rows = con.execute(
                "SELECT UPPER(ticker), event_type, event_date, amount_egp "
                "FROM events WHERE ticker IS NOT NULL AND event_date >= ? ORDER BY event_date ASC",
                [as_of],
            ).fetchall()
            for tkr, etype, edate, amt in ev_rows:
                t = str(tkr).strip().upper()
                d_str = str(edate)
                days = (date.fromisoformat(d_str) - as_of).days if len(d_str) >= 10 else 999
                amt_txt = f" ({float(amt):.2f} EGP)" if amt is not None else ""
                label = f"{etype} {d_str}{amt_txt}"
                prev = ev_map.get(t)
                # Prefer earliest date; on the same date prefer Ex-Dividend / Record
                if prev is None or (d_str == prev["date"] and "EX" in str(etype).upper() and "EX" not in str(prev["type"]).upper()):
                    ev_map[t] = {"label": label, "date": d_str, "type": str(etype), "days": days}

            n_rows = con.execute(
                "SELECT UPPER(ticker), published_at, headline, sentiment, is_material "
                "FROM news WHERE ticker IS NOT NULL ORDER BY published_at DESC NULLS LAST"
            ).fetchall()
            ref_date = as_of
            for _, pub_at, _, _, _ in n_rows[:1]:
                if pub_at is not None:
                    ref_date = max(as_of, pub_at.date() if isinstance(pub_at, datetime) else as_of)
            cutoff_dt = ref_date - timedelta(days=21)
            for tkr, pub_at, headline, sentiment, is_mat in n_rows:
                pub_d = pub_at.date() if isinstance(pub_at, datetime) else None
                if pub_d is not None and pub_d < cutoff_dt:
                    continue
                t = str(tkr).strip().upper()
                sent = str(sentiment or "Neutral")
                mat = bool(is_mat) or sent in ("Positive", "Negative")
                entry = news_map.setdefault(t, {"count": 0, "headline": None, "sentiment": None, "has_neg": False})
                if mat:
                    entry["count"] += 1
                    if sent == "Negative":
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
                  aer_db_path: Path | None = None, enrichment_home: Path | None = None) -> A.LakehouseAlphaScanner:
    """Live Multi-Factor / 52W-High+LowVol cross-sectional ranking + capped skfolio HRP weights + rebalance diff."""
    if sort not in ("mf_hrp", "hdlv_hrp"):
        raise ValueError("sort must be 'mf_hrp' or 'hdlv_hrp'")
    if mode not in ("target", "rebalance"):
        raise ValueError("mode must be 'target' or 'rebalance'")
    if not 5 <= top_n <= 75:
        raise ValueError("top_n must be between 5 and 75")
    if min_adv_egp < 0 or capital_egp < 0 or min_trade_egp < 0:
        raise ValueError("min_adv_egp, capital_egp, and min_trade_egp must be non-negative")
    if not 5.0 <= max_sector_pct <= 100.0:
        raise ValueError("max_sector_pct must be between 5 and 100")

    h = home()
    snap = Lakehouse(h)._latest_snapshot()
    if snap is None:
        raise Unavailable("no research snapshot yet")
    m = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    tv_file = (Path(enrichment_home) if enrichment_home is not None else DEFAULT_ENRICHMENT) / "tradingview_egypt_fundamentals.json"
    tv_mtime = tv_file.stat().st_mtime if tv_file.is_file() else 0.0
    held_path = ROOT / "aer" / "config" / "holdings.json"
    held_mtime = held_path.stat().st_mtime if held_path.is_file() else 0.0
    aer_db = Path(aer_db_path) if aer_db_path is not None else (ROOT / "aer" / "data" / "aer.duckdb")
    aer_mtime = aer_db.stat().st_mtime if aer_db.is_file() else 0.0
    led_pos = {str(k).upper(): int(v) for k, v in (ledger_positions or {}).items() if int(v) > 0}
    excl_list = sorted({str(t).strip().upper() for t in (exclude_tickers or ()) if str(t).strip()})
    excl_set = set(excl_list)
    cache_key = (
        str(h), m["snapshot_id"], sort, top_n, float(min_adv_egp), float(capital_egp),
        bool(exclude_insider_sell), bool(exclude_thin_adv), float(max_sector_pct),
        max_pe, min_roe, mode, float(min_trade_egp), bool(shariah_only),
        tuple(sorted(led_pos.items())), round(float(ledger_cash_egp), 2), ledger_source,
        tuple(excl_list), str(enrichment_home or ""), tv_mtime, held_mtime, aer_mtime,
    )
    if cache_key in _ALPHA_CACHE:
        return _ALPHA_CACHE[cache_key]

    ret = pl.read_parquet(snap / "returns.parquet").select(["isin", "trade_date", "close", "split_factor", "ret_nominal"]).with_columns(pl.col("trade_date").cast(pl.Date))
    con_pq = pl.read_parquet(snap / "consensus.parquet").select(["isin", "trade_date", "volume"]).with_columns(pl.col("trade_date").cast(pl.Date))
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
    cutoff = pd.Timestamp(max_d) - pd.Timedelta(days=640)
    pdf = df.filter(pl.col("trade_date") >= cutoff.date()).to_pandas()
    pdf["trade_date"] = pd.to_datetime(pdf["trade_date"])

    r_nom = pdf.pivot(index="trade_date", columns="isin", values="r_nom").sort_index()
    close = pdf.pivot(index="trade_date", columns="isin", values="close").sort_index()
    val = pdf.pivot(index="trade_date", columns="isin", values="val_traded").sort_index()

    log_r = np.log1p(r_nom)
    n_obs = len(r_nom)
    w252 = min(252, max(20, n_obs - 1))
    min252 = min(150, max(3, min(w252, n_obs) // 2))
    mom_12_1 = np.expm1(log_r.rolling(w252, min_periods=min252).sum() - log_r.rolling(min(21, n_obs), min_periods=min(5, n_obs)).sum())
    high_52w = close / close.rolling(w252, min_periods=min252).max()
    vol_60 = r_nom.rolling(min(60, n_obs), min_periods=min(10, n_obs)).std()
    down_r = r_nom.where(r_nom < 0, 0.0)
    down_vol_60 = np.sqrt((down_r ** 2).rolling(min(60, n_obs), min_periods=min(10, n_obs)).mean())
    med_val_60 = val.rolling(min(60, n_obs), min_periods=min(5, n_obs)).median()
    obs_count_60 = r_nom.notna().rolling(min(60, n_obs)).sum()
    sma_126 = close.rolling(min(126, n_obs), min_periods=min(20, n_obs)).mean()

    r_ff = r_nom.ffill(limit=5)
    c_ff = close.ffill(limit=5)
    m12_ff = mom_12_1.ffill(limit=5)
    h52_ff = high_52w.ffill(limit=5)
    v60_ff = vol_60.ffill(limit=5)
    dv60_ff = down_vol_60.ffill(limit=5)
    mv60_ff = med_val_60.ffill(limit=5)
    obs_ff = obs_count_60.ffill(limit=5)

    t_live = r_nom.index.max()
    min_obs_req = min(35, max(3, n_obs - 1))
    elig = (
        (obs_ff.loc[t_live] >= min_obs_req)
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
            insider_flagged_count=0, thin_adv_count=0, tv_matched_count=0, rows=[],
        )

    # Regime status: 126d breadth and benchmark 10M SMA series on liquid Top-75
    breadth_pct = float((c_ff.loc[t_live, top75] > sma_126.ffill(limit=5).loc[t_live, top75]).mean() * 100.0)
    month_ends = pd.Series(r_nom.index, index=r_nom.index).groupby(r_nom.index.to_period("M")).last().tolist()
    bm_above_10m: bool | None = None
    bm_sma_dist_pct: float | None = None
    regime_series: list[A.LakehouseRegimePoint] = []
    if len(month_ends) >= 2:
        eq_idx = [1.0]
        r_zero = r_nom.fillna(0.0)
        for a, b in zip(month_ends[:-1], month_ends[1:]):
            win = (r_nom.index > a) & (r_nom.index <= b)
            m_ret = float(((1.0 + r_zero.loc[win, top75]).prod(axis=0) - 1.0).mean())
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

    with closing(Lakehouse(h).connect(read_only=True)) as con:
        sec_df = con.execute(
            "SELECT isin, ticker, name FROM securities "
            "QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC, recorded_at DESC NULLS LAST) = 1"
        ).df().drop_duplicates(subset=["isin"], keep="last").set_index("isin")
        mcap_df = con.execute("SELECT isin, CAST(value AS DOUBLE) AS mcap FROM fundamentals_snapshot "
                              "WHERE field='market_cap' QUALIFY row_number() OVER (PARTITION BY isin ORDER BY available_at DESC) = 1").df().set_index("isin")
        ins_df = con.execute("SELECT isin, SUM(CASE WHEN side='BUY' THEN CAST(shares AS DOUBLE) ELSE -CAST(shares AS DOUBLE) END) AS net_sh "
                             "FROM insider_trades WHERE isin IS NOT NULL GROUP BY 1").df().set_index("isin")
        sent_df = con.execute("SELECT isin, AVG(score_pos - score_neg) AS sent_tilt FROM text_sentiment "
                              "WHERE isin IS NOT NULL GROUP BY 1").df().set_index("isin")

    tv_map = _load_tv_ratios(enrichment_home)
    held_tickers = _load_aer_held_tickers()
    aer_events, aer_news = _load_aer_overlays(aer_db_path, t_live.date())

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
    for isin in top75:
        tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else isin
        tv_r = tv_map.get(tkr.upper(), {})
        sectors_map[isin] = str(tv_r["sector"]) if tv_r.get("sector") else "Unclassified"
        adv_m = float(mv60_ff.loc[t_live, isin]) / 1e6
        ins_net = _f(ins_df.at[isin, "net_sh"]) if isin in ins_df.index else None
        if exclude_insider_sell and ins_net is not None and ins_net < 0:
            excluded_insider += 1
            continue
        if exclude_thin_adv and adv_m < 2.0:
            excluded_thin += 1
            continue
        pe_val = _f(tv_r.get("price_earnings_ttm"))
        roe_val = _f(tv_r.get("return_on_equity"))
        if max_pe is not None and (pe_val is None or pe_val <= 0 or pe_val > max_pe):
            continue
        if min_roe is not None and (roe_val is None or roe_val < min_roe):
            continue
        if shariah_only and _shariah_proxy(tv_r)[0] != "PASS":
            continue
        if tkr.upper() in excl_set or isin.upper() in excl_set:
            continue
        filtered_pool.append(isin)

    rank_col = (mf_score if sort == "mf_hrp" else hdlv_score).reindex(filtered_pool).dropna()
    selected = rank_col.nlargest(min(top_n, len(rank_col))).index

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

    last_bar = pdf[pdf["trade_date"] <= pd.Timestamp(t_live)].groupby("isin")["trade_date"].max().to_dict()
    out_rows: list[A.LakehouseAlphaRow] = []
    insider_flagged = 0
    thin_adv = 0
    tv_matched = 0
    allocated_egp_total = 0.0
    total_fees_egp = 0.0
    sector_wt_acc: dict[str, float] = {}
    upcoming_events_cnt = 0
    mat_news_cnt = 0
    shariah_pass_cnt = 0
    rebal_buy = 0.0
    rebal_sell = 0.0
    rebal_fees = 0.0
    held_val_egp = 0.0
    seen_tickers: set[str] = set()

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

    for isin in selected:
        tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else isin
        tkr_u = tkr.upper()
        seen_tickers.add(tkr_u)
        seen_tickers.add(isin.upper())
        name = str(sec_df.at[isin, "name"]) if isin in sec_df.index else tkr
        tv_r = tv_map.get(tkr_u, {})
        if tv_r:
            tv_matched += 1
        adv_m = float(mv60_ff.loc[t_live, isin]) / 1e6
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
        ev_label, ev_date, n_cnt, n_head, n_sent = _overlay_flags(tkr_u, flags)
        sh_status, debt_pct, cash_pct = _shariah_proxy(tv_r)
        if sh_status == "PASS":
            shariah_pass_cnt += 1
        qual4 = _quality_score_4(tv_r)

        px = float(c_ff.loc[t_live, isin])
        wt_frac = float(w_hrp.get(isin, 0.0))
        sec_label = str(tv_r["sector"]) if tv_r.get("sector") else "Unclassified"
        sector_wt_acc[sec_label] = round(sector_wt_acc.get(sec_label, 0.0) + wt_frac * 100.0, 2)

        target_egp = equity_budget * wt_frac
        shares = int(target_egp // px) if px > 0 and target_egp >= px else 0
        actual_egp = round(shares * px, 2)
        est_fee = float(round(order_fee(Decimal(str(actual_egp)), "T1")["TOTAL"], 2)) if actual_egp > 0 else 0.0
        allocated_egp_total += actual_egp
        total_fees_egp += est_fee

        cur_sh = led_pos.get(tkr_u, led_pos.get(isin.upper(), 0))
        held_val_egp += cur_sh * px
        if mode == "rebalance":
            raw_delta = shares - cur_sh
            raw_notional = abs(raw_delta) * px
            if raw_delta == 0 or raw_notional < float(min_trade_egp):
                action, delta_sh, tr_notional, tr_fee = "HOLD", 0, 0.0, 0.0
            else:
                action = "BUY" if raw_delta > 0 else "SELL"
                delta_sh = raw_delta
                tr_notional = round(raw_notional, 2)
                tr_fee = float(round(order_fee(Decimal(str(tr_notional)), "T1")["TOTAL"], 2))
                if delta_sh > 0:
                    rebal_buy += tr_notional
                else:
                    rebal_sell += tr_notional
                rebal_fees += tr_fee
        else:
            action, delta_sh, tr_notional, tr_fee = "TARGET", shares, actual_egp, est_fee

        mcap_raw = _f(mcap_df.at[isin, "mcap"]) if isin in mcap_df.index else _f(tv_r.get("market_cap_basic"))
        mcap_b = round(mcap_raw / 1e9, 2) if mcap_raw is not None else None
        div_y = _f(tv_r.get("dividend_yield_recent"))
        roe = _f(tv_r.get("return_on_equity"))
        out_rows.append(A.LakehouseAlphaRow(
            isin=isin, ticker=tkr, name=name,
            last_bar_date=str(pd.Timestamp(last_bar.get(isin, t_live)).date()),
            sector=str(tv_r["sector"]) if tv_r.get("sector") else None,
            close=round(px, 2),
            pct_of_52w_high=round(float(h52_ff.loc[t_live, isin]) * 100.0, 2),
            mom_12_1_pct=round(float(m12_ff.loc[t_live, isin]) * 100.0 if pd.notna(m12_ff.loc[t_live, isin]) else 0.0, 2),
            vol_60d_ann_pct=round(float(v60_ff.loc[t_live, isin]) * math.sqrt(252.0) * 100.0, 2),
            down_vol_ann_pct=round(float(dv60_ff.loc[t_live, isin]) * math.sqrt(252.0) * 100.0, 2),
            med_adv_egp_m=round(adv_m, 2),
            market_cap_egp_b=mcap_b,
            pe_ttm=round(_f(tv_r.get("price_earnings_ttm")), 2) if _f(tv_r.get("price_earnings_ttm")) is not None else None,
            pb_fq=round(_f(tv_r.get("price_book_fq")), 2) if _f(tv_r.get("price_book_fq")) is not None else None,
            roe_pct=round(roe, 2) if roe is not None else None,
            div_yield_pct=round(div_y, 2) if div_y is not None else None,
            mf_score=round(float(mf_score.loc[isin]), 2),
            hdlv_score=round(float(hdlv_score.loc[isin]), 2),
            hrp_weight_pct=round(wt_frac * 100.0, 2),
            insider_net_shares=round(ins_net, 0) if ins_net is not None else None,
            sent_tilt=round(float(sent_df.at[isin, "sent_tilt"]), 3) if isin in sent_df.index and pd.notna(sent_df.at[isin, "sent_tilt"]) else None,
            flags=flags,
            target_shares=shares,
            actual_egp=actual_egp,
            est_fee_egp=est_fee,
            held_in_aer=is_held,
            current_shares=cur_sh,
            delta_shares=delta_sh,
            action=action,
            trade_notional_egp=tr_notional,
            trade_fee_egp=tr_fee,
            upcoming_event=ev_label,
            upcoming_event_date=ev_date,
            material_news_count=n_cnt,
            latest_news_headline=n_head,
            latest_news_sentiment=n_sent,
            debt_to_mcap_pct=debt_pct,
            cash_to_mcap_pct=cash_pct,
            shariah_proxy=sh_status,
            quality_score_4=qual4,
        ))

    # Append EXIT rows for held ledger positions outside the Top-N in rebalance mode
    if mode == "rebalance" and led_pos:
        tkr_to_isin = {str(r["ticker"]).upper(): idx for idx, r in sec_df.iterrows() if r["ticker"]}
        for h_key, cur_sh in sorted(led_pos.items()):
            if h_key in seen_tickers:
                continue
            isin = h_key if h_key in sec_df.index else tkr_to_isin.get(h_key, h_key)
            tkr = str(sec_df.at[isin, "ticker"]) if isin in sec_df.index else h_key
            tkr_u = tkr.upper()
            name = str(sec_df.at[isin, "name"]) if isin in sec_df.index else tkr
            tv_r = tv_map.get(tkr_u, {})
            px = float(c_ff.at[t_live, isin]) if (isin in c_ff.columns and pd.notna(c_ff.at[t_live, isin])) else (_f(tv_r.get("close")) or 0.0)
            tr_notional = round(cur_sh * px, 2) if px > 0 else 0.0
            tr_fee = float(round(order_fee(Decimal(str(tr_notional)), "T1")["TOTAL"], 2)) if tr_notional > 0 else 0.0
            held_val_egp += tr_notional
            rebal_sell += tr_notional
            rebal_fees += tr_fee
            ex_flags = ["HELD", "EXIT"]
            ev_label, ev_date, n_cnt, n_head, n_sent = _overlay_flags(tkr_u, ex_flags)
            sh_status, debt_pct, cash_pct = _shariah_proxy(tv_r)
            qual4 = _quality_score_4(tv_r)
            out_rows.append(A.LakehouseAlphaRow(
                isin=isin, ticker=tkr, name=name,
                last_bar_date=str(pd.Timestamp(last_bar.get(isin, t_live)).date()),
                sector=str(tv_r["sector"]) if tv_r.get("sector") else None,
                close=round(px, 2),
                pct_of_52w_high=round(float(h52_ff.at[t_live, isin]) * 100.0, 2) if (isin in h52_ff.columns and pd.notna(h52_ff.at[t_live, isin])) else 0.0,
                mom_12_1_pct=round(float(m12_ff.at[t_live, isin]) * 100.0, 2) if (isin in m12_ff.columns and pd.notna(m12_ff.at[t_live, isin])) else 0.0,
                vol_60d_ann_pct=round(float(v60_ff.at[t_live, isin]) * math.sqrt(252.0) * 100.0, 2) if (isin in v60_ff.columns and pd.notna(v60_ff.at[t_live, isin])) else 0.0,
                down_vol_ann_pct=round(float(dv60_ff.at[t_live, isin]) * math.sqrt(252.0) * 100.0, 2) if (isin in dv60_ff.columns and pd.notna(dv60_ff.at[t_live, isin])) else 0.0,
                med_adv_egp_m=round(float(mv60_ff.at[t_live, isin]) / 1e6, 2) if (isin in mv60_ff.columns and pd.notna(mv60_ff.at[t_live, isin])) else 0.0,
                pe_ttm=round(_f(tv_r.get("price_earnings_ttm")), 2) if _f(tv_r.get("price_earnings_ttm")) is not None else None,
                pb_fq=round(_f(tv_r.get("price_book_fq")), 2) if _f(tv_r.get("price_book_fq")) is not None else None,
                roe_pct=round(_f(tv_r.get("return_on_equity")), 2) if _f(tv_r.get("return_on_equity")) is not None else None,
                div_yield_pct=round(_f(tv_r.get("dividend_yield_recent")), 2) if _f(tv_r.get("dividend_yield_recent")) is not None else None,
                mf_score=round(float(mf_score.get(isin, 0.0)), 2),
                hdlv_score=round(float(hdlv_score.get(isin, 0.0)), 2),
                hrp_weight_pct=0.0,
                flags=ex_flags,
                target_shares=0,
                actual_egp=0.0,
                est_fee_egp=0.0,
                held_in_aer=True,
                current_shares=cur_sh,
                delta_shares=-cur_sh,
                action="EXIT",
                trade_notional_egp=tr_notional,
                trade_fee_egp=tr_fee,
                upcoming_event=ev_label,
                upcoming_event_date=ev_date,
                material_news_count=n_cnt,
                latest_news_headline=n_head,
                latest_news_sentiment=n_sent,
                debt_to_mcap_pct=debt_pct,
                cash_to_mcap_pct=cash_pct,
                shariah_proxy=sh_status,
                quality_score_4=qual4,
            ))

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
        allocated_egp=round(allocated_egp_total, 2),
        residual_cash_egp=round(max(0.0, equity_budget - allocated_egp_total), 2),
        est_total_fees_egp=round(total_fees_egp, 2),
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
        rebalance_buy_egp=round(rebal_buy, 2), rebalance_sell_egp=round(rebal_sell, 2),
        rebalance_net_cash_egp=rebal_net_cash, rebalance_fees_egp=round(rebal_fees, 2),
        rebalance_turnover_pct=rebal_turnover,
        upcoming_events_count=upcoming_events_cnt, material_news_flagged_count=mat_news_cnt,
        shariah_pass_count=shariah_pass_cnt, excluded_tickers=excl_list,
        ledger_source=ledger_source, regime_series=regime_series, rows=out_rows,
    )
    _ALPHA_CACHE[cache_key] = res
    return res


def alpha_csv(scanner: A.LakehouseAlphaScanner) -> bytes:
    cols = list(A.LakehouseAlphaRow.model_fields)
    df = pd.DataFrame([r.model_dump() for r in scanner.rows], columns=cols)
    if "flags" in df.columns:
        df["flags"] = df["flags"].apply(lambda fs: ";".join(fs) if fs else "")
    return df.to_csv(index=False).encode("utf-8")

