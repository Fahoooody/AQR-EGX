"""Tests for T-104 research-paper readiness packet builder, exporter, verifier, CLI, and read-only API."""
from __future__ import annotations

import hashlib
import json
import warnings
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

with warnings.catch_warnings():
    warnings.filterwarnings(
        "ignore",
        message=r"Using `httpx` with `starlette\.testclient` is deprecated",
        category=Warning,
    )
    from starlette.testclient import TestClient

from egxlab import contracts as C
from egxlab.api.app import create_app
from egxlab.cli import main as cli_main
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome
from egxlab.research import paper_readiness as PR
from egxlab.research import registry
from egxlab.research import scorecard as SC

PORT = 8768
ORIGIN = f"http://127.0.0.1:{PORT}"


def _make_selection(
    scorecard_id: str,
    anchor: date,
    revision: int = 0,
    origin: C.Origin = C.Origin.DEMO,
) -> SC.ScorecardSelection:
    frozen = datetime(2025, 1, 1, 8, 0, tzinfo=timezone.utc)
    issued = datetime(2025, 1, 2 + revision, 12, 0, tzinfo=timezone.utc)
    sid = SC.slot_id(scorecard_id, anchor, revision)
    prev = SC.slot_id(scorecard_id, anchor, revision - 1) if revision > 0 else None
    entry = SC.SelectionEntry(security_id="DEMO-FXA", direction="LONG")
    base = SC.SelectionEntry(security_id="DEMO-FXA", direction="FLAT")
    return SC.ScorecardSelection(
        selection_id=sid,
        scorecard_id=scorecard_id,
        revision=revision,
        supersedes=prev,
        correction_reason="revision test" if revision > 0 else None,
        origin=origin,
        process_frozen_at=frozen,
        issued_at=issued,
        anchor_session=anchor,
        horizon_sessions=5,
        model_id="m1",
        model_config_hash="cfg123",
        engine_version="v1",
        baseline_model_id="flat",
        cost=SC.CostAssumption(round_trip_bps=Decimal("30"), basis="test scenario"),
        entries=(entry,),
        baseline_entries=(base,),
    )


def test_paper_packet_deterministic_export_verify_and_tamper_detection(tmp_path):
    st = load_settings(None, home=tmp_path / "demo_home", mode="demo")
    with demo.build(st) as s:
        demo.replay(s, st, 2)

    qh = QuantHome(tmp_path / "demo_home" / "quant_workbench")
    panel_spec = {"kind": "synthetic", "seed": 11, "n_assets": 4, "n_sessions": 300, "drift_ann": 0.0005, "vol_ann": 0.015}
    with Store.open_readonly(st.db_path) as ro:
        exp, _ = W.run_experiment(qh, "momentum", panel_spec=panel_spec, params={"lookback": 10}, seed=3, store=ro)
    assert exp.status == "SUCCEEDED"

    with Store.open_readonly(st.db_path) as ro:
        pkt1 = PR.build_paper_packet(ro, quant_home=qh, code_revision="deadbeef")
        pkt2 = PR.build_paper_packet(ro, quant_home=qh, code_revision="deadbeef")

    assert pkt1["manifest_sha256"] == pkt2["manifest_sha256"]
    lin = pkt1["content"]["data_lineage"]
    assert lin["synthetic_or_demo_count"] >= 1
    assert lin["manual_records_count"] == 0
    assert lin["real_records_count"] == 0
    assert lin["real_market_validated"] is False
    assert "non_equivalence_statement" in pkt1["content"]
    assert len(pkt1["content"]["disclosed_limitations"]) >= 4

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    PR.export_paper_packet(pkt1, out1)
    PR.export_paper_packet(pkt2, out2)
    assert (out1 / "paper_packet.json").read_bytes() == (out2 / "paper_packet.json").read_bytes()
    assert (out1 / "MANIFEST.sha256").read_bytes() == (out2 / "MANIFEST.sha256").read_bytes()

    ok, errs = PR.verify_paper_packet(out1)
    assert ok is True and errs == []

    # Mutating exported JSON must fail verification
    tampered = json.loads((out1 / "paper_packet.json").read_text(encoding="utf-8"))
    tampered["content"]["code_revision"] = "tampered"
    (out1 / "paper_packet.json").write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    ok_bad, errs_bad = PR.verify_paper_packet(out1)
    assert ok_bad is False and len(errs_bad) >= 1


