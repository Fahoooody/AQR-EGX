"""The local API boundary (egx-api/1): read-only browsing, write protection, snapshot coherence, origin separation,
idempotent controlled actions, approval re-checks and saved layouts. Isolated DEMO home only; no network."""
from __future__ import annotations

import hashlib
import socket
import warnings
from datetime import date

import pytest

from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops import demo
from egxlab.research import registry as REG
from tests.evidence_helpers import bound_packet

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8799
ORIGIN = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="module")
def home(tmp_path_factory):
    h = tmp_path_factory.mktemp("apihome")
    st = load_settings(None, home=h, mode="demo")
    s = demo.build(st)
    try:
        demo.replay(s, st, 3)
    finally:
        s.close()
    return h


def _client(home, mode="demo", token="tok-1", **kw):
    st = load_settings(None, home=home, mode=mode)
    return TestClient(create_app(st, port=PORT, token=token, **kw), base_url=ORIGIN), st


def _w(token="tok-1"):
    return {"origin": ORIGIN, "x-egx-session": token}


def _db_hash(st) -> str:
    return hashlib.sha256(st.db_path.read_bytes()).hexdigest()


@pytest.fixture
def no_network(monkeypatch):
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


def _reads(rid, sid):
    return ["/api/v1/session", "/api/v1/reports", f"/api/v1/reports/{rid}/overview", f"/api/v1/reports/{rid}/securities",
            f"/api/v1/reports/{rid}/securities/{sid}", f"/api/v1/reports/{rid}/securities/{sid}/prices",
            f"/api/v1/reports/{rid}/portfolio", "/api/v1/portfolio/history", "/api/v1/ledger", "/api/v1/research",
            "/api/v1/system", "/api/v1/system/freshness?window=20", f"/api/v1/risk-profiles?report={rid}",
            "/api/v1/layouts/main", f"/api/v1/reports/{rid}/export.md", "/api/v1/library",
            "/api/v1/library/ask?q=overnight%20deposit%20rate"]


def test_browsing_every_view_changes_nothing_holds_no_lock_and_calls_no_network(home, no_network):
    c, st = _client(home)
    before = _db_hash(st)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    for path in _reads(rid, sid):
        r = c.get(path)
        assert r.status_code == 200, (path, r.text[:200])
        with Store.open(st.db_path):                       # a writer can open while the interface is browsing
            pass
    assert _db_hash(st) == before


def test_foreign_hosts_and_unauthorised_writes_are_refused(home):
    c, st = _client(home)
    assert TestClient(c.app, base_url=f"http://evil.example:{PORT}").get("/api/v1/session").status_code == 400
    body = {"kind": "DEPOSIT", "on": "2026-01-01", "amount": "100", "submission_id": "sub-00000001"}
    assert c.post("/api/v1/actions/record-cash", json=body).status_code == 403                       # no origin
    assert c.post("/api/v1/actions/record-cash", json=body,
                  headers={"origin": "http://evil.example", "x-egx-session": "tok-1"}).status_code == 403
    assert c.post("/api/v1/actions/record-cash", json=body, headers={"origin": ORIGIN}).status_code == 403   # no token
    assert c.post("/api/v1/actions/record-cash", content="x",
                  headers={**_w(), "content-type": "text/plain"}).status_code == 415
    r = c.get("/api/v1/session")
    assert "access-control-allow-origin" not in r.headers and "script-src 'self'" in r.headers["content-security-policy"]
    c2, _ = _client(home, token="tok-2")                   # a restarted server issues a new token; the old one fails
    assert c2.post("/api/v1/actions/record-cash", json=body, headers=_w("tok-1")).status_code == 403


def test_report_views_are_coherent_snapshots_and_prices_stop_at_the_report_session(home):
    from egxlab.pipeline import DailyReport

    c, st = _client(home)
    reps = c.get("/api/v1/reports").json()["data"]["reports"]
    old = reps[-1]                                         # an older report
    assert not old["is_latest"]
    sec = c.get(f"/api/v1/reports/{old['report_id']}/securities").json()["data"]["securities"][0]
    p = c.get(f"/api/v1/reports/{old['report_id']}/securities/{sec['security_id']}/prices?n=all").json()
    assert p["meta"]["context"] == "STORED_HISTORY" and p["meta"]["report"]["report_id"] == old["report_id"]
    assert max(x["session"] for x in p["data"]["points"]) <= old["as_of_session"] == p["data"]["until"]
    with Store.open_readonly(st.db_path) as s:
        body = s.get(DailyReport, old["report_id"]).body
    card = next(x for x in body["cards"] if x["security_id"] == sec["security_id"])
    assert sec["price"] == card["price"] and sec["action"] == card["action"]          # copied as stored
    ov = c.get(f"/api/v1/reports/{old['report_id']}/overview").json()["data"]
    assert ov["counts"]["in_report"] == len(body["cards"])
    assert ov["counts"]["recommendations"] == len(body["cards"]) - ov["counts"]["abstentions"]


