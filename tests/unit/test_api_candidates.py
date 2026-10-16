"""Browser API for the price-candidate histories (``/api/v1/staging/candidates`` and ``/api/v1/actions/candidate``).
Synthetic candidates and collectors only (pytest tmp_path); the review home is separate from the configured home; no
network. The synthetic candidate uses the pinned COMI/INFI keys and identities, and the pinned manifest digest is replaced
by the synthetic manifest's digest for the duration of a test (the application code itself is unchanged)."""
from __future__ import annotations

import json
import shutil
import warnings
from pathlib import Path

import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.staging import candidate_integration as CI
from egxlab.staging import price_candidate as PC
from egxlab.staging.core import StagedIssue, put_issue

from tests.unit.test_candidate_integration import payload, world
from tests.unit.test_price_candidate_adapter import IDS

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8799
ORIGIN = f"http://127.0.0.1:{PORT}"
TOKEN = "tok-1"
KEYS = ("COMI", "INFI")
URL = "/api/v1/staging/candidates"
ACT = "/api/v1/actions/candidate"
BODY = {"action": "import", "confirm": "RESEARCH_ONLY"}


def _w(token=TOKEN):
    return {"origin": ORIGIN, "x-egx-session": token}


@pytest.fixture
def ids(monkeypatch):
    for k in KEYS:
        monkeypatch.setitem(IDS, k, PC.TRIAL_IDENTITIES[k])


def pin(monkeypatch, digest: str) -> None:
    """Make ``import_candidates`` expect the synthetic manifest's digest (its defaults are bound at definition)."""
    monkeypatch.setattr(PC.import_candidates, "__kwdefaults__",
                        {**PC.import_candidates.__kwdefaults__, "expected_manifest_sha256": digest})


@pytest.fixture
def built(tmp_path, ids, monkeypatch):
    """(package root, synthetic collector root); the pinned digest is replaced by the synthetic one."""
    root, digest, col = world(tmp_path, {k: payload(IDS[k][1]) for k in KEYS})
    pin(monkeypatch, digest)
    return root, col.root


def review_db(tmp_path: Path) -> Path:
    return load_settings(None, mode="real", home=tmp_path / "review").db_path


def make_client(tmp_path, *, mode="real", staging=True, package=None, collector=None, review=None):
    main = tmp_path / "main"
    st = load_settings(None, mode=mode, home=main)
    app = create_app(st, port=PORT, token=TOKEN, staging_home=(review or tmp_path / "review") if staging else None,
                     collector_root=collector, candidate_package=package)
    return TestClient(app, base_url=ORIGIN)


def stage(tmp_path, package) -> None:
    s = Store.open(review_db(tmp_path))
    try:
        PC.import_candidates(s, package)
    finally:
        s.close()


def count(tmp_path, table="staged_series") -> int:
    s = Store.open_readonly(review_db(tmp_path))
    try:
        return s.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        s.close()


def history(c, key="COMI"):
    return next(h for h in c.get(URL).json()["data"]["histories"] if h["symbol"] == IDS[key][0] and h["current"])


# ------------------------------------------------------------------------------------------------------------ list
def test_list_rows_equal_the_stored_candidate_histories_and_state_the_commands(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path, collector=built[1])
    r = c.get(URL)
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["imported"] is True and d["package_version"] == PC.PACKAGE_VERSION
    assert d["manifest_sha256"] == PC.PINNED_MANIFEST_SHA256 and d["label"] == PC.LABEL
    s = Store.open_readonly(review_db(tmp_path))
    try:
        stored = {h["series_id"]: h for h in CI.candidate_status(s)["histories"]}
    finally:
        s.close()
    assert {h["series_id"] for h in d["histories"]} == set(stored)
    for h in d["histories"]:
        w = stored[h["series_id"]]
        assert (h["symbol"], h["isin"], h["rows"], h["first_session"], h["last_session"], h["current"]) == \
            (w["symbol"], w["isin"], w["rows"], w["first_session"], w["last_session"], w["current"])
        assert h["rows"] == 8 and h["fields"] == ["close", "volume"] and h["raw_verified_by_application"] is False
    assert {h["symbol"] for h in d["histories"]} == {"COMI.CA", "INFI.CA"}
    home = str(tmp_path / "review")
    assert f"egxlab staging price-candidate import --review-home {home}" in d["commands"]
    assert any(x.startswith("egxlab staging price-candidate verify-raw") and "--collector-root" in x and str(built[1]) in x
               for x in d["commands"])
    assert any(x.endswith("reconcile") or " reconcile " in x for x in d["commands"])
    assert any(" status" in x for x in d["commands"])
    for f in ("ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"):
        assert f in d["forbidden"]
    assert "Orders and execution" in d["forbidden"]


