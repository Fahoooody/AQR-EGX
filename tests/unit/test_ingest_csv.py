from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone

import pytest

from egxlab import contracts as C
from egxlab.identity import master as M
from egxlab.ingest import csv_import as CI
from egxlab.ingest.coverage import coverage_report
from egxlab.marketdata import bars_asof

RETRIEVED = "2026-01-05T09:30:00+02:00"
PROV = {"origin": "FIXTURE", "source_identity": "unit-test fixture", "retrieved_at": RETRIEVED, "published_at_policy": "unknown",
        "retention_basis": "test data", "default_currency": "EGP"}
PHDR = "security_ref,date,open,high,low,close,volume\n"


def write(tmp_path, name, text, prov=PROV):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    if prov is not None:
        (tmp_path / f"{name}.provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    return p


@pytest.fixture
def sec(store):
    for sid, t, en, ar in (("S1", "AAA", "Alpha Co", "ألفا"), ("S2", "BBB", "Beta Co", "بيتا")):
        M.add_version(store, C.SecurityVersion(security_id=sid, valid_from=date(2025, 1, 1), ticker=t, name_en=en, name_ar=ar,
                                               origin=C.Origin.FIXTURE))
    return store


def n(store, table):
    return store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_refuses_missing_provenance(sec, tmp_path):
    p = write(tmp_path, "prices.csv", PHDR + "AAA,2025-12-28,1,2,1,2,10\n", prov=None)
    with pytest.raises(CI.ProvenanceError):
        CI.import_csv(sec, p, "prices")
    assert n(sec, "price_bars") == 0 and n(sec, "observations") == 0


@pytest.mark.parametrize("patch", [{"retrieved_at": "2026-01-05T09:30:00"}, {"retention_basis": ""}, {"origin": "WHATEVER"},
                                   {"published_at_policy": "sometimes"}, {"source_identity": None}])
def test_refuses_invalid_provenance(sec, tmp_path, patch):
    p = write(tmp_path, "prices.csv", PHDR + "AAA,2025-12-28,1,2,1,2,10\n", prov={**PROV, **patch})
    with pytest.raises(CI.ProvenanceError):
        CI.import_csv(sec, p, "prices")
    assert n(sec, "price_bars") == 0


def test_header_block_provenance(sec, tmp_path):
    hdr = "".join(f"# {k}: {v}\n" for k, v in PROV.items())
    p = write(tmp_path, "prices.csv", hdr + PHDR + "AAA,2025-12-28,1,2,1,2,10\n", prov=None)
    rep = CI.import_csv(sec, p, "prices")
    assert rep.counts["inserted"] == 1 and rep.origin == "FIXTURE"


def test_price_import_outcomes_and_coverage(sec, tmp_path):
    rows = ["AAA,2025-12-28,10,11,9,10.5,100", "AAA,2025-12-29,10.5,11,10,10.8,120", "AAA,2025-12-30,10.8,11,10,10.9,90",
            "BBB,2025-12-28,5,6,4,5.5,10", "BBB,2025-12-30,5.5,6,5,5.8,10",
            "ZZZ,2025-12-29,1,1,1,1,1",                      # unknown security
            "AAA,29/12/2025,1,1,1,1,1",                      # ambiguous date
            "AAA,2025-12-31,1,2,1,2,1,",                     # fine (extra trailing field ignored)
            "BBB,2025-12-31,5,4,6,5,1",                      # OHLC inconsistent
            "AAA,2025-12-31,1.000,2,1,2,1"]                  # duplicate identical-ish of the row above (value differs only by format)
    p = write(tmp_path, "prices.csv", PHDR + "\n".join(rows) + "\n")
    rep = CI.import_csv(sec, p, "prices")
    assert rep.rows_read == len(rows)
    assert rep.counts["inserted"] == 6 and rep.counts["quarantined"] == 3 and rep.counts["duplicate_rows_collapsed"] == 1
    reasons = " | ".join(q["reason"] for q in sec.quarantined())
    assert "unknown security" in reasons and "ambiguous date" in reasons and "OHLC" in reasons
    assert len(rep.quarantine_ids) == 3
    cov = rep.coverage
    assert cov["S1"]["n_expected"] == 4 and cov["S1"]["n_bars"] == 4
    # BBB: observed calendar has 12-28,12-29,12-30,12-31; BBB has bars 12-28 and 12-30 only
    assert cov["S2"]["missing_sessions"] == ["2025-12-29", "2025-12-31"] and cov["S2"]["pct"] == 50.0
    full = {c.security_id: c for c in coverage_report(sec, date(2025, 12, 1), date(2025, 12, 31))}
    assert full["S2"].pct == 50.0 and full["S2"].last_bar == date(2025, 12, 30) and full["S2"].stale_sessions == 1
    assert [(g.start, g.n_sessions) for g in full["S2"].gaps] == [(date(2025, 12, 29), 1), (date(2025, 12, 31), 1)]


def test_currency_unit_number_quarantine(sec, tmp_path):
    hdr = "security_ref,date,open,high,low,close,volume,currency,unit\n"
    rows = ["AAA,2025-12-28,1,2,1,2,10,USD,", "AAA,2025-12-29,100,200,100,200,10,EGP,piasters", "AAA,2025-12-30,1,2,1,\"1,5\",10,EGP,",
            "AAA,2025-12-31,1,2,1,2,10,EGP,EGP"]
    rep = CI.import_csv(sec, write(tmp_path, "p.csv", hdr + "\n".join(rows) + "\n"), "prices")
    assert rep.counts["inserted"] == 1 and rep.counts["quarantined"] == 3
    r = " | ".join(q["reason"] for q in sec.quarantined())
    assert "unsupported currency" in r and "ambiguous unit" in r and "ambiguous number" in r
    # missing currency with no default is ambiguous too
    prov = {k: v for k, v in PROV.items() if k != "default_currency"}
    rep2 = CI.import_csv(sec, write(tmp_path, "q.csv", PHDR + "AAA,2025-12-28,1,2,1,2,10\n", prov=prov), "prices")
    assert rep2.counts["quarantined"] == 1 and "ambiguous currency" in sec.quarantined()[-1]["reason"]


def test_ambiguous_security_quarantined(sec, tmp_path):
    M.add_version(sec, C.SecurityVersion(security_id="S3", valid_from=date(2025, 1, 1), ticker="CCC", name_en="Alpha Co", origin=C.Origin.FIXTURE))
    rep = CI.import_csv(sec, write(tmp_path, "p.csv", PHDR + "Alpha Co,2025-12-28,1,2,1,2,10\nAAA,2025-12-28,1,2,1,2,10\n"), "prices")
    assert rep.counts["inserted"] == 1 and rep.counts["quarantined"] == 1 and "ambiguous security" in sec.quarantined()[0]["reason"]


def test_reimport_idempotent(sec, tmp_path):
    p = write(tmp_path, "prices.csv", PHDR + "AAA,2025-12-28,1,2,1,2,10\nZZZ,2025-12-28,1,2,1,2,10\nAAA,2025-12-29,1,2,1,2,10\n")
    r1 = CI.import_csv(sec, p, "prices")
    state = {t: n(sec, t) for t in ("price_bars", "observations", "quarantine")}
    r2 = CI.import_csv(sec, p, "prices")
    assert r1.counts["inserted"] == 2 and r2.counts["inserted"] == 0 and r2.counts["unchanged"] == 2
    assert r1.observation_id == r2.observation_id and r1.quarantine_ids == r2.quarantine_ids
    assert {t: n(sec, t) for t in state} == state


def test_revision_creates_new_version(sec, tmp_path):
    p1 = write(tmp_path, "a.csv", PHDR + "AAA,2025-12-28,10,11,9,10.5,100\n")
    CI.import_csv(sec, p1, "prices")
    cutoff = datetime.now(timezone.utc)
    while datetime.now(timezone.utc) <= cutoff:     # coarse clocks (Windows ~15 ms): the revision must be recorded strictly later
        time.sleep(0.001)
    p2 = write(tmp_path, "b.csv", PHDR + "AAA,2025-12-28,10,11,9,10.7,100\n", prov={**PROV, "retrieved_at": "2026-01-06T09:30:00+02:00"})
    rep = CI.import_csv(sec, p2, "prices")
    assert rep.counts["revised"] == 1 and rep.counts["inserted"] == 0
    rows = sec.conn.execute("SELECT version, close FROM price_bars ORDER BY version").fetchall()
    assert [(r[0], r[1]) for r in rows] == [(1, "10.5"), (2, "10.7")]
    assert float(bars_asof(sec, cutoff).iloc[0]["close"]) == 10.5          # earlier knowledge unchanged
    assert float(bars_asof(sec, None).iloc[0]["close"]) == 10.7


def test_available_at_policy(sec, tmp_path):
    prov = {**PROV, "published_at_policy": "column:pub_time"}
    hdr = "security_ref,date,open,high,low,close,volume,pub_time\n"
    rows = ["AAA,2025-12-28,1,2,1,2,10,2025-12-28T15:00:00+02:00",        # certified
            "AAA,2025-12-29,1,2,1,2,10,",                                  # blank -> conservative
            "AAA,2025-12-30,1,2,1,2,10,2026-02-01T00:00:00+02:00",         # after retrieval -> quarantine
            "AAA,2025-12-31,1,2,1,2,10,2025-12-30T12:00:00+02:00",         # before session -> quarantine
            "BBB,2025-12-28,1,2,1,2,10,2025-12-28T15:00:00"]               # naive -> quarantine
    rep = CI.import_csv(sec, write(tmp_path, "p.csv", hdr + "\n".join(rows) + "\n", prov=prov), "prices")
    assert rep.counts["inserted"] == 2 and rep.counts["quarantined"] == 3
    av = {r[0]: r[1] for r in sec.conn.execute("SELECT session, available_at FROM price_bars")}
    assert av["2025-12-28"] == "2025-12-28T15:00:00+02:00"
    assert av["2025-12-29"] == datetime.fromisoformat(RETRIEVED).isoformat()
    # a policy naming a column that is absent is refused outright
    with pytest.raises(CI.ProvenanceError):
        CI.import_csv(sec, write(tmp_path, "q.csv", PHDR + "AAA,2025-12-28,1,2,1,2,10\n", prov=prov), "prices")


def test_securities_import(store, tmp_path):
    hdr = "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,status,aliases\n"
    rows = ["S9,2025-01-01,,ZZZ,,Zed Co,زد,LISTED,Zed;زيد", "S9,2025-01-01,2025-02-01,YYY,,Other,,LISTED,",   # same key, different -> quarantine
            ",2025-01-01,,NOID,,No Id,,LISTED,", "S8,2025-01-01,,WWW,,Dup Overlap,,LISTED,"]
    rep = CI.import_csv(store, write(tmp_path, "s.csv", hdr + "\n".join(rows) + "\n"), "securities")
    assert rep.counts["inserted"] == 2 and rep.counts["quarantined"] == 2
    assert M.resolve(store, "زيد", date(2025, 3, 1)).security_id == "S9"
    again = CI.import_csv(store, tmp_path / "s.csv", "securities")
    assert again.counts["inserted"] == 0 and again.counts["unchanged"] == 2


def test_corporate_actions_and_rules(sec, tmp_path):
    hdr = "action_id,security_ref,action_type,ex_date,ratio_new,ratio_old,cash_per_share\n"
    rows = ["ca1,AAA,STOCK_SPLIT,2025-06-01,2,1,", "ca2,AAA,CASH_DIVIDEND,2025-06-02,,,0.5", "ca3,NOPE,CASH_DIVIDEND,2025-06-02,,,0.5",
            "ca4,AAA,STOCK_SPLIT,2025-06-03,,,", "ca5,AAA,CASH_DIVIDEND,06/02/2025,,,0.5"]
    rep = CI.import_csv(sec, write(tmp_path, "ca.csv", hdr + "\n".join(rows) + "\n"), "corporate_actions")
    assert rep.counts["inserted"] == 2 and rep.counts["quarantined"] == 3
    ca = sec.get(C.CorporateAction, "ca1")
    assert ca.security_id == "S1" and ca.share_factor == 2 and ca.origin == C.Origin.FIXTURE
    # same id, different content -> quarantined, original untouched
    rep2 = CI.import_csv(sec, write(tmp_path, "ca2.csv", hdr + "ca1,AAA,STOCK_SPLIT,2025-06-01,3,1,\n"), "corporate_actions")
    assert rep2.counts["quarantined"] == 1 and sec.get(C.CorporateAction, "ca1").share_factor == 2

    rh = "rule_id,rule_type,scope,value_json,effective_from,notes\n"
    rr = ['r1,LOT_SIZE,sim,"{""lot"": 1}",2025-01-01,demo assumption', 'r2,LOT_SIZE,sim,not-json,2025-01-01,', 'r3,BOGUS,sim,"{}",2025-01-01,']
    rep3 = CI.import_csv(sec, write(tmp_path, "r.csv", rh + "\n".join(rr) + "\n"), "market_rules")
    assert rep3.counts["inserted"] == 1 and rep3.counts["quarantined"] == 2
    assert sec.get(C.MarketRuleVersion, "r1").value == {"lot": 1}


def test_ledger_import(sec, tmp_path):
    hdr = "event_id,account_id,event_type,event_date,security_ref,quantity,price,amount,fees\n"
    rows = ["e1,acct,CASH_DEPOSIT,2025-12-01,,,,1000,", "e2,acct,BUY_FILL,2025-12-02,AAA,100,10.5,,5.25", "e3,acct,BUY_FILL,2025-12-02,NOPE,1,1,,",
            "e4,acct,BUY_FILL,2025-12-02,AAA,0,10,,"]
    prov = {**PROV, "origin": "MANUAL"}
    p = write(tmp_path, "l.csv", hdr + "\n".join(rows) + "\n", prov=prov)
    got: list[C.LedgerEvent] = []
    with pytest.raises(CI.ImportRefused):
        CI.import_csv(sec, p, "ledger")
    rep = CI.import_csv(sec, p, "ledger", ledger_sink=lambda e: got.append(e) or True)
    assert rep.counts["inserted"] == 2 and rep.counts["quarantined"] == 2
    assert [e.event_id for e in got] == ["e1", "e2"] and got[1].security_id == "S1" and str(got[1].fees) == "5.25"
    with pytest.raises(CI.ProvenanceError):                                    # owner ledger can't claim REAL
        CI.import_csv(sec, write(tmp_path, "l2.csv", hdr, prov={**PROV, "origin": "REAL"}), "ledger", ledger_sink=lambda e: True)


def test_schema_errors(sec, tmp_path):
    with pytest.raises(CI.CsvSchemaError):
        CI.import_csv(sec, write(tmp_path, "x.csv", "security_ref,date,close\nAAA,2025-12-28,1\n"), "prices")
    with pytest.raises(CI.CsvSchemaError):
        CI.import_csv(sec, write(tmp_path, "y.csv", PHDR), "nonsense")
