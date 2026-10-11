"""D5 (independent audit of 615c09a): ``egxlab import`` imported a helper that no longer exists, so every CSV import raised
``ImportError`` before a file was opened. The ledger kind now goes through the supported owner-entry boundary
(``ops.entry.append_imported_event``): the effective-ledger rebuild check, origin/mode scope, the store transaction and the
hash-chained writer; re-importing the same file writes nothing and an event id reused with different content is refused.
Synthetic temporary homes only (FIXTURE/MANUAL provenance); no real import."""
from __future__ import annotations

import json
from decimal import Decimal as D

import pytest

from egxlab import cli
from egxlab import contracts as C
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ledger import writer as lw

PROV = {"origin": "FIXTURE", "source_identity": "unit-test fixture", "retrieved_at": "2026-01-05T09:30:00+02:00",
        "published_at_policy": "unknown", "retention_basis": "test data", "default_currency": "EGP"}
SEC_HDR = "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases\n"
LED_HDR = "event_id,lane,account_id,event_type,event_date,security_ref,quantity,price,amount,fees\n"
LEDGER_ROWS = ["imp:1,ACTUAL,main,CASH_DEPOSIT,2025-12-01,,,,1000,", "imp:2,ACTUAL,main,BUY_FILL,2025-12-02,AAA,100,10.5,,5.25"]


def _write(tmp_path, name, text, prov=PROV):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    (tmp_path / f"{name}.provenance.json").write_text(json.dumps(prov), encoding="utf-8")
    return p


def _run(capsys, home, mode, *args) -> dict:
    cli.main(["--mode", mode, "--home", str(home), "import", *args])
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def demo_home(tmp_path, capsys):
    h = tmp_path / "home"
    load_settings(None, home=h, mode="demo")
    p = _write(tmp_path, "securities.csv", SEC_HDR + "T1,2025-01-01,,AAA,,Alpha Co,,I1,Banks,EGP,LISTED,\n", prov=PROV)
    assert _run(capsys, h, "demo", str(p), "--kind", "securities")["counts"]["inserted"] == 1
    return h


def _events(home, mode="demo"):
    with Store.open(load_settings(None, home=home, mode=mode).db_path) as s:
        return lw.events(s, C.Lane.ACTUAL, "main"), lw.verify_chain(s)


def test_cli_imports_a_non_ledger_csv_without_the_removed_helper(tmp_path, capsys, demo_home):
    # reproduction: cmd_import did `from egxlab.ops.entry import _append_once` and raised ImportError for every kind
    hdr = "security_ref,date,open,high,low,close,volume\n"
    p = _write(tmp_path, "prices.csv", hdr + "AAA,2025-12-28,10,11,9,10.5,1000\n")
    rep = _run(capsys, demo_home, "demo", str(p), "--kind", "prices")
    assert rep["kind"] == "prices" and rep["counts"]["inserted"] == 1 and rep["counts"]["quarantined"] == 0
    again = _run(capsys, demo_home, "demo", str(p), "--kind", "prices")           # re-import of an identical file is a no-op
    assert again["counts"]["inserted"] == 0 and again["counts"]["unchanged"] == 1


def test_cli_imports_a_supported_ledger_file_through_the_ledger_writer(tmp_path, capsys, demo_home):
    p = _write(tmp_path, "ledger.csv", LED_HDR + "\n".join(LEDGER_ROWS) + "\n", prov={**PROV, "origin": "MANUAL"})
    rep = _run(capsys, demo_home, "demo", str(p), "--kind", "ledger")
    assert rep["counts"]["inserted"] == 2 and rep["counts"]["quarantined"] == 0
    evs, chain = _events(demo_home)
    assert [e.event_id for e in evs] == ["imp:1", "imp:2"] and chain == (True, None)
    assert evs[1].security_id == "T1" and evs[1].quantity == D(100) and evs[1].origin == C.Origin.MANUAL


def test_reimporting_the_same_ledger_file_appends_nothing(tmp_path, capsys, demo_home):
    p = _write(tmp_path, "ledger.csv", LED_HDR + "\n".join(LEDGER_ROWS) + "\n", prov={**PROV, "origin": "MANUAL"})
    _run(capsys, demo_home, "demo", str(p), "--kind", "ledger")
    before = _events(demo_home)
    rep = _run(capsys, demo_home, "demo", str(p), "--kind", "ledger")
    assert rep["counts"]["inserted"] == 0 and rep["counts"]["unchanged"] == 2 and rep["counts"]["quarantined"] == 0
    assert _events(demo_home) == before                                             # same rows, same recorded_at, same chain


