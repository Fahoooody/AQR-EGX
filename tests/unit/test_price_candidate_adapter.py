"""Loader trial for the frozen price-integration candidate (``staging.price_candidate``). A synthetic candidate is built
here for every counterexample (each must refuse the whole batch, writing nothing) and the positive control. The frozen v4
candidate is read only by the explicitly selected integration checks at the end of this module (``--frozen-candidate``);
no default test here touches it. No network."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import pytest

from egxlab.db.store import Store
from egxlab.staging import price_candidate as PC
from egxlab.staging.core import EgxCalendar, StagedIssue, admission_report, bars_of, put_issue
from egxlab.staging.matrix import usage_matrix

IDS = {"AAAA": ("AAAA.CA", "EGS00000A011"), "BBBB": ("BBBB.CA", "EGS00000B019")}
# Sun..Thu sessions; 2026-01-11 (Sun) follows a weekend, 2026-01-13 is the masked "event" date
DATES = ["2026-01-04", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-11", "2026-01-12", "2026-01-13"]
MASKS = ["2026-01-13"]
NOW = datetime(2026, 1, 14, 18, 0, tzinfo=timezone.utc)


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _eligibility(masks: list[str], research: bool = True, recs: bool = False) -> dict:
    def u(use, allowed, decision, m=()):
        return {"use_case": use, "decision": decision, "allowed": allowed, "required_masks": list(m), "blockers": []}
    return {"descriptive_charts": u("descriptive_charts", True, "ALLOWED_WITH_WARNINGS", masks),
            "close_only_research": u("close_only_research", research, "ALLOWED_ISOLATED_DIAGNOSTIC_WITH_EVENT_AND_GAP_MASKS"
                                     if research else "RESTRICTED_POST_TRUNCATION_WITH_MASKS", masks),
            "ohlc_replay": u("ohlc_replay", False, "DENIED"),
            "recommendations": u("recommendations", recs, "ALLOWED" if recs else "DENIED")}


def _bars(sym: str, isin: str, raw: str, capture: str, volumes: list[str]) -> list[dict]:
    closes = ["10.5", "10.6", "10.4", "10.9", "11", "11.2", "11.1", "8.5"]
    return [{"symbol": sym, "isin": isin, "date": d, "open": "", "high": "", "low": "", "close": c, "adj_close": "",
             "volume": v, "currency": "EGP", "price_basis": "UNKNOWN", "mask_return_on_date": str(d in MASKS),
             "row_flags": "close_only_no_ohlc", "source_id": "EGX_PUBLIC_BETA", "capture_id": capture,
             "input_raw_sha256": raw, "validator_version": PC.VALIDATOR_VERSION, "reparse_version": PC.REPARSE_VERSION}
            for d, c, v in zip(DATES, closes, volumes)]


def _csv(rows: list[dict]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=PC.BAR_COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


Mutate = Callable[[str, dict, dict, list], None]       # (key, index entry, validation, rows) -> None, in place


def make_candidate(root: Path, mutate: Mutate | None = None, keys=("AAAA", "BBBB"), post=None, manifest_edit=None,
                   capture_suffix: str = "", ids: dict[str, tuple[str, str]] | None = None) -> str:
    """Write a synthetic candidate under ``root`` and return its manifest sha256. ``mutate`` edits a history's index
    entry, validation record and rows before the hashes are computed (a consistently re-hashed counterexample); ``post``
    edits a bars file's bytes and ``manifest_edit`` the manifest, before hashing."""
    vh = root / "validated_histories"
    vh.mkdir(parents=True, exist_ok=True)
    index, files = {}, {}
    identities = IDS if ids is None else ids
    for key in keys:
        sym, isin = identities[key]
        raw, capture, captured = _sha(key.encode()), f"20260114T173000000000Z_{key}{capture_suffix}", "2026-01-14T17:30:01.000000+00:00"
        vols = ["1000", "", "0", "1200", "900", "1100", "1000", "2000"]   # NULL (missing) on 01-05, zero shares on 01-06
        rows = _bars(sym, isin, raw, capture, vols)
        el = _eligibility(MASKS)
        v = {"validator_version": PC.VALIDATOR_VERSION, "reparse_version": PC.REPARSE_VERSION, "capture_id": capture,
             "source_id": "EGX_PUBLIC_BETA", "provider_owner": "synthetic_provider", "origin": "saved_original",
             "is_point_in_time_labeled": False,
             "identity": {"valid": True, "status": "VALID_CANONICAL", "canonical_symbol": sym, "canonical_isin": isin,
                          "currency_code": "EGP"},
             "raw_sha256": raw, "raw_bytes_verified": True, "source_url": f"https://example.invalid/{isin}",
             "captured_at_utc": captured, "cairo_capture_date": "2026-01-14", "captured_after_cairo_close": True,
             "currency": "EGP", "price_basis": "UNKNOWN", "empirical_event_drop_status": "RAW_ON_TESTED_EVENTS",
             "ohlc_status": "CLOSE_ONLY_NO_OHLC", "accepted_bar_count": len(rows), "rejected_row_count": 0,
             "first_date": DATES[0], "last_date": DATES[-1], "masked_return_dates": list(MASKS),
             "admission_status": "VALIDATED_CANDIDATE", "use_eligibility": el,
             "bars_csv_file": f"{key}_EGX_PUBLIC_BETA_latest_bars.csv"}
        e = {"candidate": key, "canonical_symbol": sym, "canonical_isin": isin, "latest_capture_id": capture,
             "captured_at_utc": captured, "input_raw_sha256": raw, "first_date": DATES[0], "last_date": DATES[-1],
             "accepted_bar_count": len(rows), "price_basis": "UNKNOWN", "masked_return_dates": list(MASKS),
             "use_eligibility": json.loads(json.dumps(el))}
        if mutate:
            mutate(key, e, v, rows)
        b = _csv(rows)
        b = post(key, b) if post else b
        v.setdefault("bars_csv_sha256", _sha(b))
        files[f"validated_histories/{key}_EGX_PUBLIC_BETA_latest_bars.csv"] = b
        files[f"validated_histories/{key}_EGX_PUBLIC_BETA_latest_validation.json"] = json.dumps(v, indent=1).encode()
        index[key] = e
    files[PC.INDEX] = json.dumps(index, indent=1).encode()
    for rel, b in files.items():
        (root / rel).write_bytes(b)
    m = {"package_version": PC.PACKAGE_VERSION, "validator_version": PC.VALIDATOR_VERSION,
         "reparse_version": PC.REPARSE_VERSION, "service_git_base_checkpoint": "synthetic", "live_requests_sent": 0,
         "external_sqlite_files_opened": 0, "package_file_count": len(files),
         "package_files": {rel: {"sha256": _sha(b), "size_bytes": len(b)} for rel, b in files.items()}}
    if manifest_edit:
        manifest_edit(m)
    mb = json.dumps(m, indent=1).encode()
    (root / "HASH_MANIFEST.json").write_bytes(mb)
    return _sha(mb)


