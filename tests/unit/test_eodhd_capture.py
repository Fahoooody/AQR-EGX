import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError

from egxlab.staging import eodhd_capture as eodhd


def test_no_key_is_a_visible_no_request_state(tmp_path):
    status = eodhd.report(tmp_path, tmp_path / "absent.csv", tmp_path, None, datetime.now(timezone.utc))
    assert status["state"] == "KEY_REQUIRED"
    assert status["requests"] == 0


def test_current_provider_quota_includes_catalogue_and_research_capture(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    utc_day = now.date()
    market = tmp_path / "market.json"
    market.write_text(json.dumps({
        "securities": [{
            "isin": "EGS3G0Z1C014", "provider_tickers": {"egx": "SWDY.CA"},
            "currency": "EGP", "instrument_type": "EQUITY", "history": {"available": False},
        }],
    }), encoding="utf-8")
    monkeypatch.setattr(eodhd, "latest_snapshot", lambda _path: market)
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("kind,date,until,verification,primary_source\n"
                        f"coverage,{utc_day.year - 1}-01-01,{utc_day.year - 1}-12-31,UNVERIFIED,\n"
                        f"coverage,{utc_day.year}-01-01,{utc_day.year}-12-31,UNVERIFIED,\n", encoding="utf-8")
    usage = iter(eodhd.Usage(used, 20, 500) for used in (18, 19, 20, 20))
    monkeypatch.setattr(eodhd, "read_usage", lambda *_: next(usage))
    mapping = [{"Code": "SWDY", "Isin": "EGS3G0Z1C014", "Exchange": "EGX",
                "Currency": "EGP", "Type": "Common Stock"}]
    monkeypatch.setattr(eodhd, "_request", lambda *_: ("DATA", json.dumps(mapping).encode()))

    def fake_fetch(symbol, first, last, token):
        assert (symbol, first, last, token) == (
            "SWDY.EGX", utc_day - timedelta(days=365), utc_day - timedelta(days=1), "freetestkey",
        )
        return "DATA", json.dumps([{"date": last.isoformat(), "open": 10, "high": 12,
                                   "low": 9, "close": 11, "volume": 5}]).encode()

    monkeypatch.setattr(eodhd, "fetch", fake_fetch)
    state = tmp_path / "private"
    status = eodhd.report(tmp_path, calendar, state, "freetestkey", now)
    assert status["requests"] == 2
    assert status["usage_before"] == 18 and status["usage_after"] == 20
    assert status["extra_balance_unchanged"]
    report = json.loads(Path(status["symbols"][0]["comparison"]).read_text())
    assert report["symbol"] == "SWDY.EGX"
    assert report["rows"][-1]["flags"] == ["EODHD_ON_UNCLASSIFIED_DATE", "EODHD_ONLY"]
    repeated = eodhd.report(tmp_path, calendar, state, "freetestkey", now)
    assert repeated["state"] == "FREE_QUOTA_USED"
    assert repeated["requests"] == 0


def test_unreconciled_usage_halts_even_after_restart(tmp_path, monkeypatch):
    date_utc = datetime.now(timezone.utc).date()
    usage = eodhd.Usage(19, 20, 500)
    monkeypatch.setattr(eodhd, "read_usage", lambda *_: usage)
    journal = tmp_path / "journal.sqlite"
    quota = eodhd.DailyQuota("testtoken", date_utc, usage, journal)
    assert quota.request(lambda: ("CONNECTION_ERROR", None)) == ("QUOTA_UNRECONCILED", None)
    quota = eodhd.DailyQuota("testtoken", date_utc, usage, journal)
    assert quota.remaining == 0
    assert quota.request(lambda: (_ for _ in ()).throw(AssertionError("Unexpected call"))) == (
        "QUOTA_OR_DAY_BOUNDARY", None,
    )


def test_counter_rolls_at_midnight_utc_without_using_extra(monkeypatch):
    day = datetime.now(timezone.utc).date()
    old = {"apiRequests": "20", "apiRequestsDate": (day - timedelta(days=1)).isoformat(),
           "dailyRateLimit": "20", "extraLimit": 500}
    monkeypatch.setattr(eodhd, "_request", lambda *_: ("DATA", json.dumps(old).encode()))
    assert eodhd.read_usage("testtoken", day).remaining == 20
    assert eodhd.read_usage("testtoken", day - timedelta(days=1)).remaining == 0


def test_rejected_request_cannot_echo_secret(monkeypatch):
    class Rejecting:
        def open(self, request, timeout):
            assert timeout == 8
            raise HTTPError(request.full_url, 403, "refused", {}, None)

    monkeypatch.setattr(eodhd, "build_opener", lambda *_: Rejecting())
    today = datetime.now(timezone.utc).date()
    assert eodhd.fetch("SWDY.EGX", today, today, "freetestkey") == ("HTTP_403", None)
