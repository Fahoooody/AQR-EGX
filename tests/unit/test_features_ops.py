"""Hand-calculated operator examples on tiny panels. NaN propagates; nothing is forward-filled."""
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from egxlab.features import evaluate, field, op, const

NAN = np.nan


def panel(**cols):
    n = len(next(iter(cols.values())))
    idx = [date(2026, 1, 4) + timedelta(days=i) for i in range(n)]
    return pd.DataFrame(cols, index=idx)


def ev(expr, **fields):
    return evaluate(expr, {k: v for k, v in fields.items()})


def test_ts_mean_std_sum_hand_calculated():
    x = panel(A=[1.0, 2.0, 3.0, 4.0])
    assert ev(op("ts_mean", field("close"), window=3), close=x)["A"].tolist()[2:] == [2.0, 3.0]
    assert ev(op("ts_sum", field("close"), window=3), close=x)["A"].tolist()[2:] == [6.0, 9.0]
    std = ev(op("ts_std", field("close"), window=3), close=x)["A"]
    assert std.iloc[:2].isna().all() and std.iloc[3] == pytest.approx(1.0)  # std(2,3,4), ddof=1


def test_log_return_simple_return_lag_delta():
    x = panel(A=[100.0, 110.0, 121.0])
    lr = ev(op("ts_log_return", field("close"), window=2), close=x)["A"]
    assert math.isnan(lr.iloc[1]) and lr.iloc[2] == pytest.approx(2 * math.log(1.1))
    assert ev(op("ts_return", field("close"), window=1), close=x)["A"].iloc[2] == pytest.approx(0.1)
    assert ev(op("ts_lag", field("close"), window=1), close=x)["A"].tolist()[1:] == [100.0, 110.0]
    assert ev(op("ts_delta", field("close"), window=2), close=x)["A"].iloc[2] == pytest.approx(21.0)


def test_nan_propagates_and_is_never_forward_filled():
    x = panel(A=[1.0, 2.0, NAN, 4.0, 5.0, 6.0])
    m = ev(op("ts_mean", field("close"), window=2), close=x)["A"]
    assert m.isna().tolist() == [True, False, True, True, False, False]
    lag = ev(op("ts_lag", field("close"), window=1), close=x)["A"]
    assert math.isnan(lag.iloc[3])            # the gap is not filled with 2.0
    lr = ev(op("ts_log_return", field("close"), window=1), close=x)["A"]
    assert lr.isna().tolist() == [True, False, True, True, False, False]


def test_division_by_zero_and_log_domain_are_nan_not_inf():
    a, b = panel(A=[1.0, 2.0, -1.0]), panel(A=[0.0, 2.0, 0.0])
    d = ev(op("div", field("close"), field("volume")), close=a, volume=b)["A"]
    assert math.isnan(d.iloc[0]) and d.iloc[1] == 1.0 and math.isnan(d.iloc[2])
    assert ev(op("div", field("close"), const(0)), close=a)["A"].isna().all()
    lg = ev(op("log", field("close")), close=panel(A=[math.e, 0.0, -3.0]))["A"]
    assert lg.iloc[0] == pytest.approx(1.0) and lg.iloc[1:].isna().all()


def test_max_drawdown_hand_calculated():
    x = panel(A=[10.0, 12.0, 6.0, 9.0, 3.0, 4.0])
    dd = ev(op("ts_max_drawdown", field("close"), window=5), close=x)["A"]
    # window [10,12,6,9,3]: running max 10,12,12,12,12 -> drawdowns 0,0,-.5,-.25,-.75
    assert dd.iloc[4] == pytest.approx(-0.75)
    # window [12,6,9,3,4]: running max 12,12,12,12,12 -> worst 3/12-1 = -.75
    assert dd.iloc[5] == pytest.approx(-0.75)
    assert dd.iloc[:4].isna().all()
    flat = ev(op("ts_max_drawdown", field("close"), window=3), close=panel(A=[1.0, 2.0, 3.0]))["A"]
    assert flat.iloc[2] == 0.0


def test_ratio_operators():
    x = panel(A=[1.0, NAN, 3.0, 4.0])
    assert ev(op("ts_nan_ratio", field("close"), window=4), close=x)["A"].iloc[3] == pytest.approx(0.25)
    assert ev(op("ts_nan_ratio", field("close"), window=4), close=x)["A"].iloc[:3].isna().all()  # warm-up
    v = panel(A=[0.0, 5.0, 0.0, NAN])
    assert ev(op("ts_zero_ratio", field("volume"), window=4), volume=v)["A"].iloc[3] == pytest.approx(0.5)


def test_ts_corr_and_ts_rank():
    x, y = panel(A=[1.0, 2.0, 3.0, 4.0]), panel(A=[2.0, 4.0, 6.0, 8.0])
    c = ev(op("ts_corr", field("close"), field("volume"), window=4), close=x, volume=y)["A"]
    assert c.iloc[3] == pytest.approx(1.0)
    c2 = ev(op("ts_corr", field("close"), field("volume"), window=4), close=x, volume=panel(A=[4.0, 3.0, 2.0, 1.0]))["A"]
    assert c2.iloc[3] == pytest.approx(-1.0)
    const_y = ev(op("ts_corr", field("close"), field("volume"), window=4), close=x, volume=panel(A=[5.0] * 4))["A"]
    assert math.isnan(const_y.iloc[3])  # constant window: NaN, not 0
    r = ev(op("ts_rank", field("close"), window=3), close=panel(A=[1.0, 3.0, 2.0]))["A"]
    assert r.iloc[2] == pytest.approx(2 / 3)


def test_cross_sectional_operators_use_each_row_independently():
    x = panel(A=[10.0, 1.0], B=[30.0, 2.0], C=[20.0, NAN])
    r = ev(op("cs_rank", field("close")), close=x)
    assert r.iloc[0].tolist() == pytest.approx([1 / 3, 1.0, 2 / 3])
    assert r.iloc[1]["A"] == 0.5 and r.iloc[1]["B"] == 1.0 and math.isnan(r.iloc[1]["C"])  # NaN stays NaN
    z = ev(op("cs_zscore", field("close")), close=panel(A=[1.0], B=[2.0], C=[3.0]))
    assert z.iloc[0].tolist() == pytest.approx([-1.0, 0.0, 1.0])
    same = ev(op("cs_zscore", field("close")), close=panel(A=[5.0], B=[5.0]))
    assert same.isna().all().all()  # zero dispersion: NaN, never silent 0


def test_columns_are_independent():
    x = panel(A=[1.0, 2.0, 3.0], B=[NAN, NAN, NAN])
    m = ev(op("ts_mean", field("close"), window=2), close=x)
    assert m["A"].iloc[2] == 2.5 and m["B"].isna().all()