def tree(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): _sha(p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def counts(s: Store) -> tuple[int, int, int]:
    q = lambda t: s.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: E731
    return q("staged_series"), q("staged_bars"), q("observations")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("the loader must not open network connections")
    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture
def home(tmp_path):
    s = Store.open(tmp_path / "home" / "review.sqlite")
    yield s
    s.close()


def load(store, root, digest, keys=("AAAA", "BBBB"), ids=IDS):
    return PC.import_candidates(store, root, keys, expected_manifest_sha256=digest, identities=ids)


# ----------------------------------------------------------------------------------------------- positive control
def test_stages_labelled_close_volume_history_at_capture_time_and_repeat_is_a_noop(tmp_path, home):
    root = tmp_path / "cand"
    digest = make_candidate(root)
    before = tree(root)
    a = load(home, root, digest)
    assert (a["staged_new"], a["unchanged"], a["observations_new"]) == (2, 0, 2)
    snap = counts(home), [dict(r) for r in home.conn.execute("SELECT series_id, payload FROM staged_series ORDER BY 1")]
    b = load(home, root, digest)
    assert (b["staged_new"], b["unchanged"], b["observations_new"]) == (0, 2, 0)
    assert (counts(home), [dict(r) for r in home.conn.execute("SELECT series_id, payload FROM staged_series ORDER BY 1")]) == snap
    assert counts(home) == (2, 16, 2)
    assert tree(root) == before                                   # the candidate is never written
    assert home.conn.execute("SELECT COUNT(*) FROM price_bars").fetchone()[0] == 0   # nothing session-dated as available

    view = {h["symbol"]: h for h in PC.history_view(home)}
    h = view["AAAA.CA"]
    assert h["admission"] == "RESEARCH_ONLY" and h["price_basis"] == "UNKNOWN" and h["fields"] == ["close", "volume"]
    assert h["null_counts"] == {"open": 8, "high": 8, "low": 8, "adj_close": 8, "volume": 1} and h["zero_volume"] == 1
    assert h["known_at"] == "2026-01-14T17:30:01.000000+00:00" and h["raw_verified_by_application"] is None
    assert h["required_return_masks"] == MASKS and h["masked_rows"] == 1
    bars = {r["session"]: r for r in bars_of(home, h["series_id"])}
    assert bars["2026-01-05"]["volume"] is None and bars["2026-01-06"]["volume"] == "0"   # NULL stays NULL, zero stays zero
    assert bars["2026-01-04"]["close"] == "10.5" and json.loads(bars["2026-01-13"]["flags"]) == ["close_only_no_ohlc",
                                                                                                  "mask_return_on_date"]
    p = json.loads(home.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (h["series_id"],)).fetchone()[0])
    pv = p["provenance"]
    assert (pv["point_in_time"], pv["history_kind"], pv["capture_id"]) == (False, "HISTORICAL_DOWNLOAD", "20260114T173000000000Z_AAAA")
    assert pv["manifest_sha256"] == digest and pv["use_eligibility"]["recommendations"]["allowed"] is False
    assert p["derivation"]["required_return_masks"] == MASKS and p["derivation"]["capture"] == pv["capture_id"]


