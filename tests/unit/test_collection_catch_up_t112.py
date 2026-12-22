"""T-112: collection catch-up, read only, from synthetic collector folders and a synthetic calendar.

Cairo is UTC+2 in November, so the 14:30 close plus the 60 minute publish lag is 13:30Z. ``NOW`` is Thursday 2026-11-26
10:00 Cairo: Fri 20 and Sat 21 Nov are the weekend, Sun 22 to Wed 25 are the sessions before today.
"""
from __future__ import annotations

import json
import warnings
from datetime import date, datetime, timezone
from pathlib import Path

from egxlab.api import contracts as A
from egxlab.api.catch_up import collection_catch_up
from egxlab.config import load_settings
from egxlab.staging.core import EgxCalendar

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

NOW = datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc)
ISINS = ["EGS000000001", "EGS000000002", "EGS000000003"]


def _calendar(tmp_path: Path, until: str = "2026-12-31", holidays: tuple[str, ...] = ()) -> EgxCalendar:
    rows = ["kind,date,until,verification,source,note,primary_source",
            f"coverage,2026-01-01,{until},UNVERIFIED,test,synthetic,"]
    rows += [f"holiday,{h},,UNVERIFIED,test,synthetic," for h in holidays]
    p = tmp_path / "cal.csv"
    p.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return EgxCalendar.load(p)


def _cap(root: Path, name: str, kind: str, day: str, fetched: str, *, isin: str | None = None, error: str | None = None,
         source: str = "egx", universe: int = 3) -> None:
    d = root / "captures" / name
    d.mkdir(parents=True)
    prov = {"source": source, "kind": kind, "day_key": day, "fetched_at_utc": fetched}
    if isin:
        prov["isin"] = isin
    if error:
        prov["error"] = error
    (d / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    if kind == "snapshot" and not error:
        (d / "quality.json").write_text(json.dumps({"row_count": universe}), encoding="utf-8")


def _snaps(root: Path, days: list[int]) -> None:
    for n in days:
        _cap(root, f"snap-{n}", "snapshot", f"2026-11-{n}", f"2026-11-{n}T17:30:00+00:00")


def _hist(root: Path, tag: str, isins: list[str], fetched: str, day: str, kind: str = "daily") -> None:
    for i, isin in enumerate(isins):
        _cap(root, f"{tag}-{i}", kind, day, fetched, isin=isin)


def _dates(out: dict, key: str = "missed_sessions") -> list[str]:
    return [(m["session_date"] if isinstance(m, dict) else m).isoformat() for m in out[key]]


def test_one_missed_day_is_pending_and_today_is_not_missed(tmp_path):
    _snaps(tmp_path, [22, 23, 24])
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["state"] == "PENDING" and _dates(out) == ["2026-11-25"]
    m = out["missed_sessions"][0]
    assert m["closing_snapshot"] == "NOT_RECOVERABLE" and m["history_securities"] == 0 and m["history_state"] == "PENDING"
    assert out["today_session"] is True and out["today_collected"] is False
    assert out["last_success"]["session_date"] == date(2026, 11, 24) and out["last_success"]["capture"] == "snap-24"
    assert out["calendar_verification"] == "UNVERIFIED"


def test_multi_day_shutdown_lists_every_session_but_not_the_weekend(tmp_path):
    _snaps(tmp_path, [19])
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert _dates(out) == ["2026-11-22", "2026-11-23", "2026-11-24", "2026-11-25"]
    assert not any(m["attempted"] for m in out["missed_sessions"])       # PC off: no capture at all


def test_a_failed_attempt_is_told_apart_from_no_attempt(tmp_path):
    _snaps(tmp_path, [19, 22])
    _cap(tmp_path, "snap-23-failed", "snapshot", "2026-11-23", "2026-11-23T17:30:00+00:00", error="HTTP 503")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert [(m["session_date"].isoformat(), m["attempted"]) for m in out["missed_sessions"]] == [
        ("2026-11-23", True), ("2026-11-24", False), ("2026-11-25", False)]


def test_partial_catch_up_is_still_pending(tmp_path):
    _snaps(tmp_path, [19])
    _hist(tmp_path, "h", ISINS[:2], "2026-11-25T14:00:00+00:00", "2026-11-25")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["state"] == "PENDING"
    by = {m["session_date"].isoformat(): m for m in out["missed_sessions"]}
    assert by["2026-11-25"]["history_securities"] == 2 and by["2026-11-25"]["universe"] == 3
    assert by["2026-11-25"]["history_state"] == "PARTIAL"
    assert by["2026-11-22"]["history_state"] == "PARTIAL"      # fetched after 22 Nov's close too, within its 30 days
    print(json.dumps(json.loads(A.CollectionCatchUp.model_validate(out).model_dump_json()), indent=1))


def test_history_requests_with_matching_counts_do_not_attest_price_coverage(tmp_path):
    _snaps(tmp_path, [19])
    other_isins = ["EGS000000004", "EGS000000005", "EGS000000006"]
    _hist(tmp_path, "h", other_isins, "2026-11-25T14:00:00+00:00", "2026-11-25", kind="refresh")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["state"] == "PENDING"
    assert {m["history_state"] for m in out["missed_sessions"]} == {"PARTIAL"}
    assert {m["closing_snapshot"] for m in out["missed_sessions"]} == {"NOT_RECOVERABLE"}


def test_history_fetched_before_the_close_or_failed_or_not_egx_does_not_count(tmp_path):
    _snaps(tmp_path, [22, 23, 24])                                    # only 25 Nov is missed
    _hist(tmp_path, "early", [ISINS[0]], "2026-11-25T13:00:00+00:00", "2026-11-25")      # before 13:30Z
    _cap(tmp_path, "bad", "daily", "2026-11-26", "2026-11-26T07:00:00+00:00", isin=ISINS[1], error="boom")
    _cap(tmp_path, "other", "daily", "2026-11-26", "2026-11-26T07:00:00+00:00", isin=ISINS[2], source="mubasher")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["missed_sessions"][0]["history_securities"] == 0 and out["state"] == "PENDING"


def test_today_not_yet_collected_is_up_to_date(tmp_path):
    _snaps(tmp_path, [22, 23, 24, 25])
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["state"] == "UP_TO_DATE" and out["missed_sessions"] == []
    assert out["today_session"] is True and out["today_collected"] is False


def test_weekend_and_holiday_are_not_missed(tmp_path):
    _snaps(tmp_path, [22, 24, 25])                                    # 23 Nov is a holiday; 20/21 the weekend
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path, holidays=("2026-11-23",)))
    assert out["state"] == "UP_TO_DATE"


