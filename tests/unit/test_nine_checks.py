"""Nine checks (T-146 B11): Piotroski F-score on hand-built companies, UNKNOWN handling, PIT anomaly flags."""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from egxlab.lakehouse.pit import NoFundamentals
from egxlab.research import nine_checks as N
from tests.unit.investor_lake import START, fundamentals, make_home, with_fundamentals

UTC = timezone.utc
PREV = {"net_income": 50, "total_assets": 1000, "cfo": 80, "long_term_debt": 300, "current_assets": 400,
        "current_liabilities": 300, "shares_outstanding": 100, "gross_profit": 400, "revenue": 1000}
CUR = {"net_income": 80, "total_assets": 1000, "cfo": 100, "long_term_debt": 250, "current_assets": 500,
       "current_liabilities": 300, "shares_outstanding": 100, "gross_profit": 450, "revenue": 1100}


def test_f_score_of_an_improving_two_year_company_is_nine():
    r = N.piotroski(CUR, PREV)
    assert r["score"] == 9 and r["n_known"] == 9 and set(r["signals"].values()) == {1}


def test_each_signal_flips_independently():
    assert N.piotroski({**CUR, "shares_outstanding": 110}, PREV)["signals"]["no_new_equity"] == 0
    assert N.piotroski({**CUR, "cfo": 70}, PREV)["signals"]["accrual_cfo_above_net_income"] == 0   # 70 < NI 80
    r = N.piotroski({**CUR, "net_income": 40, "cfo": -5}, PREV)
    assert r["signals"]["roa_improved"] == 0 and r["signals"]["cfo_positive"] == 0 and r["score"] == 6


def test_missing_inputs_are_unknown_not_zero():
    no_cfo = {k: v for k, v in CUR.items() if k != "cfo"}
    r = N.piotroski(no_cfo, PREV)
    assert r["signals"]["cfo_positive"] == r["signals"]["accrual_cfo_above_net_income"] == N.UNKNOWN
    assert (r["score"], r["n_known"], r["n_signals"]) == (7, 7, 9)             # 7 known signals, all 1
    nothing = N.piotroski(CUR, None)                                             # no prior year: every delta unknown
    assert nothing["n_known"] == 3 and nothing["score"] == 3
    empty = N.piotroski({}, None)
    assert empty["n_known"] == 0 and empty["score"] == 0 and set(empty["signals"].values()) == {N.UNKNOWN}


def test_bank_variant_swaps_the_three_industrial_signals():
    cur = {"net_income": 20, "total_assets": 1000, "cfo": 30, "long_term_debt": 50, "shares_outstanding": 100,
           "loans": 600, "deposits": 1000, "net_interest_income": 40, "fee_income": 10}
    prev = {"net_income": 15, "total_assets": 1000, "long_term_debt": 60, "shares_outstanding": 100, "loans": 650,
            "deposits": 1000, "net_interest_income": 35, "fee_income": 12}
    r = N.piotroski(cur, prev, bank=True)
    assert r["variant"] == "bank" and "current_ratio_improved" not in r["signals"]
    assert r["signals"]["loans_to_deposits_fell"] == 1 and r["signals"]["net_interest_margin_improved"] == 1
    assert r["signals"]["fee_income_to_assets_improved"] == 0
    assert (r["score"], r["n_known"]) == (8, 9)


def _vol(n, spike_at=None):
    ix = [START + timedelta(days=i) for i in range(n)]
    return pd.Series([400 if i == spike_at else 100 for i in range(n)], index=ix)


def test_unusual_volume_flag_is_point_in_time():
    v = _vol(80, spike_at=70)
    assert N.unusual_volume(v, START + timedelta(days=79))["flag"] is False       # the spike is no longer the latest
    hit = N.unusual_volume(v, START + timedelta(days=70))
    assert hit["flag"] is True and hit["multiple"] == 4.0 and hit["median_60"] == 100.0
    # a later spike cannot leak into an earlier as-of date
    assert N.unusual_volume(_vol(80, spike_at=75), START + timedelta(days=70))["flag"] is False
    assert N.unusual_volume(_vol(30), START + timedelta(days=29))["flag"] == N.UNKNOWN


def test_filing_cadence_flag():
    f = [datetime(2025, 3, 1, tzinfo=UTC), datetime(2025, 6, 1, tzinfo=UTC), datetime(2025, 9, 1, tzinfo=UTC),
         datetime(2026, 1, 15, tzinfo=UTC)]
    ok = N.filing_cadence(f, datetime(2025, 12, 15, tzinfo=UTC))                  # the 2026 filing is not yet public
    assert ok["flag"] is False and ok["median_gap_days"] == 92.0
    assert N.filing_cadence(f[:3], datetime(2026, 2, 1, tzinfo=UTC))["flag"] is True     # 153 days > 1.5 x 92
    assert N.filing_cadence(f[:2], datetime(2026, 2, 1, tzinfo=UTC))["flag"] == N.UNKNOWN


def test_nine_checks_from_the_lakehouse_uses_only_published_facts(tmp_path, monkeypatch):
    bars = [(10.0, 100)] * 79 + [(10.0, 400)]
    home = make_home(tmp_path / "lake", {"AAA": bars}).home
    av_prev, av_cur = datetime(2025, 3, 1, tzinfo=UTC), datetime(2026, 3, 1, tzinfo=UTC)
    facts = [("AAA", k, float(v), date(2024, 12, 31), av_prev) for k, v in PREV.items()] + \
            [("AAA", k, float(v), date(2025, 12, 31), av_cur) for k, v in CUR.items()]
    with_fundamentals(monkeypatch, fundamentals(facts))
    ts = datetime(2026, 3, 2, tzinfo=UTC)
    # the bars end 2025-03-21; evaluate at a time after both filings
    r = N.nine_checks(home, "AAA", ts)
    assert r["f_score"]["score"] == 9 and r["f_score"]["current_period"] == "2025-12-31"
    assert r["f_score"]["prior_period"] == "2024-12-31"
    before = N.nine_checks(home, "AAA", datetime(2025, 3, 21, 23, tzinfo=UTC))     # only the prior filing is public
    assert before["f_score"]["n_known"] == 3 and before["f_score"]["current_period"] == "2024-12-31"
    assert before["unusual_volume"]["flag"] is True
    assert N.nine_checks(home, "ZZZ", ts)["f_score"]["n_known"] == 0


def test_no_fundamentals_table_is_refused(tmp_path):
    home = make_home(tmp_path / "lake", {"AAA": [(10.0, 1)]}).home
    with pytest.raises(NoFundamentals):
        N.nine_checks(home, "AAA", datetime(2026, 1, 1, tzinfo=UTC))
