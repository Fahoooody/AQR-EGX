"""Isolated backup and restore verification (T-072).

Verifies coherent snapshots, manifest integrity checks, full home restore
(reports, registry packets, library originals, candidate evidence blobs,
staging summaries, decisions, ledger chain checkpoints, SQLite schema
migrations, interrupted daily run recovery), and isolated read-only-copy
restores of the owner's research homes under ``--live-data``.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import library, pipeline
from egxlab.config import load_settings
from egxlab.db.store import MIGRATIONS, Store
from egxlab.ledger import writer as lw
from egxlab.ledger.book import rebuild
from egxlab.ops import backup, demo, selfcheck
from egxlab.research import registry
from egxlab.staging.candidate_integration import CandidateRawVerification

LIVE_RESEARCH_HOMES = [
    Path(r"C:\Users\mofah\Desktop\AQR-EGX\data\research_home_v10"),
    Path(r"C:\Users\mofah\Desktop\AQR-EGX\data\research_home_v11_candidate_20261016"),
    Path(r"C:\Users\mofah\Desktop\AQR-EGX\data\review_expansion_v1"),
]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_backup_restore_preserves_artifacts_ledger_source_evidence_and_library_originals(tmp_path):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = demo.build(st, fresh=True)
    try:
        r = pipeline.run_daily(s, st)
        pkt = registry.build_packet(
            s,
            hypothesis=C.Hypothesis(
                hypothesis_id="h_bk_1",
                family="fam_bk",
                title="Backup verification fixture hypothesis",
                sources=["fixture://bk"],
                rationale="Verify packet artifact roundtrip in backup/restore",
                universe="all_listed",
                inputs=["close"],
                formula={"expr": "close"},
                horizon_sessions=5,
                rebalance="5",
                entry_exit="close",
                costs="flat",
                constraints="long-only",
                benchmark="EGX30",
                failure_conditions="none",
                trial_budget=1,
                created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
                created_by="owner",
                origin=C.Origin.DEMO,
            ),
            strategy_version="fam_bk/h_bk_1/t1",
            strategy_spec={"name": "bk", "hypothesis_id": "h_bk_1", "expr": {"op": "ret", "n": 5}},
            gate_spec=registry.GateSpec(gate_spec_id="default", origin=C.Origin.DEMO),
            metrics={"oos_sessions": 10},
            holdout_accesses=[],
            input_hashes={"data": "d", "config": "c", "code": "r"},
            origin=C.Origin.DEMO,
            out_dir=st.home / "registry" / "packets",
        )
        # Representative source evidence blob, staging summary, and decision record on disk.
        blob_rel = Path("candidate_evidence/blobs/ab/abcdef.bin")
        staging_rel = Path("staging/expansion_master.json")
        decision_rel = Path("decisions/expansion_review_1.json")
        (st.home / blob_rel).parent.mkdir(parents=True, exist_ok=True)
        (st.home / blob_rel).write_bytes(b"raw-candidate-payload-bytes")
        (st.home / staging_rel).parent.mkdir(parents=True, exist_ok=True)
        (st.home / staging_rel).write_text('{"schema":"expansion_master_doc/1","ok":true}', encoding="utf-8")
        (st.home / decision_rel).parent.mkdir(parents=True, exist_ok=True)
        (st.home / decision_rel).write_text('{"decision":"HOLD"}', encoding="utf-8")

        orig_hashes = {
            "report": _sha(r.paths["json"]),
            "packet": _sha(st.home / "registry" / "packets" / f"{pkt.packet_id}.json"),
            "blob": _sha(st.home / blob_rel),
            "staging": _sha(st.home / staging_rel),
            "decision": _sha(st.home / decision_rel),
        }
        e_orig = lw.events(s, C.Lane.ACTUAL, st.account_id)
        d_report = r.report.as_of_session
        book_orig = rebuild(e_orig, d_report)

        cp_log = tmp_path / "checkpoints.jsonl"
        backup.checkpoint(st.db_path, cp_log, note="pre-backup")
        bk = backup.snapshot(st.home, st.db_path.name, tmp_path / "backups")
    finally:
        s.close()

    assert backup.verify(bk.path) == []
    target = tmp_path / "restored"
    backup.restore(bk.path, target)

    st2 = load_settings(home=target, mode="demo")
    s2 = Store.open_readonly(st2.db_path)
    try:
        assert pipeline.verify_report(s2, r.report.report_id, target / r.paths["json"].relative_to(st.home)) == []
        assert lw.verify_chain(s2) == (True, None)
        e_rest = lw.events(s2, C.Lane.ACTUAL, st2.account_id)
        book_rest = rebuild(e_rest, d_report)
        assert book_rest.shares == book_orig.shares
        assert book_rest.cash_settled == book_orig.cash_settled
        assert backup.check_against_checkpoints(st2.db_path, cp_log) == []

        assert library.verify(s2, st2) == []
        ans = library.ask(s2, st2, "overnight deposit rate", library.Scope(as_of=datetime(2026, 1, 1, tzinfo=timezone.utc)))
        assert ans.outcome == "CITED_PASSAGES" and "INTEGRITY_FAILED" not in ans.excluded

        assert _sha(target / r.paths["json"].relative_to(st.home)) == orig_hashes["report"]
        assert _sha(target / "registry" / "packets" / f"{pkt.packet_id}.json") == orig_hashes["packet"]
        assert _sha(target / blob_rel) == orig_hashes["blob"]
        assert _sha(target / staging_rel) == orig_hashes["staging"]
        assert _sha(target / decision_rel) == orig_hashes["decision"]
    finally:
        s2.close()


def test_backup_verify_handles_interrupted_or_corrupted_backup_without_creating_files(tmp_path):
    empty_bk = tmp_path / "interrupted_empty"
    empty_bk.mkdir()
    probs = backup.verify(empty_bk)
    assert probs and "manifest" in probs[0].lower()

    corrupt_bk = tmp_path / "corrupt_manifest"
    corrupt_bk.mkdir()
    (corrupt_bk / "manifest.json").write_text("{truncated-json", encoding="utf-8")
    probs = backup.verify(corrupt_bk)
    assert probs and "manifest" in probs[0].lower()

    missing_db_bk = tmp_path / "missing_db"
    missing_db_bk.mkdir()
    (missing_db_bk / "manifest.json").write_text(
        json.dumps({"db_name": "egxlab.sqlite", "files": {"egxlab.sqlite": "0" * 64}}),
        encoding="utf-8",
    )
    probs = backup.verify(missing_db_bk)
    assert any("missing egxlab.sqlite" in p for p in probs)
    assert not (missing_db_bk / "egxlab.sqlite").exists(), "verify must never create a 0-byte db via read-write connect"

    outside = tmp_path / "secret.txt"
    outside.write_text("outside", encoding="utf-8")
    traversal_bk = tmp_path / "traversal_bk"
    traversal_bk.mkdir()
    db_file = traversal_bk / "egxlab.sqlite"
    sqlite3.connect(db_file).close()
    (traversal_bk / "manifest.json").write_text(
        json.dumps({"db_name": "egxlab.sqlite", "files": {"../secret.txt": _sha(outside)}}),
        encoding="utf-8",
    )
    probs = backup.verify(traversal_bk)
    assert probs, "path traversal entry in manifest must be rejected"


def test_backup_restore_schema_compatibility_and_migration_forward(tmp_path):
    src_home = tmp_path / "v1_home"
    src_home.mkdir()
    db_path = src_home / "demo.sqlite"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
        conn.executescript(MIGRATIONS[0].read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations VALUES (?, ?)", (MIGRATIONS[0].name, "2026-01-01T00:00:00+00:00"))
        conn.execute(
            "INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                "obs_v1_compat",
                "DEMO",
                "fixture:compat",
                None,
                None,
                "2026-01-01T00:00:00+00:00",
                "abc",
                "v1",
                "UNVERIFIED",
                "{}",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    bk = backup.snapshot(src_home, "demo.sqlite", tmp_path / "backups")
    assert backup.verify(bk.path) == []

    target = tmp_path / "restored_v1"
    backup.restore(bk.path, target)
    s2 = Store.open(target / "demo.sqlite")
    try:
        applied = [r[0] for r in s2.conn.execute("SELECT name FROM schema_migrations ORDER BY name").fetchall()]
        assert applied == [m.name for m in MIGRATIONS]
        tables = {r[0] for r in s2.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {"staged_series", "staged_bars", "staged_series_selection", "staged_series_occurrence"} <= tables
        obs = s2.conn.execute("SELECT observation_id FROM observations WHERE observation_id='obs_v1_compat'").fetchone()
        assert obs is not None
    finally:
        s2.close()


def test_backup_restore_recovery_from_interrupted_run_and_stale_writer_lock(tmp_path, monkeypatch):
    st = load_settings(home=tmp_path / "home", mode="demo")
    s = demo.build(st, fresh=True)
    try:
        real_assess = pipeline.assess_security
        seen = {"n": 0}

        def interrupt_mid_run(**kw):
            seen["n"] += 1
            if seen["n"] == 2:
                raise KeyboardInterrupt("synthetic power cut")
            return real_assess(**kw)

        monkeypatch.setattr(pipeline, "assess_security", interrupt_mid_run)
        with pytest.raises(KeyboardInterrupt):
            pipeline.run_daily(s, st)
        monkeypatch.setattr(pipeline, "assess_security", real_assess)

        started_rows = s.conn.execute("SELECT run_id, status, started_at FROM runs").fetchall()
        assert len(started_rows) == 1 and started_rows[0]["status"] == "STARTED"
        orig_run_id, _, orig_started_at = started_rows[0]
    finally:
        s.close()

    # Simulate leftover writer lock file from a crashed writer process before snapshot.
    lock_file = st.db_path.with_suffix(st.db_path.suffix + ".writer.lock")
    lock_file.write_text("stale-pid", encoding="utf-8")

    bk = backup.snapshot(st.home, st.db_path.name, tmp_path / "backups")
    assert not (bk.path / lock_file.name).exists()

    target = tmp_path / "restored_interrupted"
    backup.restore(bk.path, target)
    assert not (target / lock_file.name).exists()

    st2 = load_settings(home=target, mode="demo")
    s2 = Store.open(st2.db_path)
    try:
        res = pipeline.run_daily(s2, st2)
        assert res.status == "COMPLETE"
        assert res.report.run_id == orig_run_id
        assert res.report.issued_at.isoformat() == orig_started_at
        assert s2.conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 1
        assert s2.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0] == 1
        assert pipeline.verify_report(s2, res.report.report_id, res.paths["json"]) == []
    finally:
        s2.close()


def test_selfcheck_backup_restore_verifies_library_originals(tmp_path):
    st = load_settings(home=tmp_path / "demo", mode="demo")
    demo.build(st, fresh=True).close()
    res = selfcheck.check_backup_restore(tmp_path)
    assert res["report_reproduced"] is True
    assert res["chain_ok"] is True
    assert res["library_verified"] is True


def _copy_home_isolated(src: Path, dst: Path) -> None:
    """Copy a research home read-only into an isolated directory, skipping any live .writer.lock file."""
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.name.endswith(".writer.lock"):
            continue
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target)
        elif item.is_file():
            shutil.copy2(item, target)


@pytest.mark.live_data
@pytest.mark.timeout(600)
def test_live_research_homes_isolated_backup_restore(tmp_path):
    """Copy live research homes to tmp_path, snapshot and verify them, restore into empty folders, and check
    SQLite integrity, table counts, migrations, reports, and verified candidate raw evidence blobs."""
    checked = 0
    for live_home in LIVE_RESEARCH_HOMES:
        assert live_home.is_dir(), f"expected research home missing: {live_home}"
        checked += 1
        iso_src = tmp_path / "src" / live_home.name
        _copy_home_isolated(live_home, iso_src)

        bk = backup.snapshot(iso_src, "egxlab.sqlite", tmp_path / "backups" / live_home.name, label=live_home.name)
        assert backup.verify(bk.path) == []

        restored = tmp_path / "restored" / live_home.name
        backup.restore(bk.path, restored)

        src_ro = Store.open_readonly(iso_src / "egxlab.sqlite")
        dst_ro = Store.open_readonly(restored / "egxlab.sqlite")
        try:
            assert dst_ro.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            for tbl in ("docs", "price_bars", "ledger_events", "runs", "staged_series", "staged_bars"):
                c_src = src_ro.conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                c_dst = dst_ro.conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                assert c_dst == c_src, f"{live_home.name}: {tbl} count mismatch {c_dst} != {c_src}"
            m_dst = [r[0] for r in dst_ro.conn.execute("SELECT name FROM schema_migrations ORDER BY name").fetchall()]
            assert m_dst == [m.name for m in MIGRATIONS]

            # Verify stored daily reports reproduce if present.
            for rep in dst_ro.query(pipeline.DailyReport):
                st_dst = load_settings(home=restored, mode=rep.mode)
                rep_json = pipeline._paths(st_dst, rep)["json"]
                assert pipeline.verify_report(dst_ro, rep.report_id, rep_json if rep_json.is_file() else None) == []

            # Verify materialised raw evidence blobs if CandidateRawVerification records exist.
            for crv in dst_ro.query(CandidateRawVerification):
                if crv.materialised_relative_path:
                    blob_path = restored / crv.materialised_relative_path
                    assert blob_path.is_file(), f"missing restored evidence blob: {blob_path}"
                    assert _sha(blob_path) == crv.raw_sha256

            # Verify disk files copied by backup.COPY_DIRS exist in restored with matching hashes.
            for folder_name in ("staging", "decisions"):
                src_dir = iso_src / folder_name
                if src_dir.is_dir():
                    for f in src_dir.rglob("*"):
                        if f.is_file():
                            rf = restored / f.relative_to(iso_src)
                            assert rf.is_file() and _sha(rf) == _sha(f)
        finally:
            dst_ro.close()
            src_ro.close()

    assert checked == 3
