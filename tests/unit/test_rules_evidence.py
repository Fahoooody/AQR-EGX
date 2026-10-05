"""Rule evidence collection (never VERIFIED) and operator confirmation (verbatim quotes, hashed archive)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.discovery.transport import FixtureTransport
from egxlab.ingest import csv_import as CI
from egxlab.ops import rules_evidence as RE

URL = "https://ex.test/settle"
PAGE = ("<html><head><script>var t='T+9';</script></head><body><h1>Clearing</h1>"
        "<p>Settlement of listed equities on the Egyptian Exchange is <b>T+2</b> for all trades in the main market.\n"
        "The T+2 cycle applies from 25 February 2024.</p>"
        "<p>Same-day settlement is available only for licensed member firms.</p></body></html>")
Q = {"value_quote": "Settlement of listed equities on the Egyptian Exchange is T+2",
     "units_quote": "T+2 for all trades in the main market",
     "scope_quote": "for all trades in the main market",
     "effective_date_quote": "The T+2 cycle applies from 25 February 2024."}
HDR = "rule_id,rule_type,scope,value_json,effective_from,effective_to,adopted_at,published_at,verification,primary_source,notes,effective_from_basis\n"


@dataclass
class Env:
    root: Path
    evidence: Path
    public: Path
    checks: Path
    out: Path
    sha: str
    results: list


class _LiveStub:
    """A transport that claims REAL origin but replays fixtures (offline stand-in for HttpTransport)."""
    origin = C.Origin.REAL

    def __init__(self, inner):
        self.inner = inner

    def get(self, *a, **k):
        return self.inner.get(*a, **k)


def make_env(tmp_path, *, page: str = PAGE, basis: str | None = "placeholder", live: bool = False, value_json: str = '{"sessions": 2}',
             eff_from: str = "2024-01-01") -> Env:
    fx = tmp_path / "fx"
    fx.mkdir(parents=True)
    (fx / "a.json").write_text(json.dumps({"_note": "FIXTURE", "url": URL, "status": 200, "headers": {"content-type": "text/html"},
                                           "body": page}), encoding="utf-8")
    checks = tmp_path / "checks.json"
    checks.write_text(json.dumps({"checks": [{"rule_id": "r1", "url": URL, "phrases": ["T+2"]}]}), encoding="utf-8")
    public = tmp_path / "pub.csv"
    cols = HDR if basis is not None else HDR.replace(",effective_from_basis", "")
    tail = f",{basis}" if basis is not None else ""
    public.write_text(cols + f'r1,SETTLEMENT_LAG_SESSIONS,EGX:equities,"{value_json.replace(chr(34), chr(34) * 2)}",{eff_from},,,,UNVERIFIED,,research note{tail}\n',
                      encoding="utf-8")
    (tmp_path / "pub.csv.provenance.json").write_text(json.dumps({
        "dataset": "market_rules", "origin": "REAL", "source_id": "csv:owner", "source_identity": "research", "retrieved_at": "2026-10-05T12:00:00+03:00",
        "published_at_policy": "unknown", "retention_basis": "public pages", "default_currency": "EGP"}), encoding="utf-8")
    t = FixtureTransport(fx)
    ev = tmp_path / "evidence"
    res = RE.collect_evidence(json.loads(checks.read_text())["checks"], _LiveStub(t) if live else t, ev)
    return Env(tmp_path, ev, public, checks, tmp_path / "out" / "r1-verified.csv", res[0].sha256 or "", res)


def confirm(env: Env, **over):
    kw = dict(rule_id="r1", evidence=env.sha, effective_from=None, exception_quotes=[], public_csv=env.public, checks_path=env.checks,
              evidence_root=env.evidence, out=env.out, **Q)
    kw.update(over)
    return RE.confirm_rule(**kw)


# ------------------------------------------------------------------------------------------------ evidence collection
def test_phrase_match_is_candidate_only_and_raw_page_archived(tmp_path):
    env = make_env(tmp_path)
    r = env.results[0]
    assert r.status == "CANDIDATE"
    assert r.status != "VERIFIED" and "VERIFIED" not in {x.status for x in env.results}
    assert r.sha256 == hashlib.sha256(PAGE.encode()).hexdigest()
    arch = env.evidence / "r1" / f"{r.sha256}.html"
    assert arch.read_bytes() == PAGE.encode()                               # raw bytes, not extracted text
    side = json.loads((env.evidence / "r1" / f"{r.sha256}.json").read_text())
    assert side["url"] == URL and side["final_url"] == URL and side["http_status"] == 200 and side["sha256"] == r.sha256
    assert side["content_type"] == "text/html" and side["transport"] == "FIXTURE" and side["robots"] == "allowed" and side["retrieved_at"]
    cand = json.loads((env.evidence / "r1" / "candidates.json").read_text())
    assert cand["status"] == "CANDIDATE" and cand["transport"] == "FIXTURE" and cand["sha256"] == r.sha256
    offs = [p["offset"] for p in cand["passages"]]
    assert len(offs) == 2                                                    # both T+2 mentions; the one in <script> is excluded
    assert all("t+2" in p["text"] for p in cand["passages"]) and "settlement of listed equities" in cand["passages"][0]["text"]
    assert all(p["context_start"] <= p["offset"] < p["match_end"] <= p["context_end"] for p in cand["passages"])
    assert "T+9" not in json.dumps(cand["passages"])


def test_statuses_blocked_no_match_no_url_error_and_host_stop(tmp_path):
    fx = tmp_path / "fx"
    fx.mkdir()
    for name, url, body, extra in (("a", "https://ex.test/fees", "<p>Fee: EGP 3 per order</p>", {}),
                                   ("b", "https://ex.test/robots", "<p>20%</p>", {"robots": "disallow"}),
                                   ("c", "https://ex.test/forbidden", "denied", {"status": 403}),
                                   ("d", "https://ex.test/after403", "<p>20%</p>", {}),
                                   ("e", "https://other.test/boom", "x", {"error": "connect"})):
        (fx / f"{name}.json").write_text(json.dumps({"_note": "FIXTURE", "url": url, "status": 200, "headers": {"content-type": "text/html"},
                                                     "body": body, **extra}), encoding="utf-8")
    checks = [{"rule_id": "r2", "url": "https://ex.test/fees", "phrases": ["0.1%", "EGP 2"]},
              {"rule_id": "r3", "url": "https://ex.test/robots", "phrases": ["20%"]},
              {"rule_id": "r4", "url": None, "phrases": [], "note": "none"},
              {"rule_id": "r5", "url": "https://ex.test/forbidden", "phrases": ["20%"]},
              {"rule_id": "r6", "url": "https://ex.test/after403", "phrases": ["20%"]},
              {"rule_id": "r7", "url": "https://other.test/boom", "phrases": ["x"]}]
    t = FixtureTransport(fx)
    res = {r.rule_id: r for r in RE.collect_evidence(checks, t, tmp_path / "ev")}
    assert res["r2"].status == "NO_MATCH" and set(res["r2"].missing) == {"0.1%", "EGP 2"}
    assert res["r3"].status == "BLOCKED" and res["r3"].robots == "disallowed" and res["r3"].sha256 is None
    assert res["r4"].status == "NO_PRIMARY_URL"
    assert res["r5"].status == "BLOCKED" and res["r5"].http_status == 403
    assert res["r6"].status == "BLOCKED" and "not fetched" in res["r6"].detail and "https://ex.test/after403" not in t.requests   # stop on 403
    assert res["r7"].status == "BLOCKED"            # FetchError from the transport
    assert all(r.status != "VERIFIED" for r in res.values())
    assert json.loads((tmp_path / "ev" / "r4" / "candidates.json").read_text())["status"] == "NO_PRIMARY_URL"


def test_unexpected_exception_is_error_status(tmp_path):
    class Boom:
        origin = C.Origin.REAL

        def get(self, *a, **k):
            raise RuntimeError("socket exploded")

    res = RE.collect_evidence([{"rule_id": "r9", "url": "https://x.test/", "phrases": ["a"]}], Boom(), tmp_path)
    assert res[0].status == "ERROR" and res[0].transport == "LIVE"


# ------------------------------------------------------------------------------------------------ confirm: refusals
def test_confirm_refuses_missing_quote(tmp_path):
    env = make_env(tmp_path)
    with pytest.raises(RE.ConfirmRefused, match="missing scope quote"):
        confirm(env, scope_quote="  ", effective_from="2024-02-25")
    assert not env.out.exists()


def test_confirm_refuses_quote_not_in_page(tmp_path):
    env = make_env(tmp_path)
    with pytest.raises(RE.ConfirmRefused, match="scope quote does not occur verbatim"):
        confirm(env, scope_quote="for all trades in the parallel market", effective_from="2024-02-25")
    with pytest.raises(RE.ConfirmRefused, match=r"exception\[0\] quote does not occur"):
        confirm(env, effective_from="2024-02-25", exception_quotes=["Never any exceptions at all"])
    assert not env.out.exists()


def test_confirm_refuses_tampered_archive(tmp_path):
    env = make_env(tmp_path)
    arch = env.evidence / "r1" / f"{env.sha}.html"
    arch.write_bytes(PAGE.replace("T+2", "T+1").encode())
    with pytest.raises(RE.ConfirmRefused, match="modified"):
        confirm(env, effective_from="2024-02-25")
    assert not env.out.exists()


def test_confirm_refuses_value_absent_from_value_quote(tmp_path):
    env = make_env(tmp_path, value_json='{"sessions": 3}')
    with pytest.raises(RE.ConfirmRefused, match="do not appear in the value quote"):
        confirm(env, effective_from="2024-02-25")


def test_confirm_refuses_placeholder_date_without_effective_from(tmp_path):
    # the page contains the placeholder date's neighbour "2024" and the right number, but a placeholder is never promoted by that
    for basis in ("placeholder", None):
        env = make_env(tmp_path / str(basis), basis=basis)
        with pytest.raises(RE.ConfirmRefused, match="placeholder"):
            confirm(env)
        assert not env.out.exists()


def test_confirm_refuses_effective_from_absent_from_date_quote(tmp_path):
    env = make_env(tmp_path)
    with pytest.raises(RE.ConfirmRefused, match="does not appear in the effective-date quote"):
        confirm(env, effective_from="2024-01-01")                            # the placeholder date, not the quoted one
    with pytest.raises(RE.ConfirmRefused, match="must be YYYY-MM-DD"):
        confirm(env, effective_from="25/02/2024")
    assert not env.out.exists()


def test_confirm_refuses_stated_date_not_in_quote(tmp_path):
    env = make_env(tmp_path, basis="stated", eff_from="2024-03-01")
    with pytest.raises(RE.ConfirmRefused, match="does not appear in the effective-date quote"):
        confirm(env)


def test_confirm_refuses_wrong_url_or_unknown_evidence(tmp_path):
    env = make_env(tmp_path)
    with pytest.raises(RE.ConfirmRefused, match="exactly one"):
        confirm(env, evidence="deadbeef" * 8, effective_from="2024-02-25")
    other = tmp_path / "checks2.json"
    other.write_text(json.dumps({"checks": [{"rule_id": "r1", "url": "https://elsewhere.test/", "phrases": []}]}), encoding="utf-8")
    with pytest.raises(RE.ConfirmRefused, match="primary URL"):
        confirm(env, checks_path=other, effective_from="2024-02-25")


# ----------------------------------------------------------------------------------------------- confirm: success paths
def test_confirm_succeeds_with_all_quotes_and_placeholder_date_given(tmp_path):
    env = make_env(tmp_path, live=True)
    c = confirm(env, effective_from="2024-02-25", exception_quotes=["Same-day settlement is available only for licensed member firms."])
    assert c["origin"] == "REAL" and c["verified_rule_id"] == "r1-verified" and c["effective_from"] == "2024-02-25"
    text = env.out.read_text(encoding="utf-8")
    import csv
    import io
    row = next(csv.DictReader(io.StringIO(text)))
    assert row["rule_id"] == "r1-verified" and row["verification"] == "VERIFIED" and row["effective_from"] == "2024-02-25"
    assert row["primary_source"].startswith(f"{URL} sha256:{env.sha} retrieved ") and row["primary_source"].endswith(f"evidence:r1/{env.sha}")
    assert row["effective_from_basis"] == "stated"
    for q in (*Q.values(), "Same-day settlement is available only for licensed member firms."):
        assert q in row["notes"]
    conf = json.loads(Path(str(env.out) + ".confirmation.json").read_text())
    assert conf["quotes"]["effective_date"] == Q["effective_date_quote"] and len(conf["exception_quotes"]) == 1
    assert conf["effective_from_basis_before"] == "placeholder"
    assert json.loads(Path(str(env.out) + ".provenance.json").read_text())["origin"] == "REAL"


def test_confirm_with_stated_date_needs_no_flag(tmp_path):
    env = make_env(tmp_path, basis="stated", eff_from="2024-02-25", live=True)
    c = confirm(env)
    assert c["effective_from"] == "2024-02-25" and c["effective_from_basis_before"] == "stated"


@pytest.mark.parametrize("quote,iso", [("In force since 25th Feb 2024.", "2024-02-25"), ("Effective February 25, 2024 onwards.", "2024-02-25"),
                                       ("Effective 2024-02-25 onwards.", "2024-02-25"), ("اعتبارا من ٢٥ فبراير ٢٠٢٤ فصاعدا", "2024-02-25")])
def test_date_forms_recognised(quote, iso):
    assert date.fromisoformat(iso) in RE.dates_in(RE.norm_text(quote))


@pytest.mark.parametrize("leaf,quote,ok", [("0.2", "limit of 20% of the previous close", True), ("0.001", "a fee of 0.1% of the value", True),
                                           ("0.0005", "0.5 per thousand on each side", True), ("2", "EGP 2 per order", True),
                                           ("0.2", "limit of 20 shares", False), ("0.2", "limit of 2% of close", False),
                                           ("1000", "minimum of 1,000 shares", True)])
def test_value_matching_understands_percent_and_per_mille(leaf, quote, ok):
    assert RE.value_in_quote(leaf, RE.norm_text(quote)) is ok


def test_derived_leaf_escape_hatch_is_explicit(tmp_path):
    vj = '{"bands": [["1.999", "0.001"], [null, "0.01"]]}'
    env = make_env(tmp_path, value_json=vj, live=True,
                   page="<p>Tick is 0.001 below EGP 2 and 0.01 above. The rule applies from 25 February 2024.</p>")
    q = {"value_quote": "Tick is 0.001 below EGP 2 and 0.01 above", "units_quote": "0.001 below EGP 2 and 0.01 above",
         "scope_quote": "Tick is 0.001 below EGP 2", "effective_date_quote": "The rule applies from 25 February 2024."}
    with pytest.raises(RE.ConfirmRefused, match=r"1\.999"):
        confirm(env, effective_from="2024-02-25", **q)
    assert confirm(env, effective_from="2024-02-25", derived_leaves=["1.999"], **q)["derived_leaves"] == ["1.999"]


# ------------------------------------------------------------------------------------------------- fixtures stay FIXTURE
def test_fixture_evidence_yields_fixture_origin_that_real_mode_does_not_use(tmp_path, store):
    env = make_env(tmp_path)                                                 # plain FixtureTransport => FIXTURE evidence
    assert json.loads((env.evidence / "r1" / f"{env.sha}.json").read_text())["transport"] == "FIXTURE"
    c = confirm(env, effective_from="2024-02-25")
    assert c["origin"] == "FIXTURE"
    prov = json.loads(Path(str(env.out) + ".provenance.json").read_text())
    assert prov["origin"] == "FIXTURE" and "not usable in real mode" in prov["notes"]
    rep = CI.import_csv(store, env.out, "market_rules")
    assert rep.origin == "FIXTURE"
    rules = store.query(C.MarketRuleVersion)
    assert [r.rule_id for r in rules] == ["r1-verified"] and rules[0].origin == C.Origin.FIXTURE and rules[0].verification == C.Verification.VERIFIED
    real = pipeline.rulebook_for(store, "real")
    assert not real.has(C.RuleType.SETTLEMENT_LAG_SESSIONS, date(2026, 1, 5)) and real.all_of(C.RuleType.SETTLEMENT_LAG_SESSIONS) == []


def test_live_evidence_yields_real_origin_usable_in_real_mode(tmp_path, store):
    env = make_env(tmp_path, live=True)
    assert confirm(env, effective_from="2024-02-25")["origin"] == "REAL"
    CI.import_csv(store, env.out, "market_rules")
    rb = pipeline.rulebook_for(store, "real")
    assert rb.get(C.RuleType.SETTLEMENT_LAG_SESSIONS, date(2026, 1, 5)).rule_id == "r1-verified"


def test_fixture_flag_is_sticky_for_byte_identical_pages(tmp_path):
    env = make_env(tmp_path, live=True)                                       # LIVE first
    t = FixtureTransport(tmp_path / "fx")
    RE.collect_evidence(json.loads(env.checks.read_text())["checks"], t, env.evidence)   # identical bytes via FIXTURE
    side = json.loads((env.evidence / "r1" / f"{env.sha}.json").read_text())
    assert side["transport"] == "FIXTURE" and len(side["retrievals"]) == 2


# --------------------------------------------------------------------------------------------------------------- CLI
def test_cli_verify_public_and_confirm_dispatch(tmp_path, capsys):
    from egxlab.cli import main as cli_main

    env = make_env(tmp_path)
    fx = tmp_path / "fx"
    with pytest.raises(SystemExit) as e:
        cli_main(["rules", "verify-public", "--fixtures", str(fx), "--checks", str(env.checks), "--evidence-dir", str(tmp_path / "ev2")])
    assert e.value.code == 0 and "none is verified" in capsys.readouterr().out
    args = ["rules", "confirm", "--rule-id", "r1", "--evidence", env.sha, "--value-quote", Q["value_quote"], "--units-quote", Q["units_quote"],
            "--scope-quote", Q["scope_quote"], "--effective-date-quote", Q["effective_date_quote"], "--public-csv", str(env.public),
            "--checks", str(env.checks), "--evidence-dir", str(env.evidence), "--out", str(env.out)]
    with pytest.raises(SystemExit) as e:
        cli_main(args)
    assert e.value.code == 2 and "REFUSED" in capsys.readouterr().out and not env.out.exists()
    with pytest.raises(SystemExit) as e:
        cli_main(args + ["--effective-from", "2024-02-25"])
    out = capsys.readouterr().out
    assert e.value.code == 0 and "origin=FIXTURE" in out and env.out.exists()


def test_transport_without_declared_real_origin_is_treated_as_fixture():
    from egxlab.ops.rules_evidence import _transport_kind

    class Anonymous:          # e.g. a hand-written stub with no origin attribute
        pass
    assert _transport_kind(Anonymous()) == "FIXTURE"
