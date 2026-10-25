"""What the capture reader refuses, and why — the boundary between "a page parsed" and "the page is evidence".

A capture is a folder of exported pages plus the records parsed from them. The reader must not treat it as a trusted
pointer: a ``raw_file`` outside the folder, a file that no longer hashes to the declared sha256, an oversized file, or a
record tree with the wrong nested shape are all things that make a page unusable — never things that quietly become facts
on a security card or that abort the build.

Each test here fails a specific claim the reader used to make:
* ``PARSED`` alone was enough to contribute records (no hash, no shape check);
* ``raw_file`` was joined to the capture folder without containment and read whole;
* a shape error surfaced as a ``TypeError`` at some later iteration, taking the whole build with it.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from egxlab.market import mubasher as MB
from egxlab.market.build import build

DAY = "2026-10-25"
ISIN = "EGS60121C018"
GOOD_ROW = {"isin": ISIN, "reuters": "COMI.CA", "name": "Commercial International Bank", "currShort": "L.E",
            "lastTradeDate": f"{DAY}T00:00:00", "writeTime": "202610251529", "lastPrice": "122.03",
            "closePrice": "122.03", "openPrice": "122.03", "prevClose": "122.03", "high": "122.03", "low": "122.03",
            "volume": "1846236", "value": "227167339.33", "trades": "42"}
SNAPSHOT_COLS = ["isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice",
                 "openPrice", "prevClose", "high", "low", "volume", "value", "trades", "raw_sha256", "fetched_at_utc",
                 "source_url", "instrument_kind", "raw_verified"]


# --------------------------------------------------------------------------- fixtures
def _capture(folder: Path, pages: list[dict]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / "mubasher_capture.json"
    p.write_text(json.dumps({"schema": MB.SCHEMA, "captured_at_utc": "2026-10-25T18:45:00+00:00", "adapter": "test/1",
                             "source": {"name": "Mubasher"}, "pages": pages}), encoding="utf-8")
    return p


def _raw(folder: Path, body: bytes = b"<html>a saved page</html>") -> tuple[str, str]:
    sha = hashlib.sha256(body).hexdigest()
    rel = f"raw/{sha[:2]}/{sha}.html"
    p = folder / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    return sha, rel


def _quote_page(folder: Path, **over) -> dict:
    sha, rel = _raw(folder)
    page = {"kind": MB.QUOTE, "issuer": "COMI", "url": "https://example.test/COMI", "fetched_at_utc": DAY + "T18:00:00Z",
            "raw_sha256": sha, "raw_file": rel, "http_status": 200, "parse_state": MB.PARSED,
            "quote": {"last": 122.03, "turnover": 227167339.33, "volume": 1846236}}
    page.update(over)
    return page


def _statements_page(folder: Path, **over) -> dict:
    sha, rel = _raw(folder, b"<html>statements</html>")
    page = {"kind": MB.STATEMENTS, "issuer": "COMI", "url": "https://example.test/COMI/financial-statements",
            "fetched_at_utc": DAY + "T18:00:00Z", "raw_sha256": sha, "raw_file": rel, "http_status": 200,
            "parse_state": MB.PARSED,
            "statements": {"currency": None, "periods": [
                {"label": "Fourth Quarter", "attachments": {},
                 "sections": [{"label": "Income Statement",
                               "records": [{"label": "Net Income or Loss", "values": {"2024": 40.0}}]}]}]}}
    page.update(over)
    return page


def _collector(root: Path) -> Path:
    """A minimal collector state with one successful whole-market capture, so a build has a card to attach Mubasher to."""
    cap = root / "captures" / "20261025T173005042033Z_700"
    cap.mkdir(parents=True)
    body = json.dumps({"totalCount": 1, "data": {"data": [GOOD_ROW]}}).encode()
    sha = hashlib.sha256(body).hexdigest()
    raw = root / "raw" / sha[:2] / f"{sha}.bin"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(body)
    (cap / "provenance.json").write_text(json.dumps(
        {"source": "egx", "kind": "snapshot", "day_key": DAY, "fetched_at_utc": "2026-10-25T17:30:05+00:00",
         "origin": "network", "requests": [{"call_id": 1, "url": "https://example.test/mw", "http_status": 200,
                                            "raw_sha256": sha}]}), encoding="utf-8")
    import csv
    with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SNAPSHOT_COLS, extrasaction="ignore")
        w.writeheader()
        w.writerow({**GOOD_ROW, "raw_sha256": sha, "fetched_at_utc": "2026-10-25T17:30:05+00:00",
                    "source_url": "https://example.test/mw", "instrument_kind": "EQUITY", "raw_verified": "True"})
    (cap / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": 1}), encoding="utf-8")
    return root


def _states(capture: MB.Capture) -> dict[str, str]:
    return {p.kind + ":" + str(p.issuer): p.effective_state for p in capture.pages}


# --------------------------------------------------------------------------- raw bytes are the evidence
def test_a_parsed_page_whose_raw_file_is_missing_is_not_usable(tmp_path):
    """The page says PARSED; the bytes it was parsed from are gone. Then the records cannot be re-checked, and a capture is
    only evidence when its parse can be re-checked."""
    folder = tmp_path / "capture"
    page = _quote_page(folder)
    (folder / page["raw_file"]).unlink()
    cap = MB.load_export(_capture(folder, [page]))
    assert cap.pages[0].raw_verification == MB.RAW_MISSING
    assert cap.pages[0].usable is False and cap.pages[0].effective_state == "RAW_UNVERIFIED"
    assert list(cap.quote_rows()) == []
    assert cap.gaps()[0]["reason"] == "the retained raw bytes are missing, so the parse cannot be re-checked"


def test_a_changed_raw_file_is_a_mismatch_not_a_warning(tmp_path):
    folder = tmp_path / "capture"
    page = _quote_page(folder)
    (folder / page["raw_file"]).write_bytes(b"<html>different bytes</html>")
    cap = MB.load_export(_capture(folder, [page]))
    assert cap.pages[0].raw_verification == MB.RAW_HASH_MISMATCH
    assert cap.pages[0].usable is False
    assert cap.gaps()[0]["parse_state"] == "RAW_UNVERIFIED"


def test_a_page_that_declares_no_hash_is_not_verified_evidence(tmp_path):
    folder = tmp_path / "capture"
    page = _quote_page(folder)
    page.pop("raw_sha256")
    page.pop("raw_file")
    cap = MB.load_export(_capture(folder, [page]))
    assert cap.pages[0].raw_verification == MB.NO_RAW_DECLARED and cap.pages[0].usable is False


@pytest.mark.parametrize("raw_file", [
    "C:/Windows/win.ini",
    "C:\\Windows\\win.ini",
    "/etc/passwd",
    "\\\\server\\share\\page.html",
    "../outside.html",
    "raw/../../outside.html",
    "C:relative.html",
])
def test_raw_file_outside_the_capture_folder_is_rejected_before_it_is_opened(tmp_path, raw_file):
    """An absolute, drive-relative, UNC or ``..`` path would let the capture nominate any file on the machine and then
    "verify" it against a hash the same capture declares. The path is refused; nothing outside the folder is read."""
    folder = tmp_path / "capture"
    sha = hashlib.sha256(b"outside bytes the capture does not own").hexdigest()
    (tmp_path / "outside.html").write_bytes(b"outside bytes the capture does not own")
    cap = MB.load_export(_capture(folder, [_quote_page(folder, raw_file=raw_file, raw_sha256=sha)]))
    assert cap.pages[0].raw_verification == MB.RAW_PATH_REJECTED
    assert cap.pages[0].usable is False
    assert "outside the capture folder" in cap.gaps()[0]["reason"]


def test_an_oversized_raw_file_is_refused_without_being_read_whole(tmp_path, monkeypatch):
    folder = tmp_path / "capture"
    page = _quote_page(folder)
    (folder / page["raw_file"]).write_bytes(b"\0" * 4096)
    page["raw_sha256"] = hashlib.sha256(b"\0" * 4096).hexdigest()
    monkeypatch.setattr(MB, "MAX_RAW_BYTES", 1024)
    cap = MB.load_export(_capture(folder, [page]))
    assert cap.pages[0].raw_verification == MB.RAW_TOO_LARGE and cap.pages[0].usable is False
    assert "not hashed" in cap.gaps()[0]["reason"]


# --------------------------------------------------------------------------- nested shapes
def test_a_statements_page_whose_sections_are_an_object_is_a_gap_not_a_crash(tmp_path):
    """The exact shape that used to raise ``AttributeError`` inside the build: ``periods[i].sections`` is a mapping, not a
    list. It is reported, and the other pages of the capture still contribute."""
    folder = tmp_path / "capture"
    bad = _statements_page(folder, statements={"currency": None, "periods": [
        {"label": "First Quarter", "sections": {"a": 1}}]})
    cap = MB.load_export(_capture(folder, [_quote_page(folder), bad]))
    assert cap.pages[1].effective_state == "INVALID_SHAPE"
    assert "periods[0].sections is not a list" in cap.pages[1].gap_reason()
    assert list(cap.quote_rows()) and list(cap.statements()) == []
    doc = build(_collector(tmp_path / "collector"), mubasher_export=cap.path)
    mub = next(c for c in doc["collection"] if c["component"] == "mubasher")
    assert mub["state"] == "PARTIAL" and mub["coverage"]["returned"] == 1
    assert any(e["code"] == "INVALID_SHAPE" and "sections" in e["text"] for e in mub["errors"])


def test_a_page_element_that_is_not_an_object_is_reported_and_the_build_finishes(tmp_path):
    """A retained page with a non-object element used to abort the whole build. It is now one reported gap."""
    folder = tmp_path / "capture"
    p = _capture(folder, [_quote_page(folder), "not a page"])       # type: ignore[list-item]
    cap = MB.load_export(p)
    assert cap.pages[1].effective_state == "UNKNOWN_KIND"
    assert "not an object" in cap.pages[1].gap_reason()
    doc = build(_collector(tmp_path / "collector"), mubasher_export=p)
    mub = next(c for c in doc["collection"] if c["component"] == "mubasher")
    assert mub["state"] == "PARTIAL" and mub["coverage"]["returned"] == 1


def test_a_non_numeric_quote_field_is_not_admitted(tmp_path):
    folder = tmp_path / "capture"
    cap = MB.load_export(_capture(folder, [_quote_page(folder, quote={"last": "122.03", "turnover": None})]))
    assert cap.pages[0].effective_state == "INVALID_SHAPE"
    assert "quote.last is not a number" in cap.pages[0].gap_reason()
    assert list(cap.quote_rows()) == []


def test_a_non_numeric_statement_value_is_not_admitted(tmp_path):
    folder = tmp_path / "capture"
    bad = _statements_page(folder, statements={"currency": None, "periods": [
        {"label": "Annual", "sections": [{"label": "Income Statement",
                                          "records": [{"label": "Net Income or Loss", "values": {"2024": "40"}}]}]}]})
    cap = MB.load_export(_capture(folder, [bad]))
    assert cap.pages[0].effective_state == "INVALID_SHAPE"
    assert "is not a number" in cap.pages[0].gap_reason()


def test_a_non_text_issuer_is_a_gap_rather_than_an_attribute_error(tmp_path):
    folder = tmp_path / "capture"
    cap = MB.load_export(_capture(folder, [_quote_page(folder, issuer=123)]))
    assert cap.pages[0].issuer is None and cap.pages[0].effective_state == "INVALID_SHAPE"
    assert "issuer is not text" in cap.pages[0].gap_reason()
    doc = build(_collector(tmp_path / "collector"), mubasher_export=cap.path)     # no AttributeError
    assert doc["securities"]


@pytest.mark.parametrize("over,state,fragment", [
    ({"parse_state": "BRAND_NEW_STATE"}, "UNKNOWN_STATE", "unknown parse_state"),
    ({"kind": "spreadsheet"}, "UNKNOWN_KIND", "unknown kind"),
])
def test_a_new_producer_vocabulary_is_one_gap_not_a_dead_component(tmp_path, over, state, fragment):
    """A producer that adds a state or kind must not turn every Mubasher card into an unexplained UNAVAILABLE: the page is
    a named gap, the pages the reader knows still contribute, and the reason says which vocabulary is unknown."""
    folder = tmp_path / "capture"
    cap = MB.load_export(_capture(folder, [_quote_page(folder), _quote_page(folder, **over)]))
    assert cap.pages[1].effective_state == state
    assert fragment in cap.pages[1].gap_reason()
    assert len(list(cap.quote_rows())) == 1


# --------------------------------------------------------------------------- document-level failures stay errors
@pytest.mark.parametrize("write", [
    lambda p: p.write_text('{"schema": "aqr.mubasher.capture/1", "pages": [', encoding="utf-8"),
    lambda p: p.write_text(json.dumps({"schema": "other/1", "pages": []}), encoding="utf-8"),
    lambda p: p.write_text(json.dumps({"schema": "aqr.mubasher.capture/1", "pages": {}}), encoding="utf-8"),
])
def test_a_document_that_cannot_be_interpreted_raises_an_actionable_error(tmp_path, write):
    p = tmp_path / "capture.json"
    (tmp_path / "capture").mkdir()
    write(p)
    with pytest.raises(MB.MubasherExportError) as e:
        MB.load_export(p)
    assert str(e.value)


def test_a_missing_capture_file_is_an_actionable_error(tmp_path):
    with pytest.raises(MB.MubasherExportError) as e:
        MB.load_export(tmp_path / "nope.json")
    assert "cannot be read" in str(e.value)


# --------------------------------------------------------------------------- end to end
def test_a_verified_capture_is_usable_and_a_broken_one_leaves_the_component_truthful(tmp_path):
    folder = tmp_path / "capture"
    good = MB.load_export(_capture(folder, [_quote_page(folder), _statements_page(folder)]))
    assert sorted(_states(good).values()) == [MB.PARSED, MB.PARSED]
    assert len(good.gaps()) == 0

    doc = build(_collector(tmp_path / "collector"), mubasher_export=good.path)
    mub = next(c for c in doc["collection"] if c["component"] == "mubasher")
    assert mub["state"] == "OK" and mub["coverage"]["returned"] == 2
    card = doc["securities"][0]
    assert card["financials"] and card["sources"]
    assert {s["verification"] for s in card["sources"]} == {MB.RAW_HASH_MATCH}
