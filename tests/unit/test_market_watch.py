"""Whole-market recovery (``egxlab.staging.market_watch``): rebuild a snapshot observation from the collector's retained raw
pages, including the captures its own parser rejected.

Why this exists: between 18 and 25 October 2026 the collector's snapshot step raised ``SnapshotFailure`` every day because one
legitimate new listing (the subscription-rights instrument ``KORA_r1.CA``) carries a lowercase letter in its provider token.
The bytes of every page were still retained, so the observation can be rebuilt — but only honestly: every page is re-hashed
before use, every rejected row is reported with its own raw values and its own reason, and advertised / returned / accepted /
rejected are four separate numbers so a partial universe can never read as complete.

The module under test is a RECOVERY, not a repair: the collector still discards the universe and every recovered observation
says so (``collector_status`` FAILED, ``source`` ``recovered_from_raw``). These tests hold it to that.

Two kinds of test here:
* default tests on synthetic captures in the collector's own on-disk format (page JSON + ``provenance.json`` + a
  content-addressed ``raw/`` store) — no vendor data in the repository, nothing outside ``tmp_path``;
* ``live_data`` checks (T-021): the same rules asserted against whatever the owner's real collector state holds, read only,
  deselected unless ``--live-data`` is given. ``LIVE_COLLECTOR_ROOT`` below is the one external path this module declares; a
  live check never pins a value the collector's data legitimately changes (a capture count, a security count, a name).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from egxlab.staging import market_watch as MW

ISIN_A, ISIN_B, ISIN_C, ISIN_R, ISIN_X = ("EGS00000A011", "EGS00000B011", "EGS00000C011", "EGS00000R011", "EGS00000X011")
DAY = "2026-10-25"
FETCHED = "2026-10-25T17:30:05+00:00"
LIVE_COLLECTOR_ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data")


# --------------------------------------------------------------------------- collector-format helpers
def item(*, isin: str, reuters: str, name: str, close: str = "10.5", volume: str = "1000", ccy: str = "L.E",
         type_name: str = "Ordinary Shares") -> dict:
    """One market-watch row exactly as the provider sends it (the fields the collector validates, plus the extras)."""
    return {"isin": isin, "reuters": reuters, "name": name, "nameA": "اسم", "currShort": ccy, "curr": "EGP",
            "typeName": type_name, "symbolType": "C",
            "lastTradeDate": f"{DAY}T00:00:00", "writeTime": "202610251529",
            "lastPrice": close, "closePrice": close, "openPrice": "10.2", "prevClose": "10.4",
            "high": "10.9", "low": "10.1", "volume": volume, "value": "10500000", "trades": "42"}


def page(rows: list[dict], total: int | None) -> bytes:
    """A market-watch page in the provider's envelope: ``totalCount`` plus ``data.data``."""
    doc: dict = {"data": {"data": rows}}
    if total is not None:
        doc["totalCount"] = total
    return json.dumps(doc).encode()


def put_raw(root: Path, payload: bytes) -> str:
    """Store bytes in the collector's content-addressed store and return their sha256 (the recorded key)."""
    sha = hashlib.sha256(payload).hexdigest()
    p = root / "raw" / sha[:2] / f"{sha}.bin"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(payload)
    return sha


def capture(root: Path, name: str, pages: list[bytes], *, error: str | None = None, day_key: str = DAY,
            kind: str = "snapshot", drop_rows_csv: bool = True) -> Path:
    """Write one capture folder: ``provenance.json`` recording each page's sha256, and (optionally) nothing else."""
    reqs = []
    for i, payload in enumerate(pages):
        sha = put_raw(root, payload)
        reqs.append({"call_id": 400 + i, "url": f"https://example.test/market-watch?Page={i + 1}&PageSize=50",
                     "method": "GET", "fetched_at_utc": FETCHED, "http_status": 200, "raw_sha256": sha,
                     "raw_file": str(root / "raw" / sha[:2] / f"{sha}.bin"), "bytes": len(payload)})
    prov = {"source": "egx", "kind": kind, "day_key": day_key, "origin": "network", "requests": reqs,
            "collector_version": "1.0", "admission": "RESEARCH_ONLY", "finished_at_utc": FETCHED}
    if error is not None:
        prov["error"] = error
    d = root / "captures" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    assert drop_rows_csv                                   # the failed captures this module exists for have no rows.csv
    return d


# --------------------------------------------------------------------------- synthetic: complete and partial
@pytest.fixture
def three_pages(tmp_path) -> Path:
    """A failed snapshot capture whose three retained pages hold four rows: two ordinary shares, the lowercase rights
    token ``KORA_r1.CA``, and one row whose provider identifier is malformed. ``totalCount`` advertises four."""
    root = tmp_path / "data"
    p1 = page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares"),
               item(isin=ISIN_B, reuters="BBBB.CA", name="Beta Ordinary Shares")], total=4)
    p2 = page([item(isin=ISIN_R, reuters="KORA_r1.CA", name="Subscription Rights Of KORRA -1")], total=4)
    p3 = page([item(isin=ISIN_X, reuters="BAD TOKEN!", name="Malformed Identifier Company")], total=4)
    capture(root, "20261025T173005042033Z_358", [p1, p2, p3], error="Invalid market-watch source identifier")
    return root


