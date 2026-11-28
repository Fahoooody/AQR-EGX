import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError

from egxlab.staging import eodhd_capture as eodhd


def test_no_key_is_a_visible_no_request_state(tmp_path):
    status = eodhd.report(tmp_path, tmp_path / "absent.csv", tmp_path, None, datetime.now(timezone.utc))
    assert status["state"] == "KEY_REQUIRED"
    assert status["requests"] == 0


def test_real_order_target_and_retained_comparison_are_connected(tmp_path, monkeypatch):
    market = tmp_path / "market.json"
    market.write_text(json.dumps({
        "securities": [{
            "isin": "EGS3G0Z1C014", "provider_tickers": {"egx": "SWDY.CA"},
            "currency": "EGP", "history": {"available": False},
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(eodhd, "latest_snapshot", lambda _path: market)
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("kind,date,until,verification,primary_source\n"
                        "coverage,2026-01-01,2026-12-31,UNVERIFIED,\n", encoding="utf-8")

    def fake_fetch(symbol, first, last, token):
        assert (symbol, first.isoformat(), last.isoformat(), token) == (
            "SWDY.EGX", "2026-10-27", "2026-11-27", "freetestkey",
        )
        return "DATA", b'[{"date":"2026-11-26","open":10,"high":12,"low":9,"close":11,"volume":5}]'

    monkeypatch.setattr(eodhd, "fetch", fake_fetch)
    now = datetime(2026, 11, 28, 18, tzinfo=timezone.utc)
    state = tmp_path / "private"
    status = eodhd.report(tmp_path, calendar, state, "freetestkey", now)
    assert status["requests"] == 1
    report = json.loads(Path(status["symbols"][0]["comparison"]).read_text())
    assert report["symbol"] == "SWDY.EGX"
    assert report["rows"][-2]["flags"] == ["EODHD_ON_UNCLASSIFIED_DATE", "EODHD_ONLY"]
    repeated = eodhd.report(tmp_path, calendar, state, "freetestkey", now)
    assert repeated["state"] == "ALREADY_RUN_TODAY"
    assert repeated["requests"] == 0


def test_rejected_request_cannot_echo_secret(monkeypatch):
    class Rejecting:
        def open(self, request, timeout):
            assert timeout == 8
            raise HTTPError(request.full_url, 403, "refused", {}, None)

    monkeypatch.setattr(eodhd, "build_opener", lambda *_: Rejecting())
    today = datetime.now(timezone.utc).date()
    assert eodhd.fetch("SWDY.EGX", today, today, "freetestkey") == ("HTTP_403", None)
