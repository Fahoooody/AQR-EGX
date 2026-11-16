"""The build's verdict, and the exit code that carries it to a scheduler.

An exit code is how an unattended run tells a person what happened; it is not allowed to say "success" when the snapshot
is empty or when a required source failed, and it is not allowed to say "failure" when a usable PARTIAL snapshot was
published. These tests hold both directions, and hold the status endpoint to the same vocabulary.
"""
from __future__ import annotations

import csv
import hashlib
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from egxlab.market import build as B

NOW = datetime(2026, 10, 25, 19, 0, tzinfo=timezone.utc)
DAY = "2026-10-25"
COMI = "EGS60121C018"
COLS = ["isin", "reuters", "name", "currShort", "lastTradeDate", "writeTime", "lastPrice", "closePrice", "openPrice",
        "prevClose", "high", "low", "volume", "value", "trades", "raw_sha256", "fetched_at_utc", "source_url",
        "instrument_kind", "raw_verified"]


def _component(name: str, state: str, *, code: str | None = None) -> dict:
    return {"component": name, "label": name, "state": state, "errors": ([{"code": code, "text": f"{name} did not deliver"}]
                                                                         if code else [])}


# --------------------------------------------------------------------------- the verdict itself
@pytest.mark.parametrize("components,n,state,code,publishable", [
    ([_component("egx_whole_market", "OK"), _component("egx_price_history", "OK"), _component("mubasher", "OK")],
     5, "OK", 0, True),
    ([_component("egx_whole_market", "OK"), _component("egx_price_history", "PARTIAL"), _component("mubasher", "OK")],
     5, "PARTIAL", 2, True),
    ([_component("egx_whole_market", "FAILED", code="SNAPSHOT_ABORTED"), _component("egx_price_history", "OK"),
      _component("mubasher", "OK")], 0, "FAILED", 5, False),
    ([_component("egx_whole_market", "UNAVAILABLE"), _component("egx_price_history", "UNAVAILABLE"),
      _component("mubasher", "UNAVAILABLE")], 0, "UNAVAILABLE", 4, False),
    ([_component("egx_whole_market", "OK"), _component("egx_price_history", "OK"), _component("mubasher", "OK")],
     0, "EMPTY", 3, False),
])
def test_the_verdict_separates_ok_partial_failed_unavailable_and_empty(components, n, state, code, publishable):
    out = B._outcome(components, {"securities": n}, NOW)
    assert out["state"] == state and out["exit_code"] == code and out["publishable"] is publishable
    assert out["securities"] == n
    if state not in ("OK", "EMPTY"):
        assert out["reasons"], "a degraded build must say which component is responsible"


def test_a_failed_and_an_unavailable_component_are_not_the_same_finding():
    """FAILED means a source was asked and did not deliver; UNAVAILABLE means nothing was supplied. The outcome names both
    separately, so a reader can tell a broken source from a component that was never configured."""
    out = B._outcome([_component("egx_whole_market", "FAILED", code="SNAPSHOT_ABORTED"),
                      _component("egx_price_history", "OK"), _component("mubasher", "UNAVAILABLE")],
                     {"securities": 0}, NOW)
    assert out["failed_components"] == ["egx_whole_market"]
    assert out["unavailable_components"] == ["mubasher"]
    assert any("SNAPSHOT_ABORTED" in r for r in out["reasons"])


def test_a_published_snapshot_records_its_publication_moment_separately(tmp_path):
    home = tmp_path / "home"
    doc = {"schema": B.SCHEMA, "built_at_utc": "2026-10-25T10:00:00+00:00", "securities": [], "counts": {},
           "collection": [], "outcome": {"state": "EMPTY", "publishable": False, "exit_code": 3}}
    path = B.write_snapshot(doc, home)
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["published_at_utc"] and written["published_at_utc"] != written["built_at_utc"]
    assert written["outcome"]["published_at_utc"] == written["published_at_utc"]