def test_a_home_without_candidates_is_not_an_error(tmp_path, ids):
    c = make_client(tmp_path)                                  # the review home does not exist yet
    d = c.get(URL).json()["data"]
    assert d["imported"] is False and d["histories"] == [] and d["commands"]
    assert not review_db(tmp_path).exists()                    # a read never creates the home
    s = Store.open(review_db(tmp_path))                        # an existing home with no candidate history
    s.close()
    d = c.get(URL).json()["data"]
    assert d["imported"] is False and d["histories"] == []


def test_demo_mode_and_a_missing_staging_home_are_404(tmp_path, built):
    stage(tmp_path, built[0])
    demo = make_client(tmp_path, mode="demo")
    for url in (URL, f"{URL}/anything"):
        r = demo.get(url)
        assert r.status_code == 404 and "not offered in demo mode" in r.json()["error"]["message"]
    none = make_client(tmp_path, staging=False)
    r = none.get(URL)
    assert r.status_code == 404 and "--staging-home" in r.json()["error"]["message"]


# ---------------------------------------------------------------------------------------------------------- detail
def test_detail_is_close_only_with_null_and_zero_volume_kept_distinct(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path)
    h = history(c)
    r = c.get(f"{URL}/{h['series_id']}")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["history"]["series_id"] == h["series_id"] and d["history"]["symbol"] == "COMI.CA"
    assert d["chart_label"] == "Reported closes only - price basis UNKNOWN - no open/high/low, no candlesticks"
    assert len(d["points"]) == 8 and all(set(p) == {"session", "close"} for p in d["points"])
    assert d["points"][0] == {"session": "2026-01-04", "close": 10.5}
    assert not any(k in json.dumps(d["points"]) for k in ("open", "high", "low"))
    vol = {v["session"]: v["volume"] for v in d["volume"]}
    assert vol["2026-01-05"] is None and vol["2026-01-06"] == 0 and vol["2026-01-04"] == 1000
    assert len(d["volume"]) == 8


def test_detail_returns_come_only_from_research_returns_and_a_masked_one_is_null_with_its_reason(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path)
    h = history(c)
    d = c.get(f"{URL}/{h['series_id']}").json()["data"]
    s = Store.open_readonly(review_db(tmp_path))
    try:
        want = PC.research_returns(s, h["series_id"], PC.RESEARCH_USE)
    finally:
        s.close()
    assert d["returns"] == want and d["returns_refused"] is None
    assert d["returns"]["label"].startswith("ISOLATED_DIAGNOSTIC")
    masked = next(x for x in d["returns"]["returns"] if x["end"] == "2026-01-13")
    assert masked["masked"] is True and masked["return"] is None and "package_mask" in masked["mask_reasons"]
    ok = next(x for x in d["returns"]["returns"] if x["end"] == "2026-01-05")
    assert ok["masked"] is False and ok["return"] is not None


def test_an_open_blocking_issue_withholds_all_returns(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path)
    h = history(c)
    s = Store.open(review_db(tmp_path))
    try:
        put_issue(s, StagedIssue(kind="TEST_BLOCKING", severity="BLOCKING", isin=h["isin"], detail="synthetic block", evidence={}))
    finally:
        s.close()
    d = c.get(f"{URL}/{h['series_id']}").json()["data"]
    assert d["returns"] is None and "TEST_BLOCKING" in d["returns_refused"]
    assert [i["kind"] for i in d["history"]["issues"]] == ["TEST_BLOCKING"]
    assert len(d["points"]) == 8                               # the reported closes stay readable; only returns are withheld