def test_verify_paper_packet_rejects_duplicate_unexpected_manifest_and_non_object_json(tmp_path):
    pkt = PR.build_paper_packet(None, code_revision="abc1234")

    # Duplicate MANIFEST.sha256 entry
    dup_dir = tmp_path / "dup"
    PR.export_paper_packet(pkt, dup_dir)
    manifest = dup_dir / "MANIFEST.sha256"
    orig_text = manifest.read_text(encoding="utf-8")
    first_line = orig_text.splitlines()[0]
    manifest.write_text(orig_text + first_line + "\n", encoding="utf-8")
    ok, errs = PR.verify_paper_packet(dup_dir)
    assert ok is False
    assert any("duplicate MANIFEST.sha256 entry" in e for e in errs)

    # Unexpected MANIFEST.sha256 entry
    extra_dir = tmp_path / "extra"
    PR.export_paper_packet(pkt, extra_dir)
    (extra_dir / "extra.txt").write_text("rogue", encoding="utf-8")
    extra_hash = hashlib.sha256(b"rogue").hexdigest()
    extra_manifest = extra_dir / "MANIFEST.sha256"
    extra_manifest.write_text(
        extra_manifest.read_text(encoding="utf-8") + f"{extra_hash}  extra.txt\n",
        encoding="utf-8",
    )
    ok, errs = PR.verify_paper_packet(extra_dir)
    assert ok is False
    assert any("unexpected MANIFEST.sha256 entry" in e for e in errs)

    # Non-object JSON roots (list, scalar, null) even with matching MANIFEST.sha256
    for idx, raw_json in enumerate(["[]", "123", '"hello"', "null"]):
        non_obj_dir = tmp_path / f"non_obj_{idx}"
        PR.export_paper_packet(pkt, non_obj_dir)
        json_bytes = (raw_json + "\n").encode("utf-8")
        (non_obj_dir / "paper_packet.json").write_bytes(json_bytes)
        md_bytes = (non_obj_dir / "METHODS_AND_LIMITATIONS.md").read_bytes()
        (non_obj_dir / "MANIFEST.sha256").write_text(
            f"{hashlib.sha256(md_bytes).hexdigest()}  METHODS_AND_LIMITATIONS.md\n"
            f"{hashlib.sha256(json_bytes).hexdigest()}  paper_packet.json\n",
            encoding="utf-8",
        )
        ok, errs = PR.verify_paper_packet(non_obj_dir)
        assert ok is False
        assert any("root must be a JSON object" in e for e in errs)


def test_registry_retirement_and_manual_origin_separation(tmp_path):
    st = load_settings(None, home=tmp_path / "ret_home", mode="demo")
    now = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    with Store.open(st.db_path) as s:
        # Insert a MANUAL scorecard alongside a DEMO one
        sc_manual = _make_selection("sc_manual", date(2025, 2, 1), revision=0, origin=C.Origin.MANUAL)
        sc_demo = _make_selection("sc_demo", date(2025, 2, 2), revision=0, origin=C.Origin.DEMO)
        # Insert 3 REAL approvals: one active, one retired via retired_at, one to retire via RetirementRecord
        a_active = registry.ApprovalRecord(
            approval_id="apr_real_active",
            packet_id="pkt_1",
            packet_hash="h1",
            strategy_version="v1",
            strategy_spec={"kind": "long_only"},
            approved_by="owner",
            statement="Approved for test coverage",
            approved_at=now,
            origin=C.Origin.REAL,
            retired_at=None,
        )
        a_legacy_retired = registry.ApprovalRecord(
            approval_id="apr_real_legacy_ret",
            packet_id="pkt_2",
            packet_hash="h2",
            strategy_version="v2",
            strategy_spec={"kind": "long_only"},
            approved_by="owner",
            statement="Retired via field",
            approved_at=now,
            origin=C.Origin.REAL,
            retired_at=now,
        )
        a_append_retired = registry.ApprovalRecord(
            approval_id="apr_real_append_ret",
            packet_id="pkt_3",
            packet_hash="h3",
            strategy_version="v3",
            strategy_spec={"kind": "long_only"},
            approved_by="owner",
            statement="Retired via RetirementRecord",
            approved_at=now,
            origin=C.Origin.REAL,
            retired_at=None,
        )
        with s.tx():
            s.put(sc_manual, id_field="selection_id")
            s.put(sc_demo, id_field="selection_id")
            s.put(a_active, id_field="approval_id")
            s.put(a_legacy_retired, id_field="approval_id")
            s.put(a_append_retired, id_field="approval_id")

        # Retire a_append_retired through append-only registry.RetirementRecord
        registry.retire(s, "apr_real_append_ret", by="owner", reason="superseded", origin=C.Origin.REAL)

    with Store.open_readonly(st.db_path) as ro:
        pkt = PR.build_paper_packet(ro, code_revision="rev1")

    lin = pkt["content"]["data_lineage"]
    # MANUAL is strictly separated from synthetic/demo
    assert lin["manual_records_count"] == 1
    assert lin["synthetic_or_demo_count"] == 1
    assert lin["real_records_count"] == 3
    # Only a_active remains active; both retired_at and RetirementRecord approvals are excluded
    assert [a["approval_id"] for a in lin["active_real_approvals"]] == ["apr_real_active"]
    assert lin["real_market_validated"] is True

    md_dir = tmp_path / "md_out"
    paths = PR.export_paper_packet(pkt, md_dir)
    md_text = paths["markdown"].read_text(encoding="utf-8")
    assert "Synthetic / Demo / Fixture records: `1`" in md_text
    assert "Manual owner records: `1`" in md_text

    # Retiring the final active REAL approval via RetirementRecord flips real_market_validated to False
    with Store.open(st.db_path) as s:
        registry.retire(s, "apr_real_active", by="owner", reason="final retirement", origin=C.Origin.REAL)

    with Store.open_readonly(st.db_path) as ro:
        pkt_after = PR.build_paper_packet(ro, code_revision="rev1")
    lin_after = pkt_after["content"]["data_lineage"]
    assert lin_after["active_real_approvals"] == []
    assert lin_after["real_market_validated"] is False


