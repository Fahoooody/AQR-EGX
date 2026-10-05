from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from egxlab import contracts as C
from egxlab.db.store import IdempotencyConflict, ReadOnlyStore, Store, WriterLocked
from egxlab.marketdata import Bar, bars_asof, put_bars
from tests.conftest import fixture_obs

T0 = datetime(2026, 1, 5, 14, tzinfo=timezone.utc)
T1 = datetime(2026, 1, 9, 14, tzinfo=timezone.utc)


def bar(close, s=date(2026, 1, 4), sec="FXA"):
    c = D(close)
    return Bar(sec, s, c, c, c, c, D(1000))


def test_revision_is_new_version_and_asof_respects_knowledge_time(store, monkeypatch):
    import egxlab.marketdata as md
    monkeypatch.setattr(md, "utcnow", lambda: T0)
    assert put_bars(store, [bar("10")], fixture_obs("o1"), available_at=T0)["inserted"] == 1
    assert put_bars(store, [bar("10")], fixture_obs("o1"), available_at=T0)["unchanged"] == 1
    monkeypatch.setattr(md, "utcnow", lambda: T1)
    assert put_bars(store, [bar("11")], fixture_obs("o2"), available_at=T1)["revised"] == 1
    early = bars_asof(store, datetime(2026, 1, 6, tzinfo=timezone.utc))
    late = bars_asof(store, datetime(2026, 1, 10, tzinfo=timezone.utc))
    assert early["close"].tolist() == [10.0]
    assert late["close"].tolist() == [11.0]


def test_invalid_bar_quarantined(store):
    b = Bar("FXA", date(2026, 1, 4), D(10), D(9), D(11), D(10), D(5))  # high < low
    assert put_bars(store, [b], fixture_obs(), available_at=T0)["quarantined"] == 1
    assert store.quarantined()[0]["reason"] == "OHLC inconsistent"


def test_append_only_and_idempotency(store):
    put_bars(store, [bar("10")], fixture_obs(), available_at=T0)
    with pytest.raises(Exception, match="append-only"):
        store.conn.execute("UPDATE price_bars SET close='99'")
    with pytest.raises(IdempotencyConflict):
        store.put_observation(fixture_obs(parser_version="other"))


def test_single_writer_and_readonly(tmp_path):
    p = tmp_path / "x.sqlite"
    w = Store.open(p)
    with pytest.raises(WriterLocked):
        Store.open(p)
    ro = Store.open_readonly(p)
    with pytest.raises(ReadOnlyStore):
        ro.quarantine("x", "y", {})
    import sqlite3
    with pytest.raises(sqlite3.OperationalError):
        ro.conn.execute("INSERT INTO runs(run_id,kind,status,started_at) VALUES ('a','b','c','d')")
    ro.close(); w.close()
    Store.open(p).close()  # lock released


def test_corporate_action_date_order_is_validated():
    from datetime import date
    base = dict(action_id="a", security_id="S", action_type=C.CorporateActionType.CASH_DIVIDEND, origin=C.Origin.FIXTURE,
                cash_per_share=D("1"), ex_date=date(2020, 4, 7))
    C.CorporateAction(**base, record_date=date(2020, 4, 8), payment_date=date(2020, 4, 9))
    with pytest.raises(ValueError, match="record_date"):
        C.CorporateAction(**base, record_date=date(2020, 4, 6))
    with pytest.raises(ValueError, match="payment_date"):
        C.CorporateAction(**base, payment_date=date(2020, 4, 1))