def test_dates_beyond_the_calendar_are_reported_not_counted(tmp_path):
    _snaps(tmp_path, [19, 22])
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path, until="2026-11-23"))
    assert _dates(out) == ["2026-11-23"]
    assert _dates(out, "beyond_calendar_dates") == ["2026-11-24", "2026-11-25"]
    assert out["calendar_covers_through"] == date(2026, 11, 23)


def test_unavailable_without_a_collector_or_captures(tmp_path):
    cal = _calendar(tmp_path)
    for root in (None, tmp_path / "missing", tmp_path):
        out = collection_catch_up(root, now=NOW, calendar=cal)
        assert out["state"] == "UNAVAILABLE" and out["reason"] and out["missed_sessions"] == []
    (tmp_path / "captures").mkdir()
    assert collection_catch_up(tmp_path, now=NOW, calendar=cal)["state"] == "UNAVAILABLE"


def test_failed_snapshot_is_the_last_attempt_but_not_a_success(tmp_path):
    _snaps(tmp_path, [24])
    _cap(tmp_path, "snap-25", "snapshot", "2026-11-25", "2026-11-25T17:30:00+00:00", error="HTTP 503")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["last_attempt"]["status"] == "failed" and out["last_attempt"]["error"] == "HTTP 503"
    assert out["last_success"]["session_date"] == date(2026, 11, 24) and _dates(out) == ["2026-11-25"]


