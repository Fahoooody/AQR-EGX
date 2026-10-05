"""Each adapter parses its documented response format from hand-made fixtures (no network)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.discovery import FixtureTransport, default_adapters, resolve_adapter
from egxlab.discovery.adapters import (ArxivAdapter, EgxDisclosureListAdapter, GdeltAdapter, GithubRepoAdapter, OpenAlexAdapter,
                                       RssFeedAdapter, SemanticScholarAdapter)
from egxlab.discovery.canon import lead_keys
from egxlab.discovery.models import FetchError, ParseError
from egxlab.extract.common import end_of_day_cairo
from egxlab.ingest.sources import SourceStatus

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "http"


@pytest.fixture
def t():
    return FixtureTransport(FIX)


def test_openalex(t):
    leads = OpenAlexAdapter().discover(t, "momentum emerging markets", None, 10)
    assert [x.kind for x in leads] == ["paper", "paper"] and all(x.inline and x.source_id == "openalex.api" for x in leads)
    a, b = leads
    assert a.external_ids["doi"].endswith("10.0000/fixture.mom.2024.001") and a.external_ids["openalex"] == "W9000000001"
    assert a.url == "https://doi.org/10.0000/fixture.mom.2024.001" and b.url.startswith("https://doi.org/")
    assert a.published_at == end_of_day_cairo(date(2024, 3, 1))              # date-only -> end of day, conservative
    assert a.discovered_at == t.fetched_at and a.via == t.requests[0]
    assert "openalex.org/works?" in t.requests[0] and "search=momentum+emerging+markets" in t.requests[0]


def test_openalex_since_filters_and_is_sent_to_the_api(t):
    since = datetime(2024, 1, 1, tzinfo=timezone.utc)
    assert "from_publication_date%3A2024-01-01" in OpenAlexAdapter().request_url("q", since, 5)
    t.add(OpenAlexAdapter().request_url("momentum emerging markets", since, 5), (FIX / "openalex_works.body.json").read_bytes())
    leads = OpenAlexAdapter().discover(t, "momentum emerging markets", since, 10)
    assert [x.title[:5] for x in leads] == ["Cross"]                          # the 2023 paper is older than ``since``


def test_arxiv(t):
    leads = ArxivAdapter().discover(t, "momentum equity markets", None, 10)
    assert len(leads) == 3 and leads[0].url == "https://arxiv.org/abs/2401.01234v2"
    assert leads[0].published_at == datetime(2024, 1, 2, 18, 30, tzinfo=timezone.utc)   # the source states it
    keys = lead_keys(leads[0].canonical_url, leads[0].external_ids)
    assert "arxiv:2401.01234" in keys and "doi:10.0000/fixture.mom.2024.001" in keys   # version dropped, DOI lower-cased
    assert lead_keys(leads[1].canonical_url, leads[1].external_ids)[0] == "arxiv:2402.05555"
    assert len(ArxivAdapter().discover(t, "momentum equity markets", None, 2)) == 2   # limit trims client-side


def test_semantic_scholar(t):
    leads = SemanticScholarAdapter().discover(t, "momentum premium", None, 10)
    assert len(leads) == 3
    assert leads[0].external_ids == {"s2": "fx0000000000000000000000000000000000a001", "doi": "10.0000/fixture.mom.2024.001", "arxiv": "2401.01234"}
    assert leads[1].published_at is None and leads[0].published_at == end_of_day_cairo(date(2024, 3, 1))


def test_gdelt_leads_are_not_inline_and_have_no_published_at(t):
    leads = GdeltAdapter().discover(t, "Egypt stock exchange", None, 10)
    assert len(leads) == 5 and all(not x.inline and x.kind == "news" for x in leads)
    assert all(x.published_at is None for x in leads)                          # seendate is crawl time, not publication time
    assert leads[0].meta["gdelt_seendate"] == "20240512T093000Z" and "utm_" not in leads[0].canonical_url
    assert "startdatetime=20240101000000" in GdeltAdapter().request_url("q", datetime(2024, 1, 1, tzinfo=timezone.utc), 5)


def test_gdelt_plain_text_error_is_a_parse_error(t):
    with pytest.raises(ParseError):
        GdeltAdapter().discover(t, "x", None, 5)


def test_github_named_repo_only_two_requests_each(t):
    leads = GithubRepoAdapter().discover(t, "HKUDS/Vibe-Trading", None, 10)
    assert t.requests == ["https://api.github.com/repos/HKUDS/Vibe-Trading", "https://api.github.com/repos/HKUDS/Vibe-Trading/releases?per_page=5"]
    assert [x.external_ids["github"] for x in leads] == ["HKUDS/Vibe-Trading", "hkuds/vibe-trading@v0.2.0", "hkuds/vibe-trading@v0.1.0"]   # draft excluded
    assert leads[1].published_at == datetime(2026, 1, 20, 9, 0, tzinfo=timezone.utc) and leads[0].published_at is None
    assert all(x.kind == "repo" and x.inline for x in leads)


@pytest.mark.parametrize("bad", ["momentum trading", "org", "a/b/c", "https://github.com/a/b", "a/b;rm", ""])
def test_github_refuses_anything_but_a_named_repo(t, bad):
    with pytest.raises(ValueError):
        GithubRepoAdapter().discover(t, bad, None, 5)
    assert t.requests == []                                                    # no search, no request


def test_github_http_error_is_reported(t):
    t.add("https://api.github.com/repos/o/missing", b'{"message":"Not Found"}', status=404)
    with pytest.raises(FetchError) as e:
        GithubRepoAdapter().discover(t, "o/missing", None, 5)
    assert e.value.status == 404 and not e.value.retriable


def test_rss_feed(t):
    leads = RssFeedAdapter().discover(t, "https://feeds.example.test/business.xml", None, 10)
    assert [x.published_at is None for x in leads] == [False, False, True]
    assert leads[0].published_at == datetime(2024, 5, 12, 7, 30, tzinfo=timezone.utc)
    assert leads[0].summary == "Fictional lender Fixture Alpha Bank (FXA) said first-quarter profit rose." and all(x.inline for x in leads)
    with pytest.raises(ValueError):
        RssFeedAdapter().discover(t, "not a url", None, 5)


def test_egx_disclosure_list_is_disabled_but_parses_its_fixture(t):
    ad = EgxDisclosureListAdapter()
    assert ad.status == SourceStatus.DISABLED and not ad.runnable_live
    leads = ad.discover(t, "default", None, 10)
    assert [x.url for x in leads] == ["https://www.egx.com.eg/en/disclosures/FX-2024-0412",
                                      "https://www.egx.com.eg/en/disclosures/FX-2024-0413?utm_source=list#top",
                                      "https://www.egx.com.eg/en/disclosures/FX-2024-0414"]
    assert leads[1].canonical_url == "https://www.egx.com.eg/en/disclosures/FX-2024-0413"
    assert leads[0].title == "Fixture Alpha Bank: Board resolution on interim dividend" and leads[0].published_at == end_of_day_cairo(date(2024, 5, 12))
    assert all(x.kind == "disclosure" and not x.inline for x in leads)


def test_registry_metadata_complete_and_nothing_is_certified():
    ads = default_adapters()
    assert set(ads) == {"openalex.api", "arxiv.api", "semanticscholar.api", "gdelt.api", "github.repos", "git.refs", "egx.disclosures", "rss.publisher"}
    for a in ads.values():
        assert a.terms_note and a.retention_basis and a.source_identity and a.parser_version and a.kind
        assert a.status != SourceStatus.CERTIFIED
    assert ads["egx.disclosures"].status == SourceStatus.DISABLED and ads["gdelt.api"].status == SourceStatus.BLOCKED_BY_NETWORK
    assert resolve_adapter("openalex").source_id == "openalex.api" and resolve_adapter("github.repos").source_id == "github.repos"
    with pytest.raises(KeyError):
        resolve_adapter("nope")