def test_recovery_completes_and_classifies_every_row(three_pages):
    """The observation is rebuilt from the retained pages: the rights row is a RIGHTS instrument, not an equity, and the
    malformed identifier is REJECTED AND REPORTED — never dropped silently and never coerced into an identity."""
    o = MW.read_snapshot_pages(three_pages, three_pages / "captures" / "20261025T173005042033Z_358")
    assert o["verification"] == ["RAW_HASH_MATCH"] and len(o["pages"]) == 3
    assert o["source"] == "recovered_from_raw" and o["day_key"] == DAY
    by_isin = {r["isin"]: r for r in o["rows"]}
    assert set(by_isin) == {ISIN_A, ISIN_B, ISIN_R}                       # the malformed row did NOT become a row
    assert by_isin[ISIN_R]["instrument_kind"] == "RIGHTS"
    assert by_isin[ISIN_R]["reuters"] == "KORA_r1.CA"                     # the provider token is kept exactly as sent
    assert by_isin[ISIN_A]["instrument_kind"] == "EQUITY"
    # every recovered row keeps the source's own values and says how far they were verified
    assert by_isin[ISIN_A]["closePrice"] == "10.5" and by_isin[ISIN_A]["volume"] == "1000"
    assert by_isin[ISIN_A]["raw_verified"] is True and by_isin[ISIN_A]["raw_sha256"] == o["pages"][0]["raw_sha256"]
    assert by_isin[ISIN_A]["date_status"] == "UNVERIFIED_LASTTRADEDATE_VS_WRITETIME"
    assert by_isin[ISIN_A]["price_basis"] == "UNKNOWN"


def test_rejected_row_is_reported_with_its_reason_and_its_raw_values(three_pages):
    """A rejected row is evidence about the source, so its reason AND the values that produced it must survive."""
    o = MW.read_snapshot_pages(three_pages, three_pages / "captures" / "20261025T173005042033Z_358")
    assert o["coverage"]["rejected_reasons"] == {MW.BAD_IDENTIFIER: 1}
    (rej,) = o["rejected_rows"]
    assert rej["reason"] == MW.BAD_IDENTIFIER
    assert rej["isin"] == ISIN_X and rej["reuters"] == "BAD TOKEN!" and rej["name"] == "Malformed Identifier Company"


def test_coverage_separates_advertised_returned_accepted_and_rejected(three_pages):
    """Four numbers, not one: 4 advertised, 4 returned, 3 accepted, 1 rejected — and therefore a partial universe."""
    c = MW.read_snapshot_pages(three_pages, three_pages / "captures" / "20261025T173005042033Z_358")["coverage"]
    assert (c["advertised"], c["returned"], c["accepted"], c["rejected"]) == (4, 4, 3, 1)
    assert c["partial_universe"] is True
    assert c["returned"] == c["accepted"] + c["rejected"]


def test_a_page_whose_bytes_do_not_match_its_sha256_is_refused_not_used(tmp_path):
    """The recorded sha256 is the only reason to believe a page is the page. Bytes that no longer hash to it are refused:
    the page contributes no rows, its verification state says why, and the refusal is visible in ``verification``."""
    root = tmp_path / "data"
    good = page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")], total=2)
    other = page([item(isin=ISIN_B, reuters="BBBB.CA", name="Beta Ordinary Shares")], total=2)
    cap = capture(root, "20261025T173005042033Z_900", [good, other], error="Invalid market-watch source identifier")
    # swap the second page's bytes on disk while its provenance keeps the original sha256
    sha2 = json.loads((cap / "provenance.json").read_text(encoding="utf-8"))["requests"][1]["raw_sha256"]
    tampered = page([item(isin=ISIN_C, reuters="CCCC.CA", name="Gamma Substituted Shares")], total=2)
    (root / "raw" / sha2[:2] / f"{sha2}.bin").write_bytes(tampered)
    o = MW.read_snapshot_pages(root, cap)
    assert [r["isin"] for r in o["rows"]] == [ISIN_A]                     # the substituted page's row is NOT used
    assert ISIN_C not in {r["isin"] for r in o["rows"]}
    assert o["verification"] == ["RAW_HASH_MATCH", "RAW_HASH_MISMATCH"]
    assert o["pages"][1]["verification"] == "RAW_HASH_MISMATCH"
    # the page is still counted as advertised-but-not-returned, so the shortfall is not hidden
    assert o["coverage"]["advertised"] == 2 and o["coverage"]["returned"] == 1
    assert o["coverage"]["partial_universe"] is True


def test_a_missing_raw_page_is_reported_not_silently_skipped(tmp_path):
    root = tmp_path / "data"
    cap = capture(root, "20261025T173005042033Z_901", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)],
                  error="Invalid market-watch source identifier")
    sha = json.loads((cap / "provenance.json").read_text(encoding="utf-8"))["requests"][0]["raw_sha256"]
    (root / "raw" / sha[:2] / f"{sha}.bin").unlink()
    o = MW.read_snapshot_pages(root, cap)
    assert o["rows"] == [] and o["verification"] == ["RAW_MISSING"]
    assert o["coverage"]["accepted"] == 0 and o["coverage"]["returned"] == 0


def test_a_duplicate_isin_within_the_pages_is_rejected_not_staged_twice(tmp_path):
    """Two rows for one ISIN would double-count a security in every aggregate, so the second is a reported rejection."""
    root = tmp_path / "data"
    dup = item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")
    cap = capture(root, "20261025T173005042033Z_902", [page([dup], 2), page([{**dup, "closePrice": "11.0"}], 2)],
                  error="Invalid market-watch source identifier")
    o = MW.read_snapshot_pages(root, cap)
    assert [r["isin"] for r in o["rows"]] == [ISIN_A] and len(o["rows"]) == 1
    assert o["coverage"]["rejected_reasons"] == {MW.DUPLICATE: 1} and o["coverage"]["partial_universe"] is True


@pytest.mark.parametrize("field,value,reason", [
    ("reuters", "", None),                                        # an empty token is allowed by the collector's rule
    ("reuters", "has space", MW.BAD_IDENTIFIER),
    ("reuters", "A" * 65, MW.BAD_IDENTIFIER),                      # over the collector's 64-character limit
    ("isin", "NOTANISIN", MW.BAD_ISIN),
    ("name", "   ", MW.BAD_NAME),
    ("closePrice", "abc", MW.BAD_NUMBER),
    ("closePrice", -1, MW.BAD_NUMBER),
    ("volume", None, MW.BAD_NUMBER),
    ("volume", True, MW.BAD_NUMBER),
    ("lastTradeDate", "", MW.BAD_DATE),
    ("lastTradeDate", "25/10/2026", MW.BAD_DATE),
])
def test_row_level_rules_are_the_collectors_and_each_reason_is_attributable(field, value, reason, tmp_path):
    """The identifier rule is the collector's, widened only to accept lowercase; every other per-row rule is unchanged. A
    row that fails one is quarantined with that reason — which is what makes row-level rejection honest."""
    row = item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")
    row[field] = value
    root = tmp_path / "data"
    cap = capture(root, "20261025T173005042033Z_903", [page([row], 1)], error="Invalid market-watch source identifier")
    o = MW.read_snapshot_pages(root, cap)
    if reason is None:
        assert [r["isin"] for r in o["rows"]] == [ISIN_A] and o["coverage"]["rejected"] == 0
    else:
        assert o["rows"] == [] and o["coverage"]["rejected_reasons"] == {reason: 1}


