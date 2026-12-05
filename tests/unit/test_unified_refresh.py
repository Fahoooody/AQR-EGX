"""Batch 3 A09 tests: unified refresh checkpoints, duplicate lock, missed-day catchup, quotas, backfill, and LKG recovery."""
from datetime import date
import json

import pytest

from egxlab.staging.core import EgxCalendar
from egxlab.staging.unified_refresh import (
    REFRESH_DOMAINS,
    DomainTaskResult,
    DuplicateRunError,
    QuotaExhaustedError,
    UnifiedRefreshCoordinator,
    compute_missed_sessions,
)


def test_missed_sessions_skip_egx_weekends_and_holidays():
    cal = EgxCalendar.load()
    # Thu 2026-10-08 is a holiday; Fri/Sat 2026-10-09..10 weekend; Sun 2026-10-11 is first session after 2026-10-07
    missed = compute_missed_sessions(date(2026, 10, 7), date(2026, 10, 12), cal)
    assert missed == [date(2026, 10, 11), date(2026, 10, 12)]


def test_duplicate_run_blocked_by_active_lock(tmp_path):
    coord = UnifiedRefreshCoordinator(tmp_path / "refresh")
    coord.lock_path.parent.mkdir(parents=True, exist_ok=True)
    coord.lock_path.write_text(json.dumps({"pid": 99999, "acquired_at_utc": "2099-01-01T00:00:00+00:00"}), encoding="utf-8")

    with pytest.raises(DuplicateRunError, match="DUPLICATE_RUN_BLOCKED"):
        coord.run_cycle({"prices": lambda d, c: DomainTaskResult(status="OK")})


def test_domain_failure_isolation_and_lkg_preservation(tmp_path):
    cal = EgxCalendar.load()
    coord = UnifiedRefreshCoordinator(tmp_path / "refresh")
    snap_dir = tmp_path / "snap_v1"
    snap_dir.mkdir()

    # Cycle 1 succeeds on prices & news
    s1 = coord.run_cycle(
        {
            "prices": lambda dates, _ctx: DomainTaskResult(
                status="OK",
                processed_dates=tuple(d.isoformat() for d in dates),
                snapshot_id="snap_v1",
                snapshot_dir=str(snap_dir),
            ),
            "news": lambda dates, _ctx: DomainTaskResult(status="OK", processed_dates=tuple(d.isoformat() for d in dates)),
        },
        target_date=date(2026, 12, 2),
        calendar=cal,
    )
    assert s1["any_failed"] is False
    assert coord.recover_last_known_good()["lkg_snapshot"]["snapshot_id"] == "snap_v1"

    # Cycle 2: prices fails, disclosures succeeds -> isolated failure preserves LKG and records missed day for prices
    def _boom(_dates, _ctx):
        raise RuntimeError("Upstream 503")

    s2 = coord.run_cycle(
        {
            "prices": _boom,
            "disclosures": lambda dates, _ctx: DomainTaskResult(status="OK", processed_dates=tuple(d.isoformat() for d in dates)),
        },
        target_date=date(2026, 12, 3),
        calendar=cal,
    )
    assert s2["any_failed"] is True
    assert s2["lkg_preserved"] is True
    assert s2["domains"]["prices"]["status"] == "FAILED"
    assert s2["domains"]["disclosures"]["status"] == "OK"
    assert coord.recover_last_known_good()["lkg_snapshot"]["snapshot_id"] == "snap_v1"
    assert coord.recover_last_known_good("prices")["lkg"]["last_ok_date"] == "2026-12-02"

    cp = coord.load_checkpoint()
    assert "2026-12-03" in cp["domains"]["prices"]["pending_missed_days"]

    # Cycle 3 catches up missed 2026-12-03 for prices automatically!
    seen_prices = []
    coord.run_cycle(
        {
            "prices": lambda dates, _ctx: seen_prices.extend(dates) or DomainTaskResult(
                status="OK", processed_dates=tuple(d.isoformat() for d in dates), snapshot_id="snap_v2", snapshot_dir=str(snap_dir)
            ),
        },
        target_date=date(2026, 12, 3),
        calendar=cal,
    )
    assert seen_prices == [date(2026, 12, 3)]
    assert coord.load_checkpoint()["domains"]["prices"]["pending_missed_days"] == []
    assert coord.load_checkpoint()["domains"]["prices"]["last_ok_date"] == "2026-12-03"


