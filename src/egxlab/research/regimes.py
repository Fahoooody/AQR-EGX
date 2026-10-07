"""Versioned market-regime labels, computed only from information available at each decision time.

Definition ``mkt-trend-60/1``. At the close of session ``t``, take every security that has a stored close both at ``t``
and at the session 60 trading sessions earlier. Use only the sessions and closes known at ``t``'s decision cutoff (the
end of the session day, Cairo) on the campaign's clock. The label is:

* UP when the mean log change is above 0;
* DOWN otherwise;
* INSUFFICIENT with fewer than 60 earlier sessions or fewer than 3 securities.

A breakdown of out-of-sample returns by label is a measured observation only. A label with fewer than 60 sessions is
flagged as too small to support any explanation, and no breakdown is a causal finding.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.marketdata import bars_asof
from egxlab.research.runner import _cutoff

DEFINITION: dict[str, Any] = {
    "id": "mkt-trend-60/1", "lookback_sessions": 60, "min_securities": 3, "min_sessions_per_label": 60,
    "information": "closes known at each session's decision cutoff (end of the session day, Cairo), campaign clock",
    "labels": ["UP", "DOWN", "INSUFFICIENT"],
}


def label_at(store: Store, s: date, *, origin: C.Origin, knowledge: str) -> str:
    look = int(DEFINITION["lookback_sessions"])
    df = bars_asof(store, _cutoff(s), knowledge=knowledge, origins=[origin], start=s - timedelta(days=look * 4), end=s)
    if df.empty:
        return "INSUFFICIENT"
    cal = sorted(set(df["session"]))
    if cal[-1] != s or len(cal) <= look:
        return "INSUFFICIENT"
    px = df.pivot(index="session", columns="security_id", values="close")
    a, b = px.loc[cal[-1 - look]], px.loc[s]
    ok = a.notna() & b.notna() & (a > 0) & (b > 0)
    if int(ok.sum()) < int(DEFINITION["min_securities"]):
        return "INSUFFICIENT"
    return "UP" if float(np.log(b[ok] / a[ok]).mean()) > 0 else "DOWN"


def breakdown(store: Store, oos: pd.Series, *, origin: C.Origin, knowledge: str) -> dict[str, Any]:
    """Out-of-sample session returns grouped by the label at each return's decision session."""
    r = oos.dropna()
    if r.empty:
        return {"definition": DEFINITION, "rows": [], "note": "no out-of-sample returns"}
    labels = pd.Series({s: label_at(store, s, origin=origin, knowledge=knowledge) for s in r.index})
    rows = []
    for lab in DEFINITION["labels"]:
        x = r[labels == lab]
        if len(x):
            rows.append({"label": lab, "n_sessions": int(len(x)), "mean": float(x.mean()),
                         "small_sample": bool(len(x) < int(DEFINITION["min_sessions_per_label"]))})
    return {"definition": DEFINITION, "rows": rows,
            "note": "observation only: a difference between labels is not evidence of a cause"}


__all__ = ["DEFINITION", "label_at", "breakdown"]