def test_a_row_missing_a_required_field_is_incomplete_not_accepted(tmp_path):
    row = item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")
    row.pop("high")
    root = tmp_path / "data"
    cap = capture(root, "20261025T173005042033Z_904", [page([row], 1)], error="Invalid market-watch source identifier")
    o = MW.read_snapshot_pages(root, cap)
    assert o["rows"] == [] and o["coverage"]["rejected_reasons"] == {MW.BAD_SCHEMA: 1}


@pytest.mark.parametrize("row,kind", [
    ({"reuters": "KORA_r1.CA", "name": "Anything At All"}, "RIGHTS"),
    ({"reuters": "KORA_R1.CA", "name": "Anything At All"}, "RIGHTS"),          # the token test is case-insensitive
    ({"reuters": "KORA.CA", "name": "Subscription Rights Of KORRA -1"}, "RIGHTS"),
    ({"reuters": "KORA.CA", "name": "Rights of KORRA"}, "RIGHTS"),
    ({"reuters": "KORA.CA", "name": "Korra", "typeName": "Bonds"}, "BOND"),
    ({"reuters": "KORA.CA", "name": "Korra", "typeName": "Money Market Fund"}, "FUND"),
    ({"reuters": "KORA.CA", "name": "Korra", "typeName": "ETF"}, "FUND"),
    ({"reuters": "KORA.CA", "name": "Korra", "typeName": "Ordinary Shares"}, "EQUITY"),
    ({"reuters": "KORA.CA", "name": "Korra"}, "EQUITY"),
    ({"reuters": "KORA.CA", "name": "Korra", "typeName": "Bonds"}, "BOND"),
])
def test_instrument_kind_uses_the_sources_own_fields(row, kind):
    """``symbolType`` does not distinguish a rights instrument (it carries the same ``C`` as ordinary shares), so the
    source NAME and the provider token are the evidence — and a rights instrument is never an equity."""
    assert MW.instrument_kind(row) == kind


ROWS_COLS = ["isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
             "openPrice", "high", "low", "volume", "raw_sha256"]


def write_rows_csv(cap: Path, rows: list[dict], cols: list[str] = ROWS_COLS) -> None:
    """A capture's own ``rows.csv`` in the collector's column layout."""
    import csv

    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def csv_row(sha: str, **over) -> dict:
    """One complete market-watch row as the collector would write it to ``rows.csv`` (every required field present)."""
    r = {"isin": ISIN_A, "reuters": "AAAA.CA", "name": "Alpha Ordinary Shares", "currShort": "L.E",
         "lastTradeDate": f"{DAY}T00:00:00", "writeTime": "202610251529", "lastPrice": "10.5", "closePrice": "10.5",
         "openPrice": "10.2", "high": "10.9", "low": "10.1", "volume": "1000", "raw_sha256": sha}
    r.update(over)
    return r


def test_whole_market_observations_keeps_a_successful_capture_and_a_recovered_one_distinguishable(tmp_path):
    """A successful capture is read from its own ``rows.csv``; a failed one is rebuilt from raw pages. The two must never be
    mistakable for each other, and the failed one keeps its failure."""
    root = tmp_path / "data"
    ok = capture(root, "20261024T173004495398Z_001", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)])
    sha = json.loads((ok / "provenance.json").read_text(encoding="utf-8"))["requests"][0]["raw_sha256"]
    write_rows_csv(ok, [csv_row(sha)])
    (ok / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 1}), encoding="utf-8")
    capture(root, "20261025T173005042033Z_358", [page([item(isin=ISIN_B, reuters="BBBB.CA", name="Beta")], 1)],
            error="Invalid market-watch source identifier")
    obs = MW.whole_market_observations(root)
    assert [o["capture"] for o in obs] == ["20261024T173004495398Z_001", "20261025T173005042033Z_358"]
    assert (obs[0]["source"], obs[0]["collector_status"], obs[0]["collector_error"]) == ("capture", "SUCCEEDED", None)
    assert (obs[1]["source"], obs[1]["collector_status"]) == ("recovered_from_raw", "FAILED")
    assert obs[1]["collector_error"] == "Invalid market-watch source identifier"      # the recovery never cancels it
    assert [r["isin"] for r in obs[0]["rows"]] == [ISIN_A] and [r["isin"] for r in obs[1]["rows"]] == [ISIN_B]
    assert obs[0]["rows"][0]["raw_verified"] is True
    assert obs[1]["pages"] and not obs[0]["pages"]                    # only the recovered one has raw-page evidence


