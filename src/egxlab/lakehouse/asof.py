"""As-of reads: only rows with available_at <= knowledge_ts; per key the latest available_at wins
(ties: observed_at, recorded_at, then row_sha256)."""
from datetime import datetime

import pandas as pd

from .schema import TABLE_KEYS


def _asof(con, table: str, knowledge_ts: datetime) -> pd.DataFrame:
    if knowledge_ts.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware")
    part = ", ".join(TABLE_KEYS[table])
    return con.execute(
        f"SELECT * FROM {table} WHERE available_at <= ? QUALIFY row_number() OVER "
        f"(PARTITION BY {part} ORDER BY available_at DESC, observed_at DESC NULLS LAST, recorded_at DESC, row_sha256 DESC)"
        f" = 1 ORDER BY {part}",
        [knowledge_ts]).df()


def bars_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "bars_raw", knowledge_ts)


def actions_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "corporate_actions", knowledge_ts)


def macro_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "macro_series", knowledge_ts)


def fundamentals_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "fundamentals", knowledge_ts)


def snapshot_asof(con, knowledge_ts: datetime) -> pd.DataFrame:
    return _asof(con, "fundamentals_snapshot", knowledge_ts)