def test_backfill_queue_and_source_quotas_defer_cleanly(tmp_path):
    cal = EgxCalendar.load()
    coord = UnifiedRefreshCoordinator(tmp_path / "refresh", default_quotas={"egx": 2})
    coord.enqueue_backfill("disclosures", [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26)])

    # Seed last_ok_date = 2026-12-03 so only queued backfill dates remain
    st = coord.load_checkpoint()
    st["domains"]["disclosures"]["last_ok_date"] = "2026-12-03"
    coord.save_checkpoint(st)

    def _run_disc(dates, _ctx):
        if len(dates) == 0:
            raise QuotaExhaustedError("No quota")
        return DomainTaskResult(status="OK", processed_dates=tuple(d.isoformat() for d in dates), quota_used=len(dates), source="egx")

    s1 = coord.run_cycle(
        {"disclosures": _run_disc},
        target_date=date(2026, 12, 3),
        calendar=cal,
        domain_sources={"disclosures": "egx"},
    )
    assert s1["domains"]["disclosures"]["processed"] == ["2026-11-24", "2026-11-25"]
    assert coord.load_checkpoint()["domains"]["disclosures"]["backfill_queue"] == ["2026-11-26"]

    # Second run same UTC day sees 0 egx quota left and defers 2026-11-26 without losing it
    s2 = coord.run_cycle(
        {"disclosures": _run_disc},
        target_date=date(2026, 12, 3),
        calendar=cal,
        domain_sources={"disclosures": "egx"},
    )
    assert s2["domains"]["disclosures"]["status"] == "QUOTA_EXHAUSTED"
    assert coord.load_checkpoint()["domains"]["disclosures"]["backfill_queue"] == ["2026-11-26"]
    assert set(REFRESH_DOMAINS) == {"prices", "news", "disclosures", "official_notices", "corporate_actions", "fundamentals"}


def test_run_eod_refresh_blocks_duplicates_and_preserves_lkg_on_error(tmp_path, monkeypatch):
    from egxlab.api import lakehouse_view as LAKE
    import egxlab.lakehouse.sources.bars_tv as bars_tv

    enrich = tmp_path / "enrichment"
    coord = UnifiedRefreshCoordinator(enrich / "unified_refresh")
    coord.record_snapshot_lkg("20261202T160000Z")

    # Active lock blocks duplicate EOD refresh and preserves LKG snapshot_id
    coord.lock_path.parent.mkdir(parents=True, exist_ok=True)
    coord.lock_path.write_text(json.dumps({"pid": 99999, "acquired_at_utc": "2099-01-01T00:00:00+00:00"}), encoding="utf-8")
    res_dup = LAKE.run_eod_refresh(enrichment_home=enrich, home_dir=tmp_path / "home", mode_env="real")
    assert res_dup.ok is False
    assert "duplicate" in res_dup.message.lower()
    assert res_dup.snapshot_id == "20261202T160000Z"
    coord.lock_path.unlink()

    # Source fetch error isolates failure and preserves prior LKG snapshot_id without leaving lock behind
    monkeypatch.setattr(bars_tv, "refresh_tradingview_json", lambda _e: (_ for _ in ()).throw(RuntimeError("TV down")))
    res_err = LAKE.run_eod_refresh(enrichment_home=enrich, home_dir=tmp_path / "home", mode_env="real")
    assert res_err.ok is False
    assert "last-known-good snapshot preserved" in res_err.message
    assert res_err.snapshot_id == "20261202T160000Z"
    assert not coord.lock_path.exists()

    # Intraday capture during market hours refuses snapshot/LKG advance and preserves LKG
    tv_intra = enrich / "tv_intra.json"
    enrich.mkdir(parents=True, exist_ok=True)
    tv_intra.write_text(json.dumps({"fetched_at_utc": "2026-12-03T10:00:00+00:00", "rows": [{"symbol": "COMI", "close": 80.0, "volume": 1000}]}), encoding="utf-8")
    monkeypatch.setattr(bars_tv, "refresh_tradingview_json", lambda _e: (tv_intra, 1, "2026-12-03T10:00:00+00:00"))
    monkeypatch.setattr(bars_tv, "append_tv_eod_bars", lambda *_a, **_k: {"session_date": "2026-12-03", "matched_rows": 0, "skipped_intraday": 1, "created": False, "confidence": "LOW_INTRADAY"})
    res_intra = LAKE.run_eod_refresh(enrichment_home=enrich, home_dir=tmp_path / "home", mode_env="real")
    assert res_intra.ok is False
    assert "INTRADAY_SKIPPED" in res_intra.message
    assert res_intra.snapshot_id == "20261202T160000Z"