# ---------------------------------------------------------------------------------------------- counterexamples
def _row(rows, d):
    return next(r for r in rows if r["date"] == d)


def _only(key_wanted, f):
    return lambda key, e, v, rows: f(e, v, rows) if key == key_wanted else None


# ----------------------- portable coverage of the rules the frozen v4 checks exercised (synthetic, no external files)
def test_each_history_keeps_its_own_return_mask_set(tmp_path, home):
    root = tmp_path / "cand"
    second = ["2026-01-08", *MASKS]

    def extra(e, v, rows):
        for x in (e, v):
            x["masked_return_dates"] = list(second)
            x["use_eligibility"]["close_only_research"]["required_masks"] = list(second)
        _row(rows, "2026-01-08")["mask_return_on_date"] = "True"

    load(home, root, make_candidate(root, _only("BBBB", extra)))
    view = {h["symbol"]: h for h in PC.history_view(home)}
    assert view["AAAA.CA"]["required_return_masks"] == MASKS and view["AAAA.CA"]["masked_rows"] == 1
    assert view["BBBB.CA"]["required_return_masks"] == second and view["BBBB.CA"]["masked_rows"] == 2


def test_the_eligibility_table_lists_every_history_and_import_refuses_a_denied_research_use(tmp_path, home):
    root = tmp_path / "cand"
    keys = ("AAAA", "BBBB", "CCCC")
    ids = {**IDS, "CCCC": ("CCCC.CA", "EGS00000C017")}
    digest = make_candidate(root, keys=keys, ids=ids, mutate=_only("CCCC", lambda e, v, rows: [
        x["use_eligibility"]["close_only_research"].update(allowed=False, decision="RESTRICTED_POST_TRUNCATION_WITH_MASKS")
        for x in (e, v)]))
    table = PC.eligibility_table(root, expected_manifest_sha256=digest)
    assert sorted(table) == list(keys)
    for key, row in table.items():
        for use in ("ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"):
            assert row[use] == "DENIED", (key, use)
        assert row["close_only_research"] == ("DENIED" if key == "CCCC" else "ALLOWED"), key
    with pytest.raises(PC.CandidateRefused) as ex:     # the denied history refuses the batch; nothing is staged
        load(home, root, digest, keys=("CCCC",), ids=ids)
    assert (ex.value.code, ex.value.key) == ("USE_DENIED", "CCCC")
    assert counts(home) == (0, 0, 0)


def test_the_eligibility_table_refuses_a_validation_record_changed_after_the_manifest(tmp_path):
    root = tmp_path / "cand"
    digest = make_candidate(root)
    p = root / "validated_histories" / "BBBB_EGX_PUBLIC_BETA_latest_validation.json"
    b = p.read_bytes()
    assert b'"origin": "saved_original"' in b
    p.write_bytes(b.replace(b'"origin": "saved_original"', b'"origin": "derived"', 1))
    with pytest.raises(PC.CandidateRefused) as ex:     # a forged eligibility file is refused before it is trusted
        PC.eligibility_table(root, expected_manifest_sha256=digest)
    assert (ex.value.code, ex.value.key) == ("FILE_HASH_MISMATCH", "BBBB")