def test_the_capture_path_applies_the_same_row_rules_and_the_same_hash_check_as_the_recovery_path(tmp_path):
    """The same row must not be accepted on one path and refused on the other. A capture is not trusted because it says it
    succeeded: its raw page is re-hashed and each row goes through the same per-row rules, so an incomplete row contributes
    nothing on either path and a page whose bytes do not match its sha256 cannot vouch for a row."""
    root = tmp_path / "data"
    cap = capture(root, "20261024T173004495398Z_002", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 2)])
    sha = json.loads((cap / "provenance.json").read_text(encoding="utf-8"))["requests"][0]["raw_sha256"]
    incomplete = csv_row(sha, isin=ISIN_B, reuters="BBBB.CA", name="Beta")
    incomplete.pop("high")                                            # a required field the collector would have refused
    write_rows_csv(cap, [csv_row(sha), incomplete])
    (cap / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 2}), encoding="utf-8")
    o = MW.whole_market_observations(root)[0]
    assert [r["isin"] for r in o["rows"]] == [ISIN_A]                  # the incomplete row is not a security
    assert o["coverage"]["advertised"] == 2 and o["coverage"]["accepted"] == 1
    assert o["coverage"]["partial_universe"] is True                   # ... and the shortfall is not reported as complete

    # the same bytes with a tampered page: the row's sha no longer verifies, so it cannot be presented as raw-verified
    (root / "raw" / sha[:2] / f"{sha}.bin").write_bytes(b'{"totalCount": 2, "data": {"data": []}}')
    o = MW.whole_market_observations(root)[0]
    assert [r["raw_verified"] for r in o["rows"]] == [False]


# --------------------------------------------------------------------------- a synthetic universe recovered from failed captures
def _isin(n: int) -> str:
    return f"EGS{n:08d}1"


def _universe_rows() -> list[dict]:
    """Nine rows modelled on the real 25 October 2026 universe's variety (no vendor data): ordinary shares, the lowercase rights
    token, a bond whose own ``typeName`` says so, an index ETF, two fund-certificate lines and a brokerage company whose name
    contains "Bonds" (which is NOT a bond)."""
    return [
        item(isin=_isin(1), reuters="AAAA.CA", name="Alpha Ordinary Shares"),
        item(isin=_isin(2), reuters="COMI.CA", name="Commercial International Bank-Egypt (CIB)"),
        item(isin=_isin(3), reuters="KORA_r1.CA", name="Subscription Rights Of KORRA -1"),
        item(isin=_isin(4), reuters="EGBKRSK01CV", name="Bokra Taskeek The First Issuance April 2032 V.R",
             type_name="Corporate Bonds"),
        item(isin=_isin(5), reuters="EGX30ETF.CA", name="EGX 30 INDEX ETF"),
        item(isin=_isin(6), reuters="EGREF.CA", name="Egyptians Real Estate Fund Certificates"),
        item(isin=_isin(7), reuters="KASABF.CA", name="Certificates Of Odin Egyptian Equity Investment Fund-KASAB"),
        item(isin=_isin(8), reuters="EASB.CA", name="Egyptian Arabian(Themar)Comp. For Securities&Bonds Brok. EAC"),
        item(isin=_isin(9), reuters="BBBB.CA", name="Beta Ordinary Shares"),
    ]


COMPLETE_CAPTURE, SHORT_CAPTURE = "20261025T173005042033Z_358", "20261024T173004495398Z_334"
COLLECTOR_ERROR = "Invalid market-watch source identifier"


@pytest.fixture
def recovered_state(tmp_path) -> Path:
    """Two failed snapshot captures (the collector's own error recorded, no ``rows.csv``), modelled on the real 24 and 25 October
    ones. The newer retained every page of a nine-row market (three pages: 4+3+2 rows, nine advertised); the older retained
    only two of its pages: six rows returned of eight advertised."""
    root = tmp_path / "data"
    rows = _universe_rows()
    capture(root, COMPLETE_CAPTURE, [page(rows[:4], 9), page(rows[4:7], 9), page(rows[7:], 9)], error=COLLECTOR_ERROR)
    capture(root, SHORT_CAPTURE, [page(rows[:3], 8), page(rows[4:7], 8)], error=COLLECTOR_ERROR, day_key="2026-10-24")
    return root


def _check_coverage_invariants(o: dict) -> None:
    cov = o["coverage"]
    assert cov["returned"] == cov["accepted"] + cov["rejected"]
    assert cov["rejected"] == sum(cov["rejected_reasons"].values())
    assert len(cov["rejected_rows"]) + cov["rejected_rows_truncated"] == cov["rejected"]


def _check_complete_means_complete_and_a_shortfall_is_partial(o: dict) -> None:
    cov = o["coverage"]
    if cov["advertised"] is not None and cov["returned"] == cov["advertised"] and cov["rejected"] == 0:
        assert cov["partial_universe"] is False
    if cov["advertised"] is None or cov["returned"] < cov["advertised"] or cov["rejected"]:
        assert cov["partial_universe"] is True


def test_recovery_of_the_capture_that_advertised_every_page_is_a_complete_universe(recovered_state):
    """Modelled on ``20261025T173005042033Z_358``, the real capture that finally advertised every page: every row advertised
    was returned and accepted, none rejected, so the universe is complete — even though the collector itself threw the capture
    away."""
    o = MW.read_snapshot_pages(recovered_state, recovered_state / "captures" / COMPLETE_CAPTURE)
    assert len(o["rows"]) == 9
    cov = o["coverage"]
    # Assert the INVARIANTS plus the numbers, not an exact dict: coverage legitimately carries the output-cap disclosure
    # (rejected_rows_listed / rejected_rows_truncated) as well, and pinning the whole dict made a disclosure improvement
    # look like a regression.
    assert (cov["advertised"], cov["returned"], cov["accepted"], cov["rejected"]) == (9, 9, 9, 0)
    assert cov["rejected_reasons"] == {} and cov["partial_universe"] is False
    _check_coverage_invariants(o)
    assert o["verification"] == ["RAW_HASH_MATCH"] and len(o["pages"]) == 3


def test_a_recovery_short_of_the_advertised_count_is_reported_partial_not_complete(recovered_state):
    """Modelled on ``20261024T173004495398Z_334`` (200 recovered of 223 advertised): the shortfall is the point — it must be
    reported as a partial universe, never rounded up to "the market"."""
    o = MW.read_snapshot_pages(recovered_state, recovered_state / "captures" / SHORT_CAPTURE)
    assert len(o["rows"]) == 6
    assert o["coverage"]["advertised"] == 8 and o["coverage"]["returned"] == 6
    assert o["coverage"]["accepted"] == 6 and o["coverage"]["rejected"] == 0
    assert o["coverage"]["partial_universe"] is True