def test_forecasts_state_their_semantics_and_never_fill_missing_ranges(home):
    c, _ = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    for s in c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"]:
        for f in c.get(f"/api/v1/reports/{rid}/securities/{s['security_id']}").json()["data"]["forecasts"]:
            assert f["semantics"]
            if f["kind"] == "50":
                assert f["low90"] is None and f["high90"] is None and f["low50"] is not None
            if f["kind"] in ("none", "abstained"):
                assert f["median"] is None and f["low50"] is None


def test_demo_data_never_appears_in_real_mode_and_staging_is_never_shown_in_demo(home, tmp_path):
    real, _ = _client(home, mode="real")                    # same folder, real mode: its database is a different file
    r = real.get("/api/v1/reports")
    assert r.status_code == 404 or r.json()["data"]["reports"] == []
    c, _ = _client(home, staging_home=tmp_path)
    r = c.get("/api/v1/staging/summary")
    assert r.status_code == 404 and "not offered in demo mode" in r.json()["error"]["message"]
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    assert "DEMO" in c.get(f"/api/v1/reports/{rid}/export.md").headers["content-disposition"]


def test_reports_of_another_origin_in_the_same_database_are_never_shown(home, tmp_path):
    import shutil

    from tests.invariants.test_research_trials_complete import hyp

    shutil.copy(load_settings(None, home=home, mode="demo").db_path, tmp_path / "egxlab.sqlite")   # DEMO reports, real file
    real, rst = _client(tmp_path, mode="real")
    with Store.open(rst.db_path) as s:            # one idea of each origin in the same database
        REG.register_hypothesis(s, hyp(hid="hyp_demo_only", family="demo_only").model_copy(update={"origin": C.Origin.DEMO}))
        REG.register_hypothesis(s, hyp(hid="hyp_real_one", family="real_one").model_copy(update={"origin": C.Origin.REAL}))
    d = real.get("/api/v1/reports").json()["data"]
    assert d["reports"] == [] and d["excluded_other_origin"] > 0
    led = real.get("/api/v1/ledger").json()["data"]
    assert led["rows"] == [] and led["correctable"] == []                    # DEMO fills are not the owner's records
    res = real.get("/api/v1/research").json()["data"]
    assert res["packets"] == [] and res["approvals"] == []
    assert [r["Hypothesis"] for r in res["strategies"]] == ["hyp_real_one"]