CASES = {
    "INDEX_ISIN": (_only("BBBB", lambda e, v, rows: e.update(canonical_isin="EGS00000Z999")), "IDENTITY_MISMATCH"),
    "VALIDATION_IDENTITY_INVALID": (_only("BBBB", lambda e, v, rows: v["identity"].update(valid=False)), "IDENTITY_MISMATCH"),
    "ROW_ISIN": (_only("BBBB", lambda e, v, rows: rows[3].update(isin="EGS00000Z999")), "ROW_MISMATCH"),
    "ROW_RAW_HASH": (_only("BBBB", lambda e, v, rows: rows[3].update(input_raw_sha256="0" * 64)), "ROW_MISMATCH"),
    "POINT_IN_TIME_LABEL": (_only("BBBB", lambda e, v, rows: v.update(is_point_in_time_labeled=True)), "POINT_IN_TIME_LABEL"),
    "RAW_NOT_VERIFIED": (_only("BBBB", lambda e, v, rows: v.update(raw_bytes_verified=False)), "RAW_NOT_VERIFIED"),
    "BARS_SHA_IN_VALIDATION": (_only("BBBB", lambda e, v, rows: v.update(bars_csv_sha256="0" * 64)), "BARS_HASH_MISMATCH"),
    "BASIS_COERCED": (_only("BBBB", lambda e, v, rows: v.update(price_basis="ADJUSTED")), "METADATA_MISMATCH"),
    "OPEN_MANUFACTURED": (_only("BBBB", lambda e, v, rows: rows[2].update(open=rows[2]["close"])), "OHLC_PRESENT"),
    "ADJ_CLOSE_MANUFACTURED": (_only("BBBB", lambda e, v, rows: rows[2].update(adj_close="1")), "OHLC_PRESENT"),
    "MASK_MISSING_IN_ROWS": (_only("BBBB", lambda e, v, rows: _row(rows, MASKS[0]).update(mask_return_on_date="False")),
                             "MASK_SET_MISMATCH"),
    "MASK_EXTRA_IN_ROWS": (_only("BBBB", lambda e, v, rows: rows[4].update(mask_return_on_date="True")), "MASK_SET_MISMATCH"),
    "MASK_MISSING_IN_INDEX": (_only("BBBB", lambda e, v, rows: e.update(masked_return_dates=[])), "MASK_SET_MISMATCH"),
    "MASK_EXTRA_IN_VALIDATION": (_only("BBBB", lambda e, v, rows: v.update(masked_return_dates=MASKS + ["2026-01-08"])),
                                 "MASK_SET_MISMATCH"),
    "MASK_DUPLICATED": (_only("BBBB", lambda e, v, rows: v.update(masked_return_dates=MASKS + MASKS)), "MASK_SET_MISMATCH"),
    "VOLUME_NEGATIVE": (_only("BBBB", lambda e, v, rows: rows[1].update(volume="-1")), "VOLUME_INVALID"),
    "VOLUME_FRACTION": (_only("BBBB", lambda e, v, rows: rows[1].update(volume="1.5")), "VOLUME_INVALID"),
    "FRIDAY_BAR": (_only("BBBB", lambda e, v, rows: rows[5].update(date="2026-01-09")), "NON_SESSION_DATE"),
    "COUNT": (_only("BBBB", lambda e, v, rows: e.update(accepted_bar_count=9)), "COUNT_MISMATCH"),
    "RESEARCH_DENIED": (_only("BBBB", lambda e, v, rows: [x["use_eligibility"]["close_only_research"].update(allowed=False)
                                                           for x in (e, v)]), "USE_DENIED"),
    "RECOMMENDATIONS_ALLOWED": (_only("BBBB", lambda e, v, rows: [x["use_eligibility"]["recommendations"].update(allowed=True)
                                                                   for x in (e, v)]), "ELIGIBILITY_INCONSISTENT"),
    "OHLC_ALLOWED": (_only("BBBB", lambda e, v, rows: [x["use_eligibility"]["ohlc_replay"].update(allowed=True)
                                                        for x in (e, v)]), "ELIGIBILITY_INCONSISTENT"),
    "ORIGIN": (_only("BBBB", lambda e, v, rows: v.update(origin="derived")), "ORIGIN"),
    "CURRENCY_NOT_EGP": (_only("BBBB", lambda e, v, rows: [v.update(currency="USD"), v["identity"].update(currency_code="USD")]
                                + [r.update(currency="USD") for r in rows]), "METADATA_MISMATCH"),
    "INDEX_CAPTURE": (_only("BBBB", lambda e, v, rows: e.update(latest_capture_id="other")), "METADATA_MISMATCH"),
    "INDEX_RAW": (_only("BBBB", lambda e, v, rows: e.update(input_raw_sha256="1" * 64)), "METADATA_MISMATCH"),
    "INDEX_CAPTURED_AT": (_only("BBBB", lambda e, v, rows: e.update(captured_at_utc="2026-01-15T00:00:00+00:00")),
                          "METADATA_MISMATCH"),
    "OHLC_STATUS": (_only("BBBB", lambda e, v, rows: v.update(ohlc_status="OHLC")), "METADATA_MISMATCH"),
    "DATES_OUT_OF_ORDER": (_only("BBBB", lambda e, v, rows: rows.insert(1, rows.pop(2))), "DATES_NOT_INCREASING"),
    "DATE_REPEATED": (_only("BBBB", lambda e, v, rows: rows[2].update(date=rows[1]["date"])), "DATES_NOT_INCREASING"),
    "CLOSE_ZERO": (_only("BBBB", lambda e, v, rows: rows[1].update(close="0")), "CLOSE_INVALID"),
    "CLOSE_NAN": (_only("BBBB", lambda e, v, rows: rows[1].update(close="NaN")), "CLOSE_INVALID"),
    "CLOSE_TOO_LARGE": (_only("BBBB", lambda e, v, rows: rows[1].update(close="1000000.01")), "CLOSE_INVALID"),
    "CLOSE_TEXT": (_only("BBBB", lambda e, v, rows: rows[1].update(close="ten")), "CLOSE_INVALID"),
    "MASK_FLAG_YES": (_only("BBBB", lambda e, v, rows: rows[0].update(mask_return_on_date="yes")), "MASK_FLAG_INVALID"),
    "RESEARCH_MASKS_ONLY": (_only("BBBB", lambda e, v, rows: [x["use_eligibility"]["close_only_research"].update(
        required_masks=[]) for x in (e, v)]), "MASK_SET_MISMATCH"),
    "RANGE": (_only("BBBB", lambda e, v, rows: [x.update(first_date="2026-01-01") for x in (e, v)]), "RANGE_MISMATCH"),
    "VALIDATION_COUNT": (_only("BBBB", lambda e, v, rows: v.update(accepted_bar_count=9)), "COUNT_MISMATCH"),
    "ELIGIBILITY_DISAGREES": (_only("BBBB", lambda e, v, rows: e["use_eligibility"]["close_only_research"].update(
        decision="SOMETHING_ELSE")), "ELIGIBILITY_INCONSISTENT"),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_any_failing_history_refuses_the_whole_batch(tmp_path, home, case):
    mutate, code = CASES[case]
    root = tmp_path / "cand"
    digest = make_candidate(root, mutate)
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)            # AAAA is valid; BBBB is not: nothing of either is written
    assert ex.value.code == code and ex.value.key == "BBBB"
    assert counts(home) == (0, 0, 0)


