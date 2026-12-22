"""Local, read-only MCP server (stdio) over the lakehouse and the analysis tools (T-149 B14).

Strictly read-only and offline: the lakehouse is opened with ``read_only=True`` and no tool writes or fetches anything.
`query` accepts one SELECT/WITH statement over the lakehouse views only. Every result carries ``label: RESEARCH_ONLY`` and
is capped at 5,000 rows with a ``truncated`` flag. Configure with env ``EGXLAB_LAKEHOUSE``. Run: python -m egxlab.mcp_server
"""
from __future__ import annotations

import json
import math
import os
from contextlib import closing
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import duckdb
import numpy as np
import pandas as pd
from mcp.server.mcpserver import MCPServer

from egxlab.execution import fee_simulator
from egxlab.lakehouse import ConsensusRule, Lakehouse, SCHEMAS, bars_asof, consensus
from egxlab.lakehouse.asof import _asof
from egxlab.lakehouse.pit import fundamentals_asof
from egxlab.quant import valuation
from egxlab.quant.pair_lab import pair_lab
from egxlab.quant.workbench import validate_params
from egxlab.research import nine_checks as nine_checks_mod
from egxlab.research import shariah as shariah_mod

DEFAULT_HOME = "C:/Users/mofah/Documents/ChatGPT/AQR/outputs/lakehouse_v2"
LABEL = "RESEARCH_ONLY"
CAP = 5000
CAIRO = ZoneInfo("Africa/Cairo")
# scalar functions that read files, settings or the environment; table functions are refused outright
_DENY_FUNC = ("read_", "write", "parquet_", "csv_", "sniff", "glob", "getenv", "current_setting", "query", "duckdb_",
              "pragma_", "load", "install", "copy", "export", "json_serialize")


def _home() -> Path:
    return Path(os.environ.get("EGXLAB_LAKEHOUSE", DEFAULT_HOME))


def _con():
    return closing(Lakehouse(_home()).connect(read_only=True))


def _ts(s: str | None) -> datetime:
    if s is None:
        return datetime.now(timezone.utc)
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware ISO 8601, e.g. 2026-01-31T16:00:00+02:00")
    return t


def _clean(v: Any) -> Any:
    """JSON-safe copy: Decimal -> exact string, dates -> ISO, NaN/NaT -> None, DataFrame -> list of records."""
    if isinstance(v, pd.DataFrame):
        return _clean(v.reset_index(drop=isinstance(v.index, pd.RangeIndex)).to_dict("records"))
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_clean(x) for x in v]
    if isinstance(v, np.generic):
        v = v.item()
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v if isinstance(v, (bool, int, str)) else str(v)


def _pack(df: pd.DataFrame, ts: datetime | None = None, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"label": LABEL, "knowledge_ts": (ts or datetime.now(timezone.utc)).isoformat(),
                           "n_rows": len(df), "truncated": len(df) > CAP, **extra}
    for col, key in (("source_id", "sources"), ("batch_id", "batch_ids")):
        if col in df:
            out[key] = sorted(df[col].dropna().unique().tolist())
    out["rows"] = _clean(df.head(CAP))
    return out


def _doc(result: dict[str, Any], ts: datetime | None = None) -> dict[str, Any]:
    return _clean({"label": LABEL, "knowledge_ts": (ts or datetime.now(timezone.utc)).isoformat(), **result})


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        node = node.values()
    if isinstance(node, (list, tuple)) or type(node).__name__ == "dict_values":
        for x in node:
            yield from _walk(x)


