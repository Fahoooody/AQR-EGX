"""Read-only lakehouse routes for the terminal grids (T-149 B18): status, Arrow tables and file exports.

An allow-list of views and fixed server-side filters only; the browser never sends SQL. The lakehouse is opened read only
and nothing is written or fetched. Every answer is RESEARCH_ONLY and names the snapshot it came from. Configure with env
``EGXLAB_LAKEHOUSE`` (default: the owner's lakehouse_v2 output).
"""
from __future__ import annotations

import io
import json
import os
import re
from contextlib import closing
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.ipc as paipc
import pyarrow.parquet as pq

from egxlab.api import contracts as A
from egxlab.api.service import NotFound
from egxlab.lakehouse import ConsensusRule, Lakehouse, SCHEMAS, SCHEMA_VERSION, consensus, return_views, total_returns
from egxlab.lakehouse.asof import actions_asof, bars_asof, macro_asof

DEFAULT_HOME = "C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2"
LABEL = "RESEARCH_ONLY"
MAX_LIMIT = 500_000
MAX_ISINS = 50
# stored tables the grids may read, each with the column the from/to filters apply to
RAW = {"securities": "available_at", "fundamentals": "fiscal_period_end", "insider_trades": "session_date",
       "text_sentiment": "published_at", "index_levels": "trade_date", "macro_series": "period_date"}
# computed per security from the as-of bars (consensus tiers, then total returns and the four numeraire views)
DERIVED = {"research_consensus": "trade_date", "research_returns": "trade_date"}
VIEWS = {**RAW, **DERIVED}
SERIES = dict(tbill_series="EG.TBILL.YIELD.MONTHLY", cpi_series="EG.CPI.INDEX", fx_series="EG.USDEGP.DAILY")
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


def _snapshot(h: Path) -> tuple[str, str, int, list[dict]]:
    """Id, sha256, batch count and exclusions of the visible batches: the sha is over every non-excluded batch's own sha256."""
    lake = Lakehouse(h)
    excl = lake.excluded_batches()
    rows = []
    for m in sorted((h / "manifests").glob("*.json")):
        info = json.loads(m.read_text(encoding="utf-8"))
        if info["batch_id"] not in excl:
            rows.append(f"{info['table']}:{info['batch_id']}:{info['batch_sha256']}")
    digest = sha256("\n".join(rows).encode()).hexdigest()
    return f"lake-{digest[:12]}", digest, len(rows), [
        {"batch_id": k, "reason": str(v.get("reason", "")), "excluded_at": str(v.get("excluded_at", ""))} for k, v in excl.items()]


def status() -> A.LakehouseStatus:
    h = home()
    sid, sha, n, excl = _snapshot(h)
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        tables = [A.LakehouseTable(name=t, rows=con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]) for t in SCHEMAS]
    sums = sorted((h / "reports").glob("consensus_summary_*.json"))
    summary = json.loads(sums[-1].read_text(encoding="utf-8")) if sums else None
    return A.LakehouseStatus(label=LABEL, home=h.name, schema_version=SCHEMA_VERSION, tables=tables, views=sorted(VIEWS),
                             snapshot_id=sid, snapshot_sha256=sha, batches=n, exclusions=[A.LakehouseExclusion(**e) for e in excl],
                             consensus_summary=summary)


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


def _derived(con, name: str, isins: list[str]) -> Any:
    now = datetime.now(timezone.utc)
    raw = bars_asof(con, now)
    cons = consensus(raw[raw["isin"].isin(isins)], ConsensusRule())
    if name == "research_consensus":
        return cons
    acts = actions_asof(con, now)
    return return_views(total_returns(cons, acts[acts["isin"].isin(isins)]), macro_asof(con, now), **SERIES)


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
    snap = _snapshot(h)[0]
    col = VIEWS[name]
    with closing(Lakehouse(h).connect(read_only=True)) as con:
        if name in DERIVED:
            if not isins:
                raise ValueError(f"{name} is computed per security: pass isin (up to {MAX_ISINS}).")
            df = _derived(con, name, isins)
            known = list(df.columns)
        else:
            types = {r[0]: r[1] for r in con.execute(f"DESCRIBE {name}").fetchall()}
            known = list(types)
        bad = [c for c in want if c not in known]
        if bad:
            raise ValueError(f"unknown column(s) for {name}: {', '.join(bad)}")
        if name in DERIVED:
            df = df.assign(**{c: pd.to_datetime(df[c]).dt.date for c in ("trade_date", "prev_date") if c in df})   # plain dates
            d = df[df["trade_date"] >= a] if a else df
            d = d[d["trade_date"] <= b] if b else d
            out = pa.Table.from_pandas(d[want or known].head(limit), preserve_index=False)
            return out, snap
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