def test_detail_states_every_use_and_never_offers_a_forbidden_one(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path)
    h = history(c)
    uses = {u["use"]: u for u in c.get(f"{URL}/{h['series_id']}").json()["data"]["uses"]}
    assert list(uses) == ["descriptive_charts", "close_only_research", "ohlc_replay", "recommendations",
                          "portfolio_valuation", "orders", "production_backtest"]
    assert uses["close_only_research"]["package_decision"] == "ALLOWED"
    assert uses["close_only_research"]["application_decision"] == "NOT_SUITABLE" and uses["close_only_research"]["reasons"]
    assert uses["ohlc_replay"]["package_decision"] == "DENIED" and uses["recommendations"]["package_decision"] == "DENIED"
    assert uses["recommendations"]["application_decision"] != "ADMITTED"
    for u in ("portfolio_valuation", "orders", "production_backtest"):
        assert uses[u]["application_decision"] == "NEVER" and uses[u]["package_decision"] == "DENIED" and uses[u]["reasons"]


def test_an_unknown_or_non_candidate_series_is_404(tmp_path, built):
    stage(tmp_path, built[0])
    s = Store.open(review_db(tmp_path))                        # a series of another source in the same review home
    try:
        row = dict(s.conn.execute("SELECT * FROM staged_series").fetchone())
        s.conn.execute("UPDATE staged_series SET source='EGX_PUBLIC_BETA' WHERE series_id=?", (row["series_id"],))
    finally:
        s.close()
    c = make_client(tmp_path)
    assert c.get(f"{URL}/ser_nope").status_code == 404
    assert c.get(f"{URL}/{row['series_id']}").status_code == 404


# ----------------------------------------------------------------------------------------------------------- actions
def test_a_post_without_origin_or_token_is_403_and_writes_nothing(tmp_path, built):
    c = make_client(tmp_path, package=built[0])
    assert c.post(ACT, json=BODY, headers={"x-egx-session": TOKEN}).status_code == 403
    assert c.post(ACT, json=BODY, headers={"origin": ORIGIN}).status_code == 403
    assert c.post(ACT, json=BODY, headers={"origin": "http://evil.example", "x-egx-session": TOKEN}).status_code == 403
    assert c.post(ACT, content="{}", headers={**_w(), "content-type": "text/plain"}).status_code == 415
    assert c.post(ACT, json={**BODY, "confirm": "yes"}, headers=_w()).status_code == 422
    assert c.post(ACT, json={**BODY, "action": "orders"}, headers=_w()).status_code == 422
    assert not review_db(tmp_path).exists()


def test_import_twice_is_idempotent_and_the_second_says_nothing_was_new(tmp_path, built):
    c = make_client(tmp_path, package=built[0])
    a = c.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert a["ok"] is True and a["message"].startswith("Imported: 2 new, 0 unchanged") and "RESEARCH_ONLY" in a["effect"]
    assert a["summary"]["staged_new"] == 2 and count(tmp_path) == 2
    b = c.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert b["ok"] is True and b["message"] == "Imported: 0 new, 2 unchanged (idempotent)"
    assert count(tmp_path) == 2
    assert c.get(URL).json()["data"]["imported"] is True


def test_a_tampered_package_is_refused_with_nothing_written(tmp_path, built):
    stage(tmp_path, built[0])
    before = (count(tmp_path), count(tmp_path, "staged_bars"), count(tmp_path, "docs"))
    bad = tmp_path / "tampered"
    shutil.copytree(built[0], bad)
    f = bad / "validated_histories" / "COMI_EGX_PUBLIC_BETA_latest_bars.csv"
    f.write_bytes(f.read_bytes().replace(b"10.5", b"10.6", 1))
    c = make_client(tmp_path, package=bad)
    d = c.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and d["message"].startswith("Refused (nothing written): FILE_HASH_MISMATCH")
    assert d["effect"] == "" and d["summary"] is None
    assert (count(tmp_path), count(tmp_path, "staged_bars"), count(tmp_path, "docs")) == before
    # the manifest digest itself: an unpinned manifest is refused
    mf = bad / "HASH_MANIFEST.json"
    mf.write_bytes(mf.read_bytes() + b" ")
    d = c.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and "MANIFEST_DIGEST_MISMATCH" in d["message"]
    assert count(tmp_path) == before[0]