def test_manifest_digest_and_file_bytes_are_checked_before_anything_is_read(tmp_path, home):
    root = tmp_path / "cand"
    digest = make_candidate(root)
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, "0" * 64)
    assert ex.value.code == "MANIFEST_DIGEST_MISMATCH"
    with pytest.raises(PC.CandidateRefused) as ex:      # the real pinned digest refuses a synthetic manifest too
        PC.import_candidates(home, root, ("AAAA",), identities=IDS)
    assert ex.value.code == "MANIFEST_DIGEST_MISMATCH"
    bars = root / "validated_histories" / "BBBB_EGX_PUBLIC_BETA_latest_bars.csv"
    bars.write_bytes(bars.read_bytes().replace(b",10.9,", b",10.8,"))       # one close changed after the manifest
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert (ex.value.code, ex.value.key) == ("FILE_HASH_MISMATCH", "BBBB")
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest, keys=("AAAA", "CCCC"), ids={**IDS, "CCCC": ("CCCC.CA", "EGS00000C017")})
    assert ex.value.code == "INDEX_ENTRY_MISSING"
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest, ids={"AAAA": IDS["AAAA"]})
    assert ex.value.code == "IDENTITY_NOT_PINNED"
    manifest = root / "HASH_MANIFEST.json"
    original = manifest.read_bytes()
    manifest.write_bytes(original + b"\n")              # one added byte after the digest was taken
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert ex.value.code == "MANIFEST_DIGEST_MISMATCH"
    manifest.write_bytes(original)
    assert counts(home) == (0, 0, 0)


BYTES_CASES = {
    "EXTRA_FIELD": (lambda key, b: b.replace(b"/2\n", b"/2,extra\n", 1) if key == "BBBB" else b, "SCHEMA_MISMATCH"),
    "MISSING_FIELD": (lambda key, b: b.replace(b",egxlab-reparse/2\n", b"\n", 1) if key == "BBBB" else b,
                      "SCHEMA_MISMATCH"),
    "RENAMED_COLUMN": (lambda key, b: b.replace(b",volume,", b",vol,", 1) if key == "BBBB" else b, "SCHEMA_MISMATCH"),
}


@pytest.mark.parametrize("case", sorted(BYTES_CASES))
def test_rows_must_match_the_contract_columns_exactly(tmp_path, home, case):
    post, code = BYTES_CASES[case]
    root = tmp_path / "cand"
    digest = make_candidate(root, post=post)
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert (ex.value.code, ex.value.key) == (code, "BBBB")
    assert counts(home) == (0, 0, 0)