def test_the_same_event_id_with_different_content_is_refused_and_nothing_is_written(tmp_path, capsys, demo_home):
    p = _write(tmp_path, "ledger.csv", LED_HDR + "\n".join(LEDGER_ROWS) + "\n", prov={**PROV, "origin": "MANUAL"})
    _run(capsys, demo_home, "demo", str(p), "--kind", "ledger")
    before = _events(demo_home)
    changed = [LEDGER_ROWS[0], "imp:2,ACTUAL,main,BUY_FILL,2025-12-02,AAA,100,99.9,,5.25"]
    p2 = _write(tmp_path, "ledger2.csv", LED_HDR + "\n".join(changed) + "\n", prov={**PROV, "origin": "MANUAL"})
    rep = _run(capsys, demo_home, "demo", str(p2), "--kind", "ledger")
    assert rep["counts"]["inserted"] == 0 and rep["counts"]["unchanged"] == 1 and rep["counts"]["quarantined"] == 1
    assert _events(demo_home) == before
    with Store.open(load_settings(None, home=demo_home, mode="demo").db_path) as s:
        [q] = s.conn.execute("SELECT reason FROM quarantine").fetchall()
    assert "different content" in q[0] and "imp:2" in q[0]


def test_an_invalid_row_is_rejected_and_the_good_rows_still_import(tmp_path, capsys, demo_home):
    rows = [LEDGER_ROWS[0],
            "imp:3,ACTUAL,main,SELL_FILL,2025-12-03,AAA,500,11,,2",       # sells more than is held: the ledger would not rebuild
            "imp:4,ACTUAL,main,BUY_FILL,2025-12-03,AAA,0,10,,",          # zero quantity: invalid fill
            "imp:5,ACTUAL,main,CASH_DEPOSIT,2025-12-03,,,,250,"]
    p = _write(tmp_path, "ledger.csv", LED_HDR + "\n".join(rows) + "\n", prov={**PROV, "origin": "MANUAL"})
    rep = _run(capsys, demo_home, "demo", str(p), "--kind", "ledger")
    assert rep["counts"]["inserted"] == 2 and rep["counts"]["quarantined"] == 2
    evs, chain = _events(demo_home)
    assert [e.event_id for e in evs] == ["imp:1", "imp:5"] and chain == (True, None)


def test_the_effective_ledger_check_and_origin_scope_apply_to_imports(tmp_path, capsys):
    h = tmp_path / "realhome"
    load_settings(None, home=h, mode="real")
    # real mode admits REAL/MANUAL events only: a FIXTURE-origin ledger file is refused row by row (it would never count)
    p = _write(tmp_path, "ledger.csv", LED_HDR + LEDGER_ROWS[0] + "\n", prov={**PROV, "origin": "FIXTURE"})
    rep = _run(capsys, h, "real", str(p), "--kind", "ledger")
    assert rep["counts"]["inserted"] == 0 and rep["counts"]["quarantined"] == 1
    p2 = _write(tmp_path, "ledger2.csv", LED_HDR + LEDGER_ROWS[0] + "\n", prov={**PROV, "origin": "MANUAL"})
    assert _run(capsys, h, "real", str(p2), "--kind", "ledger")["counts"]["inserted"] == 1
    # the paper lane is written by the daily run, never by an owner CSV
    p3 = _write(tmp_path, "paper.csv", LED_HDR + "imp:p,PAPER,paper:x,CASH_DEPOSIT,2025-12-01,,,,1000,\n",
                prov={**PROV, "origin": "MANUAL"})
    assert _run(capsys, h, "real", str(p3), "--kind", "ledger")["counts"]["quarantined"] == 1


def test_append_imported_event_is_one_transaction_and_idempotent(tmp_path):
    from egxlab.ops.entry import append_imported_event

    st = load_settings(None, home=tmp_path / "h", mode="demo")
    with Store.open(st.db_path) as s:
        ev = C.LedgerEvent(event_id="imp:x", lane=C.Lane.ACTUAL, account_id="main", event_type=C.LedgerEventType.CASH_DEPOSIT,
                           event_date=C.utcnow().date(), recorded_at=C.utcnow(), amount=D("10"), origin=C.Origin.MANUAL)
        assert append_imported_event(s, ev, "demo") is True
        later = ev.model_copy(update={"recorded_at": C.utcnow()})                   # a re-read of the same file
        assert append_imported_event(s, later, "demo") is False
        with pytest.raises(ValueError, match="different content"):
            append_imported_event(s, ev.model_copy(update={"amount": D("11")}), "demo")
        assert len(lw.events(s, C.Lane.ACTUAL, "main")) == 1 and lw.verify_chain(s) == (True, None)