def check_select(con: duckdb.DuckDBPyConnection, sql: str) -> None:
    """Refuse anything but one SELECT/WITH over the lakehouse tables. Allow-list on the parsed statement type, then on
    every table reference (no file paths, no table functions, no qualified or catalog names), deny-list on functions."""
    try:
        stmts = con.extract_statements(sql)
    except duckdb.Error as e:
        raise ValueError(f"query refused: cannot parse ({e})") from None
    if len(stmts) != 1:
        raise ValueError("query refused: exactly one statement is allowed")
    if stmts[0].type != duckdb.StatementType.SELECT:
        raise ValueError(f"query refused: only SELECT/WITH is allowed, not {stmts[0].type.name}")
    ast = json.loads(con.execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0])
    if ast.get("error"):
        raise ValueError(f"query refused: {ast.get('error_message')}")
    nodes = list(_walk(ast))
    ctes = {e["key"].lower() for n in nodes for e in n.get("cte_map", {}).get("map", [])}
    if any(not c.isidentifier() for c in ctes):     # a CTE named like a file would let the file itself be read elsewhere
        raise ValueError("query refused: CTE names must be plain identifiers (files are not readable)")
    for n in nodes:
        if n.get("type") == "TABLE_FUNCTION":
            raise ValueError("query refused: table functions (read_csv, read_parquet, glob, ...) are not allowed")
        if n.get("type") == "BASE_TABLE":
            name = n.get("table_name", "").lower()
            if n.get("schema_name") or n.get("catalog_name") or name not in SCHEMAS and name not in ctes:
                raise ValueError(f"query refused: {n.get('table_name')!r} is not a lakehouse table (files and system "
                                 f"tables are not readable)")
        fn = n.get("function_name")
        if fn and fn.lower().startswith(_DENY_FUNC):
            raise ValueError(f"query refused: function {fn} is not allowed")


def list_tables() -> dict[str, Any]:
    """Lakehouse tables/views with row counts and columns."""
    with _con() as con:
        tables = [{"name": t, "rows": con.execute(f"SELECT count(*) FROM {t}").fetchone()[0],
                   "columns": [{"name": r[0], "type": r[1]} for r in con.execute(f"DESCRIBE {t}").fetchall()]}
                  for t in SCHEMAS]
    return _doc({"tables": tables})


def query(sql: str) -> dict[str, Any]:
    """One SELECT/WITH over the lakehouse tables (read only); at most 5,000 rows, `truncated` says if more existed."""
    with _con() as con:
        check_select(con, sql)
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchmany(CAP + 1)
    return _doc({"columns": cols, "rows": [dict(zip(cols, r)) for r in rows[:CAP]], "n_rows": min(len(rows), CAP),
                 "truncated": len(rows) > CAP})


def _bars(con, isin: str, ts: datetime) -> pd.DataFrame:
    raw = bars_asof(con, ts)
    raw = raw[raw["isin"] == isin]
    cons = consensus(raw, ConsensusRule())
    cons["batch_ids"] = [",".join(sorted(raw.loc[raw["trade_date"] == d, "batch_id"].unique())) for d in cons["trade_date"]]
    cons["trade_date"] = pd.to_datetime(cons["trade_date"]).dt.date
    return cons


def security(ticker_or_isin: str) -> dict[str, Any]:
    """Security master row, its latest 5 consensus bars (tier, flags) and sources, as known now."""
    ts = _ts(None)
    with _con() as con:
        sec = _asof(con, "securities", ts)
        key = ticker_or_isin.strip().upper()
        sec = sec[(sec["isin"].str.upper() == key) | (sec["ticker"].fillna("").str.upper() == key)]
        if sec.empty:
            raise ValueError(f"no security {ticker_or_isin!r} known at {ts.isoformat()}")
        bars = _bars(con, sec["isin"].iloc[0], ts).tail(5)
    return _doc({"master": _pack(sec, ts), "latest_bars": bars}, ts)


def bars(isin: str, start: str, end: str, knowledge_ts: str | None = None) -> dict[str, Any]:
    """Consensus bars for `isin` between start and end (ISO dates) as known at knowledge_ts (default now)."""
    ts, a, b = _ts(knowledge_ts), date.fromisoformat(start), date.fromisoformat(end)
    with _con() as con:
        df = _bars(con, isin, ts)
    df = df[(pd.to_datetime(df["trade_date"]).dt.date >= a) & (pd.to_datetime(df["trade_date"]).dt.date <= b)]
    return _doc(_pack(df, ts, isin=isin), ts)


