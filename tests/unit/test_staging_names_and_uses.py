"""The research-only staging view with names from the package's hashed security master, the review home's per-use
decisions and the collector bridge's status. Synthetic package and homes only (built here); no network; the package and
the review home are never written by the view."""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
import warnings
from pathlib import Path

import pytest

from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.staging import expansion as X
from egxlab.staging import expansion_master as XM
import socket

from tests.unit.test_expansion_bridge import make_package, tree_hashes

warnings.filterwarnings("ignore", category=DeprecationWarning)
from starlette.testclient import TestClient  # noqa: E402

from egxlab.api.app import create_app  # noqa: E402

PORT = 8798
ORIGIN = f"http://127.0.0.1:{PORT}"
SM = Path("data") / "security_master"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def no_network(monkeypatch):
    """Only loopback (the test client's own event loop) may connect."""
    real = socket.socket.connect

    def guard(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"unexpected network connection to {addr}")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", guard)


def add_master(pkg: Path, *, names: dict[str, tuple[str, str]] | None = None, relationships: list | None = None,
               conflicts: list | None = None, currency: dict[str, str] | None = None) -> None:
    """Complete the synthetic package's master: names, aliases, relationships, conflicts and the hashed manifest."""
    folder = pkg / SM
    rows = list(csv.DictReader((folder / "securities.csv").read_text(encoding="utf-8").splitlines()))
    for r in rows:
        en, ar = (names or {}).get(r["primary_ticker"], (r["name_en"], ""))
        r["name_en"], r["name_ar"] = en, ar
        if currency and r["primary_ticker"] in currency:
            r["currency_code"] = currency[r["primary_ticker"]]
    with open(folder / "securities.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(folder / "aliases.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["instrument_id", "alias_type", "alias_value", "source", "observed_at_utc", "confidence", "note"])
        for r in rows:
            w.writerow([r["isin"], "ticker", r["primary_ticker"], "synthetic registry", "2026-10-05T13:27:42+00:00", "HIGH", ""])
            if r["name_ar"]:
                w.writerow([r["isin"], "name_ar", r["name_ar"], "synthetic registry", "2026-10-05T13:27:42+00:00", "HIGH", ""])
    (folder / "relationships.json").write_text(json.dumps({"relationships": relationships or []}), encoding="utf-8")
    (folder / "conflicts.json").write_text(json.dumps({"conflicts": conflicts or [], "archive_only_series": []}), encoding="utf-8")
    outputs = {n: _sha((folder / n).read_bytes()) for n in XM.FILES}
    (folder / "MASTER_MANIFEST.json").write_text(json.dumps({"master_version": "security_master/1.0.0", "outputs": outputs,
                                                             "limitations": ["CURRENT LISTING SNAPSHOT ONLY."]}),
                                                 encoding="utf-8")


PAIR = {"kind": "same_normalised_name_different_identifier", "tickers": ["PAIRU.CA", "PAIRE.CA"],
        "isins": ["EGS000000011", "EGS000000012"], "currency_short_codes": ["US$", "L.E"],
        "reading": "Distinct ISINs behind a shared company name: must NOT be merged."}


@pytest.fixture
def staged(tmp_path):
    pkg = make_package(tmp_path / "pkg", {"GOOD.CA": {"isin": "EGS000000001"},
                                          "PAIRU.CA": {"isin": "EGS000000011"},
                                          "PAIRE.CA": {"isin": "EGS000000012"}})
    add_master(pkg, names={"GOOD.CA": ("Good Holding", "القابضة الجيدة")}, relationships=[PAIR])
    review = tmp_path / "review"
    st = load_settings(None, mode="real", home=review)
    s = Store.open(st.db_path)
    try:
        X.import_package(s, pkg)
    finally:
        s.close()
    return pkg, review


def _client(tmp_path, review, mode="real", bridge=None):
    st = load_settings(None, home=tmp_path / f"app-{mode}", mode=mode)
    return TestClient(create_app(st, port=PORT, token="t", staging_home=review, bridge_home=bridge), base_url=ORIGIN)