@pytest.mark.parametrize("field,value", [("live_requests_sent", 1), ("external_sqlite_files_opened", 1),
                                         ("package_version", "v3"), ("validator_version", "x"), ("reparse_version", "x")])
def test_manifest_fields_are_checked(tmp_path, home, field, value):
    root = tmp_path / "cand"
    digest = make_candidate(root, manifest_edit=lambda m: m.update({field: value}))
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert ex.value.code == "MANIFEST_FIELD" and counts(home) == (0, 0, 0)


def test_a_file_absent_from_the_manifest_is_never_read(tmp_path, home):
    root = tmp_path / "cand"
    digest = make_candidate(root, manifest_edit=lambda m: m["package_files"].pop(
        "validated_histories/BBBB_EGX_PUBLIC_BETA_latest_bars.csv"))
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert (ex.value.code, ex.value.key) == ("NOT_IN_MANIFEST", "BBBB") and counts(home) == (0, 0, 0)


def test_a_home_holding_reports_is_refused(tmp_path, home):
    root = tmp_path / "cand"
    digest = make_candidate(root)
    with home.tx():
        home.conn.execute("INSERT INTO docs(kind,id,origin,payload,payload_hash,recorded_at) VALUES "
                          "('DailyReport','rep_x','FIXTURE','{}','h','2026-01-01')")
    with pytest.raises(PermissionError):
        load(home, root, digest)
    assert counts(home) == (0, 0, 0)


def test_a_write_conflict_is_refused_before_any_history_is_written(tmp_path, home):
    root = tmp_path / "cand"
    digest = make_candidate(root)
    other = Store.open(tmp_path / "other" / "review.sqlite")
    try:
        load(other, root, digest)
        row = dict(other.conn.execute("SELECT * FROM staged_series WHERE source_symbol='BBBB.CA'").fetchone())
    finally:
        other.close()
    p = json.loads(row["payload"])
    p["notes"] = ["a different stored payload under the same id"]
    row["payload"] = json.dumps(p)
    with home.tx():                                 # BBBB already staged here with different content under its id
        home.conn.execute(f"INSERT INTO staged_series({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                          list(row.values()))
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, root, digest)
    assert (ex.value.code, ex.value.key) == ("STAGED_CONFLICT", "BBBB")
    assert counts(home) == (1, 0, 0)                # AAAA (valid, verified first) was not written ahead of the refusal


def test_another_capture_with_a_different_close_or_volume_on_a_shared_session_is_refused(tmp_path, home):
    first = tmp_path / "v1"
    load(home, first, make_candidate(first))
    same = tmp_path / "v2_same"                     # a later capture stating identical values: staged as its own capture
    a = load(home, same, make_candidate(same, capture_suffix="_later"))
    assert a["staged_new"] == 2 and counts(home) == (4, 32, 4)
    changed = tmp_path / "v3_changed"
    digest = make_candidate(changed, _only("BBBB", lambda e, v, rows: rows[3].update(close="10.95")), capture_suffix="_rev")
    with pytest.raises(PC.CandidateRefused) as ex:
        load(home, changed, digest)
    assert (ex.value.code, ex.value.key) == ("VINTAGE_CONFLICT", "BBBB") and counts(home) == (4, 32, 4)
    vol = tmp_path / "v4_volume"
    digest = make_candidate(vol, _only("AAAA", lambda e, v, rows: rows[1].update(volume="0")), capture_suffix="_vol")
    with pytest.raises(PC.CandidateRefused) as ex:  # NULL volume restated as zero is a conflict, not the same value
        load(home, vol, digest)
    assert (ex.value.code, ex.value.key) == ("VINTAGE_CONFLICT", "AAAA") and counts(home) == (4, 32, 4)


def test_recommendations_and_ohlc_stay_denied_even_if_a_record_claims_them():
    claims = _eligibility(MASKS, recs=True)
    claims["ohlc_replay"]["allowed"] = True
    for use in ("recommendations", "ohlc_replay"):
        with pytest.raises(PC.UseDenied):
            PC.require_use(claims, use)
    assert PC.require_use(claims, "close_only_research")["allowed"] is True


