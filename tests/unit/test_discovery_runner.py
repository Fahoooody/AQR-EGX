"""Queue + runner behaviour on fixtures: states, limits, retry, dedupe, certification gate, CLI."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.discovery import (DiscoveryQueue, FixtureTransport, Lead, LeadStatus, Limits, default_adapters, main, run_discovery)
from egxlab.discovery.canon import canonicalize_url
from egxlab.ingest.demo import build_demo

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "http"
NOW = datetime(2026, 1, 1, 13, tzinfo=timezone.utc)
ADS = default_adapters()
QUERIES = {"openalex.api": ["momentum emerging markets"], "arxiv.api": ["momentum equity markets"], "semanticscholar.api": ["momentum premium"],
           "gdelt.api": ["Egypt stock exchange"], "github.repos": ["HKUDS/Vibe-Trading", "microsoft/qlib"],
           "rss.publisher": ["https://feeds.example.test/business.xml"], "egx.disclosures": ["default"]}


class RealLabelled(FixtureTransport):
    """Test double: replays fixtures but claims to be a live (REAL-origin) transport."""
    origin = C.Origin.REAL


def by_title(store):
    q = DiscoveryQueue(store)
    st = q.all_states()
    return {f"{lead.source_id}|{lead.title}": (lead, st[lead.lead_id]) for lead in q.leads()}


def find(store, fragment, source=""):
    hits = [(lead, s) for t, (lead, s) in by_title(store).items() if fragment in t and source in t.split("|")[0]]
    assert len(hits) == 1, (fragment, [t for t in by_title(store)])
    return hits[0]


@pytest.fixture
def demo_store(store):
    build_demo(store)           # fictional securities so issuer linking has something to resolve
    return store


def test_full_fixture_run_states_and_report(demo_store):
    s = demo_store
    t = FixtureTransport(FIX)
    rep = run_discovery(s, ADS, t, QUERIES, now=NOW)
    assert rep.errors == [] and not rep.budget_exhausted and not rep.skipped_complete
    assert rep.leads_created == 23 and rep.leads_known == 2 and rep.requests == 18 == len(t.requests)
    assert rep.queue_states == {"ADMITTED": 17, "DUPLICATE": 3, "FAILED": 2, "REJECTED": 1}
    assert rep.by_adapter["github.repos"]["created"] == 6 and rep.by_adapter["openalex.api"]["ADMITTED"] == 2
    assert s.run(rep.run_id)["status"] == "COMPLETE"
    # papers/repos are research leads only; news/disclosure fixtures reached the evidence lane
    assert find(s, "Cross-sectional momentum")[1].lane == "research_lead" and find(s, "Vibe-Trading release Version 0.2.0")[1].lane == "research_lead"
    assert find(s, "Board resolution on interim")[1].lane == "evidence"
    claims = s.query(C.EvidenceClaim)
    assert claims and all(c.origin == C.Origin.FIXTURE and c.verification == C.Verification.UNVERIFIED and c.claim_type == "news" for c in claims)
    linked = {c.observation_id for c in claims}
    for o in (s.get_observation(i) for i in linked):
        assert o.source_id in ("gdelt.api", "egx.disclosures", "rss.publisher")           # no paper/repo ever produced an issuer claim


def test_duplicate_detection_layers(demo_store):
    s = demo_store
    run_discovery(s, ADS, FixtureTransport(FIX), QUERIES, now=NOW)
    lead, st = find(s, "Liquidity and the Momentum Premium")                             # S2 copy of an arXiv paper, no shared id
    assert st.status == LeadStatus.DUPLICATE and "Liquidity and the momentum premium" in DiscoveryQueue(s).get(st.duplicate_of).title
    lead, st = find(s, "posts higher first-quarter profit")                              # syndicated copy: different URL/title, same bytes
    assert st.status == LeadStatus.DUPLICATE and st.content_hash
    orig = find(s, "Fixture Alpha Bank reports quarterly profit rise", "gdelt")           # GDELT article, first seen
    assert orig[1].status == LeadStatus.ADMITTED and st.duplicate_of == orig[0].lead_id
    assert find(s, "profit rise", "rss")[1].status == LeadStatus.DUPLICATE                                         # same normalised title from the feed


def test_cross_source_external_ids_dedupe_and_keys_merge(store):
    q = DiscoveryQueue(store)
    run_discovery(store, ADS, FixtureTransport(FIX), {k: QUERIES[k] for k in ("openalex.api", "arxiv.api", "semanticscholar.api")}, now=NOW)
    leads = q.leads()
    assert len(leads) == 6            # OpenAlex 2 + arXiv 2 (2401.01234 is known via its DOI) + S2 2 (a001 is known via DOI/arXiv id)
    dois = [k for lead in leads for k in lead.keys if k == "doi:10.0000/fixture.mom.2024.001"]
    assert len(dois) == 1                                                                   # one lead owns the DOI, upper/lower case unified
    owner = q.find_by_keys(C.Origin.FIXTURE, ["arxiv:2401.01234"])
    assert owner == q.find_by_keys(C.Origin.FIXTURE, ["doi:10.0000/fixture.mom.2024.001"])
    merged = [k for e in q.events(owner) for k in e.add_keys]
    assert "arxiv:2401.01234" in merged and any(k.startswith("s2:") for k in merged)         # learned from later sources
    # a later source that only knows the arXiv id still lands on the same lead
    late = Lead(url="https://mirror.example.test/p", canonical_url=canonicalize_url("https://mirror.example.test/p"), title="Mirror", kind="paper",
                source_id="arxiv.api", query="q", discovered_at=NOW, external_ids={"arxiv": "2401.01234v9"})
    assert q.add(late, origin=C.Origin.FIXTURE, run_id="r", now=NOW, observation_id=None) == (owner, False)


def test_transient_failure_backs_off_then_retries_and_permanent_failure_is_terminal(store):
    t = FixtureTransport(FIX)
    ad = {"gdelt.api": ADS["gdelt.api"]}
    run_discovery(store, ad, t, QUERIES, now=NOW)
    lead, st = find(store, "returns HTTP 503")
    assert st.status == LeadStatus.FAILED and st.attempts == 1 and st.last_error == "http_503"
    assert st.next_attempt_at == NOW + timedelta(seconds=900)
    n = len(t.requests)
    run_discovery(store, ad, t, QUERIES, now=NOW + timedelta(seconds=60))               # not due yet: no new fetch of it
    assert not [r for r in t.requests[n:] if "server-error" in r]
    t.add(lead.url, "<html><body><article><h1>Recovered</h1><p>Fixture Beta Cement said something fictional.</p></article></body></html>", headers={"content-type": "text/html"})
    run_discovery(store, ad, t, QUERIES, now=NOW + timedelta(seconds=901))
    assert find(store, "returns HTTP 503")[1].status == LeadStatus.ADMITTED


def test_fail_backoff_doubles_and_caps_then_goes_terminal(store):
    q = DiscoveryQueue(store)
    lead = Lead(url="https://x.test/a", canonical_url="https://x.test/a", title="t", kind="news", source_id="gdelt.api", query="q", discovered_at=NOW)
    lid, _ = q.add(lead, origin=C.Origin.FIXTURE, run_id="r", now=NOW, observation_id=None)
    lim = Limits(max_attempts=4, backoff_base_s=100, backoff_cap_s=250)
    waits = []
    for _ in range(4):
        ev = q.fail(lid, "http_503", retriable=True, run_id="r", now=NOW, limits=lim)
        waits.append(None if ev.next_attempt_at is None else (ev.next_attempt_at - NOW).total_seconds())
    assert waits == [100, 200, 250, None]                                               # doubled, capped, then attempts exhausted
    assert q.state(lid).terminal and q.pending(NOW + timedelta(days=9), origin=C.Origin.FIXTURE) == []


def test_max_leads_defers_and_later_run_completes_without_duplicates(store):
    q = DiscoveryQueue(store)
    ad = {k: ADS[k] for k in ("openalex.api", "arxiv.api")}
    qs = {k: QUERIES[k] for k in ad}
    r1 = run_discovery(store, ad, FixtureTransport(FIX), qs, now=NOW, limits=Limits(max_leads=2))
    assert r1.leads_created == 2 and r1.leads_deferred >= 1 and len(q.leads()) == 2
    r2 = run_discovery(store, ad, FixtureTransport(FIX), qs, now=NOW, limits=Limits(max_leads=50), run_id="second")
    assert len(q.leads()) == 4 and r2.leads_deferred == 0
    assert len({k for lead in q.leads() for k in lead.keys[:1]}) == 4


def test_fetch_budget_stops_cleanly_and_next_run_resumes(store):
    t = FixtureTransport(FIX)
    ad = {"gdelt.api": ADS["gdelt.api"]}
    r1 = run_discovery(store, ad, t, QUERIES, now=NOW, limits=Limits(max_fetches=3))      # 1 listing + 2 articles
    assert r1.budget_exhausted and r1.requests == 3
    assert any(s.status == LeadStatus.NEW for _, s in by_title(store).values())
    r2 = run_discovery(store, ad, t, QUERIES, now=NOW, limits=Limits(max_fetches=25), run_id="r2")
    assert not r2.budget_exhausted
    assert not any(s.status in (LeadStatus.NEW, LeadStatus.FETCHED) for _, s in by_title(store).values())


def test_byte_budget_is_enforced(store):
    r = run_discovery(store, {"gdelt.api": ADS["gdelt.api"]}, FixtureTransport(FIX), QUERIES, now=NOW, limits=Limits(max_bytes=500))
    assert r.budget_exhausted and r.requests <= 2


def test_real_origin_gate_disabled_adapter_refused_and_uncertified_news_gives_no_claims(demo_store):
    s = demo_store
    t = RealLabelled(FIX)
    r = run_discovery(s, {"egx.disclosures": ADS["egx.disclosures"]}, t, QUERIES, now=NOW)
    assert r.requests == 0 and "DISABLED" in r.errors[0]["error"] and DiscoveryQueue(s).leads() == []
    r = run_discovery(s, {"gdelt.api": ADS["gdelt.api"]}, t, QUERIES, now=NOW, run_id="real")
    assert s.query(C.EvidenceClaim) == []                                                  # UNCERTIFIED real source: research leads only
    lead, st = find(s, "Fixture Alpha Bank reports quarterly profit rise", "gdelt")
    assert lead.origin == C.Origin.REAL and st.status == LeadStatus.ADMITTED and st.lane == "research_lead"


def test_robots_disallow_rejects_without_retention(store):
    run_discovery(store, {"gdelt.api": ADS["gdelt.api"]}, FixtureTransport(FIX), QUERIES, now=NOW)
    lead, st = find(store, "disallows crawlers")
    assert st.status == LeadStatus.REJECTED and st.last_error == "robots_disallowed" and st.observation_id is None


def test_oversized_body_is_rejected(store):
    t = FixtureTransport(FIX)
    t.add(ADS["gdelt.api"].request_url("big", None, 5), json.dumps({"articles": [{"url": "https://big.example.test/p", "title": "Huge page", "domain": "big.example.test"}]}))
    t.add("https://big.example.test/p", b"<html><body>" + b"x" * 5000 + b"</body></html>", headers={"content-type": "text/html"})
    r = run_discovery(store, {"gdelt.api": ADS["gdelt.api"]}, t, {"gdelt.api": ["big"]}, now=NOW, limits=Limits(max_body_bytes=2000))
    lead, st = find(store, "Huge page")
    assert st.status == LeadStatus.REJECTED and "body_too_large" in st.last_error and r.errors == []


def test_discovery_errors_are_reported_not_raised(store):
    r = run_discovery(store, {"gdelt.api": ADS["gdelt.api"], "github.repos": ADS["github.repos"]}, FixtureTransport(FIX),
                      {"gdelt.api": ["x"], "github.repos": ["not a repo", "o/missing-no-fixture"]}, now=NOW)
    kinds = [e["error"].split(":")[0] for e in r.errors]
    assert kinds == ["ParseError", "ValueError", "FixtureMissing"] and DiscoveryQueue(store).leads() == []


def test_cli_run_and_queue(tmp_path, capsys):
    db = str(tmp_path / "cli.sqlite")
    assert main(["run", "--source", "openalex", "--query", "momentum emerging markets", "--fixtures", str(FIX), "--max-leads", "5", "--store", db]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["leads_created"] == 2 and rep["queue_states"] == {"ADMITTED": 2}
    assert main(["queue", "--state", "ADMITTED", "--store", db]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert json.loads(lines[-1]) == {"total": 2} and json.loads(lines[0])["origin"] == "FIXTURE"
    assert main(["run", "--source", "egx.disclosures", "--query", "x", "--live", "--store", db]) == 2          # DISABLED: refuses live
    assert main(["run", "--source", "nope", "--query", "x", "--store", db]) == 2
