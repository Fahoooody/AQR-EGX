from __future__ import annotations

from datetime import date, datetime, timezone
import json
import os
import sqlite3
from pathlib import Path

from starlette.testclient import TestClient

from egxlab.agents.hydrogen import HydrogenUpstreamError, _ExecutionContext, _default_http_post
from egxlab.api import contracts as A
from egxlab.api.app import create_app
from egxlab.api.enrichment_view import _JSON_FILE_CACHE, _read_real_json_file
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.quant import panel as P
from egxlab.staging.corporate_actions import (
    collect_eodhd_targeted_splits,
    collect_stockanalysis_dividends,
    load_eodhd_split_dates,
    parse_stockanalysis_dividend_json,
)
from egxlab.staging.core import StagedBar, StagedSeries, put_series


def test_stockanalysis_error_and_skip_nodes_return_no_dividends(tmp_path: Path) -> None:
    err_payload = json.dumps({"type": "data", "nodes": [{"type": "data"}, None, {"type": "error", "data": None}]}).encode("utf-8")
    skip_payload = json.dumps({"type": "data", "nodes": [{"type": "data"}, None, {"type": "skip"}]}).encode("utf-8")

    r1 = parse_stockanalysis_dividend_json("ATQA", err_payload)
    r2 = parse_stockanalysis_dividend_json("ELKA", skip_payload)
    assert r1["status"] == "NO_DIVIDENDS"
    assert r1["history"] == []
    assert r1["history_count"] == 0
    assert r2["status"] == "NO_DIVIDENDS"
    assert r2["history"] == []
    assert r2["history_count"] == 0

    out_dir = tmp_path / "sa"
    out_dir.mkdir()
    now_iso = datetime.now(timezone.utc).isoformat()
    (out_dir / "stockanalysis_dividends.json").write_text(
        json.dumps(
            {
                "tickers": {
                    "ATQA": {
                        "ticker": "ATQA",
                        "status": "NO_DIVIDENDS",
                        "checked_at_utc": now_iso,
                        "history_count": 0,
                        "history": [],
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    called: list[str] = []

    def _boom(url: str, *, method: str = "GET", body: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        called.append(url)
        raise AssertionError(f"Unexpected fetch for cached NO_DIVIDENDS ticker: {url}")

    summary = collect_stockanalysis_dividends(
        out_dir,
        ["ATQA"],
        min_age_days=14,
        delay_seconds=0.0,
        fetcher=_boom,
    )
    assert called == []
    assert summary["batch_fetched"] == 0


def test_eodhd_targeted_splits_respects_lock_and_loads_dates(tmp_path: Path) -> None:
    enrichment_home = tmp_path / "enrich"
    eodhd_home = tmp_path / "eodhd"
    enrichment_home.mkdir()
    eodhd_home.mkdir()

    recon_summary = {"stocks": [{"symbol": "COMI.EGX", "counts": {"SPLIT_OR_BASIS_DIFF": 1}}]}

    def _ok_fetch(url: str, *, method: str = "GET", body: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        assert "COMI.EGX" in url
        return (200, json.dumps([{"date": "2025-07-01", "split": "2/1"}]).encode("utf-8"))

    res = collect_eodhd_targeted_splits(
        enrichment_home,
        recon_summary,
        eodhd_home=eodhd_home,
        max_calls=2,
        token="demo-token",
        fetcher=_ok_fetch,
    )
    assert res["tickers"]["COMI"]["status"] == "OK"
    split_map = load_eodhd_split_dates(enrichment_home)
    assert split_map == {"COMI": {"2025-07-01"}}

    # While another process holds an EXCLUSIVE lock on collector-lock.sqlite, fetcher must not run.
    lock_path = eodhd_home / "collector-lock.sqlite"
    assert lock_path.exists()
    conn = sqlite3.connect(str(lock_path))
    conn.execute("BEGIN EXCLUSIVE")
    try:
        called: list[str] = []
        recon_pending = {"stocks": [{"symbol": "ETEL.EGX", "counts": {"SPLIT_OR_BASIS_DIFF": 1}}]}

        def _busy_fetch(url: str, *, method: str = "GET", body: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
            called.append(url)
            return (200, b"[]")

        locked_res = collect_eodhd_targeted_splits(
            enrichment_home,
            recon_pending,
            eodhd_home=eodhd_home,
            max_calls=2,
            token="demo-token",
            fetcher=_busy_fetch,
        )
        assert called == []
        assert locked_res["status"] == "COLLECTOR_BUSY"
    finally:
        conn.rollback()
        conn.close()


def test_admission_readiness_endpoint_and_json_cache_invalidation(tmp_path: Path) -> None:
    enrich = tmp_path / "enrichment"
    enrich.mkdir()
    payload = {
        "status": "OK",
        "admission": "RESEARCH_ONLY",
        "evaluated_at_utc": "2026-11-29T18:00:00+00:00",
        "snapshot_file": "snap.json",
        "calendar_verified": False,
        "canonical_admitted": False,
        "securities_total": 2,
        "counts_by_status": {
            "ELIGIBLE_RESEARCH_ONLY": 1,
            "QUARANTINED_CONFLICT": 1,
            "INSUFFICIENT_HISTORY": 0,
            "EXCLUDED_NON_EQUITY": 0,
        },
        "securities": [
            {
                "isin": "EGS60121C018",
                "symbol": "COMI",
                "status": "ELIGIBLE_RESEARCH_ONLY",
                "bar_count": 500,
                "earliest_date": "2024-01-01",
                "latest_date": "2026-11-26",
                "cross_source_status": "CORROBORATED_WITH_EODHD",
                "reasons": [],
            },
            {
                "isin": "EGS48031C016",
                "symbol": "ETEL",
                "status": "QUARANTINED_CONFLICT",
                "bar_count": 480,
                "earliest_date": "2024-01-01",
                "latest_date": "2026-11-26",
                "cross_source_status": "CONFLICT_OR_SPLIT_BASIS_DIFF",
                "reasons": ["cross_source_conflict_or_split_basis"],
            },
        ],
    }
    adm_path = enrich / "ADMISSION_READINESS.json"
    adm_path.write_text(json.dumps(payload), encoding="utf-8")

    # Verify thread-safe JSON file cache hits and invalidates on write.
    _JSON_FILE_CACHE.clear()
    st1, first = _read_real_json_file(adm_path)
    st2, second = _read_real_json_file(adm_path)
    assert st1 == "OK" and first == payload
    assert st2 == "OK" and second == payload
    assert adm_path.resolve() in _JSON_FILE_CACHE

    updated = {**payload, "securities_total": 3}
    adm_path.write_text(json.dumps(updated), encoding="utf-8")
    stat = adm_path.stat()
    os.utime(adm_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    st3, third = _read_real_json_file(adm_path)
    assert st3 == "OK" and third is not None and third["securities_total"] == 3

    adm_path.write_text(json.dumps(payload), encoding="utf-8")
    settings = load_settings(None, home=tmp_path / "home", mode="real")
    app = create_app(settings, port=8805, token="t137-tok", enrichment_home=enrich)
    client = TestClient(app, base_url="http://127.0.0.1:8805")
    resp = client.get("/api/v1/research/admission-readiness?status=QUARANTINED_CONFLICT")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "OK"
    assert data["admission"] == "RESEARCH_ONLY"
    assert data["counts_by_status"]["ELIGIBLE_RESEARCH_ONLY"] == 1
    assert len(data["securities"]) == 1
    assert data["securities"][0]["symbol"] == "ETEL"


def test_hydrogen_retry_fallback_model_and_local_command_degradation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("EGXLAB_HYDROGEN_MODEL", "gemini-primary-test")
    monkeypatch.setenv("EGXLAB_HYDROGEN_FALLBACK_MODEL", "gemini-fallback-test")

    enrich = tmp_path / "enrichment"
    enrich.mkdir()
    (enrich / "ADMISSION_READINESS.json").write_text(
        json.dumps(
            {
                "status": "OK",
                "admission": "RESEARCH_ONLY",
                "evaluated_at_utc": "2026-11-29T18:00:00+00:00",
                "snapshot_file": "snap.json",
                "calendar_verified": False,
                "canonical_admitted": False,
                "securities_total": 1,
                "counts_by_status": {"ELIGIBLE_RESEARCH_ONLY": 1},
                "securities": [{"isin": "EGS60121C018", "symbol": "COMI", "status": "ELIGIBLE_RESEARCH_ONLY", "bar_count": 100}],
            }
        ),
        encoding="utf-8",
    )
    settings = load_settings(None, home=tmp_path / "home", mode="real")
    app = create_app(
        settings,
        port=8806,
        token="t137-tok",
        collector_root=tmp_path / "col",
        market_home=tmp_path / "mkt",
        enrichment_home=enrich,
    )
    hg = app.state.hydrogen

    seen_models: list[str] = []

    def _fallback_success(body: dict, api_key: str) -> dict:
        seen_models.append(str(body.get("model")))
        if body.get("model") == "gemini-primary-test":
            raise HydrogenUpstreamError("HTTP 503", status_code=503)
        return {
            "id": "int-fallback",
            "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Fallback model succeeded."}]}],
        }

    hg._http_post = _fallback_success
    out1 = hg.chat(A.HydrogenChatIn(message="Check status", session_id="s1"))
    assert seen_models == ["gemini-primary-test", "gemini-fallback-test"]
    assert out1.model == "gemini-fallback-test"
    assert out1.reply == "Fallback model succeeded."

    # Both primary & fallback fail transiently -> transparent Local Command Mode response
    def _all_fail(body: dict, api_key: str) -> dict:
        raise HydrogenUpstreamError("HTTP 503 overloaded", status_code=503)

    hg._http_post = _all_fail
    out2 = hg.chat(A.HydrogenChatIn(message="Check admission readiness", session_id="s2"))
    assert out2.mode == "local_command"
    assert "eligible" in out2.reply.lower() or "admission" in out2.reply.lower()
    assert any(tr.tool == "get_admission_readiness" and tr.ok for tr in out2.tool_traces)

    # Direct dry-run snapshot rebuild tool
    snap_res, snap_ok, _ = hg._invoke_tool(
        "build_market_snapshot",
        {"dry_run": True},
        _ExecutionContext(allow_live_quota=False, ui_actions=[]),
    )
    assert snap_ok is True
    assert snap_res["ok"] is True
    assert snap_res["dry_run"] is True

    # Missing captures guard on dry_run=False returns ok=False safely without calling write_snapshot
    snap_live, snap_live_ok, _ = hg._invoke_tool(
        "build_market_snapshot",
        {"dry_run": False},
        _ExecutionContext(allow_live_quota=False, ui_actions=[]),
    )
    assert snap_live_ok is False
    assert snap_live["ok"] is False
    assert "captures" in snap_live["message"].lower()


def test_default_http_post_retries_transient_503_and_stops_on_400(monkeypatch) -> None:
    import httpx
    import pytest

    slept: list[float] = []
    calls = 0

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self) -> dict:
            return self._payload

    def _fake_post(url: str, *, json: dict, headers: dict, timeout: float):
        nonlocal calls
        calls += 1
        if calls < 3:
            return _FakeResp(503, {"error": {"message": "overloaded"}})
        return _FakeResp(200, {"id": "int_ok", "outputs": [{"type": "text", "text": "ok"}]})

    monkeypatch.setattr(httpx, "post", _fake_post)
    out = _default_http_post({"model": "m"}, "k", sleep_fn=slept.append)
    assert calls == 3
    assert slept == [0.8, 1.6]
    assert out["id"] == "int_ok"

    bad_calls = 0
    bad_slept: list[float] = []

    def _bad_post(url: str, *, json: dict, headers: dict, timeout: float):
        nonlocal bad_calls
        bad_calls += 1
        return _FakeResp(400, {"error": {"message": "bad request"}})

    monkeypatch.setattr(httpx, "post", _bad_post)
    with pytest.raises(HydrogenUpstreamError) as exc_info:
        _default_http_post({"model": "m"}, "k", sleep_fn=bad_slept.append)
    assert exc_info.value.status_code == 400
    assert bad_calls == 1
    assert bad_slept == []


def test_staged_panel_extra_split_dates_masks_first_session_on_or_after_split(tmp_path: Path) -> None:
    isin = "EGS60121C018"
    sessions = P.sun_thu_sessions(date(2025, 1, 5), 130)
    split_day = sessions[60]
    bars = [StagedBar(session=d, close=str(round(10 + 0.01 * i, 2)), volume="100") for i, d in enumerate(sessions)]
    series = StagedSeries(
        source="EGX_PUBLIC_BETA",
        source_symbol="COMI.CA",
        isin=isin,
        currency="EGP",
        price_basis="UNADJUSTED",
        raw_sha256="a" * 64,
        fetched_at="2026-10-16T10:00:00+00:00",
        bars=bars,
        raw_verified=True,
        provenance={
            "basis_status": "EVENT_CONSISTENT",
            "parse_check": {"status": "MATCH"},
            "capture_id": "cap_split",
            "event_selection": {
                "policy": "event-source/1",
                "status": "SELECTED",
                "selected_capture_id": "cap_split",
                "selected_raw_sha256": "a" * 64,
            },
        },
    )
    store = Store.open(tmp_path / "stage" / "review.sqlite")
    put_series(store, series)
    try:
        panel = P.staged_panel(
            store,
            [isin],
            now=datetime(2026, 10, 16, 12, tzinfo=timezone.utc),
            extra_split_dates={"COMI": {split_day.isoformat()}},
        )
        assert bool(panel.withheld.at[split_day, isin]) is True
        assert panel.provenance["series"][isin]["external_split_masks"] == [split_day.isoformat()]
    finally:
        store.close()
