"""Same-session PARTIAL report reissue and idempotency invariants (T-073)."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

import pandas as pd
import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.forecast import baselines
from egxlab.identity import master
from egxlab.ledger import writer as lw
from egxlab.marketdata import Bar, bars_asof, put_bars
from egxlab.ops import demo

pytestmark = pytest.mark.invariant

UNPRICED = "DEMO-NOPX"
PRICED = "DEMO-FXA"


def _hold_unpriced(store: Store, start_session, trade_session, recorded_at: datetime, *, qty: Decimal = Decimal(100)) -> None:
    v = C.SecurityVersion(
        security_id=UNPRICED,
        valid_from=start_session,
        ticker="NOPX",
        isin="ZZDEMO999001",
        name_en="No Price Demo Co",
        issuer_id="ISS-DEMO-NOPX",
        origin=C.Origin.DEMO,
    )
    if not master.versions_for(store, UNPRICED):
        master.add_version(store, v)
    lw.LedgerWriter(store).append(
        C.LedgerEvent(
            event_id=f"test:hold:{UNPRICED}:{qty}",
            lane=C.Lane.ACTUAL,
            account_id="main",
            event_type=C.LedgerEventType.BUY_FILL,
            event_date=trade_session,
            recorded_at=recorded_at,
            security_id=UNPRICED,
            quantity=qty,
            price=Decimal("10.00"),
            fees=Decimal("2.00"),
            settlement_date=trade_session,
            origin=C.Origin.DEMO,
            note="held name without close",
        )
    )


def _setup_demo(tmp_path):
    st = load_settings(None, home=tmp_path / "home", mode="demo")
    with demo.build(st, fresh=True) as s:
        bars = bars_asof(s, None, origins=[C.Origin.DEMO])
        cal = sorted(set(bars["session"]))
    return st, cal


def test_partial_report_reissues_without_force_after_missing_held_price_is_supplied(tmp_path):
    st, cal = _setup_demo(tmp_path)
    as_of = cal[-1]
    t1 = utcnow()
    with Store.open(st.db_path) as s:
        _hold_unpriced(s, cal[0], cal[-5], t1)
        t1 = utcnow() + timedelta(seconds=1)
        r1 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t1)
        assert r1.status == "PARTIAL"
        assert r1.reused is False
        assert UNPRICED in r1.report.body["book"].get("valuation_unavailable", [])
        assert r1.report.body["proposal"] is None
        r1_json_before = r1.paths["json"].read_text(encoding="utf-8")

        obs = C.SourceObservation(
            observation_id="obs_test_nopx_late_bar",
            origin=C.Origin.DEMO,
            source_id="test:late_bar",
            source_identity="late price arrival for DEMO-NOPX",
            fetched_at=t1 + timedelta(seconds=1),
            content_hash=content_hash({"sid": UNPRICED, "session": as_of.isoformat(), "close": "12.20"}),
            parser_version="test/1",
            retention_basis="unit test fixture",
        )
        put_bars(
            s,
            [Bar(UNPRICED, as_of, Decimal("12.00"), Decimal("12.50"), Decimal("11.80"), Decimal("12.20"),
                 Decimal("50000"), Decimal("610000.00"), 120)],
            obs,
            available_at=datetime.combine(as_of, time(15, 0), tzinfo=timezone.utc),
        )
        t2 = utcnow() + timedelta(seconds=2)

        r2 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t2)
        assert r2.status == "COMPLETE"
        assert r2.reused is False
        assert r2.report.run_id != r1.report.run_id
        assert r2.report.report_id != r1.report.report_id
        assert r2.report.body["book"]["equity"] is not None
        assert "valuation_unavailable" not in r2.report.body["book"]
        assert r2.report.body["proposal"] is not None

        # Earlier PARTIAL report stays immutable on disk and in store
        stored_r1 = s.get(pipeline.DailyReport, r1.report.report_id)
        assert stored_r1 is not None and stored_r1.numeric_hash == r1.report.numeric_hash
        assert r1.paths["json"].read_text(encoding="utf-8") == r1_json_before
        assert pipeline.verify_report(s, r1.report.report_id, r1.paths["json"]) == []
        assert pipeline.verify_report(s, r2.report.report_id, r2.paths["json"]) == []

        # Subsequent unforced call reuses the COMPLETE reissue instead of spawning a third run
        r3 = pipeline.run_daily(s, st, as_of=as_of)
        assert r3.reused is True
        assert r3.status == "COMPLETE"
        assert r3.report.report_id == r2.report.report_id
        assert len(s.query(pipeline.DailyReport)) == 2


def test_partial_report_unchanged_rerun_is_idempotent_and_failed_retry_keeps_partial(tmp_path, monkeypatch):
    st, cal = _setup_demo(tmp_path)
    as_of = cal[-1]
    t1 = utcnow()
    with Store.open(st.db_path) as s:
        _hold_unpriced(s, cal[0], cal[-5], t1)
        t1 = utcnow() + timedelta(seconds=1)
        r1 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t1)
        assert r1.status == "PARTIAL"

        t2 = t1 + timedelta(seconds=5)
        r2 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t2)
        assert r2.reused is True
        assert r2.status == "PARTIAL"
        assert r2.report.report_id == r1.report.report_id
        assert len(s.query(pipeline.DailyReport)) == 1
        assert s.conn.execute("SELECT COUNT(*) FROM runs WHERE kind='daily_report'").fetchone()[0] == 1

        def boom(*_args, **_kwargs):
            raise RuntimeError("injected risk boom")

        monkeypatch.setattr(pipeline, "assess_security", boom)
        obs = C.SourceObservation(
            observation_id="obs_test_nopx_boom",
            origin=C.Origin.DEMO,
            source_id="test:late_bar",
            source_identity="late price during failing retry",
            fetched_at=t2 + timedelta(seconds=1),
            content_hash=content_hash({"sid": UNPRICED, "session": as_of.isoformat(), "close": "11.00"}),
            parser_version="test/1",
            retention_basis="unit test fixture",
        )
        put_bars(
            s,
            [Bar(UNPRICED, as_of, Decimal("11.00"), Decimal("11.20"), Decimal("10.90"), Decimal("11.00"),
                 Decimal("20000"), Decimal("220000.00"), 60)],
            obs,
            available_at=datetime.combine(as_of, time(15, 0), tzinfo=timezone.utc),
        )
        t3 = utcnow() + timedelta(seconds=2)
        with pytest.raises(RuntimeError, match="injected risk boom") as exc:
            pipeline.run_daily(s, st, as_of=as_of, issued_at=t3)
        assert exc.value.egx_run_state["outcome"] == "finalized_kept"
        assert exc.value.egx_run_state["run_id"] == r1.report.run_id
        assert s.run(r1.report.run_id)["status"] == "PARTIAL"

        # Now let stage evaluation succeed, and inject failure at file export after reissue is stored:
        # earlier PARTIAL run r1 stays PARTIAL while the new candidate run is recorded FAILED and retryable.
        monkeypatch.undo()

        def export_boom(*_args, **_kwargs):
            raise RuntimeError("injected export boom")

        monkeypatch.setattr(pipeline, "write_report_files", export_boom)
        with pytest.raises(RuntimeError, match="injected export boom") as exc2:
            pipeline.run_daily(s, st, as_of=as_of, issued_at=t3 + timedelta(seconds=1))
        assert s.run(r1.report.run_id)["status"] == "PARTIAL"
        assert exc2.value.egx_run_state["run_id"] != r1.report.run_id
        assert exc2.value.egx_run_state["outcome"] == "recorded_failed"


def test_same_session_force_new_run_after_ledger_fill_updates_risk_without_idempotency_conflict(tmp_path):
    st, cal = _setup_demo(tmp_path)
    as_of = cal[-1]
    t1 = utcnow()
    with Store.open(st.db_path) as s:
        r1 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t1)
        c1 = next(c for c in r1.report.body["cards"] if c["security_id"] == PRICED)
        conc_before = c1["risk"]["concentration"]
        aid_before = c1["risk"]["assessment_id"]
        assert conc_before is not None and conc_before > 0

        t_fill = t1 + timedelta(seconds=2)
        lw.LedgerWriter(s).append(
            C.LedgerEvent(
                event_id="test:cash:deposit:reissue",
                lane=C.Lane.ACTUAL,
                account_id="main",
                event_type=C.LedgerEventType.CASH_DEPOSIT,
                event_date=as_of,
                recorded_at=t_fill,
                amount=Decimal("2000000.00"),
                origin=C.Origin.DEMO,
                note="deposit changes portfolio value while PRICED shares stay unchanged",
            )
        )
        t2 = t_fill + timedelta(seconds=1)
        r2 = pipeline.run_daily(s, st, as_of=as_of, issued_at=t2, force_new_run=True)
        assert r2.report.report_id != r1.report.report_id
        c2 = next(c for c in r2.report.body["cards"] if c["security_id"] == PRICED)
        assert c2["risk"]["concentration"] != conc_before
        assert c2["risk"]["assessment_id"] != aid_before
        assert pipeline.verify_report(s, r1.report.report_id, r1.paths["json"]) == []
        assert pipeline.verify_report(s, r2.report.report_id, r2.paths["json"]) == []

        # Baselines issued at the same timestamp with changed closes/cutoffs produce distinct forecast_ids
        s1 = pd.Series([10.0, 10.5, 11.0], index=cal[-3:])
        s2 = pd.Series([10.0, 10.5, 12.0], index=cal[-3:])
        f1 = baselines.no_change(
            s1, security_id=PRICED, anchor_session=as_of, horizon_sessions=5,
            issued_at=t2, info_cutoff=t1, origin=C.Origin.DEMO, sessions=cal[-3:],
        )
        f2 = baselines.no_change(
            s2, security_id=PRICED, anchor_session=as_of, horizon_sessions=5,
            issued_at=t2, info_cutoff=t2, origin=C.Origin.DEMO, sessions=cal[-3:],
        )
        assert f1.forecast_id != f2.forecast_id
        with s.tx():
            s.put(f1, id_field="forecast_id")
            s.put(f2, id_field="forecast_id")