# -------------------------------------------------------------------------------------------- use gates downstream
def test_returns_withhold_every_mask_and_no_other_use_is_served(tmp_path, home):
    root = tmp_path / "cand"
    load(home, root, make_candidate(root))
    sid = PC.history_view(home)[0]["series_id"]
    r = PC.research_returns(home, sid, "close_only_research")
    by_end = {x["end"]: x for x in r["returns"]}
    assert r["masked"] == 1 and by_end["2026-01-13"] == {"anchor": "2026-01-12", "end": "2026-01-13", "masked": True,
                                                         "mask_reasons": ["package_mask"], "return": None,
                                                         "gap_sessions": 0}
    assert by_end["2026-01-05"]["return"] is not None and not by_end["2026-01-05"]["masked"]
    assert r["known_at"] == "2026-01-14T17:30:01.000000+00:00" and r["label"].startswith("ISOLATED_DIAGNOSTIC")
    for use in ("recommendations", "ohlc_replay", "portfolio_valuation", "orders", "production_backtest",
                "descriptive_charts", "execution_backtest"):
        with pytest.raises(PC.UseDenied):
            PC.research_returns(home, sid, use)
    with pytest.raises(PC.UseDenied):
        PC.research_returns(home, "ser_not_a_candidate", "close_only_research")


def test_returns_also_withhold_the_matrix_jump_masks_and_stop_on_blocking_issues(tmp_path, home):
    root = tmp_path / "cand"
    load(home, root, make_candidate(root, _only("AAAA", lambda e, v, rows: rows[4].update(close="20"))))  # +83%, then -44%
    sid = next(h["series_id"] for h in PC.history_view(home) if h["symbol"] == "AAAA.CA")
    by_end = {x["end"]: x for x in PC.research_returns(home, sid, "close_only_research")["returns"]}
    for d in ("2026-01-08", "2026-01-11"):
        assert by_end[d]["return"] is None and by_end[d]["mask_reasons"] == ["app_jump_mask"], by_end[d]
    put_issue(home, StagedIssue(kind="DATE_CONFLICT", severity="BLOCKING", detail="test", evidence={"series_ids": [sid]},
                                isin=IDS["AAAA"][1]))
    with pytest.raises(PC.UseDenied, match="BLOCKING"):
        PC.research_returns(home, sid, "close_only_research")


def test_existing_admission_and_matrix_gates_still_refuse(tmp_path, home):
    root = tmp_path / "cand"
    load(home, root, make_candidate(root))
    isins = [i for _, i in IDS.values()]
    for d in admission_report(home, isins, now=NOW, calendar=EgxCalendar.load()):
        assert d.admitted is False
        heads = {x.split(":", 1)[0] for x in d.reasons}
        assert {"BASIS", "FIELDS", "RAW_UNVERIFIED", "IDENTITY", "PERMISSION"} <= heads, d.reasons
        assert "BASIS:UNKNOWN" in d.reasons and "FIELDS:close-only (no OHLC)" in d.reasons
    rows = [r for r in usage_matrix(home, now=NOW, calendar=EgxCalendar.load()) if r["source"] == PC.SOURCE]
    assert len(rows) == 2
    for r in rows:
        assert (r["research_close_only"], r["research_ohlc"], r["execution_backtest"]) == ("NOT_SUITABLE", "NOT_SUITABLE",
                                                                                          "DISABLED")
        assert r["recommendation"] in ("NOT_ADMITTED", "NOT_CANDIDATE")
        assert "raw payload not re-hashed" in r["reasons"]["research_close_only"]


# ------------------------------------------- the frozen v4 candidate (explicit integration check, never live data)
# A frozen 2026-10-16 artifact outside the repository. Named LIVE_* so the default-suite guard sees an external path; every
# use is inside a frozen_candidate test or a live_-named fixture, so no default test reaches it.
LIVE_FROZEN_V4 = Path(r"C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_price_integration_candidate_v4_20261016")
NEEDED = ["HASH_MANIFEST.json", PC.INDEX] + [f"validated_histories/{k}_EGX_PUBLIC_BETA_latest_{x}"
                                             for k in ("ARAB", "COMI", "GGCC", "IFAP", "INFI", "LUTS", "MPCO", "ZMID")
                                             for x in ("bars.csv", "validation.json")]


@pytest.fixture
def live_v4_copy(tmp_path):
    live_v4_require()
    dst = tmp_path / "v4_copy"
    for rel in NEEDED:
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(LIVE_FROZEN_V4 / rel, dst / rel)
    return dst


def live_v4_require() -> None:
    """The check is explicitly selected, so an absent folder means the artifact is not on this machine; a folder that is
    present without its manifest is incomplete (``Candidate`` refuses it with ``MANIFEST_MISSING``) and must not skip."""
    if not LIVE_FROZEN_V4.exists():
        pytest.skip("frozen v4 candidate not available on this machine: explicit integration check --frozen-candidate")
    if not (LIVE_FROZEN_V4 / "HASH_MANIFEST.json").is_file():
        pytest.fail(f"frozen v4 candidate is present but incomplete: {LIVE_FROZEN_V4 / 'HASH_MANIFEST.json'} is missing")