def test_an_old_reports_prices_ignore_revisions_recorded_after_it_was_issued(home, tmp_path):
    import shutil
    import sqlite3
    from decimal import Decimal

    shutil.copy(load_settings(None, home=home, mode="demo").db_path, tmp_path / "demo.sqlite")
    c, st = _client(tmp_path)
    old = c.get("/api/v1/reports").json()["data"]["reports"][-1]
    sid = c.get(f"/api/v1/reports/{old['report_id']}/securities").json()["data"]["securities"][0]["security_id"]
    url = f"/api/v1/reports/{old['report_id']}/securities/{sid}/prices?n=all"
    before = c.get(url).json()["data"]["points"]
    db = sqlite3.connect(st.db_path)
    cols = [d[0] for d in db.execute("SELECT * FROM price_bars LIMIT 0").description]
    row = dict(zip(cols, db.execute("SELECT * FROM price_bars WHERE security_id=? AND session=? ORDER BY version DESC LIMIT 1",
                                    (sid, old["as_of_session"])).fetchone()))
    row.update(version=row["version"] + 1, close=str(Decimal(row["close"]) * 2),
               available_at="2026-10-07T12:00:00+00:00", recorded_at="2026-10-07T12:00:00+00:00")   # a later correction
    db.execute(f"INSERT INTO price_bars({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [row[k] for k in cols])
    db.commit()
    db.close()
    assert c.get(url).json()["data"]["points"] == before


def test_prices_stop_at_the_report_session_even_when_later_sessions_were_already_known(home, tmp_path):
    import shutil
    import sqlite3

    shutil.copy(load_settings(None, home=home, mode="demo").db_path, tmp_path / "demo.sqlite")
    c, st = _client(tmp_path)
    old = c.get("/api/v1/reports").json()["data"]["reports"][-1]
    sid = c.get(f"/api/v1/reports/{old['report_id']}/securities").json()["data"]["securities"][0]["security_id"]
    db = sqlite3.connect(st.db_path)
    cols = [d[0] for d in db.execute("SELECT * FROM price_bars LIMIT 0").description]
    later = dict(zip(cols, db.execute("SELECT * FROM price_bars WHERE security_id=? AND session>? ORDER BY session, version DESC "
                                      "LIMIT 1", (sid, old["as_of_session"])).fetchone()))
    later.update(version=later["version"] + 1, available_at="2000-01-01T00:00:00+00:00",
                 recorded_at="2000-01-01T00:00:00+00:00")       # as if the report had been issued late, after this session
    db.execute(f"INSERT INTO price_bars({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", [later[k] for k in cols])
    db.commit()
    db.close()
    pts = c.get(f"/api/v1/reports/{old['report_id']}/securities/{sid}/prices?n=all").json()["data"]["points"]
    assert pts and max(p["session"] for p in pts) <= old["as_of_session"]


def test_the_research_collector_is_never_shown_in_demo_mode(home, tmp_path):
    c, _ = _client(home, collector_root=tmp_path)
    col = c.get("/api/v1/system").json()["data"]["collector"]
    assert not col["configured"] and col["task"] is None and col["runs"] == []


def test_entries_recorded_in_a_demo_home_are_labelled_demo(home):
    from egxlab.ledger.writer import events

    c, st = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    body = {"side": "BUY", "security_id": sid, "trade_date": "2025-08-14", "quantity": "3", "price": "10", "fees": "2",
            "submission_id": "fill-origin-001"}
    assert c.post("/api/v1/actions/record-fill", json=body, headers=_w()).json()["data"]["ok"]
    with Store.open_readonly(st.db_path) as s:
        mine = [e for e in events(s, C.Lane.ACTUAL, st.account_id) if e.event_date.isoformat() == "2025-08-14"
                and e.quantity is not None and str(e.quantity) == "3"]
    assert mine and all(e.origin == C.Origin.DEMO for e in mine)


def test_a_submission_id_is_never_reused_for_different_values(home):
    c, _ = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    body = {"side": "BUY", "security_id": sid, "trade_date": "2025-08-13", "quantity": "10", "price": "20", "fees": "2",
            "submission_id": "same-sub-0001"}
    n0 = len(c.get("/api/v1/ledger").json()["data"]["rows"])
    assert c.post("/api/v1/actions/record-fill", json=body, headers=_w()).json()["data"]["ok"]
    changed = c.post("/api/v1/actions/record-fill", json={**body, "quantity": "11"}, headers=_w()).json()["data"]
    assert not changed["ok"] and "different values" in changed["message"]
    cash = {"kind": "DEPOSIT", "on": "2025-08-13", "amount": "100", "submission_id": "same-sub-0002"}
    assert c.post("/api/v1/actions/record-cash", json=cash, headers=_w()).json()["data"]["ok"]
    assert not c.post("/api/v1/actions/record-cash", json={**cash, "amount": "101"}, headers=_w()).json()["data"]["ok"]
    assert len(c.get("/api/v1/ledger").json()["data"]["rows"]) == n0 + 2


def test_reviewer_counterexamples_are_fixed_through_the_api(home):
    from egxlab.ledger.book import rebuild
    from egxlab.ledger.writer import events

    c, st = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][-1]["security_id"]
    buy = {"side": "BUY", "security_id": sid, "trade_date": "2025-08-11", "quantity": "10", "price": "5", "fees": "2",
           "settlement_date": "2025-08-13", "submission_id": "rv-fill-0001", "note": "initial"}
    first = c.post("/api/v1/actions/record-fill", json=buy, headers=_w()).json()["data"]
    assert first["ok"]
    again = c.post("/api/v1/actions/record-fill", json=buy, headers=_w()).json()["data"]
    assert again["ok"] and "Already recorded" in again["message"]
    changed = c.post("/api/v1/actions/record-fill", json={**buy, "settlement_date": "2025-08-14", "note": "changed"},
                     headers=_w()).json()["data"]
    assert not changed["ok"] and "different values" in changed["message"]                    # F1
    n = len(c.get("/api/v1/ledger").json()["data"]["rows"])
    over = c.post("/api/v1/actions/record-fill", json={**buy, "side": "SELL", "quantity": "999999", "trade_date": "2025-08-12",
                                                      "settlement_date": None, "submission_id": "rv-sell-0001"},
                  headers=_w()).json()["data"]
    assert not over["ok"] and "short selling" in over["message"]                             # F3: refused
    assert len(c.get("/api/v1/ledger").json()["data"]["rows"]) == n
    with Store.open_readonly(st.db_path) as s:
        rebuild([e for e in events(s, C.Lane.ACTUAL, st.account_id)], date.today())         # the book still rebuilds
    eid = next(r["event_id"] for r in c.get("/api/v1/ledger").json()["data"]["rows"] if r["note"] == "initial")
    corr = {"corrects_event_id": eid, "on": "2025-08-14", "reason": "synthetic cancellation", "submission_id": "rv-corr-0001"}
    assert c.post("/api/v1/actions/record-correction", json=corr, headers=_w()).json()["data"]["ok"]
    retry = c.post("/api/v1/actions/record-correction", json=corr, headers=_w()).json()["data"]
    assert retry["ok"] and "Already recorded" in retry["message"]                           # F2


