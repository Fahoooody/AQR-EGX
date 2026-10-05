"""URL canonicalisation and external-id keys."""
from __future__ import annotations

import pytest

from egxlab.discovery.canon import (canonicalize_url, external_keys, ids_from_url, lead_keys, normalize_arxiv, normalize_doi,
                                    normalize_github, sanitize_text)

CASES = [
    ("HTTPS://Example.COM:443/a/b/?utm_source=x&b=2&a=1&fbclid=z#frag", "https://example.com/a/b?a=1&b=2"),
    ("http://example.com:80/", "http://example.com"),
    ("http://example.com", "http://example.com"),
    ("http://example.com:8080/x/", "http://example.com:8080/x"),
    ("https://example.com:80/x", "https://example.com:80/x"),                    # 80 is not the default for https
    ("https://example.com/p?gclid=1&UTM_Campaign=a&q=z", "https://example.com/p?q=z"),
    ("https://example.com/p?x=&a=1", "https://example.com/p?a=1&x="),
    ("https://example.com/p?q=a+b&q=a", "https://example.com/p?q=a&q=a%20b"),
    ("https://example.com/p/#top", "https://example.com/p"),
    ("  https://Example.com/Path/Case  ", "https://example.com/Path/Case"),       # path case is significant
    ("https://example.com/?b=1&a=2", "https://example.com?a=2&b=1"),
]


@pytest.mark.parametrize("raw,want", CASES)
def test_canonicalize_table(raw, want):
    assert canonicalize_url(raw) == want
    assert canonicalize_url(want) == want                       # idempotent


def test_equivalent_spellings_collapse():
    a = canonicalize_url("https://News.Example.test/x/?utm_medium=a&id=3&utm_source=b#c")
    b = canonicalize_url("https://news.example.test:443/x?id=3")
    assert a == b


@pytest.mark.parametrize("fn,raw,want", [
    (normalize_doi, "https://doi.org/10.1000/ABC.1", "10.1000/abc.1"),
    (normalize_doi, "doi: 10.1000/X", "10.1000/x"),
    (normalize_doi, "10.0000/FIXTURE.MOM.2024.001", "10.0000/fixture.mom.2024.001"),
    (normalize_arxiv, "arXiv:2401.01234v3", "2401.01234"),
    (normalize_arxiv, "https://arxiv.org/abs/2401.01234v2", "2401.01234"),
    (normalize_arxiv, "http://arxiv.org/pdf/2401.01234v1.pdf", "2401.01234"),
    (normalize_arxiv, "https://arxiv.org/abs/hep-th/9901001v2", "hep-th/9901001"),
    (normalize_github, "https://github.com/HKUDS/Vibe-Trading.git", "hkuds/vibe-trading"),
    (normalize_github, "Microsoft/Qlib/", "microsoft/qlib"),
    (normalize_github, "https://github.com/microsoft/qlib/releases/tag/v1", "microsoft/qlib"),
])
def test_external_id_normalisation(fn, raw, want):
    assert fn(raw) == want


def test_external_keys_order_and_blank_skipped():
    keys = external_keys({"openalex": "W1", "doi": "https://doi.org/10.1/A", "arxiv": "2401.01234v2", "s2": ""})
    assert keys == ["doi:10.1/a", "arxiv:2401.01234", "openalex:w1"]


def test_lead_keys_include_url_and_ids_recognised_from_url():
    k = lead_keys("https://arxiv.org/abs/2401.01234v5", {})
    assert "arxiv:2401.01234" in k and k[-1] == "url:https://arxiv.org/abs/2401.01234v5"
    assert ids_from_url("https://github.com/Foo/Bar") == {"github": "/Foo/Bar"}
    assert ids_from_url("https://github.com/Foo/Bar/issues") == {}
    assert ids_from_url("https://doi.org/10.1/x") == {"doi": "10.1/x"}


def test_sanitize_text_is_data_only():
    s = sanitize_text("a\x00b\x1b[31m  c\n\td" + "x" * 1000, 20)
    assert "\x00" not in s and "\x1b" not in s and len(s) <= 20 and s.startswith("a b [31m c d")
    assert sanitize_text("   ") is None and sanitize_text(None) is None