# --------------------------------------------------------------------------- the CLI exit codes
def _collector(root: Path, *, row: bool = True, failed: bool = False) -> Path:
    cap = root / "captures" / "20261025T173005042033Z_700"
    cap.mkdir(parents=True)
    rows = ([{"isin": COMI, "reuters": "COMI.CA", "name": "Commercial International Bank", "currShort": "L.E",
              "lastTradeDate": f"{DAY}T00:00:00", "writeTime": "202610251529", "lastPrice": "122.03",
              "closePrice": "122.03", "openPrice": "122.03", "prevClose": "122.03", "high": "122.03", "low": "122.03",
              "volume": "1846236", "value": "227167339.33", "trades": "42"}] if row else [])
    body = json.dumps({"totalCount": len(rows), "data": {"data": rows}}).encode()
    sha = hashlib.sha256(body).hexdigest()
    raw = root / "raw" / sha[:2] / f"{sha}.bin"
    raw.parent.mkdir(parents=True, exist_ok=True)
    if not failed:
        raw.write_bytes(body)
    prov = {"source": "egx", "kind": "snapshot", "day_key": DAY, "fetched_at_utc": "2026-10-25T17:30:05+00:00",
            "origin": "network", "requests": [{"call_id": 1, "url": "https://example.test/mw", "http_status": 200,
                                               "raw_sha256": sha}]}
    if failed:
        prov["error"] = "Invalid market-watch source identifier"
    (cap / "provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    if not failed:
        with (cap / "rows.csv").open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=COLS, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({**r, "raw_sha256": sha, "fetched_at_utc": "2026-10-25T17:30:05+00:00",
                            "source_url": "https://example.test/mw", "instrument_kind": "EQUITY", "raw_verified": "True"})
        (cap / "quality.json").write_text(json.dumps({"status": "PARSED_RESEARCH_ONLY", "row_count": len(rows)}),
                                          encoding="utf-8")
    return root


def _run(tmp_path, root: Path, *extra):
    from egxlab.cli import cmd_market

    return cmd_market(SimpleNamespace(collector_root=str(root), mubasher_export=None, units=None,
                                      market_home=str(tmp_path / "home"), now=NOW.isoformat(), json=False,
                                      allow_partial=False, *extra))


def test_a_partial_build_publishes_and_exits_2(tmp_path, capsys):
    _collector(tmp_path / "collector")
    with pytest.raises(SystemExit) as e:
        _run(tmp_path, tmp_path / "collector")
    assert e.value.code == 2
    out = capsys.readouterr().out
    assert "outcome: PARTIAL (exit 2); published" in out
    assert "outcome-json:" in out                                 # the cloud pilot reads component states from this line
    assert (tmp_path / "home" / "index.json").is_file()          # the usable snapshot IS published


def test_allow_partial_turns_a_published_partial_into_exit_0(tmp_path):
    _collector(tmp_path / "collector")
    from egxlab.cli import cmd_market
    cmd_market(SimpleNamespace(collector_root=str(tmp_path / "collector"), mubasher_export=None, units=None,
                               market_home=str(tmp_path / "home"), now=NOW.isoformat(), json=False,
                               allow_partial=True))                # no SystemExit
    doc = json.loads((tmp_path / "home" / "index.json").read_text(encoding="utf-8"))
    assert len(doc["snapshots"]) == 1


def test_an_empty_collector_exits_4_and_publishes_nothing_servable(tmp_path, capsys):
    root = tmp_path / "collector"
    (root / "captures").mkdir(parents=True)
    with pytest.raises(SystemExit) as e:
        _run(tmp_path, root)
    assert e.value.code == 4
    assert "outcome: UNAVAILABLE (exit 4); NOT published" in capsys.readouterr().out
    assert B.latest_snapshot(tmp_path / "home") is None


def test_a_failed_required_collection_with_no_data_exits_5(tmp_path, capsys):
    _collector(tmp_path / "collector", failed=True)
    with pytest.raises(SystemExit) as e:
        _run(tmp_path, tmp_path / "collector")
    assert e.value.code == 5
    assert "SNAPSHOT_ABORTED" in capsys.readouterr().out
    assert B.latest_snapshot(tmp_path / "home") is None


def test_json_mode_prints_the_published_document_not_the_pre_publication_one(tmp_path, capsys):
    _collector(tmp_path / "collector")
    from egxlab.cli import cmd_market
    cmd_market(SimpleNamespace(collector_root=str(tmp_path / "collector"), mubasher_export=None, units=None,
                               market_home=str(tmp_path / "home"), now=NOW.isoformat(), json=True,
                               allow_partial=True))
    printed = json.loads(capsys.readouterr().out)
    assert printed["published_at_utc"] and printed["outcome"]["state"] == "PARTIAL"


# --------------------------------------------------------------------------- the status endpoint says the same thing
def test_status_reports_an_empty_attempt_instead_of_claiming_nothing_was_built(tmp_path):
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    from starlette.testclient import TestClient
    from egxlab.api.app import create_app
    from egxlab.config import load_settings

    home = tmp_path / "market"
    home.mkdir()
    B.write_snapshot({"schema": B.SCHEMA, "built_at_utc": "2026-10-25T10:00:00+00:00", "securities": [], "counts": {},
                      "collection": [], "outcome": {"state": "EMPTY", "publishable": False, "exit_code": 3,
                                                    "reasons": ["egx_whole_market is OK but returned no listings"]}}, home)
    st = load_settings(None, home=tmp_path / "app", mode="demo")
    c = TestClient(create_app(st, port=8811, token="t", market_home=home), base_url="http://127.0.0.1:8811")
    data = c.get("/api/v1/market/status").json()["data"]
    assert data["available"] is False
    assert data["outcome"]["state"] == "EMPTY" and data["outcome"]["exit_code"] == 3
    assert "EMPTY (exit 3)" in data["reason"] and "not published" in data["reason"]
    assert data["snapshot_file"].startswith("market_snapshot_")     # the attempt is named, not hidden
    assert data["collection"] == [] and data["counts"] is None
    assert c.get("/api/v1/market/securities").status_code == 404