def test_an_approval_retry_by_the_same_owner_returns_the_earlier_approval(home):
    from tests.invariants.test_promotion_lane import GOOD
    from tests.invariants.test_research_trials_complete import hyp

    c, st = _client(home)
    with Store.open(st.db_path) as s:
        h = hyp(hid="hyp_api_retry", family="api_retry").model_copy(update={"origin": C.Origin.DEMO})
        good = bound_packet(s, h, metrics=GOOD)          # evidence-binding/1: approval needs bound evidence
    body = {"packet_id": good.packet_id, "approved_by": "Owner", "statement": "I approve this strategy myself.", "confirm": True}
    assert c.post("/api/v1/actions/approve-strategy", json=body, headers=_w()).json()["data"]["ok"]
    again = c.post("/api/v1/actions/approve-strategy", json=body, headers=_w()).json()["data"]
    assert again["ok"] and "Already approved" in again["message"]
    other = c.post("/api/v1/actions/approve-strategy", json={**body, "statement": "A different statement here."},
                   headers=_w()).json()["data"]
    assert not other["ok"]
    with Store.open_readonly(st.db_path) as s:
        assert len([a for a in s.query(REG.ApprovalRecord) if a.packet_id == good.packet_id]) == 1


def test_the_launcher_reuses_only_the_same_home(tmp_path, monkeypatch):
    import types

    from egxlab import cli
    from egxlab.api.service import home_identity, home_name

    a = load_settings(None, mode="demo", home=tmp_path / "one" / "same-name")
    b = load_settings(None, mode="demo", home=tmp_path / "two" / "same-name")
    alias = load_settings(None, mode="demo", home=tmp_path / "one" / "." / "same-name")
    real = load_settings(None, mode="real", home=tmp_path / "one" / "same-name")
    assert home_name(a) == home_name(b) and home_identity(a) != home_identity(b)
    assert home_identity(a) == home_identity(alias) and home_identity(a) != home_identity(real)
    from egxlab.api.service import config_identity

    opened = []
    monkeypatch.setattr("webbrowser.open", lambda url: opened.append(url))
    for k in ("EGXLAB_STAGING_HOME", "EGXLAB_BRIDGE_HOME", "EGXLAB_COLLECTOR_ROOT", "EGXLAB_MACRO_HOME", "EGXLAB_DISCLOSURE_HOME", "EGXLAB_ENRICHMENT_HOME"):
        monkeypatch.delenv(k, raising=False)
    running = {"mode": "demo", "home_name": "same-name", "home_id": home_identity(a),
               "config_id": config_identity(a, None, None, None, cli.ROOT / "data" / "market")}
    monkeypatch.setattr(cli, "_app_running", lambda port: running)
    args = types.SimpleNamespace(port=8799, no_browser=False, collector_root=None, staging_home=None)
    for requested in (b, real):                                   # same folder name elsewhere; same folder, other mode
        monkeypatch.setattr(cli, "_settings", lambda _a, st=requested: st)
        with pytest.raises(SystemExit, match="different EGX Quant Lab home"):
            cli.cmd_app(args)
    monkeypatch.setattr(cli, "_settings", lambda _a: alias)        # the same home reached through another spelling
    cli.cmd_app(args)
    assert opened == ["http://127.0.0.1:8799/"]
    monkeypatch.setattr(cli, "_app_running", lambda port: {"mode": "demo", "home_name": "same-name"})   # older server
    with pytest.raises(SystemExit):
        cli.cmd_app(args)


