import hashlib
import json
from pathlib import Path

import pytest

from egxlab.staging.eodhd_gap_review import compare_case, main


ISIN = "EGS3G0Z1C014"
DAYS = {f"2026-11-{day:02d}": state for day, state in
        [(1, "open"), (2, "open"), (3, "open"), (4, "open"), (5, "open"), (6, "closed"),
         (7, "closed"), (8, "open"), (9, "open"), (10, "open"), (11, "unknown"), (12, "open")]}


def evidence(path, payload):
    body = json.dumps(payload).encode()
    path.write_bytes(body)
    return {"path": path.name, "sha256": hashlib.sha256(body).hexdigest()}


def bar(day, **updates):
    return {"date": f"2026-11-{day:02d}", "open": 10, "close": 11.02,
            "high": 12, "low": 9, "adjusted_close": 8.5, "volume": 100, **updates}


def make_case(tmp_path: Path, bars, reference=None):
    case = {
        "isin": ISIN, "symbol": "SWDY.EGX", "identity_evidence": "fixture ISIN and symbol",
        "session_evidence": "fixture open and closed dates", "period": "d", "origin": "FIXTURE",
        "captured_at": "2026-11-13T12:00:00+02:00", "sessions": DAYS,
        "eodhd": evidence(tmp_path / "sample.json", bars),
    }
    if reference is not None:
        case["official"] = evidence(tmp_path / "official.json", {
            "schema": "aqr.market.history/1", "isin": ISIN, "source": "EGX_PUBLIC_BETA", "points": reference,
        })
    path = tmp_path / "case.json"
    path.write_text(json.dumps(case), encoding="utf-8")
    return path


def test_exact_prices_stay_separate_with_source_and_cadence(tmp_path, monkeypatch, capsys):
    path = make_case(tmp_path, [bar(day) for day in (1, 2, 3, 6, 11)], [{
        "session": "2026-11-01", "close": 11.01, "price_basis": "UNKNOWN", "capture": "fixture",
    }])
    monkeypatch.setattr("sys.argv", ["review", str(path)])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["cadence"] == "DAILY_SPACING_OBSERVED"
    assert result["admission"] == "RESEARCH_ONLY"
    assert result["input_sha256"]["eodhd"]
    rows = {row["date"]: row for row in result["rows"]}
    assert rows["2026-11-01"]["official"]["close"] == "11.01"
    assert rows["2026-11-01"]["eodhd"]["close"] == "11.02"
    assert rows["2026-11-01"]["flags"] == ["OFFICIAL_BASIS_NOT_CONFIRMED_RAW", "NUMERIC_CLOSES_DIFFER"]
    assert rows["2026-11-02"]["flags"] == ["EODHD_ONLY"]
    assert "EODHD_ON_DECLARED_CLOSURE" in rows["2026-11-06"]["flags"]
    assert "EODHD_ON_UNCLASSIFIED_DATE" in rows["2026-11-11"]["flags"]
    assert rows["2026-11-04"]["eodhd"] is None
    assert result["basis"]["eodhd_volume"] == "SPLIT_ADJUSTED_AS_DOCUMENTED"


def test_sparse_series_and_reference_absence_are_disclosed(tmp_path):
    case = make_case(tmp_path, [bar(day) for day in (1, 4, 9)])
    result = compare_case(case)
    assert result["cadence"] == "SPARSE_OR_COARSER"
    assert result["open_session_intervals_in_declared_calendar"] == [3, 3]
    assert result["input_sha256"]["official_egx"] is None


@pytest.mark.parametrize("bars,message", [
    ([bar(2), bar(2)], "Duplicate EODHD date"),
    ([bar(2, open=True)], "finite JSON numbers"),
    ([bar(2, high=8)], "Invalid OHLC range"),
    ([bar(2, volume=1.5)], "Volume must be an integer"),
    ([bar(13)], "outside the declared comparison window"),
    ({"error": "access denied"}, "did not return a daily bar array"),
])
def test_refuses_malformed_or_out_of_window_data(tmp_path, bars, message):
    case = make_case(tmp_path, bars)
    with pytest.raises(ValueError, match=message):
        compare_case(case)


def test_refuses_tampered_input(tmp_path):
    case = make_case(tmp_path, [bar(2)])
    (tmp_path / "sample.json").write_text("[]")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        compare_case(case)


def test_mixed_cadence_and_unknown_intervals_are_distinguished(tmp_path):
    case = make_case(tmp_path, [bar(day) for day in (1, 2, 8)])
    assert compare_case(case)["cadence"] == "IRREGULAR_OR_MIXED_SPACING"
    case = make_case(tmp_path, [bar(day) for day in (2, 3, 12)])
    report = compare_case(case)
    assert report["cadence"] == "INCOMPLETE_CALENDAR_EVIDENCE"
    assert report["unclassified_intervals"] == 1


def test_cairo_date_and_exact_decimal_precision(tmp_path):
    case = make_case(tmp_path, [bar(1)], [{
        "session": "2026-11-01", "close": 11.02, "price_basis": "RAW", "capture": "fixture",
    }])
    sample = tmp_path / "sample.json"
    raw = sample.read_bytes().replace(b"11.02", b"11.0200000000000001")
    sample.write_bytes(raw)
    metadata = json.loads(case.read_bytes())
    metadata["eodhd"]["sha256"] = hashlib.sha256(raw).hexdigest()
    # 23:30 UTC on Nov 11 is already Nov 12 in Cairo.
    metadata["captured_at"] = "2026-11-11T23:30:00+00:00"
    case.write_text(json.dumps(metadata), encoding="utf-8")
    assert compare_case(case)["rows"][0]["flags"] == ["CLOSES_DIFFER"]
    metadata["captured_at"] = "2026-11-11T18:30:00+00:00"
    case.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="ends after the provider capture date"):
        compare_case(case)
