"""Point-in-time readers for the investor tools (valuation lab, any-pair lab, nine checks).

Everything is filtered to ``available_at <= knowledge_ts`` (timezone-aware), so no input is newer than the decision
time. ``fundamentals`` is the long table (isin, field, value, as_of_date, available_at, optional fact_id) another branch
creates; until it exists every reader refuses with :class:`NoFundamentals` rather than returning an empty or zero answer.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import duckdb
import pandas as pd

from egxlab.lakehouse.asof import bars_asof
from egxlab.lakehouse.consensus import ConsensusRule, consensus

ALLOWED_TIERS = ("A", "B", "C")      # D (disagreement) and X (invalid) bars are never used


class NoFundamentals(ValueError):
    """There is no ``fundamentals`` table (or no row) to read; nothing is estimated in its place."""


def fundamentals_asof(con: duckdb.DuckDBPyConnection, knowledge_ts: datetime,
                      *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    """Latest known value per (isin, field, as_of_date) published by ``knowledge_ts``."""
    if knowledge_ts.tzinfo is None:
        raise ValueError("knowledge_ts must be timezone-aware")
    isin_sql = ""
    params: list = [knowledge_ts]
    if isins is not None:
        clean = list(dict.fromkeys(isins))
        if not clean:
            raise NoFundamentals("no fundamentals for requested ISINs")
        isin_sql = f" AND isin IN ({', '.join('?' * len(clean))})"
        params.extend(clean)
    try:
        cols = {r[0] for r in con.execute("DESCRIBE fundamentals").fetchall()}
        if "line_item" in cols:
            # T-144 statement facts: value in EGP = printed value x unit_multiplier; annual (FY) facts only, consolidated
            # preferred over standalone; facts whose balance-sheet identity failed are left out.
            df = con.execute(
                "SELECT isin, line_item AS field, value * unit_multiplier AS value, fiscal_period_end AS as_of_date, "
                "available_at, row_sha256 AS fact_id, consolidated, check_status FROM fundamentals "
                f"WHERE available_at <= ? AND isin IS NOT NULL AND period_type = 'FY' "
                f"AND check_status NOT IN ('IDENTITY_FAILED', 'PERIOD_IDENTITY_FAILED'){isin_sql} "
                "QUALIFY row_number() OVER (PARTITION BY isin, line_item, fiscal_period_end "
                "ORDER BY coalesce(consolidated, false) DESC, available_at DESC, observed_at DESC NULLS LAST) = 1",
                params).df()
        else:  # the long test layout (isin, field, value, as_of_date, available_at)
            df = con.execute(f"SELECT * FROM fundamentals WHERE available_at <= ?{isin_sql} QUALIFY row_number() OVER "
                             "(PARTITION BY isin, field, as_of_date ORDER BY available_at DESC) = 1", params).df()
    except duckdb.CatalogException:
        raise NoFundamentals("no fundamentals table in this lakehouse yet; nothing is estimated in its place") from None
    if df.empty:
        raise NoFundamentals("the fundamentals table has no row published by the knowledge time")
    return df


def closes_asof(con: duckdb.DuckDBPyConnection, knowledge_ts: datetime,
                allowed_tiers: tuple[str, ...] = ALLOWED_TIERS,
                *, isins: Sequence[str] | None = None) -> pd.DataFrame:
    """Consensus bars (isin, trade_date, close, volume, tier) known at ``knowledge_ts``, allowed tiers only."""
    cons = consensus(bars_asof(con, knowledge_ts, isins=isins), ConsensusRule())
    return cons[cons["tier"].isin(allowed_tiers) & cons["close"].notna()][["isin", "trade_date", "close", "volume", "tier"]]


__all__ = ["ALLOWED_TIERS", "NoFundamentals", "closes_asof", "fundamentals_asof"]