def test_scorecard_selection_ordering_is_deterministic(tmp_path):
    sels = [
        _make_selection("sc_beta", date(2025, 1, 10), revision=0),
        _make_selection("sc_alpha", date(2025, 1, 15), revision=0),
        _make_selection("sc_alpha", date(2025, 1, 15), revision=1),
    ]
    st_fwd = load_settings(None, home=tmp_path / "sc_fwd", mode="demo")
    st_rev = load_settings(None, home=tmp_path / "sc_rev", mode="demo")

    with Store.open(st_fwd.db_path) as s:
        with s.tx():
            for sel in sels:
                s.put(sel, id_field="selection_id")

    with Store.open(st_rev.db_path) as s:
        with s.tx():
            for sel in reversed(sels):
                s.put(sel, id_field="selection_id")

    with Store.open_readonly(st_fwd.db_path) as ro1, Store.open_readonly(st_rev.db_path) as ro2:
        pkt1 = PR.build_paper_packet(ro1, code_revision="screv")
        pkt2 = PR.build_paper_packet(ro2, code_revision="screv")

    assert pkt1["manifest_sha256"] == pkt2["manifest_sha256"]
    assert pkt1["content"]["data_lineage"]["scorecards_count"] == 3
    assert pkt1["content"]["data_lineage"]["origin_counts"]["scorecard:DEMO"] == 3


def test_readonly_api_handles_empty_home_without_database(tmp_path):
    st = load_settings(None, home=tmp_path / "empty_home", mode="demo")
    assert not st.db_path.exists()

    client = TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN)
    resp = client.get("/api/v1/research/paper-readiness")
    assert resp.status_code == 200
    d = resp.json()["data"]
    assert d["packet_version"] == PR.PACKET_VERSION
    assert d["methods_count"] >= 1
    assert d["experiments_count"] == 0
    assert d["trials_count"] == 0
    assert d["promotion_packets_count"] == 0
    assert d["scorecards_count"] == 0
    assert d["synthetic_or_demo_count"] == 0
    assert d["manual_records_count"] == 0
    assert d["staged_research_count"] == 0
    assert d["real_records_count"] == 0
    assert d["real_market_validated"] is False
    assert d["origin_counts"] == {}
    assert len(d["disclosed_limitations"]) >= 4
    # Read-only endpoint must not materialize a database file
    assert not st.db_path.exists()


def test_cli_paper_packet_and_readonly_api_preserve_store_bytes(tmp_path, capsys):
    st = load_settings(None, home=tmp_path / "h", mode="demo")
    with demo.build(st) as s:
        demo.replay(s, st, 2)

    db_sha_before = hashlib.sha256(st.db_path.read_bytes()).hexdigest()
    out_dir = tmp_path / "cli_out"
    cli_main(["--mode", "demo", "--home", str(st.home), "research", "paper-packet", "--out-dir", str(out_dir)])
    out_txt = json.loads(capsys.readouterr().out)
    assert out_txt["ok"] is True
    assert hashlib.sha256(st.db_path.read_bytes()).hexdigest() == db_sha_before

    cli_main(["--mode", "demo", "--home", str(st.home), "research", "paper-packet", "--out-dir", str(out_dir), "--verify"])
    ver_txt = json.loads(capsys.readouterr().out)
    assert ver_txt["ok"] is True and ver_txt["errors"] == []

    client = TestClient(create_app(st, port=PORT, token="tok"), base_url=ORIGIN)
    resp = client.get("/api/v1/research/paper-readiness")
    assert resp.status_code == 200
    d = resp.json()["data"]
    assert d["manifest_sha256"] == out_txt["manifest_sha256"]
    assert d["methods_count"] >= 1
    assert d["real_market_validated"] is False
    assert d["synthetic_or_demo_count"] >= 1
    assert d["manual_records_count"] == 0
    assert hashlib.sha256(st.db_path.read_bytes()).hexdigest() == db_sha_before