def test_the_launcher_reuses_a_server_only_when_every_data_folder_matches(tmp_path, monkeypatch):
    """Audit F6: the staging, bridge and collector folders (including environment defaults) are part of what is reused;
    a server with the same production home but other folders is refused and left running."""
    import types

    from egxlab import cli
    from egxlab.api.service import config_identity, home_identity

    st = load_settings(None, mode="real", home=tmp_path / "app-home")
    s1, s2, b1, c1 = (tmp_path / n for n in ("staging-1", "staging-2", "bridge-1", "collector-1"))
    for k in ("EGXLAB_STAGING_HOME", "EGXLAB_BRIDGE_HOME", "EGXLAB_COLLECTOR_ROOT", "EGXLAB_MACRO_HOME", "EGXLAB_DISCLOSURE_HOME",
              "EGXLAB_ENRICHMENT_HOME", "EGXLAB_MARKET_HOME", "EGXLAB_AER_DB"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(cli, "_settings", lambda _a: st)
    monkeypatch.setattr("webbrowser.open", lambda url: None)
    created = []
    monkeypatch.setattr("egxlab.api.app.create_app", lambda *a, **k: created.append(k) or (_ for _ in ()).throw(AssertionError))

    def serving(staging, bridge, collector):
        info = {"mode": "real", "home_name": "app-home", "home_id": home_identity(st),
                "config_id": config_identity(st, staging, bridge, collector, cli.ROOT / "data" / "market",
                                             aer_db_path=st.home / "aer.duckdb")}
        monkeypatch.setattr(cli, "_app_running", lambda port: info)

    def ask(staging=None, bridge=None, collector=None):
        return types.SimpleNamespace(port=8799, no_browser=True, staging_home=staging, bridge_home=bridge,
                                     collector_root=collector)

    serving(s1, b1, c1)
    cli.cmd_app(ask(s1, b1, c1))                                              # everything matches: reused
    serving(s1, b1, None)
    with pytest.raises(SystemExit, match="different data folders"):          # the audit case: new folders requested
        cli.cmd_app(ask(s2, b1, c1))
    with pytest.raises(SystemExit, match="different data folders"):
        cli.cmd_app(ask(None, None, None))
    monkeypatch.setenv("EGXLAB_STAGING_HOME", str(s1))                        # environment defaults are resolved first
    monkeypatch.setenv("EGXLAB_BRIDGE_HOME", str(b1))
    cli.cmd_app(ask())
    # T-156: demo ignores inherited real folders, so a demo server started without them is still the same server
    demo = load_settings(None, mode="demo", home=tmp_path / "demo-home")
    monkeypatch.setattr(cli, "_settings", lambda _a: demo)
    monkeypatch.setattr(cli, "_app_running", lambda port: {
        "mode": "demo", "home_name": "demo-home", "home_id": home_identity(demo),
        "config_id": config_identity(demo, None, None, None, cli.ROOT / "data" / "market")})
    cli.cmd_app(ask())
    assert created == []                                                      # nothing was started over a running server
    assert config_identity(st, s1, b1, None) == config_identity(st, tmp_path / "x" / ".." / "staging-1", b1, None)
    assert config_identity(st, s1, b1, None) != config_identity(st, s1, None, None)


def test_the_launcher_says_that_demo_mode_ignores_the_real_data_folders(tmp_path, monkeypatch, capsys):
    """The staging and bridge folders hold real research-only data and are never shown in demo mode; asking for them there
    says so instead of ignoring them silently (review of the F6 repair). Nothing is started: create_app is stopped."""
    import types

    from egxlab import cli

    st = load_settings(None, mode="demo", home=tmp_path / "demo-home")
    for k in ("EGXLAB_STAGING_HOME", "EGXLAB_BRIDGE_HOME", "EGXLAB_COLLECTOR_ROOT", "EGXLAB_MACRO_HOME", "EGXLAB_DISCLOSURE_HOME", "EGXLAB_ENRICHMENT_HOME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(cli, "_settings", lambda _a: st)
    monkeypatch.setattr(cli, "_app_running", lambda port: None)
    monkeypatch.setattr(cli, "_port_free", lambda port: True)

    class Stop(Exception):
        pass

    def stop(*a, **k):
        raise Stop

    monkeypatch.setattr("egxlab.api.app.create_app", stop)

    def ask(staging=None, bridge=None):
        return types.SimpleNamespace(port=8799, no_browser=True, staging_home=staging, bridge_home=bridge,
                                     collector_root=None)

    with pytest.raises(Stop):
        cli.cmd_app(ask(str(tmp_path / "staging"), str(tmp_path / "bridge")))
    err = capsys.readouterr().err
    assert "demo mode" in err and "staging" in err and "bridge" in err and "ignored" in err
    with pytest.raises(Stop):
        cli.cmd_app(ask())                                                    # positive control: nothing asked, no note
    assert "ignored" not in capsys.readouterr().err


def test_the_session_reports_the_configuration_it_serves(tmp_path):
    from egxlab.api.service import config_identity

    st = load_settings(None, mode="real", home=tmp_path / "app-home")
    c = TestClient(create_app(st, port=PORT, token="t", staging_home=tmp_path / "s", bridge_home=tmp_path / "b"),
                   base_url=ORIGIN)
    assert c.get("/api/v1/session").json()["data"]["config_id"] == config_identity(st, tmp_path / "s", tmp_path / "b", None)


def test_implausible_fills_are_refused_before_recording(home):
    c, _ = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    ok = {"side": "BUY", "security_id": sid, "trade_date": "2025-08-12", "quantity": "10", "price": "20", "fees": "2"}
    n0 = len(c.get("/api/v1/ledger").json()["data"]["rows"])
    bad = [{"quantity": "0.5"}, {"quantity": "1e30"}, {"quantity": "9" * 400}, {"price": "0"}, {"price": "nan"},
           {"fees": "-1"}, {"trade_date": "2099-01-01"}, {"trade_date": "1850-01-01"},
           {"settlement_date": "2025-08-01"}]
    for i, change in enumerate(bad):
        r = c.post("/api/v1/actions/record-fill", json={**ok, **change, "submission_id": f"bad-fill-{i:04d}"}, headers=_w())
        assert r.status_code in (200, 422) and not (r.status_code == 200 and r.json()["data"]["ok"]), change
    assert len(c.get("/api/v1/ledger").json()["data"]["rows"]) == n0


def test_entry_dates_are_checked_against_today_in_cairo(home, monkeypatch):
    # The PC clock can still be on the previous day (another time zone) while the Cairo session date has moved on: an entry
    # dated today in Cairo is accepted, and the next Cairo day is still the future (review of the F3 repair).
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    import egxlab.api.app as appmod
    cairo = datetime.now(ZoneInfo("Africa/Cairo")).date()

    class Behind(date):
        @classmethod
        def today(cls):
            return cairo - timedelta(days=1)

    monkeypatch.setattr(appmod, "date", Behind)
    c, _ = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    ok = {"side": "BUY", "security_id": sid, "quantity": "1", "price": "20", "fees": "2"}
    today = c.post("/api/v1/actions/record-fill", json={**ok, "trade_date": cairo.isoformat(),
                                                         "submission_id": "cairo-today-0001"}, headers=_w()).json()["data"]
    assert today["ok"], today
    later = c.post("/api/v1/actions/record-fill", json={**ok, "trade_date": (cairo + timedelta(days=1)).isoformat(),
                                                         "submission_id": "cairo-tomorrow-0001"}, headers=_w())
    assert not (later.status_code == 200 and later.json()["data"]["ok"])
    cash = c.post("/api/v1/actions/record-cash", json={"kind": "DEPOSIT", "on": cairo.isoformat(), "amount": "5",
                                                       "submission_id": "cairo-cash-0001"}, headers=_w()).json()["data"]
    assert cash["ok"], cash


def test_an_approval_is_recorded_once_even_when_requested_twice(home):
    from tests.invariants.test_promotion_lane import GOOD
    from tests.invariants.test_research_trials_complete import hyp

    c, st = _client(home)
    with Store.open(st.db_path) as s:
        h = hyp(hid="hyp_api_twice", family="api_twice").model_copy(update={"origin": C.Origin.DEMO})
        good = bound_packet(s, h, metrics=GOOD)          # evidence-binding/1: approval needs bound evidence
    assert good.all_passed
    with Store.open(st.db_path) as s:            # the server-side check is bypassed: the registry itself must refuse
        REG.approve(s, good.packet_id, approved_by="Owner", statement="I approve this strategy myself.")
        with pytest.raises(REG.ApprovalRefused, match="already approved"):
            REG.approve(s, good.packet_id, approved_by="Owner", statement="I approve this strategy myself.")
    with Store.open_readonly(st.db_path) as s:
        assert len([a for a in s.query(REG.ApprovalRecord) if a.packet_id == good.packet_id]) == 1


def test_malformed_headers_and_parameters_are_refused_not_crashed(home):
    c, _ = _client(home)
    body = {"kind": "DEPOSIT", "on": "2025-08-11", "amount": "5", "submission_id": "hdr-check-01"}
    r = c.post("/api/v1/actions/record-cash", json=body, headers={"origin": ORIGIN, "x-egx-session": b"t\xe9k"})
    assert r.status_code == 403
    for w in ("7", "0", "-5", "1000000000000000000000"):
        assert c.get(f"/api/v1/system/freshness?window={w}").status_code == 400
    assert c.get("/api/v1/system/freshness?window=120").status_code == 200
    assert c.put("/api/v1/layouts/a%0a", json={"layout": {}}, headers=_w()).status_code == 400


def test_recording_is_idempotent_and_corrections_append(home):
    c, _ = _client(home)
    rid = c.get("/api/v1/reports").json()["data"]["reports"][0]["report_id"]
    sid = c.get(f"/api/v1/reports/{rid}/securities").json()["data"]["securities"][0]["security_id"]
    body = {"side": "BUY", "security_id": sid, "trade_date": "2025-08-18", "quantity": "10", "price": "50.5", "fees": "2",
            "submission_id": "fill-idem-0001"}
    n0 = len(c.get("/api/v1/ledger").json()["data"]["rows"])
    first = c.post("/api/v1/actions/record-fill", json=body, headers=_w()).json()["data"]
    again = c.post("/api/v1/actions/record-fill", json=body, headers=_w()).json()["data"]
    assert first["ok"] and again["ok"] and "Already recorded" in again["message"] and "No order was placed" in first["effect"]
    rows = c.get("/api/v1/ledger").json()["data"]["rows"]
    assert len(rows) == n0 + 1
    eid = next(x["event_id"] for x in rows if x["date"] == "2025-08-18" and x["type"] == "BUY_FILL" and " 10 " in f" {x['what']} ")
    corr = {"corrects_event_id": eid, "on": "2025-08-19", "reason": "typed the wrong price", "submission_id": "corr-0000001"}
    assert c.post("/api/v1/actions/record-correction", json=corr, headers=_w()).json()["data"]["ok"]
    rows = c.get("/api/v1/ledger").json()["data"]["rows"]
    assert next(x for x in rows if x["event_id"] == eid)["corrected_by"]                # still visible, marked
    twice = c.post("/api/v1/actions/record-correction", json={**corr, "submission_id": "corr-0000002"}, headers=_w()).json()
    assert not twice["data"]["ok"]                                                        # cannot correct it again
    bad = c.post("/api/v1/actions/record-fill", json={**body, "security_id": "NOT-A-SECURITY", "submission_id": "fill-bad-01"},
                 headers=_w()).json()["data"]
    assert not bad["ok"] and "not in the latest report" in bad["message"]


def test_a_held_writer_lock_refuses_the_action_without_recording(home):
    c, st = _client(home)
    held = Store.open(st.db_path)                          # e.g. the daily job is running
    try:
        r = c.post("/api/v1/actions/record-cash", json={"kind": "DEPOSIT", "on": "2025-08-18", "amount": "5",
                                                        "submission_id": "cash-locked-01"}, headers=_w()).json()["data"]
    finally:
        held.close()
    assert not r["ok"] and "lock" in r["message"].lower()


def test_approval_is_rechecked_on_the_server(home):
    from tests.invariants.test_promotion_lane import GOOD
    from tests.invariants.test_research_trials_complete import hyp

    c, st = _client(home)
    with Store.open(st.db_path) as s:
        h = hyp(hid="hyp_api_test", family="api_test")
        REG.register_hypothesis(s, h)
        failing = REG.build_packet(s, hypothesis=h, strategy_version="api/v1", strategy_spec={},
                                   gate_spec=REG.GateSpec(gate_spec_id="g", origin=C.Origin.DEMO),
                                   metrics={**GOOD, "dsr": 0.1}, holdout_accesses=[], input_hashes={}, origin=C.Origin.DEMO)
    body = {"packet_id": failing.packet_id, "approved_by": "Owner", "statement": "I approve this strategy myself.", "confirm": True}
    r = c.post("/api/v1/actions/approve-strategy", json=body, headers=_w()).json()["data"]
    assert not r["ok"] and "check failed" in r["message"]
    r = c.post("/api/v1/actions/approve-strategy", json={**body, "confirm": False}, headers=_w()).json()["data"]
    assert not r["ok"]
    with Store.open_readonly(st.db_path) as s:
        assert not [a for a in s.query(REG.ApprovalRecord) if a.packet_id == failing.packet_id]


def test_library_cites_passages_within_its_restrictions_and_validates_input(home, no_network):
    c, st = _client(home)
    before = _db_hash(st)
    lib = c.get("/api/v1/library").json()
    assert lib["meta"]["context"] == "LIBRARY" and not lib["data"]["assistant"]["available"]
    docs = {d["doc_key"]: d for d in lib["data"]["documents"]}
    assert docs["demo-policy-note"]["version"] == 2 and len(docs["demo-policy-note"]["versions"]) == 2
    assert docs["demo-final-results"]["sensitivity"] == "holdout" and all(d["origin"] == "DEMO" for d in docs.values())
    a = c.get("/api/v1/library/ask", params={"q": "final period momentum strategy overnight deposit rate"}).json()["data"]
    assert a["excluded"] == {"HOLDOUT": 1, "RESTRICTED": 1}
    assert all(p["doc_key"] not in ("demo-final-results", "demo-licensed-digest") for p in a["passages"])
    old = c.get("/api/v1/library/ask", params={"q": "overnight deposit rate", "as_of": "2025-07-10"}).json()["data"]
    assert {p["version"] for p in old["passages"] if p["doc_key"] == "demo-policy-note"} == {1}
    ar = c.get("/api/v1/library/ask", params={"q": "أرباح شركة النيل للأسمنت"}).json()["data"]
    assert ar["outcome"] == "CITED_PASSAGES" and ar["passages"][0]["doc_key"] == "demo-cement-bulletin"
    assert c.get("/api/v1/library/ask", params={"q": " "}).status_code == 400
    assert c.get("/api/v1/library/ask", params={"q": "x" * 600}).status_code == 400
    assert c.get("/api/v1/library/ask", params={"q": "rate", "as_of": "yesterday"}).status_code == 400
    assert c.get("/api/v1/library/ask", params={"q": "rate", "campaign": "../nope"}).status_code == 404
    assert c.post("/api/v1/library/ask", params={"q": "rate"}, headers=_w()).status_code in (404, 405)
    assert _db_hash(st) == before


def test_layouts_are_saved_per_mode_and_survive_a_restart(home):
    c, _ = _client(home)
    lay = {"grid": {"root": {"type": "branch"}}, "panels": {"report": {"id": "report"}}}
    assert c.put("/api/v1/layouts/advanced", json={"layout": lay}, headers=_w()).status_code == 200
    c2, _ = _client(home, token="tok-9")
    assert c2.get("/api/v1/layouts/advanced").json()["data"]["layout"] == lay
    assert c2.put("/api/v1/layouts/..%2Fescape", json={"layout": lay}, headers=_w("tok-9")).status_code in (400, 404)
    for bad in ("Main", "x" * 41, "a.b", "-lead", "con%20sole"):
        assert c2.put(f"/api/v1/layouts/{bad}", json={"layout": lay}, headers=_w("tok-9")).status_code == 400, bad
    big = {"x": "a" * 70_000}
    assert c2.put("/api/v1/layouts/big", json={"layout": big}, headers=_w("tok-9")).status_code in (400, 413)


def test_desktop_reuse_requires_market_path_and_build_and_returns_instance(tmp_path, monkeypatch, capsys):
    import types

    from egxlab import cli
    from egxlab.api import service

    st = load_settings(None, mode="demo", home=tmp_path / "home")
    market = tmp_path / "market"
    instance = "a" * 32
    marker = tmp_path / "BUILD_COMMIT"
    marker.write_text("1" * 40, encoding="utf-8")
    monkeypatch.setattr(service, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "_settings", lambda _a: st)
    monkeypatch.setenv("AQR_DESKTOP_LAUNCH_ID", "b" * 32)
    for key in ("EGXLAB_STAGING_HOME", "EGXLAB_BRIDGE_HOME", "EGXLAB_COLLECTOR_ROOT", "EGXLAB_MACRO_HOME", "EGXLAB_DISCLOSURE_HOME", "EGXLAB_ENRICHMENT_HOME"):
        monkeypatch.delenv(key, raising=False)
    base = {"home_id": service.home_identity(st), "home_name": "home", "instance_id": instance,
            "config_id": service.config_identity(st, None, None, None, market)}
    monkeypatch.setattr(cli, "_app_running", lambda port: base)
    args = types.SimpleNamespace(port=8799, no_browser=True, collector_root=None, market_home=market)
    cli.cmd_app(args)
    assert f"AQR_DESKTOP_REUSE={instance}" in capsys.readouterr().out

    args.market_home = tmp_path / "different"
    with pytest.raises(SystemExit, match="different data folders"):
        cli.cmd_app(args)
    assert "AQR_DESKTOP_REUSE=" not in capsys.readouterr().out
    args.market_home = market
    marker.write_text("2" * 40, encoding="utf-8")
    with pytest.raises(SystemExit, match="different build"):
        cli.cmd_app(args)
    marker.write_text("1" * 40, encoding="utf-8")
    base.pop("instance_id")
    with pytest.raises(SystemExit, match="instance identity"):
        cli.cmd_app(args)


def test_desktop_server_session_identifies_its_launch(tmp_path):
    st = load_settings(None, mode="demo", home=tmp_path / "home")
    instance = "a" * 32
    client = TestClient(create_app(st, port=8799, instance_id=instance), base_url="http://127.0.0.1:8799")
    assert client.get("/api/v1/session").json()["data"]["instance_id"] == instance
