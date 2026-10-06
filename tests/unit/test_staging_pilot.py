"""Pilot import tests on small REAL excerpts of the owner's data package (tests/fixtures/pilot, see README.txt there)."""
import json
import shutil
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from egxlab.identity.master import version_on
from egxlab.staging import pilot
from egxlab.staging.core import EgxCalendar, StagedBar, admission_report, bars_of, issues, series_rows

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pilot"
COMI, CCAP, HRHO, EGBE = "EGS60121C018", "EGS73541C012", "EGS69101C011", "EGS60182C010"
NOW = datetime(2026, 10, 5, 13, 45, tzinfo=timezone.utc)
KAGGLE = "KAGGLE:mahmoudalrefaey/egx-egyptian-stocks-2021-2026"


@pytest.fixture
def pdir(tmp_path):
    d = tmp_path / "pilot"
    shutil.copytree(FIX, d)
    # tiny zip built from real kaggle_COMI_sample.csv rows; the .py member and the unmapped ticker exist only to test the rules
    comi = (d / "kaggle_COMI_head.csv").read_bytes()
    with zipfile.ZipFile(d / "backfill_samples" / "mahmoudalrefaey__egx-egyptian-stocks-2021-2026.zip", "w") as zf:
        zf.writestr("README.md", "# readme")
        zf.writestr("raw/COMI_Commercial International Bank/COMI.csv", comi)
        zf.writestr("raw/ZZZZ_Not In Snapshot/ZZZZ.csv", comi)
        zf.writestr("raw/COMI_Commercial International Bank/evil.py", "raise SystemExit('must never run')")
    return d


@pytest.fixture
def imported(store, pdir):
    return pilot.import_pilot(store, pdir)


def _series(store, source, isin=COMI):
    return [r for r in series_rows(store, isin) if r["source"] == source]


def _bars(store, source, isin=COMI):
    return bars_of(store, _series(store, source, isin)[0]["series_id"])


def _issue(store, kind, isin=COMI):
    return [i for i in issues(store, isin) if i["kind"] == kind]


def test_history_is_close_volume_only_and_open_high_low_stay_none(store, imported):
    (s,) = _series(store, "EGX_PUBLIC_BETA")
    # the route's EMPIRICAL determination is recorded as ROUTE_INFERRED_RAW, but RAW needs an event test on the series' own
    # data, which the pilot import does not run: the series stays UNKNOWN (and RESEARCH_ONLY)
    assert s["price_basis"] == "UNKNOWN" and json.loads(s["payload"])["provenance"]["basis_status"] == "ROUTE_INFERRED_RAW"
    assert s["currency"] == "EGP" and s["admission"] == "RESEARCH_ONLY"
    assert json.loads(s["fields"]) == ["close", "volume"] and s["last_session"] == "2026-10-04"
    bars = _bars(store, "EGX_PUBLIC_BETA")
    assert [b["close"] for b in bars] == ["126.3", "127.69", "126.99"]
    assert all(b["open"] is None and b["high"] is None and b["low"] is None for b in bars)
    assert json.loads(s["payload"])["raw_verified"] is False          # raw page JSON is not in the fixture/mirror


def test_date_conflict_comi_history_vs_quote_is_detected(store, imported):
    (i,) = _issue(store, "DATE_CONFLICT")
    ev = json.loads(i["evidence"])
    assert i["severity"] == "BLOCKING" and i["session"] == "2026-10-04"
    assert ev["history_close"] == "126.99" and ev["quote_close"] == "126.05"
    # the quote's own prevClose (126.99) equals the history close at the label and it was written 2026-10-05 15:35: the quote
    # describes the next session under a stale label, so the conflict is scoped to the quote series (still BLOCKING for it)
    assert ev["quote_prevClose"] == "126.99" and ev["finding"] == "QUOTE_IS_SESSION_AFTER_LABEL"
    quote = [r for r in store.conn.execute("SELECT series_id FROM staged_series WHERE isin=? AND source='EGX_PUBLIC_BETA_QUOTE'", (COMI,))]
    assert ev["series_ids"] == [quote[0][0]]
    # CCAP/HRHO histories end 2026-10-01 here, so there is nothing to compare on the labelled date
    assert not _issue(store, "DATE_CONFLICT", HRHO)


