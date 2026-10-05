"""Point-in-time feature snapshots from the market-data store."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.features.baseline import FeatureSet
from egxlab.features.ops import evaluate
from egxlab.marketdata import BAR_FIELDS, bars_asof, close_panel

_HASH_COLS = ["security_id", "session", *BAR_FIELDS, "origin", "verification", "version"]


def build_panels(df: pd.DataFrame, as_of_session: date) -> dict[str, pd.DataFrame]:
    """Field -> sessions x securities panels. Sessions are those present in ``df`` (all <= as_of);
    the as-of session is added as an all-missing row if no security has a bar for it. Never filled."""
    if df.empty:
        return {}
    panels = {f: close_panel(df, f) for f in BAR_FIELDS}
    idx = panels["close"].index
    if as_of_session not in set(idx):
        idx = idx.append(pd.Index([as_of_session])).sort_values()
        panels = {f: p.reindex(idx) for f, p in panels.items()}
    return panels


def _rows_hash(rows: pd.DataFrame) -> str:
    recs = [[("" if (isinstance(v, float) and np.isnan(v)) else (v.isoformat() if isinstance(v, date) else str(v)))
             for v in r] for r in rows[_HASH_COLS].itertuples(index=False, name=None)]
    return C.content_hash(recs)


def compute_snapshots(store, as_of_session: date, cutoff_dt: datetime, feature_set: FeatureSet,
                      origin: C.Origin, *, knowledge: Literal["recorded", "available"] = "recorded"
                      ) -> list[C.FeatureSnapshot]:
    """One FeatureSnapshot per security with any bar at or before ``as_of_session``.

    Inputs are ``bars_asof(cutoff)`` rows for ``origin`` only, with session <= ``as_of_session``;
    rows recorded after ``cutoff_dt`` (revisions, late discoveries) and later sessions are invisible.
    Only the trailing ``feature_set.max_lookback + 1`` sessions are evaluated, which is exactly the
    history the expressions read, and ``input_hash`` hashes exactly those rows (this security's rows,
    or every security's rows when the set uses cross-sectional operators).
    """
    if cutoff_dt.tzinfo is None:
        raise ValueError("cutoff_dt must be timezone-aware")
    cutoff_utc = cutoff_dt.astimezone(timezone.utc)
    df = bars_asof(store, cutoff_utc, knowledge=knowledge, origins=[origin], end=as_of_session)
    panels = build_panels(df, as_of_session)
    if not panels:
        return []
    rows_needed = feature_set.max_lookback + 1
    all_sessions = list(panels["close"].index)
    keep = all_sessions[-rows_needed:]
    full_close = panels["close"]
    trimmed = {f: p.loc[keep] for f, p in panels.items()}
    in_window = df[df["session"].isin(set(keep))]

    results = {name: evaluate(expr, trimmed, _validated=True).loc[as_of_session]
               for name, expr in feature_set.features.items()}
    spec_hash = feature_set.spec_hash
    cs_hash = _rows_hash(in_window) if feature_set.uses_cross_section else None
    by_sec = {k: g for k, g in in_window.groupby("security_id")}

    out: list[C.FeatureSnapshot] = []
    for sec in sorted(full_close.columns):
        col = full_close[sec]
        n_bars = int(col.notna().sum())
        last_bar = col.dropna().index.max()
        flags: list[str] = []
        if n_bars < rows_needed:
            flags.append("insufficient_history")
        if last_bar != as_of_session:
            flags.append("stale_last_bar")
        values: dict[str, float | None] = {}
        for name in feature_set.features:
            v = results[name].get(sec, np.nan)
            ok = v is not None and np.isfinite(v)
            values[name] = float(v) if ok else None
            if not ok:
                flags.append(f"nan:{name}")
        own = by_sec.get(sec)
        input_hash = cs_hash if cs_hash is not None else (_rows_hash(own) if own is not None else C.content_hash([]))
        sid = C.content_hash([feature_set.name, spec_hash, sec, as_of_session.isoformat(),
                              cutoff_utc.isoformat(), input_hash, origin.value, knowledge])[:32]
        out.append(C.FeatureSnapshot(
            snapshot_id=f"fs_{sid}", feature_set=feature_set.name, feature_set_version=feature_set.version,
            security_id=sec, as_of_session=as_of_session, knowledge_cutoff=cutoff_utc, values=values,
            input_hash=input_hash, origin=origin, coverage_flags=flags))
    return out