# --------------------------------------------------------------------------------------------- the names document
def test_the_master_is_verified_written_once_and_the_package_is_not_touched(staged):
    pkg, review = staged
    before = tree_hashes(pkg)
    first = XM.import_master(pkg, review)
    assert first["written"] and first["securities"] == 3 and first["relationships"] == 1
    doc_bytes = (review / XM.DOC_PATH).read_bytes()
    again = XM.import_master(pkg, review)                     # exact repeat
    assert again["unchanged"] and not again["written"]
    assert (review / XM.DOC_PATH).read_bytes() == doc_bytes
    assert tree_hashes(pkg) == before
    doc = XM.load_master(review)
    assert doc["securities"]["EGS000000001"]["name_ar"] == "القابضة الجيدة"
    assert {n["merged"] for n in XM.identity_notes(doc, "EGS000000011")} == {False}


@pytest.mark.parametrize("damage", ["corrupt", "missing", "no_hash"])
def test_a_damaged_master_refuses_and_keeps_the_earlier_document(staged, damage):
    pkg, review = staged
    XM.import_master(pkg, review)
    kept = (review / XM.DOC_PATH).read_bytes()
    folder = pkg / SM
    if damage == "corrupt":
        (folder / "securities.csv").write_text((folder / "securities.csv").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif damage == "missing":
        (folder / "aliases.csv").unlink()
    else:
        m = json.loads((folder / "MASTER_MANIFEST.json").read_text(encoding="utf-8"))
        del m["outputs"]["conflicts.json"]
        (folder / "MASTER_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(XM.MasterRefused):
        XM.import_master(pkg, review)
    assert (review / XM.DOC_PATH).read_bytes() == kept


def test_a_tampered_document_is_treated_as_absent_and_a_review_home_inside_the_package_is_refused(staged):
    pkg, review = staged
    XM.import_master(pkg, review)
    p = review / XM.DOC_PATH
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["securities"]["EGS000000001"]["name_en"] = "Someone Else"
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert XM.load_master(review) is None
    with pytest.raises(XM.MasterRefused):
        XM.import_master(pkg, pkg / "inside")


# --------------------------------------------------------------------------------------------- the API view
def test_names_identity_notes_and_per_use_decisions_are_served_read_only(staged, tmp_path, no_network):
    pkg, review = staged
    XM.import_master(pkg, review)
    db = load_settings(None, mode="real", home=review).db_path
    before = _sha(db.read_bytes())
    c = _client(tmp_path, review)
    rows = {r["symbol"]: r for r in c.get("/api/v1/staging/series").json()["data"]}
    assert (rows["GOOD.CA"]["name_en"], rows["GOOD.CA"]["name_ar"]) == ("Good Holding", "القابضة الجيدة")
    assert rows["GOOD.CA"]["identity_flag"] is None
    assert "PAIRE.CA" in rows["PAIRU.CA"]["identity_flag"] and "not merged" in rows["PAIRU.CA"]["identity_flag"]
    assert rows["PAIRU.CA"]["isin"] != rows["PAIRE.CA"]["isin"]                     # two securities, never one
    d = c.get(f"/api/v1/staging/series/{rows['GOOD.CA']['series_id']}").json()["data"]
    uses = {u["use"]: u for u in d["uses"]}
    assert uses["descriptive_display"]["decision"] == "ALLOWED_LABELLED"
    assert {uses[k]["decision"] for k in ("returns_and_rankings", "forecasts", "risk", "portfolio_values", "orders")} == {"NEVER"}
    assert uses["research_close_only"]["decision"] == "NOT_DECIDED"                  # no review decision recorded yet
    assert uses["recommendation"]["decision"] == uses["execution_backtest"]["decision"] == "NEVER"
    assert d["points"] and d["display_blocked"] is None and d["names"]["name_en"] == "Good Holding"
    assert d["selection"]["derivation_hash"]
    s = c.get("/api/v1/staging/summary").json()["data"]
    assert s["master"]["verified"] and s["unresolved"]["currency_conflicts"] == []
    assert any("FX" in x for x in s["context_only"]) and s["identity_notes"][0]["merged"] is False
    assert {u["use"]: u["allowed"] for u in s["uses"]}["recommendation"] == 0
    assert _sha(db.read_bytes()) == before                                           # reads wrote nothing


def test_without_a_names_document_the_names_are_unavailable_not_guessed(staged, tmp_path):
    _, review = staged
    c = _client(tmp_path, review)
    rows = c.get("/api/v1/staging/series").json()["data"]
    assert rows and all(r["name_en"] is None and r["name_ar"] is None for r in rows)
    s = c.get("/api/v1/staging/summary").json()["data"]
    assert s["master"] is None and s["unresolved"]["names_document"].startswith("absent")


def test_a_currency_conflict_withholds_the_chart(staged, tmp_path):
    pkg, review = staged
    add_master(pkg, names={"GOOD.CA": ("Good Holding", "")}, relationships=[PAIR], currency={"GOOD.CA": "USD"})
    XM.import_master(pkg, review)
    c = _client(tmp_path, review)
    sid = {r["symbol"]: r["series_id"] for r in c.get("/api/v1/staging/series").json()["data"]}["GOOD.CA"]
    d = c.get(f"/api/v1/staging/series/{sid}").json()["data"]
    assert d["points"] == [] and "Currency conflict" in d["display_blocked"]
    assert {u["use"]: u["decision"] for u in d["uses"]}["descriptive_display"] == "BLOCKED"
    assert c.get("/api/v1/staging/summary").json()["data"]["unresolved"]["currency_conflicts"] == ["GOOD.CA"]


def test_a_recorded_admission_never_makes_staged_data_usable_for_orders_or_recommendations(staged, tmp_path):
    """Even if a review decision file records ADMITTED/ENABLED, the application serves no staged series for
    recommendations or execution backtests; an outdated decision is shown as not decided (review of 7 Oct, M1)."""
    pkg, review = staged
    XM.import_master(pkg, review)
    c = _client(tmp_path, review)
    rows = {r["symbol"]: r for r in c.get("/api/v1/staging/series").json()["data"]}
    good, pair = rows["GOOD.CA"], rows["PAIRU.CA"]
    decided = [{"series_id": good["series_id"], "n_rows": good["n_rows"], "last_session": good["last_session"],
                "research_close_only": "SUITABLE_LIMITED", "research_ohlc": "NOT_SUITABLE", "execution_backtest": "ENABLED",
                "recommendation": "ADMITTED", "reasons": {}},
               {"series_id": pair["series_id"], "n_rows": pair["n_rows"] + 5, "last_session": pair["last_session"],
                "research_close_only": "SUITABLE_LIMITED", "reasons": {}}]
    (review / "decisions").mkdir()
    (review / "decisions" / "expansion_review_20261007T000000Z.json").write_text(json.dumps(
        {"decision": {"decided_at": "2026-10-07T00:00:00+00:00", "uses": {}}, "rows": decided}), encoding="utf-8")
    uses = {u["use"]: u for u in c.get(f"/api/v1/staging/series/{good['series_id']}").json()["data"]["uses"]}
    assert uses["recommendation"]["decision"] == "NEVER" and uses["recommendation"]["recorded"] == "ADMITTED"
    assert uses["execution_backtest"]["decision"] == "NEVER" and uses["research_close_only"]["decision"] == "ALLOWED_LIMITED"
    stale = {u["use"]: u for u in c.get(f"/api/v1/staging/series/{pair['series_id']}").json()["data"]["uses"]}
    assert stale["research_close_only"]["decision"] == "NOT_DECIDED" and "earlier import" in stale["research_close_only"]["reasons"][0]
    s = {u["use"]: u for u in c.get("/api/v1/staging/summary").json()["data"]["uses"]}
    assert s["recommendation"]["allowed"] == 0 and s["execution_backtest"]["allowed"] == 0


def test_an_unresolved_identity_conflict_withholds_the_chart_and_counts_as_blocked(staged, tmp_path):
    """One display decision for detail and summary: an unresolved identity conflict blocks the points, the details stay
    inspectable, and nothing is promoted (audit F5)."""
    pkg, review = staged
    add_master(pkg, names={"GOOD.CA": ("Good Holding", "")}, relationships=[PAIR],
               conflicts=[{"isin": "EGS000000001", "kind": "identity_conflict", "detail": "Two issuers claim this ISIN."}])
    XM.import_master(pkg, review)
    c = _client(tmp_path, review)
    rows = {r["symbol"]: r for r in c.get("/api/v1/staging/series").json()["data"]}
    d = c.get(f"/api/v1/staging/series/{rows['GOOD.CA']['series_id']}").json()["data"]
    assert d["points"] == [] and "identity conflict" in d["display_blocked"]
    assert any(n["kind"] == "conflict" for n in d["identity_notes"]) and d["derivation"] and d["n_rows"] > 0   # inspectable
    uses = {u["use"]: u["decision"] for u in d["uses"]}
    assert uses["descriptive_display"] == "BLOCKED" and uses["recommendation"] == "NEVER"
    s = c.get("/api/v1/staging/summary").json()["data"]
    disp = {u["use"]: u for u in s["uses"]}["descriptive_display"]
    assert (disp["allowed"], disp["not_allowed"]) == (2, 1)
    assert s["unresolved"]["identity_conflicts"] == ["GOOD.CA"]
    # positive control: a same-name pair with distinct ISINs is evidence of two securities, not a conflict
    for sym in ("PAIRU.CA", "PAIRE.CA"):
        p = c.get(f"/api/v1/staging/series/{rows[sym]['series_id']}").json()["data"]
        assert p["points"] and p["display_blocked"] is None and "not merged" in rows[sym]["identity_flag"]


def test_an_index_level_is_never_drawn_as_a_company_price(staged, tmp_path):
    pkg, review = staged
    XM.import_master(pkg, review)
    db = load_settings(None, mode="real", home=review).db_path
    con = sqlite3.connect(db)
    sid, payload = con.execute("SELECT series_id, payload FROM staged_series WHERE source_symbol='GOOD.CA'").fetchone()
    p = json.loads(payload)
    p.setdefault("provenance", {})["instrument_type_reported_by_provider"] = "INDEX"
    con.execute("UPDATE staged_series SET payload=? WHERE series_id=?", (json.dumps(p), sid))
    con.commit()
    con.close()
    d = _client(tmp_path, review).get(f"/api/v1/staging/series/{sid}").json()["data"]
    assert d["points"] == [] and "index level" in d["display_blocked"]


def test_a_damaged_names_document_is_repaired_by_the_next_import(staged):
    pkg, review = staged
    XM.import_master(pkg, review)
    p = review / XM.DOC_PATH
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["securities"]["EGS000000001"]["name_en"] = "Someone Else"          # body changed, stored digest kept
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert XM.load_master(review) is None
    assert XM.import_master(pkg, review)["written"] is True
    assert XM.load_master(review)["securities"]["EGS000000001"]["name_en"] == "Good Holding"


def test_a_hash_valid_but_unreadable_master_is_refused_cleanly(staged):
    pkg, review = staged
    folder = pkg / SM
    (folder / "relationships.json").write_text("not json", encoding="utf-8")
    m = json.loads((folder / "MASTER_MANIFEST.json").read_text(encoding="utf-8"))
    m["outputs"]["relationships.json"] = _sha((folder / "relationships.json").read_bytes())
    (folder / "MASTER_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(XM.MasterRefused):
        XM.import_master(pkg, review)
    assert not (review / XM.DOC_PATH).exists()


def test_staging_and_the_bridge_are_never_shown_in_demo_mode_and_a_missing_bridge_is_stated(staged, tmp_path):
    _, review = staged
    demo = _client(tmp_path, review, mode="demo", bridge=tmp_path / "bridge")
    for path in ("/api/v1/staging/summary", "/api/v1/staging/series", "/api/v1/staging/bridge"):
        r = demo.get(path)
        assert r.status_code == 404 and "demo mode" in r.json()["error"]["message"]
    real = _client(tmp_path, review)
    b = real.get("/api/v1/staging/bridge").json()["data"]
    assert b == {"available": False, "reason": "No bridge home is configured (start the app with --bridge-home).", "status": None}
    empty = _client(tmp_path, review, bridge=tmp_path / "nobridge")
    b = empty.get("/api/v1/staging/bridge").json()["data"]
    assert b["available"] is False and b["status"]["state"] == "NO_BRIDGE_HOME"
    assert not (tmp_path / "nobridge").exists()                                        # status never creates a home


def test_collector_histories_are_browsable_without_superseded_or_quotes(tmp_path):
    """Collector histories (EGX_PUBLIC_BETA, YAHOO_CHART) are browsable via StagingService with RESEARCH_ONLY/UNKNOWN
    provenance and series-scoped issues, while superseded derivations and single-bar quotes stay excluded."""
    from datetime import date as _date
    from egxlab.staging.core import StagedBar, StagedIssue, StagedSeries, put_issue, put_series
    from egxlab.staging.pilot import SRC_HISTORY, SRC_QUOTE, SRC_YAHOO

    review = tmp_path / "collector_review"
    st = load_settings(None, mode="real", home=review)
    raw_sha = _sha(b'{"raw": "collector"}')
    egx_bars = [StagedBar(session=_date(2026, 10, 1), close="80.0"), StagedBar(session=_date(2026, 10, 4), close="81.0")]
    yahoo_bars = [StagedBar(session=_date(2026, 10, 1), close="80.1"), StagedBar(session=_date(2026, 10, 5), close="82.0")]

    egx_old = StagedSeries(
        source=SRC_HISTORY, source_symbol="COMI", isin="EGS60121C018", currency="EGP", price_basis="UNKNOWN",
        raw_sha256=raw_sha, fetched_at="2026-10-05T12:00:00+00:00", bars=egx_bars,
        derivation={"capture": "cap_egx_1", "rev": 1}, provenance={"identity": {"listing_status": "LISTED"}},
    )
    egx_cur = StagedSeries(
        source=SRC_HISTORY, source_symbol="COMI", isin="EGS60121C018", currency="EGP", price_basis="UNKNOWN",
        raw_sha256=raw_sha, fetched_at="2026-10-05T12:00:00+00:00", bars=egx_bars,
        derivation={"capture": "cap_egx_1", "rev": 2}, provenance={"identity": {"listing_status": "LISTED"}},
    )
    yahoo_cur = StagedSeries(
        source=SRC_YAHOO, source_symbol="COMI.CA", isin="EGS60121C018", currency="EGP", price_basis="UNKNOWN",
        raw_sha256=_sha(b'{"raw": "yahoo"}'), fetched_at="2026-10-05T12:05:00+00:00", bars=yahoo_bars,
        derivation={"capture": "cap_yahoo_1", "rev": 1}, provenance={"identity": {"listing_status": "LISTED"}},
    )
    quote = StagedSeries(
        source=SRC_QUOTE, source_symbol="COMI", isin="EGS60121C018", currency="EGP", price_basis="UNKNOWN",
        raw_sha256=_sha(b'{"raw": "quote"}'), fetched_at="2026-10-05T15:35:00+00:00",
        bars=[StagedBar(session=_date(2026, 10, 5), close="81.5")],
        derivation={"capture": "cap_quote_1"},
    )
    s = Store.open(st.db_path)
    try:
        for ser in (egx_old, egx_cur, yahoo_cur, quote):
            put_series(s, ser)
        put_issue(s, StagedIssue(kind="BASIS_UNRESOLVED", severity="WARNING", detail="ISIN-wide basis notice",
                                 evidence={}, isin="EGS60121C018"))
        put_issue(s, StagedIssue(kind="CAPTURE_QUALITY_BLOCK", severity="BLOCKING", detail="Yahoo capture only",
                                 evidence={"series_ids": [yahoo_cur.series_id]}, isin="EGS60121C018"))
    finally:
        s.close()

    c = _client(tmp_path, review)
    summ = c.get("/api/v1/staging/summary")
    assert summ.status_code == 200
    sd = summ.json()["data"]
    assert sd["series"] == 2
    assert (sd["first_session"], sd["last_session"]) == ("2026-10-01", "2026-10-05")
    assert any("UNKNOWN" in w for w in sd["warnings"])

    rows = c.get("/api/v1/staging/series").json()["data"]
    assert {r["series_id"] for r in rows} == {egx_cur.series_id, yahoo_cur.series_id}
    assert all(r["price_basis"] == "UNKNOWN" for r in rows)

    egx_detail = c.get(f"/api/v1/staging/series/{egx_cur.series_id}").json()["data"]
    assert egx_detail["derivation"]["source"] == SRC_HISTORY
    assert [p["session"] for p in egx_detail["points"]] == ["2026-10-01", "2026-10-04"]
    assert [i["kind"] for i in egx_detail["issues"]] == ["BASIS_UNRESOLVED"]

    yahoo_detail = c.get(f"/api/v1/staging/series/{yahoo_cur.series_id}").json()["data"]
    assert yahoo_detail["derivation"]["source"] == SRC_YAHOO
    assert {i["kind"] for i in yahoo_detail["issues"]} == {"BASIS_UNRESOLVED", "CAPTURE_QUALITY_BLOCK"}

