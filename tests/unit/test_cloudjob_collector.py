"""The packaged collector, exercised offline: the T-093 failure, an interrupted run, and a resume (T-094).

These tests run the collector that ships in ``cloud/collector`` — the copy the cloud image would install — not a mock
of it. The network is replaced at the one place the collector opens it (``build_opener``), so everything else is the
real code path: the request accounting, the daily cap, the cooldown, the lock, the database, the provenance files.
"""
from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

REPO = Path(__file__).resolve().parents[2]
COLLECTOR_DIR = REPO / "cloud" / "collector"


def load_collector():
    if str(COLLECTOR_DIR) not in sys.path:
        sys.path.insert(0, str(COLLECTOR_DIR))
    path = COLLECTOR_DIR / "collect.py"
    spec = importlib.util.spec_from_file_location("aqr_packaged_collect_under_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


collect = load_collector()

MAPPING = """isin,reuters,name,nameA,sector,currShort,marketCode,source,fetched_at_utc,raw_sha256,admission
EGS000000001,AAA.CA,Alpha Holding,الفا,Holding,L.E,NOPL,EGX_PUBLIC_BETA,2026-11-16T00:00:00+00:00,{sha},RESEARCH_ONLY
EGS000000002,BBB.CA,Beta Bank,بيتا,Banks,L.E,BNKS,EGX_PUBLIC_BETA,2026-11-16T00:00:00+00:00,{sha},RESEARCH_ONLY
EGS000000003,CCC.CA,Gamma Cement,جاما,Cement,L.E,CEMT,EGX_PUBLIC_BETA,2026-11-16T00:00:00+00:00,{sha},RESEARCH_ONLY
""".format(sha="0" * 64)


def market_row(isin: str, token: str, name: str) -> dict:
    return {"isin": isin, "reuters": token, "name": name, "currShort": "L.E", "typeName": "Equity",
            "lastTradeDate": "11/16/2026 12:00:00 PM", "writeTime": "202611161200", "lastPrice": "10.50",
            "closePrice": "10.40", "openPrice": "10.20", "volume": 1000, "high": "10.60", "low": "10.10"}


def market_payload(rows: list[dict]) -> bytes:
    return json.dumps({"success": True, "totalCount": len(rows), "data": {"data": rows}}).encode()


class FakeResponse:
    def __init__(self, body: bytes, url: str, code: int = 200):
        self._body, self.url, self.code = body, url, code
        self.headers = {"Content-Type": "application/json; charset=utf-8", "Date": "Mon, 16 Nov 2026 17:30:00 GMT"}

    def read(self, size: int | None = None) -> bytes:
        return self._body if size is None else self._body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpener:
    """Answers every request with a scripted result and remembers what was asked for."""

    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.requests: list[str] = []

    def open(self, request, timeout=None):
        self.requests.append(request.full_url)
        result = self.behaviour(request.full_url)
        if isinstance(result, Exception):
            raise result
        return FakeResponse(result, request.full_url)


@pytest.fixture()
def state(tmp_path):
    root = tmp_path / "data"
    mapping = tmp_path / "mapping.csv"
    mapping.write_text(MAPPING, encoding="utf-8")
    client = collect.Collector(root)
    with client.writer():
        client.plan(mapping)
    return client


def install_opener(monkeypatch, behaviour) -> FakeOpener:
    opener = FakeOpener(behaviour)
    monkeypatch.setattr(collect, "build_opener", lambda *args, **kwargs: opener)
    return opener


def db(client) -> sqlite3.Connection:
    connection = sqlite3.connect(str(client.path("manifest.sqlite")))
    connection.row_factory = sqlite3.Row
    return connection


def test_the_packaged_collector_carries_the_t093_fix():
    source = (COLLECTOR_DIR / "collect.py").read_text(encoding="utf-8")
    # The reviewed fix copies the metadata without the key it is about to set, so the record cannot point at itself.
    assert '{k: v for k, v in exc.metadata.items() if k != "requests"}' in source
    assert "requests.append(exc.metadata)" not in source


def test_a_fetch_failure_writes_provenance_instead_of_crashing(state, monkeypatch):
    install_opener(monkeypatch, lambda url: URLError("[Errno 11001] getaddrinfo failed"))
    with state.writer() as client:
        result = client.collect("egx", 1, snapshot=True, snapshot_phase="evening")

    assert result["attempted"] == 1
    with db(state) as connection:
        attempt = connection.execute("SELECT * FROM attempts ORDER BY id DESC LIMIT 1").fetchone()
        task = connection.execute("SELECT * FROM tasks WHERE id=?", (attempt["task_id"],)).fetchone()
    assert attempt["status"] == "failed"
    assert task["state"] == "failed"
    assert "getaddrinfo" in (attempt["error"] or "")

    capture = Path(attempt["capture_path"])
    provenance = json.loads((capture / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["error"] and "getaddrinfo" in provenance["error"]
    assert len(provenance["requests"]) == 1
    # The record must not contain itself: that cycle is exactly what crashed the 14 and 15 November scheduled runs.
    assert "requests" not in provenance["requests"][0]
    json.dumps(provenance)                                   # would raise ValueError if the cycle were back


def test_an_interrupted_capture_is_recovered_when_the_next_writer_opens(state):
    with state.writer() as client:
        task = client.ensure_task("egx", "snapshot", "current-market:evening",
                                  day=datetime.now(timezone.utc).date().isoformat())
        attempt_id, capture = client.claim(task, "network")
        (capture / "page-1.json").write_text('{"kept": true}', encoding="utf-8")
        # No finish(): this is what a killed container leaves behind.

    with state.writer() as client:                           # the next run opens the state
        with db(client) as connection:
            attempt = connection.execute("SELECT * FROM attempts WHERE id=?", (attempt_id,)).fetchone()
            task_row = connection.execute("SELECT * FROM tasks WHERE id=?", (task["id"],)).fetchone()
    assert attempt["status"] == "interrupted"
    assert task_row["state"] == "failed"
    assert "Previous collector interrupted" in (task_row["error"] or "")
    interruption = json.loads((capture / "interruption.json").read_text(encoding="utf-8"))
    assert interruption["error"] == "Previous collector interrupted"
    # The pages the interrupted attempt had already retained are still there to recover from.
    assert (capture / "page-1.json").is_file()


def test_a_resume_after_a_restart_captures_and_reports(state, monkeypatch):
    install_opener(monkeypatch, lambda url: URLError("temporary failure"))
    with state.writer() as client:
        assert client.collect("egx", 1, snapshot=True, snapshot_phase="evening")["attempted"] == 1

    rows = [market_row("EGS000000001", "AAA.CA", "Alpha Holding"),
            market_row("EGS000000002", "BBB.CA", "Beta Bank")]
    install_opener(monkeypatch, lambda url: market_payload(rows))
    with state.writer() as client:
        result = client.collect("egx", 1, snapshot=True, snapshot_phase="evening")
    assert result["attempted"] == 1

    with db(state) as connection:
        attempts = connection.execute("SELECT * FROM attempts ORDER BY id").fetchall()
    assert [a["status"] for a in attempts] == ["failed", "succeeded"]
    capture = Path(attempts[-1]["capture_path"])
    assert (capture / "rows.csv").is_file() and (capture / "quality.json").is_file()
    quality = json.loads((capture / "quality.json").read_text(encoding="utf-8"))
    assert quality["accepted"] == 2 and quality["complete_pagination"] is True
    # Evidence timestamps are the run's own, not a reconstruction.
    provenance = json.loads((capture / "provenance.json").read_text(encoding="utf-8"))
    assert provenance["fetched_at_utc"] and provenance["finished_at_utc"]


def test_the_same_cairo_day_is_reused_without_a_second_capture(state, monkeypatch):
    rows = [market_row("EGS000000001", "AAA.CA", "Alpha Holding")]
    opener = install_opener(monkeypatch, lambda url: market_payload(rows))
    with state.writer() as client:
        client.collect("egx", 1, snapshot=True, snapshot_phase="evening")
        calls_after_first = len(opener.requests)
        again = client.collect("egx", 1, snapshot=True, snapshot_phase="evening")
    assert again["attempted"] == 0                          # the capture already exists for this phase and day
    assert len(opener.requests) == calls_after_first


def test_the_daily_call_cap_is_shared_and_never_exceeded(state, monkeypatch):
    rows = [market_row("EGS000000001", "AAA.CA", "Alpha Holding")]
    opener = install_opener(monkeypatch, lambda url: market_payload(rows))
    with state.writer() as client:
        client.collect("egx", 1, snapshot=True, snapshot_phase="evening", daily_cap=1)
        used = len(opener.requests)
        assert used == 1
        refresh = client.refresh("egx", ["AAA.CA", "BBB.CA"], 2, interval=2.0, daily_cap=1)
    assert refresh["attempted"] == 0
    assert {row["reason"].split(":")[0] for row in refresh["skipped"]} == {"DAILY_CAP"}
    assert len(opener.requests) == used                     # nothing was spent over the cap
    with db(state) as connection:
        today = datetime.now(collect.CAIRO).date().isoformat()
        calls = connection.execute("SELECT count(*) FROM provider_calls WHERE source='egx' AND cairo_day=?",
                                   (today,)).fetchone()[0]
    assert calls == 1


def test_a_429_sets_a_cooldown_that_stops_the_next_run(state, monkeypatch):
    def refuse(url):
        return HTTPError(url, 429, "Too Many Requests", {"Content-Type": "application/json"}, None)

    opener = install_opener(monkeypatch, refuse)
    with state.writer() as client:
        client.collect("egx", 1, snapshot=True, snapshot_phase="evening")
        with db(client) as connection:
            cooldown = connection.execute("SELECT cooldown_until_utc FROM source_state WHERE source='egx'").fetchone()[0]
        assert cooldown is not None
        calls_after_first = len(opener.requests)
        second = client.collect("egx", 1, snapshot=True, snapshot_phase="evening")
    assert second["attempted"] == 0
    assert len(opener.requests) == calls_after_first
