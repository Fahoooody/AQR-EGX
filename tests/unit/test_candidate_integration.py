"""Application raw verification, cross-source reconciliation and the provenance clarification of the price-candidate
histories (``staging.candidate_integration``). A synthetic collector (manifest + content-addressed payloads, as in the
bridge tests) and synthetic candidates only; the frozen v4 is read (never written) by the last test, an explicitly
selected integration check (``--frozen-candidate``) when it is present."""
from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from egxlab.db.store import Store
from egxlab.staging import candidate_integration as CI
from egxlab.staging import price_candidate as PC
from egxlab.staging.core import EgxCalendar, StagedBar, admission_report, bars_of, issues, put_series
from egxlab.staging.matrix import usage_matrix

from tests.unit.test_collector_bridge import Col
from tests.unit.test_price_candidate_adapter import (DATES, IDS, LIVE_FROZEN_V4, load, make_candidate, tree)

NOW = datetime(2026, 1, 14, 18, 0, tzinfo=timezone.utc)
CAPTURED = "2026-01-14T17:30:01.000000+00:00"
CLOSES = ["10.5", "10.6", "10.4", "10.9", "11", "11.2", "11.1", "8.5"]
VOLS = ["1000", "", "0", "1200", "900", "1100", "1000", "2000"]


def payload(isin: str, closes=CLOSES, vols=VOLS) -> bytes:
    data = [{"tradeDate": f"{d}T00:00:00", "isinCode": isin, "closePrice": float(c),
             "tradeVolume": None if v == "" else int(v)} for d, c, v in zip(DATES, closes, vols)]
    return json.dumps({"data": data}).encode()