def test_interruption_only_snapshot_is_a_failed_attempt(tmp_path):
    _snaps(tmp_path, [24])
    d = tmp_path / "captures" / "intr-25"
    d.mkdir(parents=True)
    (d / "interruption.json").write_text(json.dumps({"kind": "snapshot", "day_key": "2026-11-25",
                                                     "started_at_utc": "2026-11-25T17:30:00+00:00"}), encoding="utf-8")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["last_attempt"]["status"] == "failed" and out["last_attempt"]["capture"] == "intr-25"
    assert _dates(out) == ["2026-11-25"]


def test_unreadable_provenance_is_reported_and_does_not_crash(tmp_path):
    _snaps(tmp_path, [24, 25])
    bad = tmp_path / "captures" / "snap-bad"
    bad.mkdir()
    (bad / "provenance.json").write_text("{not json", encoding="utf-8")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert [p["capture"] for p in out["problems"]] == ["snap-bad"] and out["problems"][0]["code"] == "PROVENANCE_UNREADABLE"
    assert out["state"] == "UP_TO_DATE"


def test_endpoint_returns_the_contract(tmp_path):
    _snaps(tmp_path, [22])
    # demo never shows the real collector, whatever folder it is given
    for mode, root, states in (("real", tmp_path, {"PENDING", "UP_TO_DATE"}), ("real", None, {"UNAVAILABLE"}), ("demo", tmp_path, {"UNAVAILABLE"})):
        st = load_settings(None, home=tmp_path / f"home-{mode}", mode=mode)
        c = TestClient(create_app(st, port=8797, token="tok-1", collector_root=root), base_url="http://127.0.0.1:8797")
        r = c.get("/api/v1/collection/catch-up")
        assert r.status_code == 200, r.text[:300]
        env = A.Envelope[A.CollectionCatchUp].model_validate(r.json())
        assert env.meta.context == "MARKET_DATA" and env.data.state in states
        assert any("unverified" in n for n in env.meta.notes) and any("not built" in n for n in env.data.notes)
        assert all(m.closing_snapshot == "NOT_RECOVERABLE" for m in env.data.missed_sessions)


def test_snapshot_before_close_plus_lag_does_not_count_as_collected(tmp_path):
    _snaps(tmp_path, [22, 23, 24])
    _cap(tmp_path, "early-25", "snapshot", "2026-11-25", "2026-11-25T09:00:00+00:00")     # 11:00 Cairo, before the close
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert _dates(out) == ["2026-11-25"] and out["state"] != "UP_TO_DATE"
    assert out["last_success"]["capture"] == "early-25"                                  # newest success of any time


def test_snapshot_after_close_counts_as_collected(tmp_path):
    _snaps(tmp_path, [22, 23, 24, 25])                                                    # 19:30 Cairo each
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["missed_sessions"] == [] and out["state"] == "UP_TO_DATE"


def test_only_a_failed_snapshot_is_pending_not_up_to_date(tmp_path):
    _cap(tmp_path, "fail-26", "snapshot", "2026-11-26", "2026-11-26T07:00:00+00:00", error="boom")
    out = collection_catch_up(tmp_path, now=NOW, calendar=_calendar(tmp_path))
    assert out["state"] == "PENDING" and out["last_success"] is None
    assert out["reason"] == "No successful collection yet."


def test_calendar_expiry_withholds_up_to_date(tmp_path):
    _cap(tmp_path, "snap-31", "snapshot", "2026-12-31", "2026-12-31T17:30:00+00:00")
    out = collection_catch_up(tmp_path, now=datetime(2027, 1, 5, 10, tzinfo=timezone.utc), calendar=_calendar(tmp_path))
    assert out["state"] == "PENDING" and not out["today_session"]
    assert _dates(out, "beyond_calendar_dates") == ["2027-01-03", "2027-01-04"]
    assert out["missed_sessions"] == []


def test_today_is_not_missed_while_the_scheduled_run_is_still_due(tmp_path):
    _snaps(tmp_path, [22, 23, 24, 25])
    due = datetime(2026, 11, 26, 14, tzinfo=timezone.utc)
    out = collection_catch_up(tmp_path, now=due, calendar=_calendar(tmp_path))
    assert out["state"] == "UP_TO_DATE" and not out["today_collected"]
    assert out["missed_sessions"] == []
