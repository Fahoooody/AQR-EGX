"""Series derived from lakehouse inputs (source DERIVED). Each row's available_at is the latest available_at of its inputs and its
observed_at the latest observed_at of its inputs, so a derived value is never visible before every input and re-runs are identical.
Dates must match exactly: nothing is forward-filled, and a missing input leaves no row."""
from datetime import date
from decimal import Decimal
from statistics import median

import pandas as pd

from ..asof import bars_asof, macro_asof
from ..consensus import ConsensusRule, consensus
from .macro import COLUMNS

RATIOS = (1, 2, 5, 10)
RATIO_TOL = 0.05
RATIO_CHECK_END = date(2022, 3, 1)  # the check uses only dates before this
TROY_OUNCE_G = Decimal("31.1034768")
PURITY = {"24K": Decimal(24), "21K": Decimal(21), "18K": Decimal(18)}
_Q = Decimal("1e-8")


def _series(macro: pd.DataFrame, sid: str) -> pd.DataFrame:
    s = macro[macro["series_id"] == sid]
    return pd.DataFrame({"d": s["period_date"].map(lambda x: pd.Timestamp(x).date()), "v": s["value"].astype(float),
                         "a": pd.to_datetime(s["available_at"], utc=True), "o": pd.to_datetime(s["observed_at"], utc=True)}
                        ).drop_duplicates("d", keep="last").set_index("d")


def _rows(sid: str, unit: str, d, value, avail, observed) -> dict:
    return {"source_id": "DERIVED", "series_id": sid, "period_date": d, "value": Decimal(repr(float(value))).quantize(_Q),
            "unit": unit, "available_at": avail.to_pydatetime(), "observed_at": observed.to_pydatetime()}


def comi_closes(con, knowledge_ts) -> pd.DataFrame:
    """COMI consensus close (EGP) per date with the latest available_at of that day's bars; index = date."""
    sec = con.execute("SELECT DISTINCT isin FROM securities WHERE ticker = 'COMI'").df()
    if len(sec) != 1:
        raise ValueError(f"COMI must map to exactly one ISIN in securities, found {len(sec)}")
    bars = bars_asof(con, knowledge_ts)
    bars = bars[bars["isin"] == sec["isin"].iloc[0]]
    avail = bars.groupby("trade_date")["available_at"].max()
    c = consensus(bars, ConsensusRule()).dropna(subset=["close"])
    out = pd.DataFrame({"v": c["close"].astype(float).to_numpy(), "a": pd.to_datetime(avail.reindex(c["trade_date"]).to_numpy(), utc=True)},
                       index=c["trade_date"].map(lambda x: pd.Timestamp(x).date()))
    return out


def gdr_ratio(comi: pd.DataFrame, gdr: pd.DataFrame, official: pd.DataFrame) -> tuple[int | None, dict]:
    """Ordinary shares per GDR: the one ratio in RATIOS whose median implied/official FX before RATIO_CHECK_END is within RATIO_TOL
    of 1. None (refuse) when no ratio, or more than one, fits."""
    j = comi.join(gdr, lsuffix="_c", rsuffix="_g", how="inner").join(official["v"].rename("v_f"), how="inner")
    pre = j[j.index < RATIO_CHECK_END]
    # Yahoo's CBKD.L history may start after 2022 (it does: 2026-07). Then the check uses the available overlap and the
    # series is labelled, because official and implied FX can diverge in FX stress.
    window = "PRE_2022" if len(pre) else "ALL_AVAILABLE_POST_2022"
    j = pre if len(pre) else j
    med = {r: float(median(j["v_c"] * r / j["v_g"] / j["v_f"])) for r in RATIOS} if len(j) else {}
    fit = [r for r, m in med.items() if abs(m - 1) <= RATIO_TOL]
    return (fit[0] if len(fit) == 1 else None), {"check_dates": len(j), "window": window, "medians_by_ratio": med,
                                                "tolerance": RATIO_TOL,
                                                "accepted": fit[0] if len(fit) == 1 else None}


def gdr_implied_fx(con, knowledge_ts, official: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """EG.USDEGP.GDR_IMPLIED = COMI close x ratio / CBKD.L close. `official` (series frame like _series) defaults to the lake's
    EG.USDEGP.DAILY. Returns (rows, evidence); no rows when the ratio cannot be determined."""
    macro = macro_asof(con, knowledge_ts)
    gdr = _series(macro, "LSE.CBKD.USD")
    official = _series(macro, "EG.USDEGP.DAILY") if official is None else official
    if gdr.empty or official.empty:
        return pd.DataFrame(columns=COLUMNS), {"refused": "LSE.CBKD.USD or official USD/EGP series missing"}
    comi = comi_closes(con, knowledge_ts)
    ratio, ev = gdr_ratio(comi, gdr, official)
    if ratio is None:
        return pd.DataFrame(columns=COLUMNS), {**ev, "refused": "no integer ratio in (1, 2, 5, 10) fits"}
    j = comi.join(gdr, lsuffix="_c", rsuffix="_g", how="inner")
    unit = "egp_per_usd" if ev["window"] == "PRE_2022" else "egp_per_usd;RATIO_CHECKED_POST_2022"
    rows = [_rows("EG.USDEGP.GDR_IMPLIED", unit, d, r.v_c * ratio / r.v_g, max(r.a_c, r.a_g), r.o)
            for d, r in j.iterrows()]
    return pd.DataFrame(rows, columns=COLUMNS), {**ev, "rows": len(rows)}


def gold_parity(con, knowledge_ts, official: pd.DataFrame | None = None) -> pd.DataFrame:
    """EG.GOLD{24,21,18}K.EGP_GRAM_PARITY = GC=F (USD/oz) x USD/EGP / 31.1034768 x purity/24. Not a local shop price."""
    macro = macro_asof(con, knowledge_ts)
    gold = _series(macro, "GLOBAL.GOLD.USD_OZ")
    official = _series(macro, "EG.USDEGP.DAILY") if official is None else official
    j = gold.join(official, lsuffix="_g", rsuffix="_f", how="inner")
    rows = []
    for d, r in j.iterrows():
        gram24 = Decimal(repr(float(r.v_g))) * Decimal(repr(float(r.v_f))) / TROY_OUNCE_G
        for k, p in PURITY.items():
            rows.append(_rows(f"EG.GOLD{k}.EGP_GRAM_PARITY", "egp_per_gram;PARITY_NOT_LOCAL_PRICE", d, gram24 * p / 24,
                              max(r.a_g, r.a_f), max(r.o_g, r.o_f)))
    return pd.DataFrame(rows, columns=COLUMNS)
