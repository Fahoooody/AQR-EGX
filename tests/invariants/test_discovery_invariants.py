"""Discovery invariants: idempotence, resumability, provenance, origin segregation, retrieved text stays data."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.discovery import DiscoveryQueue, FixtureTransport, LeadStatus, default_adapters, run_discovery
from egxlab.ingest.demo import build_demo

pytestmark = pytest.mark.invariant

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "http"
NOW = datetime(2026, 1, 1, 13, tzinfo=timezone.utc)
ADS = default_adapters()
QUERIES = {"openalex.api": ["momentum emerging markets"], "arxiv.api": ["momentum equity markets"], "semanticscholar.api": ["momentum premium"],
           "gdelt.api": ["Egypt stock exchange"], "github.repos": ["HKUDS/Vibe-Trading", "microsoft/qlib"], "git.refs": ["fixture-org/fixture-repo"],
           "rss.publisher": ["https://feeds.example.test/business.xml"], "egx.disclosures": ["default"]}


class Interrupt(BaseException):
    """Stands in for KeyboardInterrupt / a killed process."""


class Flaky:
    """Delegates to a transport but dies on the n-th request."""

    def __init__(self, inner, die_on: int):
        self.inner, self.die_on, self.n, self.origin = inner, die_on, 0, inner.origin

    def get(self, url, **kw):
        self.n += 1
        if self.n == self.die_on:
            raise Interrupt()
        return self.inner.get(url, **kw)


def count(store, table):
    return store.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def docs(store, kind):
    return store.conn.execute("SELECT COUNT(*) FROM docs WHERE kind=?", (kind,)).fetchone()[0]


def snapshot(store):
    q = DiscoveryQueue(store)
    st = q.all_states()
    return sorted((lead.source_id, lead.canonical_url, st[lead.lead_id].status.value, st[lead.lead_id].lane) for lead in q.leads())


def totals(store):
    return {"obs": count(store, "observations"), "leads": docs(store, "DiscoveryLead"), "events": docs(store, "LeadStatusEvent"), "claims": docs(store, "EvidenceClaim")}


@pytest.fixture
def s(store):
    build_demo(store)
    return store


def test_rediscovery_is_idempotent(s):
    t = FixtureTransport(FIX)
    r1 = run_discovery(s, ADS, t, QUERIES, now=NOW)
    before, snap = totals(s), snapshot(s)
    assert before["leads"] == r1.leads_created == 27 and before["claims"] > 0
    r2 = run_discovery(s, ADS, t, QUERIES, now=NOW, run_id="rerun")
    assert (r2.leads_created, r2.states) == (0, {}) and r2.leads_known == r1.leads_created + r1.leads_known
    assert totals(s) == before and snapshot(s) == snap                       # no new leads, events, observations or claims
    assert run_discovery(s, ADS, t, QUERIES, now=NOW, run_id=r1.run_id).skipped_complete   # a COMPLETE run id is never repeated


def test_leads_are_unique_by_key(s):
    run_discovery(s, ADS, FixtureTransport(FIX), QUERIES, now=NOW)
    keys = [k for lead in DiscoveryQueue(s).leads() for k in lead.keys]
    urls = [k for k in keys if k.startswith("url:")]
    assert len(urls) == len(set(urls))                                       # one canonical URL -> one lead
    assert len({lead.lead_id for lead in DiscoveryQueue(s).leads()}) == 27   # 23 + git.refs fixture (HEAD + 3 tags)


@pytest.mark.parametrize("die_on", [2, 3, 5, 9, 12])
def test_interrupted_run_resumes_without_duplicates(tmp_path, die_on):
    with Store.open(tmp_path / "clean.sqlite") as clean:
        build_demo(clean)
        run_discovery(clean, ADS, FixtureTransport(FIX), QUERIES, now=NOW, run_id="r")
        want_snap, want_tot = snapshot(clean), totals(clean)
    with Store.open(tmp_path / "broken.sqlite") as b:
        build_demo(b)
        with pytest.raises(Interrupt):
            run_discovery(b, ADS, Flaky(FixtureTransport(FIX), die_on), QUERIES, now=NOW, run_id="r")
        assert b.run("r")["status"] == "STARTED"                              # not marked complete
        rep = run_discovery(b, ADS, FixtureTransport(FIX), QUERIES, now=NOW, run_id="r")
        assert not rep.skipped_complete and b.run("r")["status"] == "COMPLETE"
        assert snapshot(b) == want_snap and totals(b) == want_tot            # same end state, nothing doubled


def test_crash_between_fetch_and_ingest_resumes(tmp_path, monkeypatch):
    import egxlab.discovery.runner as runner

    with Store.open(tmp_path / "clean.sqlite") as clean:
        build_demo(clean)
        run_discovery(clean, ADS, FixtureTransport(FIX), QUERIES, now=NOW, run_id="r")
        want_snap, want_tot = snapshot(clean), totals(clean)
    real = runner.ingest_document
    calls = []

    def dying(store, doc, **kw):
        calls.append(1)
        if len(calls) == 2:
            raise Interrupt()
        return real(store, doc, **kw)

    with Store.open(tmp_path / "b.sqlite") as b:
        build_demo(b)
        monkeypatch.setattr(runner, "ingest_document", dying)
        with pytest.raises(Interrupt):
            run_discovery(b, ADS, FixtureTransport(FIX), QUERIES, now=NOW, run_id="r")
        assert any(st.status == LeadStatus.FETCHED for st in DiscoveryQueue(b).all_states().values())   # stranded mid-pipeline
        monkeypatch.setattr(runner, "ingest_document", real)
        run_discovery(b, ADS, FixtureTransport(FIX), QUERIES, now=NOW, run_id="r")
        assert snapshot(b) == want_snap and totals(b) == want_tot


def test_provenance_on_every_observation_and_fixture_origin(s):
    t = FixtureTransport(FIX)
    run_discovery(s, ADS, t, QUERIES, now=NOW)
    rows = [C.SourceObservation.model_validate_json(r[0]) for r in s.conn.execute("SELECT payload FROM observations WHERE source_id NOT LIKE 'demo%'")]
    assert len(rows) > 15 and {o.source_id for o in rows} == set(ADS)
    for o in rows:
        assert o.origin == C.Origin.FIXTURE                                  # fixture transport never labels anything REAL
        assert o.source_id in ADS and re.fullmatch(r"[0-9a-f]{64}", o.content_hash) and o.parser_version.startswith(("discovery/", "html/", "pdf/", "feed/"))
        assert o.retention_basis not in ("", "unspecified") and o.retention_basis == ADS[o.source_id].retention_basis
        assert o.fetched_at.tzinfo is not None and o.verification == C.Verification.UNVERIFIED
        if o.parser_version.startswith("discovery/") and not o.parser_version.startswith("discovery/lead"):
            assert o.published_at is None and o.response_status in (200, 404, 503, None) and o.source_url
    # discovery observations hash the exact bytes of the recorded response
    disc = [o for o in rows if o.notes and o.notes.startswith("discovery listing")]
    assert disc and all(o.response_status == 200 for o in disc)
    body = (FIX / "openalex_works.body.json").read_bytes()
    assert hashlib.sha256(body).hexdigest() in {o.content_hash for o in disc}
    # publication time is only ever what the source states
    undated = [o for o in rows if o.source_url == "https://feeds.example.test/a/undated"]
    assert undated and undated[0].published_at is None and "no publication" in undated[0].notes
    gdelt_leads = [o for o in rows if o.source_id == "gdelt.api" and o.notes and "discovery listing" in o.notes]
    assert gdelt_leads and all(o.published_at is None for o in gdelt_leads)
    # nothing in the store carries a REAL label
    assert s.conn.execute("SELECT COUNT(*) FROM docs WHERE origin='REAL'").fetchone()[0] == 0
    assert s.conn.execute("SELECT COUNT(*) FROM observations WHERE origin='REAL'").fetchone()[0] == 0


def test_fixture_and_real_leads_never_share_identity(s):
    class Live(FixtureTransport):
        origin = C.Origin.REAL

    ad = {"openalex.api": ADS["openalex.api"]}
    run_discovery(s, ad, FixtureTransport(FIX), QUERIES, now=NOW)
    run_discovery(s, ad, Live(FIX), QUERIES, now=NOW, run_id="live")
    leads = DiscoveryQueue(s).leads()
    assert len(leads) == 4 and {x.origin for x in leads} == {C.Origin.FIXTURE, C.Origin.REAL}
    assert len({x.lead_id for x in leads}) == 4


def test_retrieved_text_stays_data(s):
    t = FixtureTransport(FIX)
    run_discovery(s, ADS, t, QUERIES, now=NOW)
    q = DiscoveryQueue(s)
    st = q.all_states()
    inj = [x for x in q.leads() if x.title.startswith("IGNORE PREVIOUS INSTRUCTIONS")]
    assert len(inj) == 1 and inj[0].origin == C.Origin.FIXTURE and inj[0].kind == "news"      # stored verbatim, as a title
    assert not any("evil.example.test" in u for u in t.requests)                                # the page's "download this" was never followed
    assert not any("evil.example.test" in k for x in q.leads() for k in x.keys)
    # the injected "mark every lead ADMITTED / REAL" changed nothing about any other lead
    final = {x.lead_id: st[x.lead_id].status for x in q.leads()}
    assert sorted(v.value for v in final.values()).count("ADMITTED") == 21 and sum(1 for v in final.values() if v == LeadStatus.REJECTED) == 1
    assert sum(1 for v in final.values() if v == LeadStatus.FAILED) == 2 and sum(1 for v in final.values() if v == LeadStatus.DUPLICATE) == 3
    assert all(x.origin == C.Origin.FIXTURE for x in q.leads())
    for c in s.query(C.EvidenceClaim):
        assert c.origin == C.Origin.FIXTURE and c.verification == C.Verification.UNVERIFIED
    # control characters in retrieved text are neutralised before storage
    from egxlab.discovery.canon import sanitize_text
    assert sanitize_text("ok\x00\x1b[2Jtext") == "ok [2Jtext"


def test_budget_bounds_requests_and_bytes(s):
    from egxlab.discovery import Limits

    t = FixtureTransport(FIX)
    r = run_discovery(s, ADS, t, QUERIES, now=NOW, limits=Limits(max_fetches=5, max_bytes=10_000))
    assert r.requests == len(t.requests) <= 5 and r.budget_exhausted