def test_quote_snapshot_staged_at_labelled_date_with_session_label_issue(store, imported):
    (s,) = _series(store, "EGX_PUBLIC_BETA_QUOTE")
    (b,) = _bars(store, "EGX_PUBLIC_BETA_QUOTE")
    assert b["session"] == "2026-10-04" and b["close"] == "126.05" and b["open"] is not None and b["value_traded"] is not None
    assert b["source_date_label"] == "lastTradeDate=2026-10-04T00:00:00;writeTime=202610051535"
    assert s["price_basis"] == "UNKNOWN"
    for isin in (COMI, CCAP, HRHO, EGBE):
        (i,) = _issue(store, "SESSION_LABEL_UNVERIFIED", isin)
        assert i["severity"] == "BLOCKING" and json.loads(i["evidence"])["writeTime"] == "202610051535"


def test_yahoo_null_and_latest_rows_not_staged_and_adj_close_kept_separate(store, imported):
    (s,) = _series(store, "YAHOO_CHART")
    bars = {b["session"]: b for b in _bars(store, "YAHOO_CHART")}
    assert s["price_basis"] == "PROVIDER_ADJUSTED"
    assert set(bars) == {"2021-01-03", "2021-01-04", "2026-10-01", "2026-10-04"}      # 2024-05-01 null row and 2026-10-05 latest row absent
    b = bars["2021-01-03"]
    assert round(float(b["close"]), 4) == 29.4783 and round(float(b["adj_close"]), 4) == 26.1669 and b["close"] != b["adj_close"]
    (nul,) = _issue(store, "NULL_ROWS_QUARANTINED")
    assert json.loads(nul["evidence"])["sessions_sample"] == ["2024-05-01"] and nul["severity"] == "WARNING"
    (lat,) = _issue(store, "LATEST_ROW_QUARANTINED")
    assert lat["session"] == "2026-10-05" and json.loads(lat["evidence"])["close"] is None
    payload = json.loads(s["payload"])
    assert {a["type"] for a in payload["provider_actions"]} == {"dividend", "split"}


