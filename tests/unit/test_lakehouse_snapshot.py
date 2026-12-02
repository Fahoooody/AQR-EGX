"""Research snapshot (T-143 B7): reconciled actions in returns, point-in-time, manifest, views. Synthetic data only."""
import json
from datetime import date, datetime, timezone
from decimal import Decimal

import pandas as pd
import pytest

from egxlab.lakehouse import ConsensusRule, Lakehouse, consensus
from egxlab.lakehouse.build import _tiers
from egxlab.lakehouse.research_snapshot import build_research_snapshot

UTC = timezone.utc
T0 = datetime(2026, 1, 1, tzinfo=UTC)
KTS = datetime(2026, 3, 3, 23, tzinfo=UTC)


def bar(day, close="10", src="S1", av=None, o=None, h=None, l=None):
    c = Decimal(close)
    return {"source_id": src, "isin": "EGX1", "ticker": "T", "trade_date": date(2026, 3, day), "open": o, "high": h,
            "low": l, "close": c, "volume": 100, "value": None, "currency": "EGP", "price_basis": "RAW",
            "source_flags": None, "available_at": av or datetime(2026, 3, day, 16, tzinfo=UTC), "observed_at": None}


def action(src, day, cash, av=datetime(2026, 2, 1, tzinfo=UTC)):
    return {"source_id": src, "isin": "EGX1", "ex_date": date(2026, 3, day), "kind": "DIVIDEND", "split_factor": None,
            "cash_amount": Decimal(cash), "currency": "EGP", "source_flags": None, "available_at": av, "observed_at": None}


def put(lake, table, rows, src):
    return lake.append(table, pd.DataFrame(rows), source_id=src, source_path="p", source_sha256="x", recorded_at=T0)


@pytest.fixture
def lake(tmp_path):
    lk = Lakehouse.create(tmp_path / "lake")
    put(lk, "bars_raw", [bar(1), bar(2), bar(3), bar(4)], "S1")  # the 4th bar is published after KTS
    put(lk, "corporate_actions", [action("S1", 2, "0.5"), action("S1", 3, "0.5")], "S1")
    put(lk, "corporate_actions", [action("S2", 2, "0.9"),  # disagrees with S1: CONFLICT
                                  action("S2", 3, "0.5", av=datetime(2026, 3, 5, tzinfo=UTC))], "S2")  # not yet known at KTS
    return lk


def test_conflict_flagged_not_applied_single_source_applied_and_future_absent(lake):
    m = build_research_snapshot(lake.home, knowledge_ts=KTS)
    snap = lake.home / "derived" / m["snapshot_id"]
    r = pd.read_parquet(snap / "returns.parquet")
    c = pd.read_parquet(snap / "consensus.parquet")
    r["trade_date"], c["trade_date"] = pd.to_datetime(r["trade_date"]).dt.date, pd.to_datetime(c["trade_date"]).dt.date
    assert {"bar_flags_t", "bar_flags_prev"} <= set(r.columns)
    r = r.set_index("trade_date")
    assert date(2026, 3, 4) not in set(c["trade_date"]) and date(2026, 3, 4) not in r.index  # bar available after KTS
    assert r.loc[date(2026, 3, 2), "dividend"] == 0 and r.loc[date(2026, 3, 2), "ret"] == 0  # conflict not applied
    assert r.loc[date(2026, 3, 2), "flags"].split(",")[0] == "ACTION_CONFLICT:DIVIDEND:2026-03-02"  # then NO_RF etc: no macro here
    assert r.loc[date(2026, 3, 3), "dividend"] == 0.5 and r.loc[date(2026, 3, 3), "ret"] == pytest.approx(0.05)
    assert r.loc[date(2026, 3, 3), "flags"].split(",")[0] == "ACTION_SINGLE_SOURCE:DIVIDEND"  # S2's later row is invisible


