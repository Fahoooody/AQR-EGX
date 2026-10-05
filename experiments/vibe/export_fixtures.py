"""Write the comparison fixtures (DEMO / FIXTURE labelled, synthetic, never evidence).

    uv run python experiments/vibe/export_fixtures.py

* fixtures/demo_bars.csv     4 securities x 150 sessions from egxlab.ingest.demo.build_demo (origin DEMO):
                             FXA, FXB, FXE (2:1 split in the data), FXG (5-session suspension, rows absent).
* fixtures/hand_bars.csv     3 hand-built securities x 16 sessions (origin FIXTURE): HFA plain, HFB suspended on
                             sessions 6-7 (rows absent), HFC 2:1 split with ex-date at session 8 (raw prices halve).
* fixtures/hand_corporate_actions.csv, fixtures/hand_rules.json   FIXTURE rules copied from the demo rule values.
"""
import json
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo, sec_id
from egxlab.marketdata import bars_asof

OUT = Path(__file__).parent / "fixtures"
COLS = ["security_id", "session", "open", "high", "low", "close", "volume", "value_traded", "origin"]


def demo() -> pd.DataFrame:
    with tempfile.TemporaryDirectory() as td:
        st = Store.open(Path(td) / "d.sqlite")
        build_demo(st, seed=7, sessions=150)
        df = bars_asof(st, None)
        st.close()
    keep = [sec_id(t) for t in ("FXA", "FXB", "FXE", "FXG")]
    df = df[df["security_id"].isin(keep)].copy()
    df["security_id"] = df["security_id"].str.replace("DEMO-", "", regex=False)
    df["origin"] = "DEMO"
    return df[COLS].round(4)


def hand() -> tuple[pd.DataFrame, pd.DataFrame]:
    sessions = []
    d = date(2026, 3, 2)
    while len(sessions) < 16:
        if d.weekday() < 5:
            sessions.append(d)
        d += timedelta(days=1)
    rows = []
    for i, s in enumerate(sessions):
        for sec, base, step, vol in (("HFA", 10.0, 0.1, 200_000), ("HFB", 20.0, 0.2, 200_000), ("HFC", 40.0, 1.0, 100_000)):
            if sec == "HFB" and i in (6, 7):
                continue                                  # suspension: no rows
            o = base + step * i
            if sec == "HFC" and i >= 8:
                o, v = o / 2, vol * 2                      # raw 2:1 split at ex-date index 8
            else:
                v = vol
            c = o + step / 2
            rows.append(dict(security_id=sec, session=s.isoformat(), open=round(o, 4), high=round(c + .1, 4),
                             low=round(o - .1, 4), close=round(c, 4), volume=v, value_traded=round(c * v, 2), origin="FIXTURE"))
    ca = pd.DataFrame([dict(security_id="HFC", action_type="STOCK_SPLIT", ex_date=sessions[8].isoformat(),
                            ratio_new=2, ratio_old=1, origin="FIXTURE")])
    return pd.DataFrame(rows)[COLS], ca


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    demo().to_csv(OUT / "demo_bars.csv", index=False)
    h, ca = hand()
    h.to_csv(OUT / "hand_bars.csv", index=False)
    ca.to_csv(OUT / "hand_corporate_actions.csv", index=False)
    (OUT / "hand_rules.json").write_text(json.dumps({
        "label": "FIXTURE values copied from egxlab.ingest.demo; not verified EGX rules",
        "commission": {"rate": "0.0015", "min": "5"}, "exchange_fee": {"rate": "0.0002"},
        "tax": {"buy_rate": "0", "sell_rate": "0.0005"}, "lot": 1, "settlement_lag_sessions": 2,
        "max_participation": "0.10"}, indent=1))
    print({k: len(v) for k, v in (("demo", demo()), ("hand", h))})