def fundamentals(isin: str, knowledge_ts: str | None = None) -> dict[str, Any]:
    """Point-in-time statement facts with document sha256, page and source label. Refuses when there are none."""
    ts = _ts(knowledge_ts)
    with _con() as con:
        df = fundamentals_asof(con, ts)
        df = df[df["isin"] == isin]
        prov = con.execute("SELECT row_sha256 AS fact_id, document_sha256, page, source_label, batch_id, source_id "
                           "FROM fundamentals WHERE row_sha256 IN (SELECT unnest(?))", [df["fact_id"].tolist()]).df()
    return _doc(_pack(df.merge(prov, on="fact_id", how="left"), ts, isin=isin), ts)


def valuation_run(method: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Valuation scenario (dcf, ddm, relative, residual_income, justified_pb) on the caller's hypothetical inputs. Pure."""
    p = validate_params(valuation.SPEC, {**inputs, "method": method})
    r = valuation.run(None, p, None, None)
    return _doc({"method": method, "inputs": p, "summary": r.summary, "artifacts": r.artifacts})


def shariah(isin: str, knowledge_ts: str | None = None) -> dict[str, Any]:
    """Point-in-time Shariah screen result with reasons."""
    ts = _ts(knowledge_ts)
    with _con() as con:
        df = shariah_mod.screen_lake(con, ts)
    return _doc({"isin": isin, "results": df[df["isin"] == isin]}, ts)


def nine_checks(isin: str, knowledge_ts: str | None = None) -> dict[str, Any]:
    """Point-in-time F-score and anomaly flags with reasons."""
    ts = _ts(knowledge_ts)
    return _doc(nine_checks_mod.nine_checks(_home(), isin, ts), ts)


def pair(isin_a: str, isin_b: str, start: str, end: str) -> dict[str, Any]:
    """Pair-lab summary on closes known at the end of `end`. `start` is validated but not applied: pair_lab uses all
    allowed-tier history known by `end` (shortcut: add a start filter in pair_lab if a window is ever needed)."""
    date.fromisoformat(start)
    ts = datetime.combine(date.fromisoformat(end), time(23, 59, 59), tzinfo=CAIRO)
    return _doc({**pair_lab(_home(), isin_a, isin_b, ts), "start_applied": False}, ts)


def fees(mode: str, params: dict[str, Any]) -> dict[str, Any]:
    """Fee simulator (lump_sum, dca, cycling, drag). OWNER_SUPPLIED scenario; an UNKNOWN commission is refused unless
    `commission_rate` is passed. `params`: broker, amount, prices (one per session), optional commission_rate, ..."""
    p = dict(params)
    for k in ("amount", "commission_rate", "commission_min", "turnover", "portfolio_value"):
        if p.get(k) is not None:
            p[k] = Decimal(str(p[k]))
    if "prices" in p:
        p["prices"] = [Decimal(str(x)) for x in p["prices"]]
    r = fee_simulator.simulate(mode, **p)
    return _doc({**r, "label": LABEL, "fee_label": r["label"]})


def _filtered(table: str, isin: str | None, since: str | None, col: str) -> dict[str, Any]:
    ts = _ts(None)
    with _con() as con:
        df = _asof(con, table, ts)
    if isin:
        df = df[df["isin"] == isin]
    if since:
        df = df[pd.to_datetime(df[col], utc=True).dt.date >= date.fromisoformat(since)]
    return _doc(_pack(df, ts, table=table), ts)


def insider_trades(isin: str | None = None, since: str | None = None) -> dict[str, Any]:
    """EGX insider bulletin rows known now, optionally for one ISIN and from a session date (ISO)."""
    return _filtered("insider_trades", isin, since, "session_date")


def sentiment(isin: str | None = None, since: str | None = None) -> dict[str, Any]:
    """Text-sentiment rows (qualitative model output, never prices) known now, from an available_at date (ISO)."""
    return _filtered("text_sentiment", isin, since, "available_at")


TOOLS = {"list_tables": list_tables, "query": query, "security": security, "bars": bars, "fundamentals": fundamentals,
         "valuation": valuation_run, "shariah": shariah, "nine_checks": nine_checks, "pair": pair, "fees": fees,
         "insider_trades": insider_trades, "sentiment": sentiment}

mcp = MCPServer("egxlab")
for _name, _fn in TOOLS.items():
    mcp.add_tool(_fn, name=_name)

if __name__ == "__main__":
    mcp.run()