@pytest.mark.parametrize("name", [COMPLETE_CAPTURE, SHORT_CAPTURE])
def test_recovery_keeps_the_collectors_own_error_on_the_observation(recovered_state, name):
    """Recovery is not absolution: the collector's own error text stays on the observation, and the status stays FAILED."""
    o = MW.read_snapshot_pages(recovered_state, recovered_state / "captures" / name)
    prov = json.loads((recovered_state / "captures" / name / "provenance.json").read_text(encoding="utf-8"))
    assert prov["error"] and o["collector_error"] == prov["error"]
    assert "identifier" in o["collector_error"].lower()          # the collector's message about the lowercase rights token
    assert o["collector_status"] == "FAILED" and o["source"] == "recovered_from_raw"


def test_recovery_classifies_every_non_equity_from_the_sources_own_fields(recovered_state):
    """The row that broke the collector is the subscription-rights instrument; it must not enter an equity view as one — and
    neither must the other instruments whose own name or type field says they are not ordinary shares.

    The expectation is derived from the page, not from a count the code reports: for each row the test reads the source's own
    ``name``/``reuters``/``typeName`` and asserts the classification that those fields justify. A count is asserted too, but
    only as a conservation check (every row is classified, none is dropped), so a reclassification cannot pass silently.
    """
    o = MW.read_snapshot_pages(recovered_state, recovered_state / "captures" / COMPLETE_CAPTURE)
    by_ticker = {r["reuters"]: r for r in o["rows"]}

    # The source's own words, for each instrument in the universe that is not an ordinary share.
    assert [(r["isin"], r["reuters"]) for r in o["rows"] if r["instrument_kind"] == "RIGHTS"] == \
        [(_isin(3), "KORA_r1.CA")]                                    # "Subscription Rights Of KORRA -1", token _r1
    bond = by_ticker["EGBKRSK01CV"]
    assert "bond" in str(bond.get("typeName") or "").lower() and bond["instrument_kind"] == "BOND"
    for ticker in ("EGX30ETF.CA", "EGREF.CA", "KASABF.CA"):           # an index ETF and two fund-certificate lines
        row = by_ticker[ticker]
        assert row["instrument_kind"] == "FUND", (ticker, row["name"], row.get("typeName"))
        assert any(w in str(row["name"]).lower() for w in ("etf", "fund", "certificate")), row["name"]

    # Conservation: every one of the 9 rows carries one of the four kinds, and nothing is left UNKNOWN.
    kinds = [r["instrument_kind"] for r in o["rows"]]
    assert len(kinds) == 9 and set(kinds) == {"EQUITY", "FUND", "BOND", "RIGHTS"}
    assert kinds.count("EQUITY") + kinds.count("FUND") + kinds.count("BOND") + kinds.count("RIGHTS") == 9

    # The counterexample that keeps BOND off the name: a brokerage COMPANY whose name contains "Bonds" is not a bond.
    assert by_ticker["EASB.CA"]["instrument_kind"] == "EQUITY"
    assert MW.instrument_kind({"reuters": "EASB.CA",
                               "name": "Egyptian Arabian(Themar)Comp. For Securities&Bonds Brok. EAC"}) == "EQUITY"


def _equity_offenders(rows: list[dict]) -> list[tuple]:
    return [(r["reuters"], r["name"], r.get("typeName")) for r in rows
            if r["instrument_kind"] == "EQUITY"
            and ("bond" in str(r.get("typeName") or "").lower()
                 or any(w in str(r["name"]).lower() for w in ("etf", "fund certificate", "certificates of",
                                                              "investment fund", "subscription rights")))]


def test_no_row_the_source_describes_as_a_fund_or_a_bond_is_counted_as_an_equity(recovered_state):
    """The invariant behind the classification test, stated so it holds for any future universe: a row whose own name or type
    field says fund / ETF / certificate / bond must not be presented as an ordinary share."""
    o = MW.read_snapshot_pages(recovered_state, recovered_state / "captures" / COMPLETE_CAPTURE)
    assert _equity_offenders(o["rows"]) == []


def _check_kind_and_basis_agree(observations: list[dict]) -> int:
    checked = 0
    for obs in observations:
        for r in obs["rows"]:
            checked += 1
            assert (MW.instrument_kind(r) == "EQUITY") == (MW.instrument_kind_basis(r) == "DEFAULT_EQUITY"), \
                (obs["capture"], r.get("reuters"), r.get("name"), r.get("typeName"))
    return checked


def test_kind_and_basis_never_disagree_on_any_retained_observation(recovered_state):
    """The same invariant over every row of every retained snapshot capture, read through the public entry point (so both the
    successful-capture path and the recovery path are covered), so a future divergence between the two copies of the
    classification rules is caught on the whole retained state and not only on a handful of rows. One successful capture
    (read from its own ``rows.csv``) is added to the two failed ones."""
    ok = capture(recovered_state, "20261023T173004495398Z_001", [page([_universe_rows()[3]], 1)])
    sha = json.loads((ok / "provenance.json").read_text(encoding="utf-8"))["requests"][0]["raw_sha256"]
    write_rows_csv(ok, [csv_row(sha, isin=_isin(4), reuters="EGBKRSK01CV", name="Bokra Taskeek", typeName="Corporate Bonds"),
                        csv_row(sha, isin=_isin(1), reuters="AAAA.CA", name="Alpha")],
                   cols=ROWS_COLS + ["typeName"])
    (ok / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 2}), encoding="utf-8")
    observations = MW.whole_market_observations(recovered_state)
    assert [o["source"] for o in observations] == ["capture", "recovered_from_raw", "recovered_from_raw"]
    assert _check_kind_and_basis_agree(observations) == 2 + 6 + 9      # the retained state really was swept, not skipped


def _tree_state(root: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(root)): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


def _provenance_hashes(root: Path) -> dict[str, str]:
    return {d.name: hashlib.sha256((d / "provenance.json").read_bytes()).hexdigest()
            for d in (root / "captures").iterdir() if (d / "provenance.json").is_file()}


