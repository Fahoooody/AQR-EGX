from __future__ import annotations

import hashlib
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab.extract.common import dedupe, link_issuers, normalize_title, ExtractError
from egxlab.extract.feeds import extract_feed
from egxlab.extract.html import extract_html
from egxlab.extract.pdf import extract_pdf
from egxlab.identity import master as M
from egxlab.ingest.demo import build_demo, sec_id

SRC = Path(__file__).resolve().parents[2] / "fixtures" / "sources"
KW = dict(origin=C.Origin.DEMO, source_id="demo:fixture", source_identity="fictional fixture", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
          retention_basis="synthetic fixture")


def test_html_english():
    raw = (SRC / "demo_news_en.html").read_bytes()
    d = extract_html(raw, **KW)
    assert d.title.startswith("Fixture Alpha Bank reports quarterly profit rise")
    assert "net profit for the first quarter rose 12 percent" in d.text and "Home" not in d.text and "Copyright" not in d.text   # boilerplate dropped
    o = d.observation
    assert o.content_hash == hashlib.sha256(raw).hexdigest() and o.parser_version.startswith("html/trafilatura-")
    assert o.published_at == datetime.fromisoformat("2024-05-12T10:30:00+03:00") and o.origin == C.Origin.DEMO
    assert d.language == "en" and d.spans and d.spans[0].text in d.text and len(d.spans[0].text) <= 200
    assert extract_html(SRC / "demo_news_en.html", **KW).observation == o            # path == bytes, deterministic


def test_html_arabic():
    d = extract_html(SRC / "demo_news_ar.html", **KW)
    assert d.language == "ar" and "بنك ألفا التجريبي" in d.text and "الرئيسية" not in d.text
    assert d.observation.published_at == datetime.fromisoformat("2024-08-04T09:00:00+03:00")


def test_html_without_date_has_no_published_at():
    d = extract_html(b"<html><body><article><p>Fictional demo paragraph with enough words to be extracted as the main text of this page, "
                     b"describing nothing real at all.</p></article></body></html>", **KW)
    assert d.observation.published_at is None
    with pytest.raises(ExtractError):
        extract_html(b"   ", **KW)


def test_pdf_pages_and_spans():
    raw = (SRC / "demo_report.pdf").read_bytes()
    d = extract_pdf(raw, **KW)
    assert len(d.pages) == 2 and d.meta["page_count"] == 2 and d.observation.content_hash == hashlib.sha256(raw).hexdigest()
    assert "Fixture Delta Foods (FXD)" in d.pages[1] and "Fixture Delta Foods" not in d.pages[0]
    s = d.locate("EGP 0.50 per share")
    assert s.page == 1 and d.pages[0][s.start:s.end] == "EGP 0.50 per share" and s.ref().startswith("p1:")
    assert d.locate("voluntary delisting").page == 2 and d.locate("absent text") is None
    assert d.observation.published_at is None                                          # PDF metadata dates are not publication time
    with pytest.raises(ExtractError):
        extract_pdf(b"not a pdf", **KW)


def test_pdf_builder_roundtrip(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_sources", SRC.parent / "build_sources.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.build(tmp_path / "x.pdf")
    assert extract_pdf(tmp_path / "x.pdf", **KW).pages == extract_pdf(SRC / "demo_report.pdf", **KW).pages


def test_feed_entries():
    docs = extract_feed(SRC / "demo_feed.xml", **KW)
    assert len(docs) == 5 and len({d.observation.observation_id for d in docs}) == 5 and len({d.observation.content_hash for d in docs}) == 5
    assert docs[0].observation.published_at == datetime(2024, 9, 15, 5, 0, tzinfo=timezone.utc)
    assert docs[1].language == "ar" and "إبسيلون" in docs[1].text
    assert docs[4].observation.published_at is None and docs[4].observation.notes == "entry has no publication date"
    assert docs[0].meta["feed_content_hash"] == hashlib.sha256((SRC / "demo_feed.xml").read_bytes()).hexdigest()
    with pytest.raises(ExtractError):
        extract_feed(b"<rss><channel></channel></rss>", **KW)


def test_dedupe_hash_and_title():
    feed = extract_feed(SRC / "demo_feed.xml", **KW)
    html = extract_html(SRC / "demo_news_en.html", **KW)
    assert normalize_title(html.title) == normalize_title(feed[3].title)
    res = dedupe([html, *feed, html])
    assert [d.doc.observation.observation_id for d in res.dropped] == [feed[3].observation.observation_id, html.observation.observation_id]
    assert [x.reason for x in res.dropped] == ["title", "content_hash"] and len(res.kept) == 5
    assert res.kept[0] is html                                                           # first occurrence wins
    a, b = feed[0], feed[1]
    assert len(dedupe([a, b]).kept) == 2                                                  # EN/AR versions are not merged
    assert dedupe([a, a]).dropped[0].reason == "content_hash"


def test_link_issuers_english_and_arabic(store):
    build_demo(store)
    en = extract_html(SRC / "demo_news_en.html", **KW)
    ar = extract_html(SRC / "demo_news_ar.html", **KW)
    d = date(2024, 8, 5)
    l_en, l_ar = link_issuers(en.text, store, d), link_issuers(ar.text, store, d)
    assert l_en.security_ids == (sec_id("FXA"),) and l_ar.security_ids == (sec_id("FXA"),)
    assert not l_en.ambiguous and not l_ar.ambiguous
    # a ticker only matches as an upper-case token
    assert link_issuers("the fxa case", store, d).links == () and link_issuers("shares of FXA rose", store, d).security_ids == (sec_id("FXA"),)
    assert link_issuers("FXAB only", store, d).links == ()


def test_link_issuers_uses_alias_validity_and_reports_ambiguity(store):
    s = build_demo(store)
    feed = extract_feed(SRC / "demo_feed.xml", **KW)
    rename = date.fromisoformat(s.events["rename"])
    txt = feed[2].text                                                  # "Fixture Gamma Digital, formerly Fixture Gamma Telecom ... FXCN"
    after = link_issuers(txt, store, rename)
    assert after.security_ids == (sec_id("FXC"),) and {l.alias for l in after.links} == {"fixture gamma digital", "fxcn"}
    before = link_issuers(txt, store, date(2024, 6, 1))
    assert {l.alias for l in before.links} == {"fixture gamma telecom"}  # old name valid then; new name/ticker not yet
    # ambiguity: an alias shared by two securities is reported, not linked
    M.add_alias(store, sec_id("FXA"), "Fixture Group", date(2024, 1, 1))
    M.add_alias(store, sec_id("FXB"), "Fixture Group", date(2024, 1, 1))
    r = link_issuers("Fixture Group said on Sunday", store, date(2024, 6, 1))
    assert r.links == () and r.ambiguous[0].alias == "fixture group" and set(r.ambiguous[0].security_ids) == {sec_id("FXA"), sec_id("FXB")}
    # longest match wins: "Fixture Alpha Bank" must not also fire a shorter alias inside it
    M.add_alias(store, sec_id("FXB"), "Alpha", date(2024, 1, 1))
    assert link_issuers("Fixture Alpha Bank reported", store, date(2024, 6, 1)).security_ids == (sec_id("FXA"),)