def test_manifest_hashes_and_refuse_overwrite(lake):
    put(lake, "securities", [{"source_id": "S1", "isin": "EGX1", "ticker": "T", "name": "n", "first_trade_date": None,
                              "last_trade_date": None, "status": "ACTIVE", "available_at": T0, "observed_at": None}], "S1")
    m = build_research_snapshot(lake.home, knowledge_ts=KTS)
    snap = lake.home / "derived" / "research_snapshot_20260303T230000000000Z"  # microseconds in the name
    assert m["snapshot_id"] == snap.name and json.loads((snap / "manifest.json").read_text()) == m
    import hashlib
    for name, sha in m["output_sha256"].items():
        assert hashlib.sha256((snap / name).read_bytes()).hexdigest() == sha
    assert m["snapshot_sha256"] == hashlib.sha256("".join(sorted(m["output_sha256"].values())).encode()).hexdigest()
    assert len(m["input_batches"]) == 3 and all(len(b["sha256"]) == 64 for b in m["input_batches"])  # the securities batch is not read
    assert m["row_counts"] == {"consensus": 3, "returns": 2} and m["knowledge_ts"] == KTS.isoformat()
    assert m["ex_post_columns"] == ["ret_real", "ret_usd"] and m["causal_columns"] == ["ret", "ret_nominal", "rf", "ret_excess"]
    assert m["vendor_revisions_dated"] is False and m["vendor_revisions_note"] and m["excluded_batches"] == []
    before = (snap / "returns.parquet").read_bytes()
    with pytest.raises(FileExistsError):
        build_research_snapshot(lake.home, knowledge_ts=KTS)
    assert (snap / "returns.parquet").read_bytes() == before
    with pytest.raises(ValueError, match="timezone"):
        build_research_snapshot(lake.home, knowledge_ts=datetime(2026, 3, 3))


def test_views_read_latest_snapshot(lake):
    con = lake.connect()
    assert "research_returns" not in {r[0] for r in con.execute("select view_name from duckdb_views()").fetchall()}
    con.close()
    build_research_snapshot(lake.home, knowledge_ts=datetime(2026, 3, 2, 23, tzinfo=UTC))
    new = build_research_snapshot(lake.home, knowledge_ts=KTS)
    con = lake.connect()
    try:
        assert {r[0] for r in con.execute("select snapshot_id from research_returns").fetchall()} == {new["snapshot_id"]}
        assert con.execute("select count(*) from research_consensus").fetchone()[0] == 3
        assert {r[0] for r in con.execute("select snapshot_sha256 from research_returns").fetchall()} == {new["snapshot_sha256"]}
    finally:
        con.close()


def test_single_source_fast_path_equals_consensus():
    rows = [bar(1), bar(2, o=Decimal("9"), h=Decimal("10"), l=Decimal("9")), bar(3, o=Decimal("11"), h=Decimal("12"), l=Decimal("9"), close="10"),
            bar(4, close="20", h=Decimal("12"), l=Decimal("9"))]  # close-only, open outside range, close outside range
    asof = pd.DataFrame(rows).astype({"close": float, "open": float, "high": float, "low": float})
    fast = _tiers(asof, ConsensusRule()).sort_values("trade_date").reset_index(drop=True)
    slow = consensus(asof, ConsensusRule()).sort_values("trade_date").reset_index(drop=True)
    pd.testing.assert_frame_equal(fast, slow, check_dtype=False)


def test_excluded_batches_are_left_out_of_reads_and_listed(lake):
    s2 = next(p.stem for p in (lake.home / "batches" / "corporate_actions").glob("*.parquet")
              if pd.read_parquet(p)["source_id"].iloc[0] == "S2")
    rec = {"batch_id": s2, "reason": "bad extractor", "by": "t", "excluded_at": T0.isoformat()}
    (lake.home / "exclusions.jsonl").write_text(json.dumps(rec) + "\n")
    m = build_research_snapshot(lake.home, knowledge_ts=KTS)
    assert m["excluded_batches"] == [{"batch_id": s2, "reason": "bad extractor"}]
    assert len(m["input_batches"]) == 2 and all(s2 not in b["file"] for b in m["input_batches"])
    r = pd.read_parquet(lake.home / "derived" / m["snapshot_id"] / "returns.parquet")
    assert "ACTION_CONFLICT" not in "".join(r["flags"])  # S2's disagreeing row was not read


def test_old_second_named_snapshot_is_still_read(lake):
    old = build_research_snapshot(lake.home, knowledge_ts=datetime(2026, 3, 2, 23, tzinfo=UTC))
    (lake.home / "derived" / old["snapshot_id"]).rename(lake.home / "derived" / "research_snapshot_20260302T230000Z")
    con = lake.connect()
    try:
        assert con.execute("select distinct snapshot_id from research_returns").fetchall() == [("research_snapshot_20260302T230000Z",)]
    finally:
        con.close()