def test_reading_the_collector_state_does_not_modify_it(recovered_state):
    """The collector's state is evidence. Reading it must not write, touch or lock anything: every file keeps its size and
    modification time, plus content hashes of the capture records the read actually parses."""
    before, before_prov = _tree_state(recovered_state), _provenance_hashes(recovered_state)
    assert before and before_prov
    MW.whole_market_observations(recovered_state)
    assert _tree_state(recovered_state) == before and _provenance_hashes(recovered_state) == before_prov


def test_a_successful_capture_with_no_rows_csv_is_reported_partial_not_complete(tmp_path):
    """A capture whose provenance records no error but whose ``rows.csv`` is absent or unreadable yields NO rows. Reporting
    that as ``returned: 0, partial_universe: false`` would call an empty universe complete — and the builder would then keep
    the previous universe as if it were current. It must be reported as partial."""
    root = tmp_path / "data"
    cap = capture(root, "20261025T173005042033Z_905", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)])
    (cap / "rows.csv").unlink(missing_ok=True)
    o = MW.whole_market_observations(root)[0]
    assert o["collector_status"] == "SUCCEEDED" and o["rows"] == []
    assert o["coverage"]["returned"] == 0 and o["coverage"]["accepted"] == 0
    assert o["coverage"]["partial_universe"] is True


# --------------------------------------------------------------------------- unattended operation: a bad record is a gap, not a crash
def test_an_unreadable_provenance_record_is_reported_and_the_other_captures_are_still_read(tmp_path):
    """A capture whose ``provenance.json`` cannot be parsed used to be silently dropped by the snapshot filter and then raised
    by the next reader, killing the whole build (SENTINEL S-4/S-03b). It must be reported as an observation whose outcome is
    UNKNOWN: no rows, no advertised count, ``partial_universe`` true — and the readable captures must still come through."""
    root = tmp_path / "data"
    capture(root, "20261024T173004495398Z_001", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)],
            error="Invalid market-watch source identifier")
    bad = root / "captures" / "20261025T173005042033Z_999"
    bad.mkdir(parents=True)
    (bad / "provenance.json").write_text('{"kind": "snapshot", "requ', encoding="utf-8")

    problems: list[dict] = []
    obs = MW.whole_market_observations(root, problems=problems)

    assert [o["capture"] for o in obs] == ["20261024T173004495398Z_001", "20261025T173005042033Z_999"]
    assert obs[0]["collector_status"] == "FAILED" and [r["isin"] for r in obs[0]["rows"]] == [ISIN_A]
    broken = obs[1]
    assert broken["collector_status"] == "UNREADABLE" and broken["source"] == "unreadable_provenance"
    assert broken["rows"] == [] and broken["pages"] == [] and broken["verification"] == ["PROVENANCE_UNREADABLE"]
    assert broken["coverage"]["advertised"] is None and broken["coverage"]["partial_universe"] is True
    assert [(p["capture"], p["code"]) for p in problems] == [("20261025T173005042033Z_999", "PROVENANCE_UNREADABLE")]
    assert "provenance.json" in problems[0]["error"]


def test_a_parsed_provenance_is_used_once_instead_of_being_read_again(tmp_path, monkeypatch):
    """S-03b: the capture used to be chosen from one parse of its record and then judged from a second. A caller that has
    already parsed the record passes it in, so both decisions come from the same read."""
    root = tmp_path / "data"
    cap = capture(root, "20261025T173005042033Z_358", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)],
                  error="Invalid market-watch source identifier")
    prov = json.loads((cap / "provenance.json").read_text(encoding="utf-8"))

    monkeypatch.setattr(MW, "_read_provenance", lambda cap: pytest.fail("the record was parsed a second time"))
    o = MW.read_snapshot_pages(root, cap, provenance=prov)
    assert [r["isin"] for r in o["rows"]] == [ISIN_A] and o["collector_status"] == "FAILED"


