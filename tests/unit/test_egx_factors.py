"""T-145 B8: EGX factor library. Synthetic snapshot and lakehouse only; windows are shrunk so values are hand-computable."""
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from egxlab.lakehouse import Lakehouse
from egxlab.quant import egx_factors as F

UTC = timezone.utc
KTS = datetime(2026, 6, 1, tzinfo=UTC)
CAL = pd.bdate_range("2026-01-01", "2026-03-13")  # Jan 30 and Feb 27 are completed month-ends; March is open


@pytest.fixture(autouse=True)
def small_windows(monkeypatch):
    for k, v in dict(WIN=20, MONTH=5, MIN_OBS=15, MIN_AMI=5, MIN_BETA=10, MIN_MKT=2).items():
        monkeypatch.setattr(F, k, v)


def snapshot(tmp_path, rets, vols=None, tiers=None):
    """rets: isin -> array over CAL (NaN = no bar). Writes returns/consensus/manifest and a lakehouse home."""
    snap = tmp_path / "lake" / "derived" / "research_snapshot_x"
    snap.mkdir(parents=True)
    rows, cons = [], []
    for isin, r in rets.items():
        for i, d in enumerate(CAL):
            if np.isnan(r[i]):
                continue
            t = (tiers or {}).get(isin, "A")
            rows.append(dict(isin=isin, trade_date=d, close=10.0, ret=r[i], ret_excess=r[i] - 0.001, ret_real=r[i], ret_usd=r[i],
                             tier_t=t, tier_prev=t))
            cons.append(dict(isin=isin, trade_date=d, volume=float((vols or {}).get(isin, np.full(len(CAL), 100.0))[i])))
    pd.DataFrame(rows).to_parquet(snap / "returns.parquet", index=False)
    pd.DataFrame(cons).to_parquet(snap / "consensus.parquet", index=False)
    (snap / "manifest.json").write_text(json.dumps({"snapshot_id": snap.name, "snapshot_sha256": "ab" * 32,
                                                    "knowledge_ts": KTS.isoformat()}), encoding="utf-8")
    Lakehouse.create(tmp_path / "lake")
    return snap, tmp_path / "lake"


def put(lake, table, rows):
    return Lakehouse.create(lake).append(table, pd.DataFrame([{"source_id": "S", **r} for r in rows]), source_id="S", source_path="p", source_sha256="x",
                                         recorded_at=datetime(2026, 1, 1, tzinfo=UTC))


def chars(snap, home, **k):
    ch = F.characteristics(snap, home=home, knowledge_ts=KTS, **k)
    return ch, ch.set_index(["isin", "trade_date"])


def fillers(rng, n=5):
    m = rng.normal(0, 0.01, len(CAL))
    return m, {f"F{i}": m.copy() for i in range(n)}


def test_ret_rev_rvol_zrd_ami_hand_computed(tmp_path):
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.02, len(CAL))
    r[[30, 33]] = 0.0  # two zero returns inside the 20-row window ending Feb 27 (row 41)
    vol = np.full(len(CAL), 200.0)
    vol[[36, 37]] = 0.0  # no volume: excluded from Amihud
    snap, home = snapshot(tmp_path, {"A": r, "B": rng.normal(0, 0.02, len(CAL)), "C": rng.normal(0, 0.02, len(CAL))}, {"A": vol})
    _, c = chars(snap, home)
    e = list(CAL).index(pd.Timestamp("2026-02-27"))
    row = c.loc[("A", pd.Timestamp("2026-02-27"))]
    w = r[e - 19:e + 1]
    assert row["ret_12_1"] == pytest.approx(np.prod(1 + r[e - 19:e - 4]) - 1)  # rows e-19..e-5: the last 5 rows (month) skipped
    assert row["ret_1_0"] == pytest.approx(np.prod(1 + r[e - 4:e + 1]) - 1)
    assert row["rvol_252d"] == pytest.approx(w.std(ddof=1))
    assert row["zero_trades_252d"] == pytest.approx(2 / 20)
    ok = vol[e - 19:e + 1] > 0
    assert row["ami_252d"] == pytest.approx(np.mean(np.abs(w[ok]) / (10.0 * vol[e - 19:e + 1][ok])) * 1e6)
    assert c.index.get_level_values("trade_date").max() == pd.Timestamp("2026-02-27")  # open March gives no row


def test_thin_inputs_give_nan_not_zero_and_tier_filter(tmp_path):
    rng = np.random.default_rng(2)
    thin = np.full(len(CAL), np.nan)
    thin[-30:-20] = 0.0  # 10 present returns only (< MIN_OBS=15), all zero
    thin[list(CAL).index(pd.Timestamp("2026-02-27"))] = 0.0
    snap, home = snapshot(tmp_path, {"T": thin, "A": rng.normal(0, 0.02, len(CAL)), "W": rng.normal(0, 0.02, len(CAL))},
                          tiers={"W": "C"})
    _, c = chars(snap, home)
    t = c.loc[("T", pd.Timestamp("2026-02-27"))]
    assert t[["ret_12_1", "rvol_252d", "zero_trades_252d"]].isna().all()
    assert t["size"] != 0 and np.isnan(t["size"]) and np.isnan(t["be_me"])  # no shares known: NaN and no source flag
    assert "W" not in set(chars(snap, home)[0]["isin"]) and "W" in set(chars(snap, home, min_tier="C")[0]["isin"])