def test_yahoo_latest_row_with_values_is_still_quarantined_and_granularity_enforced():
    base = json.loads((FIX / "backfill_samples" / "yahoo_COMI.CA.json").read_text())
    r = base["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    for k in q:                                          # give the latest (null) row real-looking values: it must still not be staged
        q[k][-1] = 1.0
    r["indicators"]["adjclose"][0]["adjclose"][-1] = 1.0
    p = pilot.parse_yahoo(base, isin=COMI, fetched_at=None, source_url=None, raw_sha256="x", raw_verified=False)
    assert date(2026, 10, 5) not in {b.session for b in p.series.bars}
    assert [i.kind for i in p.issues if i.kind == "LATEST_ROW_QUARANTINED"] and not any(i.kind == "NULL_ROWS_QUARANTINED" and "2026-10-05" in str(i.evidence) for i in p.issues)
    r["meta"]["dataGranularity"] = "1wk"
    rej = pilot._Rejects()
    assert pilot.parse_yahoo(base, isin=COMI, fetched_at=None, source_url=None, raw_sha256="x", raw_verified=False, rej=rej) is None
    assert rej.by_reason["yahoo:granularity_not_1d"] == 1


def test_stale_quote_metadata_never_staged_as_price(store, imported):
    (i,) = _issue(store, "STALE_QUOTE_METADATA")
    ev = json.loads(i["evidence"])
    assert ev["regularMarketPrice"] == 81.2 and ev["regularMarketTime_date"].startswith("2024-07-23") and ev["fetched_at"].startswith("2026-10-05")
    assert "81.2" not in {b["close"] for b in _bars(store, "YAHOO_CHART")}


def test_basis_incompatible_comi_2021_01_03(store, imported):
    (i,) = _issue(store, "BASIS_INCOMPATIBLE")
    ev = json.loads(i["evidence"])
    assert i["severity"] == "BLOCKING" and i["session"] == "2021-01-03"
    assert (round(float(ev["kaggle_close"]), 4), round(float(ev["yahoo_close"]), 4), round(float(ev["yahoo_adj_close"]), 4)) == (27.4563, 29.4783, 26.1669)
    (k,) = _series(store, KAGGLE)
    assert k["price_basis"] == "UNKNOWN" and k["source_symbol"] == "COMI"
    assert json.loads(k["payload"])["licence"] == "CC0: Public Domain"


def test_kaggle_zip_inventory_not_executed_and_unmapped_not_staged(store, imported):
    (inv,) = imported["kaggle"]
    assert inv["dataset"] == "mahmoudalrefaey/egx-egyptian-stocks-2021-2026" and inv["licence"] == "CC0: Public Domain"
    assert inv["publisher_last_updated"] and len(inv["zip_sha256"]) == 64
    assert inv["n_files"] == 4 and inv["n_csv"] == 2 and inv["n_csv_parsed"] == 2 and inv["n_not_executed"] == 1
    assert inv["not_executed"][0]["name"].endswith("evil.py") and inv["not_executed"][0]["flag"] == "NOT_EXECUTED"
    assert inv["n_unmapped_not_staged"] == 1 and inv["unmapped_tickers"] == ["ZZZZ"] and inv["n_series_staged"] == 1


def test_usd_currency_preserved_and_admission_reason(store, imported):
    (s,) = _series(store, "EGX_PUBLIC_BETA_QUOTE", EGBE)
    assert s["currency"] == "USD"
    d = admission_report(store, [EGBE], now=NOW, calendar=EgxCalendar.load())[0]
    assert not d.admitted and "CURRENCY:USD" in d.reasons


def test_ohlc_range_flag():
    ok = StagedBar(date(2026, 1, 1), "10", None, "9.9", "10.1", "9.8")
    bad = StagedBar(date(2026, 1, 2), "11", None, "9.9", "10.1", "9.8")          # arithmetic fixture for the flag rule only
    assert not pilot.ohlc_violation(ok) and pilot.ohlc_violation(bad)
    assert not pilot.ohlc_violation(StagedBar(date(2026, 1, 1), "10.0000001", None, "9.9", "10", "9.8"))     # within 1e-6 relative


def test_idempotent_and_nothing_admitted(store, pdir):
    first = pilot.import_pilot(store, pdir)
    counts = lambda: [store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("staged_series", "staged_bars", "staged_issues")]  # noqa: E731
    before = counts()
    second = pilot.import_pilot(store, pdir)
    assert counts() == before and second["series_new"] == {} and second["bars_new"] == 0 and second["issues"]["new"] == 0
    assert first["series_new"] == second["series_seen"]
    cal = EgxCalendar.load()
    decisions = admission_report(store, [COMI, CCAP, HRHO, EGBE], now=NOW, calendar=cal)
    assert decisions and not any(d.admitted for d in decisions)
    assert all(s["admission"] == "RESEARCH_ONLY" for s in series_rows(store))


def test_raw_hash_verification_and_mismatch_is_blocking(store, pdir):
    sha = "85da10584c6c555c1471b4d3a547db8175294111dfcc21d15c1d54ff4f0d1b25"
    raw = pdir / "captures" / "20261005T132742879527Z" / "raw"
    raw.mkdir()
    (raw / f"{sha}.json").write_text("{\"tampered\": true}")
    summary = pilot.import_pilot(store, pdir)
    assert summary["raw_verification"]["by_status"]["MISMATCH"] == 1
    assert [i["severity"] for i in _issue(store, "RAW_HASH_MISMATCH")] == ["BLOCKING"]
    assert summary["raw_verification"]["by_status"]["OK"] == 1        # the Yahoo JSON hashes to the recorded value


def test_register_snapshot_securities(store, pdir):
    assert pilot.register_snapshot_securities(store, pdir) == 4
    assert pilot.register_snapshot_securities(store, pdir) == 0
    v = version_on(store, "egx:" + COMI, date(2026, 10, 4))
    assert v and v.ticker == "COMI" and v.currency == "EGP" and v.valid_from == date(2026, 10, 4) and v.origin.value == "REAL"
    assert version_on(store, "egx:" + COMI, date(2026, 10, 3)) is None            # a current snapshot is never back-dated
    assert version_on(store, "egx:" + EGBE, date(2026, 10, 4)).currency == "USD"


def test_register_snapshot_securities_isin_filter(store, pdir):
    assert pilot.register_snapshot_securities(store, pdir, {COMI, "EGS000000000"}) == 1
    assert version_on(store, "egx:" + COMI, date(2026, 10, 4)) and version_on(store, "egx:" + CCAP, date(2026, 10, 4)) is None
    assert pilot.register_snapshot_securities(store, pdir, set()) == 0
    assert pilot.register_snapshot_securities(store, pdir) == 3


def test_coverage_manifest_and_writers(store, pdir, tmp_path):
    pilot.import_pilot(store, pdir)
    pilot.register_snapshot_securities(store, pdir)
    rows = pilot.coverage_manifest(store, [COMI, "EGS000000000"], now=NOW, calendar=EgxCalendar.load())
    comi, missing = rows
    assert comi["ticker"] == "COMI" and comi["currency"] == "EGP" and not comi["admitted"]
    assert comi["expected_last_completed_session"] == "2026-10-05" and comi["best_last_session"] == "2026-10-04" and comi["sessions_behind"] == 1
    assert {s["source"] for s in comi["series"]} == {"EGX_PUBLIC_BETA", "EGX_PUBLIC_BETA_QUOTE", "YAHOO_CHART", KAGGLE}
    # the date conflict is the quote's (stale label), so it no longer blocks the history series; other blockers remain
    assert not any(r.startswith("ISSUE:DATE_CONFLICT") for r in comi["reasons"])
    assert any(r.startswith("CALENDAR_UNVERIFIED") for r in comi["reasons"]) and any(r.startswith("PERMISSION") for r in comi["reasons"])
    egx_hist = [s for s in comi["series"] if s["source"] == "EGX_PUBLIC_BETA"][0]
    assert egx_hist["last_session"] == "2026-10-04" and egx_hist["sessions_behind"] == 1
    assert comi["history_last_session"] == "2026-10-04" and comi["history_sessions_behind"] == 1
    assert missing["reasons"] == ["NO_STAGED_DATA"] and missing["series"] == []
    pilot.write_coverage(rows, tmp_path / "c.json", tmp_path / "c.csv")
    assert json.loads((tmp_path / "c.json").read_text())[0]["isin"] == COMI
    assert (tmp_path / "c.csv").read_text().splitlines()[0].startswith("isin,ticker")


def test_real_daily_report_over_pilot_abstains_with_research_only_reasons(tmp_path, pdir):
    """End to end: staged pilot data never becomes a price; every card abstains, says why, and the saved report renders
    (regression: the research-only block once shadowed the report variable in the Markdown renderer)."""
    from egxlab import pipeline
    from egxlab.config import load_settings
    from egxlab.db.store import Store

    st = load_settings(home=tmp_path / "home", mode="real")
    s = Store.open(st.db_path)
    try:
        pilot.import_pilot(s, pdir)
        assert pilot.register_snapshot_securities(s, pdir, isins={COMI, EGBE}) == 2
        r = pipeline.run_daily(s, st, as_of=date(2026, 10, 5), issued_at=NOW)
        cards = {c["isin"] if "isin" in c else c["security_id"]: c for c in r.report.body["cards"]}
        assert len(cards) == 2 and all(c["action"] == "ABSTAIN" for c in cards.values())
        for c in cards.values():
            assert c["price"] is None and c["research_only"]["label"].startswith("RESEARCH_ONLY")
            assert any(f.startswith("NOT_ADMITTED") for f in c["coverage_flags"])
        md = Path(r.paths["md"]).read_text(encoding="utf-8")
        assert "blocked: ISSUE:DATE_CONFLICT@2026-10-04" not in md and "blocked: CURRENCY:USD" in md
        assert "(PROVISIONAL count: calendar CONFLICT; uncertain session status on 2026-10-06, 2026-10-08)" not in md  # range Oct 4..5 touches neither
        assert "(PROVISIONAL count: calendar CONFLICT)" in md and "blocked: CALENDAR_UNVERIFIED:CONFLICT" in md
        assert any(f.startswith("STAGED_SOURCES") for f in r.report.body["coverage"]["flags"])
        assert pipeline.verify_report(s, r.report.report_id, Path(r.paths["json"])) == []
    finally:
        s.close()


def _with_raw_page(pdir, mutate=None):
    """Wrap the real market-watch records in a page named by its sha256 and point the fixture snapshot rows at it."""
    import csv
    import hashlib
    cap = pdir / "captures" / "20261005T132742879527Z"
    recs = json.loads((FIX / "raw_market_watch_records.json").read_text(encoding="utf-8"))["records"]
    body = json.dumps({"data": {"data": recs, "totalCount": len(recs)}, "success": True}, ensure_ascii=False).encode("utf-8")
    sha = hashlib.sha256(body).hexdigest()
    (cap / "raw").mkdir(exist_ok=True)
    (cap / "raw" / f"{sha}.json").write_bytes(body)
    for name in ("current_market_observations.csv", "current_security_mapping.csv"):
        f = cap / name
        rows = list(csv.DictReader(f.open(encoding="utf-8-sig")))
        for r in rows:
            r["raw_sha256"] = sha
            if mutate and name == "current_market_observations.csv":
                mutate(r)
        with f.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return sha


def test_snapshot_rows_reproduce_from_raw_page_and_identity_cites_it(store, pdir):
    sha = _with_raw_page(pdir)
    s = pilot.import_pilot(store, pdir)
    assert s["raw_verification"]["by_status"].get("OK", 0) >= 1
    assert not _issue(store, "RAW_PARSE_MISMATCH")
    q = _series(store, "EGX_PUBLIC_BETA_QUOTE")[0]
    assert json.loads(q["payload"])["raw_verified"] is True
    pilot.register_snapshot_securities(store, pdir, isins={COMI})
    v = version_on(store, "egx:" + COMI, date(2026, 10, 4))
    obs = store.conn.execute("SELECT payload FROM observations WHERE observation_id=?", (v.observation_id,)).fetchone()
    assert obs and json.loads(obs[0])["content_hash"] == sha


def test_parsed_row_differing_from_raw_page_is_blocking(store, pdir):
    def tamper(r):
        if r["isin"] == COMI:
            r["closePrice"] = "126.99"            # the history value, not what the raw page says
    _with_raw_page(pdir, tamper)
    pilot.import_pilot(store, pdir)
    iss = _issue(store, "RAW_PARSE_MISMATCH")
    assert iss and iss[0]["severity"] == "BLOCKING" and "closePrice" in iss[0]["detail"]
    d = admission_report(store, [COMI], now=NOW, calendar=EgxCalendar.load())[0]
    assert any(r.startswith("ISSUE:RAW_PARSE_MISMATCH") for r in d.reasons)


def test_snapshot_identity_does_not_cover_older_history(store, pdir):
    _with_raw_page(pdir)
    pilot.import_pilot(store, pdir)
    pilot.register_snapshot_securities(store, pdir, isins={COMI})
    d = admission_report(store, [COMI], now=NOW, calendar=EgxCalendar.load())[0]
    assert any(r.startswith("IDENTITY:no dated identity evidence covering") for r in d.reasons), d.reasons
    assert any(r.startswith("CALENDAR_UNVERIFIED") for r in d.reasons) and d.provisional