def collector(tmp: Path, entries: dict[str, tuple[bytes, str]], *, call_time: str = CAPTURED,
              missing: tuple[str, ...] = (), corrupt: tuple[str, ...] = ()) -> Col:
    """A synthetic collector that recorded, for each key, payload bytes under the given content address."""
    col = Col(tmp / "collector")
    for i, (key, (data, h)) in enumerate(entries.items(), start=1):
        sym, isin = IDS[key]
        if key not in missing:
            p = col.root / "data" / "raw" / h[:2] / f"{h}.bin"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data + b" tampered" if key in corrupt else data)
        t = col.task("egx", "refresh", isin, isin, sym)
        url = f"https://example.invalid/{isin}"
        col.db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (i, t, "network", CAPTURED, "2026-01-14", CAPTURED, "succeeded", 200, url, h, len(data),
                        f"captures/20260114T173000000000Z_{key}", json.dumps({"source": "egx"}), None))
        col.db.execute("INSERT INTO provider_calls VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (i, "egx", i, "2026-01-14", "2026-01-14", call_time, url, 200, h, len(data), None))
        col.db.execute("INSERT INTO captures VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (i, i, h, "r", "e", "q", 8, DATES[0], DATES[-1], "PARSED_RESEARCH_ONLY", "RESEARCH_ONLY"))
    col.close()
    return col


def candidate_on(tmp: Path, raws: dict[str, bytes], keys=tuple(IDS)) -> tuple[Path, str]:
    """The synthetic candidate (rows state CLOSES/VOLS) whose raw hash for each key is the sha256 of ``raws[key]``."""
    shas = {k: hashlib.sha256(raws[k]).hexdigest() for k in keys}

    def mutate(key, e, v, rows):
        e["input_raw_sha256"] = v["raw_sha256"] = shas[key]
        for r in rows:
            r["input_raw_sha256"] = shas[key]
    root = tmp / "cand"
    return root, make_candidate(root, mutate, keys=keys)


def world(tmp: Path, raws: dict[str, bytes] | None = None, **kw) -> tuple[Path, str, Col]:
    raws = raws or {k: payload(IDS[k][1]) for k in IDS}
    root, digest = candidate_on(tmp, raws, tuple(raws))
    col = collector(tmp, {k: (b, hashlib.sha256(b).hexdigest()) for k, b in raws.items()}, **kw)
    return root, digest, col


@pytest.fixture
def home(tmp_path):
    s = Store.open(tmp_path / "home" / "review.sqlite")
    yield s
    s.close()


def _cur(home, key="AAAA"):
    return next(r for r in CI.candidate_rows(home) if r["source_symbol"] == IDS[key][0])


# ------------------------------------------------------------------------------------------------ raw verification
def test_verified_raw_stages_a_new_current_derivation_and_leaves_the_collector_untouched(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    trial_ids = {r["series_id"] for r in CI.candidate_rows(home)}
    before = tree(col.root)
    r = CI.verify_raw_evidence(home, col.root)
    assert (r["checked"], r["verified"]) == (2, 2)
    assert tree(col.root) == before                                      # no sidefile, no change in the collector
    cur = _cur(home)
    p = json.loads(cur["payload"])
    assert cur["series_id"] not in trial_ids and p["derivation"]["verifies_series"] in trial_ids
    assert p["raw_verified"] is True and p["provenance"]["parse_check"]["status"] == "MATCH"
    assert p["price_basis"] == "UNKNOWN" and "basis_status" not in p["provenance"]       # no basis is determined here
    sha = cur["raw_sha256"]
    assert (Path(home.path).parent / CI.EVIDENCE_DIR / "blobs" / sha[:2] / f"{sha}.bin").read_bytes() == \
        payload(IDS["AAAA"][1])
    old = p["derivation"]["verifies_series"]
    key = lambda sid: [(b["session"], b["close"], b["volume"]) for b in bars_of(home, sid)]  # noqa: E731
    assert key(cur["series_id"]) == key(old) and len(key(old)) == 8
    # repeat verification and repeat import are no-ops; the verified derivative stays current
    n = home.conn.execute("SELECT COUNT(*) FROM staged_series_selection").fetchone()[0]
    assert CI.verify_raw_evidence(home, col.root)["checked"] == 0
    again = load(home, root, digest)
    assert (again["staged_new"], again["unchanged"]) == (0, 2)
    assert home.conn.execute("SELECT COUNT(*) FROM staged_series_selection").fetchone()[0] == n
    assert _cur(home)["series_id"] == cur["series_id"]


def test_verification_clears_only_the_raw_reason_and_no_use_is_admitted(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    CI.verify_raw_evidence(home, col.root)
    cur = _cur(home)
    d = admission_report(home, [cur["isin"]], now=NOW, calendar=EgxCalendar.load())[0]
    assert not d.admitted and not any(x.startswith("RAW_UNVERIFIED") for x in d.reasons)
    assert any(x.startswith("BASIS:UNKNOWN") for x in d.reasons) and any(x.startswith("PERMISSION") for x in d.reasons)
    row = next(x for x in usage_matrix(home, now=NOW, calendar=EgxCalendar.load()) if x["series_id"] == cur["series_id"])
    assert row["parse"] == "PARSE_RECONCILED" and row["research_close_only"] == "NOT_SUITABLE"
    assert any("basis not event-consistent" in x for x in row["reasons"]["research_close_only"])
    assert PC.research_returns(home, cur["series_id"], PC.RESEARCH_USE)["masked"] == 1     # the diagnostic still serves


@pytest.mark.parametrize("kw, status, issue", [
    (dict(missing=("AAAA",)), "RAW_MISSING", None),
    (dict(corrupt=("AAAA",)), "RAW_HASH_MISMATCH", "RAW_HASH_MISMATCH"),
    (dict(call_time="2026-01-14T17:31:00.000000+00:00"), "PROVENANCE_MISMATCH", "RAW_PROVENANCE_MISMATCH"),
])
def test_missing_or_contradicting_evidence_leaves_verification_unset(tmp_path, home, kw, status, issue):
    root, digest, col = world(tmp_path, **kw)
    load(home, root, digest)
    trial = _cur(home)["series_id"]
    r = CI.verify_raw_evidence(home, col.root)
    got = {x["symbol"]: x for x in r["results"]}
    if "call_time" in kw:
        assert got["BBBB.CA"]["status"] == "PROVENANCE_MISMATCH"          # the call time is shared by both histories
    else:
        assert got["BBBB.CA"]["status"] == "VERIFIED"
    assert got["AAAA.CA"]["status"] == status
    assert _cur(home)["series_id"] == trial and json.loads(_cur(home)["payload"]).get("raw_verified") is None
    kinds = {i["kind"] for i in issues(home, IDS["AAAA"][1])}
    assert (issue in kinds) if issue else not kinds


@pytest.mark.parametrize("closes, vols, why", [
    (CLOSES[:3] + ["10.95"] + CLOSES[4:], VOLS, "a close differs"),
    (CLOSES, ["1000", "0"] + VOLS[2:], "NULL volume in the rows, 0 in the payload"),
])
def test_rows_that_disagree_with_the_apps_parse_are_never_verified(tmp_path, home, closes, vols, why):
    """The candidate's rows state CLOSES/VOLS; the raw payload, correctly addressed by its own hash, says otherwise."""
    isin = IDS["AAAA"][1]
    raw = payload(isin, closes, vols)
    root, digest = candidate_on(tmp_path, {"AAAA": raw}, ("AAAA",))
    col = collector(tmp_path, {"AAAA": (raw, hashlib.sha256(raw).hexdigest())})
    load(home, root, digest, keys=("AAAA",))
    r = CI.verify_raw_evidence(home, col.root)
    assert r["results"][0]["status"] == "PARSE_MISMATCH", why
    assert r["results"][0]["parse"]["row_mismatches"] == 1
    assert json.loads(_cur(home)["payload"]).get("raw_verified") is None
    assert "RAW_PARSE_MISMATCH" in {i["kind"] for i in issues(home, isin)}
    with pytest.raises(PC.UseDenied, match="RAW_PARSE_MISMATCH"):
        PC.research_returns(home, _cur(home)["series_id"], PC.RESEARCH_USE)


def test_verification_refuses_a_home_with_reports_or_ledger(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    home.conn.execute("INSERT INTO docs(kind,id,security_id,as_of,origin,payload,payload_hash,recorded_at) "
                      "VALUES ('LedgerEvent','x',NULL,NULL,'REAL','{}','h','t')")
    with pytest.raises(PermissionError):
        CI.verify_raw_evidence(home, col.root)


# ------------------------------------------------------------------------------------------- cross-source reconcile
def _peer(home, root, digest, *, key="AAAA", edit=None, fetched_at=CAPTURED, currency="EGP"):
    cand = PC.Candidate(root, expected_manifest_sha256=digest)
    s = PC.build_series(cand, PC.verify_history(cand, cand.json(PC.INDEX), key, IDS[key]))
    bars = [replace(b, flags=[]) for b in s.bars]
    if edit:
        bars = edit(bars)
    peer = replace(s, source="EGX_PUBLIC_BETA", raw_sha256="c" * 64, bars=bars, fetched_at=fetched_at, currency=currency,
                   derivation={**s.derivation, "adapter": "collection-adapter/3"})
    put_series(home, peer)
    return peer.series_id


def _set(i, **kw):
    return lambda bars: [replace(b, **kw) if n == i else b for n, b in enumerate(bars)]


def _staged(tmp_path, home):
    root = tmp_path / "c"
    digest = make_candidate(root)
    load(home, root, digest)
    return root, digest


def test_identical_peer_gets_lineage_and_no_issue(tmp_path, home):
    root, digest = _staged(tmp_path, home)
    peer = _peer(home, root, digest)
    r = CI.reconcile_sources(home)
    pair = next(x for x in r["pairs_detail"] if x["peer_series_id"] == peer)
    assert (pair["status"], pair["overlap"], pair["equal"], pair["differences"]) == ("IDENTICAL", 8, 8, 0)
    assert not issues(home, IDS["AAAA"][1])
    st = {h["series_id"]: h for h in CI.candidate_status(home, now=NOW)["histories"]}
    lin = st[pair["candidate_series_id"]]["reconciliation"][0]
    assert lin["status"] == "IDENTICAL" and "not an independent confirmation" in lin["lineage"]
    n = home.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    assert CI.reconcile_sources(home)["new_records"] == 0
    assert home.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0] == n


@pytest.mark.parametrize("edit, kind", [
    (_set(3, close="10.95"), "VALUE_DIFFERS"),
    (_set(1, volume="0"), "NULL_VS_ZERO"),            # candidate NULL on 2026-01-05, peer states zero shares
    (_set(2, volume=None), "NULL_VS_ZERO"),           # candidate zero on 2026-01-06, peer NULL
])
def test_conflicting_peer_quarantines_both_and_changes_no_bar(tmp_path, home, edit, kind):
    root, digest = _staged(tmp_path, home)
    peer = _peer(home, root, digest, edit=edit)
    cand = _cur(home)["series_id"]
    before = bars_of(home, cand), bars_of(home, peer)
    r = CI.reconcile_sources(home)
    pair = next(x for x in r["pairs_detail"] if x["peer_series_id"] == peer)
    assert pair["status"] == "CONFLICT" and pair["differences"] == 1
    rec = home.query(CI.CrossSourceReconciliation)[0]
    assert rec.differences[0]["kind"] == kind
    iss = [i for i in issues(home, IDS["AAAA"][1]) if i["kind"] == "CROSS_SOURCE_CONFLICT"]
    assert len(iss) == 1 and json.loads(iss[0]["evidence"])["series_ids"] == sorted([cand, peer])
    assert (bars_of(home, cand), bars_of(home, peer)) == before
    rows = {x["series_id"]: x for x in usage_matrix(home, now=NOW, calendar=EgxCalendar.load())}
    assert "ISSUE:CROSS_SOURCE_CONFLICT" in rows[peer]["reasons"]["research_close_only"]
    with pytest.raises(PC.UseDenied, match="CROSS_SOURCE_CONFLICT"):
        PC.research_returns(home, cand, PC.RESEARCH_USE)


def test_sessions_after_the_earlier_capture_day_are_not_compared(tmp_path, home):
    root, digest = _staged(tmp_path, home)
    peer = _peer(home, root, digest, edit=lambda bars: bars[:6] + [replace(bars[6], close="99")],
                 fetched_at="2026-01-11T17:30:00+00:00")       # captured on 11 Jan: its 12 Jan "bar" cannot be shared
    pair = next(x for x in CI.reconcile_sources(home)["pairs_detail"] if x["peer_series_id"] == peer)
    assert (pair["status"], pair["overlap"]) == ("IDENTICAL", 6)


def test_incompatible_currency_is_not_compared_numerically(tmp_path, home):
    root, digest = _staged(tmp_path, home)
    peer = _peer(home, root, digest, currency="USD", edit=_set(3, close="1"))
    pair = next(x for x in CI.reconcile_sources(home)["pairs_detail"] if x["peer_series_id"] == peer)
    assert pair["status"] == "INCOMPATIBLE" and pair["differences"] == 0
    assert not [i for i in issues(home, IDS["AAAA"][1]) if i["kind"] == "CROSS_SOURCE_CONFLICT"]


# ------------------------------------------------------------------------------------------ provenance clarification
def test_clarification_separates_base_and_reviewed_checkpoint_and_never_writes_the_package(tmp_path, home):
    builder = b"print('build')\n"
    crlf = builder.replace(b"\n", b"\r\n")
    inputs = {r"C:\svc\package\scripts\build_price_integration_candidate.py": hashlib.sha256(crlf).hexdigest(),
              r"C:\svc\package\src\v.py": hashlib.sha256(b"v").hexdigest()}
    root = tmp_path / "c"
    digest = make_candidate(root, manifest_edit=lambda m: m.update(service_git_base_checkpoint="6952d8c",
                                                                   input_source_file_sha256=inputs))
    review = tmp_path / "review"
    review.mkdir()
    with tarfile.open(review / "source.tar", "w") as t:
        for name, data in (("scripts/build_price_integration_candidate.py", builder), ("src/v.py", b"changed")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    before = tree(root)
    c = CI.provenance_clarification(root, reviewed_checkpoint="7c2f830", review_dir=review,
                                    expected_manifest_sha256=digest)
    assert c.manifest_field_service_git_base_checkpoint == "6952d8c" and c.reviewed_service_checkpoint == "7c2f830"
    assert c.reviewed_source_comparison["files"] == {"scripts/build_price_integration_candidate.py":
                                                     "IDENTICAL_AFTER_CRLF_NORMALISATION", "src/v.py": "DIFFERENT"}
    assert CI.record_provenance_clarification(home, c) is True
    assert CI.record_provenance_clarification(home, c) is False
    assert tree(root) == before


@pytest.mark.frozen_candidate
def test_real_v4_clarification_is_computed_read_only():
    if not (LIVE_FROZEN_V4 / "HASH_MANIFEST.json").is_file():
        pytest.skip("frozen v4 candidate absent: explicit integration check --frozen-candidate")
    before = tree(LIVE_FROZEN_V4)
    review = LIVE_FROZEN_V4.parent / "review_price_candidate_7c2f830_20261016_ce365137"
    c = CI.provenance_clarification(LIVE_FROZEN_V4, reviewed_checkpoint="7c2f83030a9a493dc9703997c7fb87c61a956aa1",
                                    review_dir=review if review.exists() else None)
    assert c.manifest_sha256 == PC.PINNED_MANIFEST_SHA256 and c.manifest_field_service_git_base_checkpoint == "6952d8c"
    assert c.input_source_file_count == 927
    if review.exists():
        assert c.reviewed_source_comparison["files"]["scripts/build_price_integration_candidate.py"] == \
            "IDENTICAL_AFTER_CRLF_NORMALISATION"
    assert tree(LIVE_FROZEN_V4) == before


def test_staged_bar_conversion_round_trips(tmp_path, home):
    _staged(tmp_path, home)
    row = _cur(home)
    s = CI._series_obj(home, row)
    assert s.series_id == row["series_id"] and isinstance(s.bars[0], StagedBar) and s.bars[0].session == date(2026, 1, 4)


# ------------------------------------------------------------------- review of 336719b (HIGH-1, LOW-3): regressions
def _conflicting_peer(home, root, digest):
    return _peer(home, root, digest, edit=_set(3, close="10.95"))


def test_conflict_after_verification_blocks_every_copy_of_the_candidate(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    old = _cur(home)["series_id"]
    CI.verify_raw_evidence(home, col.root)
    new = _cur(home)["series_id"]
    _conflicting_peer(home, root, digest)
    CI.reconcile_sources(home)
    for sid in (old, new):
        with pytest.raises(PC.UseDenied):
            PC.research_returns(home, sid, PC.RESEARCH_USE)


def test_verification_after_a_conflict_carries_the_quarantine_to_the_new_copy(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    _conflicting_peer(home, root, digest)
    CI.reconcile_sources(home)
    CI.verify_raw_evidence(home, col.root)
    new = _cur(home)["series_id"]
    assert json.loads(_cur(home)["payload"]).get("raw_verified") is True
    with pytest.raises(PC.UseDenied, match="CROSS_SOURCE_CONFLICT"):
        PC.research_returns(home, new, PC.RESEARCH_USE)
    st = {h["series_id"]: h for h in CI.candidate_status(home, now=NOW)["histories"]}
    assert any(i["kind"] == "CROSS_SOURCE_CONFLICT" for i in st[new]["issues"])


def test_a_superseded_copy_never_serves_returns(tmp_path, home):
    root, digest, col = world(tmp_path)
    load(home, root, digest)
    old = _cur(home)["series_id"]
    CI.verify_raw_evidence(home, col.root)
    with pytest.raises(PC.UseDenied, match="superseded"):
        PC.research_returns(home, old, PC.RESEARCH_USE)
    PC.research_returns(home, _cur(home)["series_id"], PC.RESEARCH_USE)


def test_verify_refuses_a_review_home_inside_the_collector(tmp_path):
    root, digest, col = world(tmp_path)
    inside = Store.open(col.root / "data" / "review" / "review.sqlite")
    try:
        load(inside, root, digest)
        with pytest.raises(PermissionError):
            CI.verify_raw_evidence(inside, col.root)
    finally:
        inside.close()
    assert not (col.root / "data" / "review" / CI.EVIDENCE_DIR).exists()