def test_dimson_sums_lag_betas_on_planted_lagged_market(tmp_path):
    rng = np.random.default_rng(3)
    m, fil = fillers(rng, 5)
    idx = np.zeros(len(CAL))
    x = np.zeros(len(CAL))
    for i in range(len(CAL)):  # x_t = 0.5 idx_t + 0.8 idx_{t-1} with idx the equal-weighted index of 5 fillers and x
        prev = idx[i - 1] if i else 0.0
        idx[i] = (5 * m[i] + 0.8 * prev) / 5.5
        x[i] = 0.5 * idx[i] + 0.8 * prev
    snap, home = snapshot(tmp_path, {**fil, "X": x})
    _, c = chars(snap, home, lags=2)
    assert c.loc[("X", pd.Timestamp("2026-02-27")), "beta_dimson_252d"] == pytest.approx(1.3, abs=1e-6)
    assert c.loc[("F0", pd.Timestamp("2026-02-27")), "beta_dimson_252d"] != pytest.approx(1.3, abs=1e-3)


def fx_rows(values, extra=None):
    out = []
    for d, v in zip(CAL, values):  # a daily fx value is available at 02:59 Cairo the next day, after that day's close
        out.append({"series_id": F.FX_SERIES, "period_date": d.date(), "value": Decimal(str(round(v, 8))), "unit": "EGP",
                    "available_at": datetime.combine(d.date() + timedelta(days=1), datetime.min.time(), tzinfo=UTC) + timedelta(hours=0),
                    "observed_at": None})
    return out


def test_fx_beta_on_planted_exposure_and_fx_after_close_unused(tmp_path):
    rng = np.random.default_rng(4)
    m, fil = fillers(rng, 5)
    fx = 30.0 * np.cumprod(1 + rng.normal(0, 0.01, len(CAL)))
    dfx = np.r_[np.nan, fx[1:] / fx[:-1] - 1]
    # fx values are rounded to 8 dp when stored, so plant the exposure on the stored values
    fx = np.round(fx, 8)
    dfx = np.r_[np.nan, fx[1:] / fx[:-1] - 1]
    idx = np.zeros(len(CAL))
    x = np.zeros(len(CAL))
    for i in range(len(CAL)):  # x = 0.3 idx + 2 dfx with idx the equal-weighted index of 5 fillers and x
        d = 0.0 if np.isnan(dfx[i]) else dfx[i]
        idx[i] = (5 * m[i] + 2 * d) / 5.7
        x[i] = 0.3 * idx[i] + 2 * d
    x[0] = np.nan
    for f in fil.values():
        f[0] = np.nan
    snap, home = snapshot(tmp_path, {**fil, "X": x})
    put(home, "macro_series", fx_rows(fx))
    _, c = chars(snap, home)
    assert c.loc[("X", pd.Timestamp("2026-02-27")), "beta_fx_252d"] == pytest.approx(2.0, abs=1e-5)
    # PIT: change the fx level on the month-end itself (published after the close): the beta must not move
    e = list(CAL).index(pd.Timestamp("2026-02-27"))
    fx2 = fx.copy()
    fx2[e] *= 1.5
    snap2, home2 = snapshot(tmp_path / "b", {**fil, "X": x})
    put(home2, "macro_series", fx_rows(fx2))
    _, c2 = chars(snap2, home2)
    assert c2.loc[("X", pd.Timestamp("2026-02-27")), "beta_fx_252d"] == pytest.approx(2.0, abs=1e-5)


def fund(item, fpe, value, avail, ptype="FY", mult=1):
    return {"isin": "X", "ticker": "X", "fiscal_period_end": fpe, "period_type": ptype, "statement": "BS", "line_item": item,
            "value": Decimal(str(value)), "currency": "EGP", "unit_multiplier": mult, "consolidated": True,
            "document_sha256": "d", "page": 1, "source_label": "l", "extraction_method": "t", "check_status": "UNCHECKED",
            "source_flags": None, "available_at": avail, "observed_at": None}