def test_run_eod_refresh_records_real_derived_lkg_snapshot_recoverably(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    import pandas as pd
    from egxlab.api import lakehouse_view as LAKE
    from egxlab.lakehouse.store import Lakehouse
    import egxlab.lakehouse.sources.bars_tv as bars_tv

    lh = Lakehouse.create(tmp_path / "lake")
    rec_ts = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    lh.append("securities", pd.DataFrame([{"source_id": "SRC", "isin": "EGS0001", "ticker": "COMI", "name": "CIB", "first_trade_date": date(2020, 1, 1), "last_trade_date": None, "status": "ACTIVE", "available_at": datetime(2025, 1, 1, tzinfo=timezone.utc), "observed_at": None}]), source_id="SRC", source_path="syn", source_sha256="x", recorded_at=rec_ts)
    lh.append("bars_raw", pd.DataFrame([
        {"source_id": "EGX", "isin": "EGS0001", "ticker": "COMI", "trade_date": date(2026, 12, 2), "open": 80.0, "high": 81.0, "low": 79.0, "close": 80.5, "volume": 1000, "value": 80500.0, "currency": "EGP", "price_basis": "RAW", "source_flags": None, "available_at": datetime(2026, 12, 2, 13, 30, tzinfo=timezone.utc), "observed_at": rec_ts},
        {"source_id": "EGX", "isin": "EGS0001", "ticker": "COMI", "trade_date": date(2026, 12, 3), "open": 81.0, "high": 82.0, "low": 80.0, "close": 81.5, "volume": 1200, "value": 97800.0, "currency": "EGP", "price_basis": "RAW", "source_flags": None, "available_at": datetime(2026, 12, 3, 13, 30, tzinfo=timezone.utc), "observed_at": rec_ts},
    ]).assign(volume=lambda x: x["volume"].astype("Int64")), source_id="EGX", source_path="syn", source_sha256="x", recorded_at=rec_ts)
    enrich = tmp_path / "enrich"
    enrich.mkdir()
    tv_json = enrich / "tv.json"
    tv_json.write_text(json.dumps({"fetched_at_utc": "2026-12-03T15:00:00+00:00", "rows": [{"symbol": "COMI", "close": 81.5, "volume": 1200}]}), encoding="utf-8")
    monkeypatch.setenv("EGXLAB_LAKEHOUSE", str(lh.home))
    monkeypatch.setattr(bars_tv, "refresh_tradingview_json", lambda _e: (tv_json, 1, "2026-12-03T15:00:00+00:00"))
    monkeypatch.setattr(LAKE, "generate_daily_brief", lambda **_k: type("B", (), {"as_of_date": "2026-12-03", "regime_note": "NEUTRAL"})())

    out = LAKE.run_eod_refresh(enrichment_home=enrich, home_dir=tmp_path / "home", mode_env="real")
    assert out.ok is True and out.snapshot_id.startswith("research_snapshot_")
    lkg = UnifiedRefreshCoordinator(enrich / "unified_refresh").recover_last_known_good()
    assert lkg["snapshot_valid"] is True
    assert lkg["lkg_snapshot"]["snapshot_id"] == out.snapshot_id
    assert "derived" in lkg["lkg_snapshot"]["snapshot_dir"]


def test_quota_gate_on_empty_work_dates_and_dict_failure_keeps_pending_and_priority(tmp_path):
    cal = EgxCalendar.load()
    coord = UnifiedRefreshCoordinator(tmp_path / "refresh_q", default_quotas={"egx": 1})
    coord.enqueue_backfill("disclosures", [date(2026, 11, 10)])
    st = coord.load_checkpoint()
    st["domains"]["disclosures"]["pending_missed_days"] = ["2026-12-02"]
    coord.save_checkpoint(st)

    # Dict failure with processed_dates=[] must NOT drop pending or backfill dates
    s_fail = coord.run_cycle(
        {"disclosures": lambda _d, _c: {"status": "FAILED", "processed_dates": [], "error": "boom"}},
        target_date=date(2026, 12, 3),
        calendar=cal,
        domain_sources={"disclosures": "egx"},
    )
    assert s_fail["domains"]["disclosures"]["status"] == "FAILED"
    cp_after_fail = coord.load_checkpoint()
    assert cp_after_fail["domains"]["disclosures"]["pending_missed_days"] == ["2026-12-02", "2026-12-03"]
    assert cp_after_fail["domains"]["disclosures"]["backfill_queue"] == ["2026-11-10"]

    # With quota=1, current pending missed day (2026-12-02) must execute ahead of historical backfill (2026-11-10)
    seen = []
    coord.run_cycle(
        {"disclosures": lambda dates, _c: seen.extend(dates) or DomainTaskResult(status="OK", processed_dates=tuple(d.isoformat() for d in dates), quota_used=1, source="egx")},
        target_date=date(2026, 12, 3),
        calendar=cal,
        domain_sources={"disclosures": "egx"},
    )
    assert seen == [date(2026, 12, 2)]

    # Next call with 0 remaining quota must be blocked EVEN when work_dates would be empty
    called = []
    coord.run_cycle({"prices": lambda d, c: DomainTaskResult(status="OK", processed_dates=(date(2026, 12, 3).isoformat(),), quota_used=1, source="tv")}, quotas={"tv": 1}, target_date=date(2026, 12, 3), calendar=cal, domain_sources={"prices": "tv"})
    s_empty_q = coord.run_cycle({"prices": lambda d, c: called.append(d) or DomainTaskResult(status="OK")}, quotas={"tv": 1}, target_date=date(2026, 12, 3), calendar=cal, domain_sources={"prices": "tv"})
    assert s_empty_q["domains"]["prices"]["status"] == "QUOTA_EXHAUSTED"
    assert called == []
