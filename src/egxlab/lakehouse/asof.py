"""As-of reads: only rows with available_at <= knowledge_ts; per key the latest available_at wins
(ties: observed_at, recorded_at, then row_sha256)."""
from collections.abc import Sequence
from datetime import datetime

import pandas as pd

from .schema import TABLE_KEYS


def _asof(con, table: str, knowledge_ts: datetime, *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    if knowledge_ts.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware")
    part = ", ".join(TABLE_KEYS[table])
    where_sql = "available_at <= ?"
    q_params: list = [knowledge_ts]
    if isins is not None:
        clean = list(dict.fromkeys(isins))
        if not clean:
            return con.execute(f"SELECT * FROM {table} WHERE 1=0").df()
        where_sql += f" AND isin IN ({', '.join('?' * len(clean))})"
        q_params.extend(clean)
    return con.execute(
        f"SELECT * FROM {table} WHERE {where_sql} QUALIFY row_number() OVER "
        f"(PARTITION BY {part} ORDER BY available_at DESC, observed_at DESC NULLS LAST, recorded_at DESC, row_sha256 DESC)"
        f" = 1 ORDER BY {part}",
        q_params).df()


def bars_asof(con, knowledge_ts: datetime, *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    return _asof(con, "bars_raw", knowledge_ts, isins=isins)


def actions_asof(con, knowledge_ts: datetime, *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    return _asof(con, "corporate_actions", knowledge_ts, isins=isins)


def macro_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "macro_series", knowledge_ts)


def fundamentals_asof(con, knowledge_ts: datetime, *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    return _asof(con, "fundamentals", knowledge_ts, isins=isins)


def snapshot_asof(con, knowledge_ts: datetime, *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    return _asof(con, "fundamentals_snapshot", knowledge_ts, isins=isins)
