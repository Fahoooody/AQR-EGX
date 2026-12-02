"""Synthetic lakehouse helpers for the investor-tools tests (valuation lab, pair lab, nine checks)."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd

from egxlab.lakehouse import Lakehouse

UTC = timezone.utc
START = date(2025, 1, 1)


def make_home(path, series: dict[str, list[tuple[float, int]]], start: date = START) -> Lakehouse:
    """A lakehouse with one single-source (tier C) daily bar per calendar day: ``series[isin] = [(close, volume)]``."""
    lake = Lakehouse.create(path)
    rows = []
    for isin, bars in series.items():
        for i, (c, v) in enumerate(bars):
            d = start + timedelta(days=i)
            c = Decimal(str(round(c, 6)))
            rows.append({"source_id": "S1", "isin": isin, "ticker": "T", "trade_date": d, "open": c, "high": c, "low": c,
                         "close": c, "volume": v, "value": None, "currency": "EGP", "price_basis": "RAW",
                         "source_flags": None, "available_at": datetime(d.year, d.month, d.day, 16, tzinfo=UTC),
                         "observed_at": None})
    lake.append("bars_raw", pd.DataFrame(rows), source_id="S1", source_path="p", source_sha256="x",
                recorded_at=datetime(2030, 1, 1, tzinfo=UTC))
    return lake


def fundamentals(facts: list[tuple]) -> pd.DataFrame:
    """facts: (isin, field, value, as_of_date, available_at)."""
    return pd.DataFrame([{"isin": i, "field": f, "value": v, "as_of_date": d, "available_at": a, "fact_id": f"fact:{i}:{f}:{d}"}
                         for i, f, v, d, a in facts])


def with_fundamentals(monkeypatch, df: pd.DataFrame) -> None:
    """Make every ``Lakehouse.connect`` expose ``df`` as the ``fundamentals`` table (another branch creates the real one)."""
    orig = Lakehouse.connect

    def connect(self, read_only=True):
        con = orig(self, read_only)
        con.register("fundamentals", df)
        return con
    monkeypatch.setattr(Lakehouse, "connect", connect)