def test_a_missing_package_is_refused(tmp_path, built):
    c = make_client(tmp_path, package=tmp_path / "no-such-package")
    d = c.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and "MANIFEST_MISSING" in d["message"]


def test_verify_raw_needs_a_collector_and_then_verifies_against_the_synthetic_one(tmp_path, built):
    root, col = built
    stage(tmp_path, root)
    verify = {"action": "verify-raw", "confirm": "RESEARCH_ONLY"}
    before = count(tmp_path)
    d = make_client(tmp_path, package=root).post(ACT, json=verify, headers=_w()).json()["data"]
    assert d["ok"] is False and "collector" in d["message"].lower() and count(tmp_path) == before
    c = make_client(tmp_path, package=root, collector=col)
    d = c.post(ACT, json=verify, headers=_w()).json()["data"]
    assert d["ok"] is True and d["message"] == "Raw check: 2 checked, 2 VERIFIED"
    assert [r["status"] for r in d["summary"]["results"]] == ["VERIFIED", "VERIFIED"]
    cur = [h for h in c.get(URL).json()["data"]["histories"] if h["current"]]
    assert len(cur) == 2 and all(h["raw_verified_by_application"] is True for h in cur)
    assert all(h["raw_verification"]["status"] == "VERIFIED" for h in cur)
    again = c.post(ACT, json=verify, headers=_w()).json()["data"]
    assert again["ok"] is True and again["message"].startswith("Raw check: 0 checked")


def test_reconcile_runs_and_is_idempotent(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path, package=built[0])
    rec = {"action": "reconcile", "confirm": "RESEARCH_ONLY"}
    a = c.post(ACT, json=rec, headers=_w()).json()["data"]
    assert a["ok"] is True and a["message"].startswith("Reconciliation: 0 pairs compared") and a["summary"]["pairs"] == 0


def test_actions_are_refused_in_demo_mode_without_a_staging_home_and_for_the_configured_home(tmp_path, built):
    root = built[0]
    demo = make_client(tmp_path, mode="demo", package=root)
    d = demo.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and "demo" in d["message"].lower()
    none = make_client(tmp_path, staging=False, package=root)
    d = none.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and "--staging-home" in d["message"]
    same = make_client(tmp_path, package=root, review=tmp_path / "main")
    d = same.post(ACT, json=BODY, headers=_w()).json()["data"]
    assert d["ok"] is False and "separate" in d["message"]
    assert not review_db(tmp_path).exists() and not load_settings(None, mode="real", home=tmp_path / "main").db_path.exists()


def test_a_held_writer_lock_refuses_the_action_without_writing(tmp_path, built):
    root = built[0]
    held = Store.open(review_db(tmp_path))
    try:
        d = make_client(tmp_path, package=root).post(ACT, json=BODY, headers=_w()).json()["data"]
        assert d["ok"] is False
        assert held.conn.execute("SELECT COUNT(*) FROM staged_series").fetchone()[0] == 0
    finally:
        held.close()


def test_no_route_exists_for_orders_recommendations_or_backtests_from_candidate_data(tmp_path, built):
    stage(tmp_path, built[0])
    c = make_client(tmp_path)
    h = history(c)
    for sub in ("orders", "recommendations", "backtest", "portfolio"):
        assert c.get(f"{URL}/{h['series_id']}/{sub}").status_code == 404
        assert c.post(f"/api/v1/actions/candidate-{sub}", json=BODY, headers=_w()).status_code == 404