def test_live_v4_require_skips_an_absent_artifact_and_fails_an_incomplete_one(tmp_path, monkeypatch):
    monkeypatch.setattr("tests.unit.test_price_candidate_adapter.LIVE_FROZEN_V4", tmp_path / "absent")
    with pytest.raises(pytest.skip.Exception):
        live_v4_require()
    incomplete = tmp_path / "candidate"
    incomplete.mkdir()
    monkeypatch.setattr("tests.unit.test_price_candidate_adapter.LIVE_FROZEN_V4", incomplete)
    with pytest.raises(pytest.fail.Exception) as ex:
        live_v4_require()
    assert "present but incomplete" in str(ex.value)
    (incomplete / "HASH_MANIFEST.json").write_text("{}", encoding="utf-8")
    live_v4_require()


@pytest.mark.frozen_candidate
def test_frozen_v4_comi_infi_import_and_repeat(live_v4_copy, home):
    a = PC.import_candidates(home, live_v4_copy)
    assert a["manifest_sha256"] == PC.PINNED_MANIFEST_SHA256
    assert [(s["key"], s["rows"], s["new"]) for s in a["series"]] == [("COMI", 707, True), ("INFI", 709, True)]
    first = counts(home)
    b = PC.import_candidates(home, live_v4_copy)
    assert (b["staged_new"], b["unchanged"], b["observations_new"]) == (0, 2, 0) and counts(home) == first == (2, 1416, 2)
    view = {h["symbol"]: h for h in PC.history_view(home)}
    assert view["COMI.CA"]["required_return_masks"] == ["2023-11-06", "2023-11-26", "2023-12-17", "2024-01-14", "2025-12-17"]
    assert view["INFI.CA"]["required_return_masks"] == ["2023-11-06", "2023-11-26", "2023-12-17", "2024-01-14", "2024-02-08",
                                                        "2025-02-20", "2026-02-18"]
    for h in view.values():
        assert h["null_counts"]["open"] == h["null_counts"]["high"] == h["null_counts"]["low"] == h["rows"]
        assert h["null_counts"]["adj_close"] == h["rows"] and h["known_at"].startswith("2026-10-13T17:30")


@pytest.mark.frozen_candidate
def test_frozen_v4_eligibility_luts_denied_and_ohlc_recommendations_denied_for_all_eight(live_v4_copy, home):
    t = PC.eligibility_table(live_v4_copy)
    assert sorted(t) == ["ARAB", "COMI", "GGCC", "IFAP", "INFI", "LUTS", "MPCO", "ZMID"]
    for key, row in t.items():
        for use in ("ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"):
            assert row[use] == "DENIED", (key, use)
        assert row["close_only_research"] == ("DENIED" if key == "LUTS" else "ALLOWED"), key
    with pytest.raises(PC.CandidateRefused) as ex:
        PC.import_candidates(home, live_v4_copy, ("LUTS",), identities={"LUTS": ("LUTS.CA", "EGS07661C019")})
    assert ex.value.code == "USE_DENIED"
    assert counts(home) == (0, 0, 0)


@pytest.mark.frozen_candidate
def test_frozen_v4_tampered_copy_is_refused(live_v4_copy, home):
    bars = live_v4_copy / "validated_histories" / "INFI_EGX_PUBLIC_BETA_latest_bars.csv"
    b = bars.read_bytes()
    bars.write_bytes(b.replace(b",EGS01041C010,", b",EGS01041C011,", 1))
    with pytest.raises(PC.CandidateRefused) as ex:
        PC.import_candidates(home, live_v4_copy)
    assert (ex.value.code, ex.value.key) == ("FILE_HASH_MISMATCH", "INFI")
    bars.write_bytes(b)
    with pytest.raises(PC.CandidateRefused) as ex:          # a wrong pinned identity refuses although the files are intact
        PC.import_candidates(home, live_v4_copy, identities={**PC.TRIAL_IDENTITIES, "COMI": ("COMI.CA", "EGS60121C019")})
    assert (ex.value.code, ex.value.key) == ("IDENTITY_MISMATCH", "COMI")
    m = live_v4_copy / "HASH_MANIFEST.json"
    m.write_bytes(m.read_bytes() + b"\n")
    with pytest.raises(PC.CandidateRefused) as ex:
        PC.import_candidates(home, live_v4_copy)
    assert ex.value.code == "MANIFEST_DIGEST_MISMATCH"
    assert counts(home) == (0, 0, 0)