def test_a_readable_non_snapshot_capture_is_not_a_whole_market_observation(tmp_path):
    """Non-snapshot captures (histories, refreshes) share the ``captures/`` folder. An unreadable record whose kind cannot be
    determined is still reported, but a READABLE history capture is not turned into a whole-market observation."""
    root = tmp_path / "data"
    capture(root, "20261025T120000000000Z_100", [page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha")], 1)],
            kind="daily")
    capture(root, "20261025T173005042033Z_358", [page([item(isin=ISIN_B, reuters="BBBB.CA", name="Beta")], 1)],
            error="Invalid market-watch source identifier")
    obs = MW.whole_market_observations(root)
    assert [(o["capture"], o["collector_status"]) for o in obs] == [("20261025T173005042033Z_358", "FAILED")]


@pytest.mark.parametrize("row", [
    {"reuters": "KORA_r1.CA", "name": "Anything At All"},
    {"reuters": "KORA.CA", "name": "Subscription Rights Of KORRA -1"},
    {"reuters": "EGX30ETF.CA", "name": "EGX 30 INDEX ETF"},
    {"reuters": "EGREF.CA", "name": "Egyptians Real Estate Fund Certificates"},
    {"reuters": "KASABF.CA", "name": "Certificates Of Odin Egyptian Equity Investment Fund-KASAB"},
    {"reuters": "EGBKRSK01CV", "name": "Bokra Taskeek The First Issuance April 2032 V.R", "typeName": "Corporate Bonds"},
    {"reuters": "EASB.CA", "name": "Egyptian Arabian(Themar)Comp. For Securities&Bonds Brok. EAC"},
    {"reuters": "COMI.CA", "name": "Commercial International Bank-Egypt (CIB)", "typeName": "Ordinary Shares"},
])
def test_the_recorded_basis_agrees_with_the_recorded_kind(row):
    """``instrument_type_basis`` exists so a default is never mistaken for an observation. It is computed by its own copy of
    the rules, so the two can drift: EQUITY must be exactly the DEFAULT_EQUITY case, and a non-equity kind must name the
    source field it came from."""
    kind, basis = MW.instrument_kind(row), MW.instrument_kind_basis(row)
    assert (kind == "EQUITY") == (basis == "DEFAULT_EQUITY"), (kind, basis)
    assert basis in ("SOURCE_NAME", "SOURCE_TYPE_FIELD", "DEFAULT_EQUITY")


def test_interrupted_snapshot_capture_without_provenance_is_reported_as_failed_attempt(tmp_path):
    """When ``collect.py snapshot`` crashes before writing ``provenance.json``, ``recover_interrupted()`` writes
    ``interruption.json`` instead. Ignoring it makes ``market.build`` report an older successful day as ``OK``."""
    root = tmp_path / "data"
    prior_payload = page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")], total=1)
    capture(root, "20261113T173006355472Z_711", [prior_payload], day_key="2026-11-13")
    intr_dir = root / "captures" / "20261114T173006392499Z_735"
    intr_dir.mkdir(parents=True)
    intr_doc = {
        "attempt_id": 735,
        "task_id": 4323,
        "capture": str(intr_dir),
        "started_at_utc": "2026-11-14T17:30:06.392499+00:00",
        "finished_at_utc": "2026-11-14T17:30:19.429357+00:00",
        "error": "Previous collector interrupted",
        "requests": [
            {
                "id": 847,
                "attempt_id": 735,
                "source": "egx",
                "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50&SortBy=name&SortDescending=false",
                "started_at_utc": "2026-11-14T17:30:06.397089+00:00",
                "utc_day": "2026-11-14",
                "cairo_day": "2026-11-14",
                "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                "raw_sha256": None,
            }
        ],
    }
    (intr_dir / "interruption.json").write_text(json.dumps(intr_doc), encoding="utf-8")

    obs = MW.whole_market_observations(root)
    assert len(obs) == 2
    latest = obs[-1]
    assert latest["capture"] == "20261114T173006392499Z_735"
    assert latest["day_key"] == "2026-11-14"
    assert latest["fetched_at_utc"] == "2026-11-14T17:30:06.397089+00:00"
    assert latest["collector_status"] == "FAILED"
    assert latest["source"] == "interrupted_capture"
    assert "Previous collector interrupted" in (latest["collector_error"] or "")
    assert "getaddrinfo failed" in (latest["collector_error"] or "")
    assert latest["rows"] == []
    assert latest["coverage"]["partial_universe"] is True


def test_interrupted_non_snapshot_capture_is_ignored(tmp_path):
    """An interrupted price-history or empty-request interruption must not masquerade as a whole-market snapshot."""
    root = tmp_path / "data"
    hist_intr = root / "captures" / "20261114T173100000000Z_736"
    hist_intr.mkdir(parents=True)
    (hist_intr / "interruption.json").write_text(
        json.dumps(
            {
                "attempt_id": 736,
                "task_id": 4324,
                "started_at_utc": "2026-11-14T17:31:00+00:00",
                "finished_at_utc": "2026-11-14T17:31:05+00:00",
                "error": "Previous collector interrupted",
                "requests": [
                    {
                        "source_url": "https://beta.egx.com.eg/api/bff/egx/price-volume-points?isin=EGS60121C018&date=30",
                        "cairo_day": "2026-11-14",
                        "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    empty_intr = root / "captures" / "20261114T173200000000Z_737"
    empty_intr.mkdir(parents=True)
    (empty_intr / "interruption.json").write_text(
        json.dumps(
            {
                "attempt_id": 737,
                "task_id": 4325,
                "started_at_utc": "2026-11-14T17:32:00+00:00",
                "error": "Previous collector interrupted",
                "requests": [],
            }
        ),
        encoding="utf-8",
    )
    assert MW.whole_market_observations(root) == []


def test_interrupted_snapshot_with_partial_raw_page_recovers_rows_as_interrupted_capture(tmp_path):
    """If Page 1 succeeded before Page 2 raised FetchFailure + Circular reference detected, Page 1 is still recovered
    with hash verification while preserving collector_status='FAILED' and source='interrupted_capture'."""
    root = tmp_path / "data"
    p1 = page([item(isin=ISIN_A, reuters="AAAA.CA", name="Alpha Ordinary Shares")], total=2)
    sha1 = put_raw(root, p1)
    intr_dir = root / "captures" / "20261114T173006392499Z_735"
    intr_dir.mkdir(parents=True)
    intr_doc = {
        "attempt_id": 735,
        "task_id": 4323,
        "started_at_utc": "2026-11-14T17:30:06+00:00",
        "finished_at_utc": "2026-11-14T17:30:19+00:00",
        "error": "Previous collector interrupted",
        "requests": [
            {
                "id": 847,
                "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=1&PageSize=50",
                "fetched_at_utc": "2026-11-14T17:30:06+00:00",
                "cairo_day": "2026-11-14",
                "http_status": 200,
                "raw_sha256": sha1,
            },
            {
                "id": 848,
                "source_url": "https://beta.egx.com.eg/api/bff/egx/market-watch?Page=2&PageSize=50",
                "started_at_utc": "2026-11-14T17:30:08+00:00",
                "cairo_day": "2026-11-14",
                "error": "URLError: <urlopen error [Errno 11001] getaddrinfo failed>",
                "raw_sha256": None,
            },
        ],
    }
    (intr_dir / "interruption.json").write_text(json.dumps(intr_doc), encoding="utf-8")

    (obs,) = MW.whole_market_observations(root)
    assert obs["source"] == "interrupted_capture"
    assert obs["collector_status"] == "FAILED"
    assert obs["verification"] == ["RAW_HASH_MATCH"]
    assert [r["isin"] for r in obs["rows"]] == [ISIN_A]
    assert obs["coverage"]["advertised"] == 2
    assert obs["coverage"]["accepted"] == 1
    assert obs["coverage"]["partial_universe"] is True


# --------------------------------------------------------------------------- live checks: the owner's real collector state
# Every check below is read only, marked ``live_data`` and run only with ``--live-data``. They assert the SAME rules as the
# default tests above against whatever LIVE_COLLECTOR_ROOT holds; none pins a count, a name or a capture id.
@pytest.fixture(scope="module")
def live_observations() -> list[dict]:
    return MW.whole_market_observations(LIVE_COLLECTOR_ROOT)


@pytest.mark.live_data
def test_live_recovered_captures_keep_their_coverage_invariants_and_never_round_a_shortfall_up(live_observations):
    recovered = [o for o in live_observations if o["source"] == "recovered_from_raw"]
    assert recovered, "no failed snapshot capture is retained, so there is nothing to recover"
    for o in recovered:
        _check_coverage_invariants(o)
        _check_complete_means_complete_and_a_shortfall_is_partial(o)
        if o["coverage"]["partial_universe"] is False:
            assert o["verification"] == ["RAW_HASH_MATCH"] and o["pages"], o["capture"]


@pytest.mark.live_data
def test_live_recovered_captures_keep_the_collectors_own_error(live_observations):
    recovered = [o for o in live_observations if o["source"] == "recovered_from_raw"]
    assert recovered
    for o in recovered:
        prov = json.loads((LIVE_COLLECTOR_ROOT / "captures" / o["capture"] / "provenance.json").read_text(encoding="utf-8"))
        assert prov["error"] and o["collector_error"] == prov["error"], o["capture"]
        assert o["collector_status"] == "FAILED"


@pytest.mark.live_data
def test_live_every_row_carries_one_of_the_four_kinds_and_a_rights_row_is_never_an_equity(live_observations):
    rows = [r for o in live_observations for r in o["rows"]]
    assert rows
    assert {r["instrument_kind"] for r in rows} <= {"EQUITY", "FUND", "BOND", "RIGHTS"}
    for r in rows:
        if "subscription rights" in str(r["name"]).lower() or MW.RIGHTS_TOKEN.search(str(r["reuters"])):
            assert r["instrument_kind"] == "RIGHTS", (r["reuters"], r["name"])
        elif "bond" in str(r.get("typeName") or "").lower():
            assert r["instrument_kind"] == "BOND", (r["reuters"], r["name"])


@pytest.mark.live_data
def test_live_no_row_the_source_describes_as_a_fund_or_a_bond_is_counted_as_an_equity(live_observations):
    assert _equity_offenders([r for o in live_observations for r in o["rows"]]) == []


@pytest.mark.live_data
def test_live_kind_and_basis_never_disagree_on_any_retained_observation(live_observations):
    assert _check_kind_and_basis_agree(live_observations) > 3000        # the retained state really was swept, not skipped


@pytest.mark.live_data
def test_live_state_reads_without_modifying_the_collector():
    """Compared by (path, size, mtime_ns) plus content hashes of the capture records the read parses. The scheduled collector
    may write while this runs; a difference is then a finding about concurrency, not a reason to edit the assertion."""
    before, before_prov = _tree_state(LIVE_COLLECTOR_ROOT), _provenance_hashes(LIVE_COLLECTOR_ROOT)
    MW.whole_market_observations(LIVE_COLLECTOR_ROOT)
    assert _tree_state(LIVE_COLLECTOR_ROOT) == before and _provenance_hashes(LIVE_COLLECTOR_ROOT) == before_prov


@pytest.mark.live_data
def test_live_the_named_historical_captures_keep_their_recorded_coverage_and_classification(live_observations):
    """The original real-state assertions, on the two named captures (fixed history, so they are not 'mutable'): 25 October
    advertised and returned all 224 rows; 24 October recovered 200 of 223; every row is one of four kinds; the named
    non-equities are classified from the source's own fields. A capture or ticker the data lacks skips with what was observed."""
    by_capture = {o["capture"]: o for o in live_observations}
    absent = []
    full = by_capture.get(COMPLETE_CAPTURE)
    if full is None:
        absent.append(f"capture {COMPLETE_CAPTURE}, observed {len(by_capture)} captures")
    else:
        assert len(full["rows"]) == 224
        cov = full["coverage"]
        assert (cov["advertised"], cov["returned"], cov["accepted"], cov["rejected"]) == (224, 224, 224, 0)
        assert cov["rejected_reasons"] == {} and cov["partial_universe"] is False
        assert full["verification"] == ["RAW_HASH_MATCH"] and len(full["pages"]) == 5
        kinds = [r["instrument_kind"] for r in full["rows"]]
        assert len(kinds) == 224 and set(kinds) == {"EQUITY", "FUND", "BOND", "RIGHTS"}
        assert [(r["isin"], r["reuters"]) for r in full["rows"] if r["instrument_kind"] == "RIGHTS"] == \
            [("EGS924O1C014", "KORA_r1.CA")]
        by_ticker = {r["reuters"]: r for r in full["rows"]}
        if "EGBKRSK01CV" in by_ticker:
            bond = by_ticker["EGBKRSK01CV"]
            assert "bond" in str(bond.get("typeName") or "").lower() and bond["instrument_kind"] == "BOND"
        else:
            absent.append("bond EGBKRSK01CV, observed absent")
        for ticker in ("EGX30ETF.CA", "EGREF.CA", "KASABF.CA"):
            if ticker in by_ticker:
                assert by_ticker[ticker]["instrument_kind"] == "FUND", ticker
            else:
                absent.append(f"fund {ticker}, observed absent")
    short = by_capture.get(SHORT_CAPTURE)
    if short is None:
        absent.append(f"capture {SHORT_CAPTURE}, observed {len(by_capture)} captures")
    else:
        assert len(short["rows"]) == 200
        assert short["coverage"]["advertised"] == 223 and short["coverage"]["returned"] == 200
        assert short["coverage"]["accepted"] == 200 and short["coverage"]["rejected"] == 0
        assert short["coverage"]["partial_universe"] is True
    for o in (full, short):
        if o is not None:
            assert "identifier" in str(o["collector_error"]).lower()
            assert o["collector_status"] == "FAILED" and o["source"] == "recovered_from_raw"
    if absent:
        pytest.skip("live premise absent: " + "; ".join(absent))