def test_fundamentals_are_point_in_time(tmp_path):
    rng = np.random.default_rng(5)
    snap, home = snapshot(tmp_path, {"X": rng.normal(0, 0.02, len(CAL)), "Y": rng.normal(0, 0.02, len(CAL)),
                                     "Z": rng.normal(0, 0.02, len(CAL))})
    early, mid, late = (datetime(2025, 12, 1, tzinfo=UTC), datetime(2026, 2, 10, tzinfo=UTC), datetime(2026, 3, 1, tzinfo=UTC))
    put(home, "fundamentals", [
        fund("total_equity", date(2025, 12, 31), 1000, mid, mult=1000), fund("operating_profit", date(2025, 12, 31), 200, mid, mult=1000),
        fund("total_assets", date(2025, 12, 31), 5000, mid, mult=1000), fund("total_assets", date(2024, 12, 31), 4000, early, mult=1000),
        fund("total_equity", date(2026, 3, 31), 9999, late, ptype="Q1")])  # filed after Feb 27: must not be used then
    put(home, "fundamentals_snapshot", [
        {"isin": "X", "ticker": "X", "field": "shares_outstanding", "value": Decimal("100000"), "unit": "shares",
         "as_of_date": date(2026, 1, 5), "available_at": early, "observed_at": None},
        {"isin": "Y", "ticker": "Y", "field": "shares_outstanding", "value": Decimal("100000"), "unit": "shares",
         "as_of_date": date(2026, 3, 5), "available_at": datetime(2026, 3, 5, tzinfo=UTC), "observed_at": None}], )
    _, c = chars(snap, home)
    x = c.loc[("X", pd.Timestamp("2026-02-27"))]
    assert x["mcap_source"] == "vendor_snapshot" and x["size"] == pytest.approx(np.log(10.0 * 100000))
    assert x["be_me"] == pytest.approx(1_000_000 / 1_000_000) and x["ope_be"] == pytest.approx(0.2) and x["at_gr1"] == pytest.approx(0.25)
    assert c.loc[("X", pd.Timestamp("2026-01-30")), ["be_me", "ope_be", "at_gr1"]].isna().all()  # mid filing not yet available
    assert np.isnan(c.loc[("Y", pd.Timestamp("2026-02-27")), "size"])  # Y's share count was fetched in March


def test_forward_returns_next_month_only_and_no_overlap(tmp_path):
    rng = np.random.default_rng(6)
    r = rng.normal(0, 0.02, len(CAL))
    snap, home = snapshot(tmp_path, {"A": r, "B": rng.normal(0, 0.02, len(CAL))})
    fw = F.forward_returns(snap, numeraire="nominal")
    jan_end, feb_end = pd.Timestamp("2026-01-30"), pd.Timestamp("2026-02-27")
    feb = [i for i, d in enumerate(CAL) if d.month == 2]
    assert fw.loc[jan_end, "A"] == pytest.approx(np.prod(1 + r[feb]) - 1)  # February only: dates strictly after Jan 30
    assert feb_end not in fw.index or np.isnan(fw.loc[feb_end, "A"])  # March is still open: no forward return
    assert F.forward_returns(snap, numeraire="excess").loc[jan_end, "A"] == pytest.approx(np.prod(1 + r[feb] - 0.001) - 1)
    ch, _ = chars(snap, home)
    assert fw.index.max() < pd.Timestamp("2026-03-01") and (ch["trade_date"] <= feb_end).all()


def test_write_factors_smoke_and_refuses_overwrite(tmp_path):
    rng = np.random.default_rng(7)
    global CAL
    old = CAL
    CAL = pd.bdate_range("2025-01-01", "2026-03-13")
    try:
        rets = {f"S{i}": rng.normal(0, 0.02, len(CAL)) for i in range(30)}
        snap, home = snapshot(tmp_path, rets)
        out = F.write_factors(snap, home=home)
        names = {p.name for p in out.iterdir()}
        assert {"characteristics.parquet", "sorts.parquet", "fama_macbeth.json", "coverage.json", "manifest.json"} <= names
        man = json.loads((out / "manifest.json").read_text())
        assert man["input_snapshot_sha256"] == "ab" * 32 and man["label"] == "RESEARCH_ONLY"
        cov = json.loads((out / "coverage.json").read_text())
        assert cov["characteristics"]["rvol_252d"]["assets"] == 30 and cov["characteristics"]["size"]["rows_with_value"] == 0
        with pytest.raises(FileExistsError):
            F.write_factors(snap, home=home)
    finally:
        CAL = old


def test_month_end_observation_is_last_bar_within_last_five_sessions(tmp_path):
    rng = np.random.default_rng(8)
    e = list(CAL).index(pd.Timestamp("2026-02-27"))
    rl, rg = rng.normal(0, 0.02, len(CAL)), rng.normal(0, 0.02, len(CAL))
    rl[e - 1:e + 1] = np.nan  # last February bar is 2 sessions before the month-end: still counts
    rg[e - 6:e + 1] = np.nan  # last February bar is the 7th session from the end: no February row
    snap, home = snapshot(tmp_path, {"L": rl, "G": rg, "A": rng.normal(0, 0.02, len(CAL)), "B": rng.normal(0, 0.02, len(CAL))})
    ch, c = chars(snap, home)
    feb = pd.Timestamp("2026-02-27")
    row = c.loc[("L", feb)]  # keyed by month-end, observed at its own last bar
    assert row["obs_date"] == CAL[e - 2]
    assert row["rvol_252d"] == pytest.approx(rl[e - 21:e - 1].std(ddof=1))  # window ends at the observation, nothing later
    assert ("G", feb) not in c.index and ("G", pd.Timestamp("2026-01-30")) in c.index
    assert (ch["obs_date"] <= ch["trade_date"]).all()
