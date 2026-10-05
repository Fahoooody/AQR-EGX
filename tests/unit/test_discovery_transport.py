"""HttpTransport behaviour against an in-process httpx.MockTransport (no network) and FixtureTransport replay."""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from egxlab import contracts as C
from egxlab.discovery.models import BodyTooLarge, FetchError, FixtureMissing, Limits, RobotsDisallowed
from egxlab.discovery.transport import BudgetExhausted, FixtureTransport, HttpTransport, RecordingTransport

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "http"


def make(handler, **kw):
    sleeps: list[float] = []
    kw.setdefault("min_interval", 0.0)
    tr = HttpTransport(client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleeps.append, monotonic=lambda: 0.0, **kw)
    return tr, sleeps


def test_retries_are_bounded_with_exponential_backoff():
    calls = []

    def h(req):
        calls.append(req.url.path)
        return httpx.Response(503, text="down")

    tr, sleeps = make(h, max_retries=3, backoff_base=1.0, backoff_max=30.0)
    res = tr.get("https://api.test/x")
    assert res.status == 503 and res.attempts == 4 and len(calls) == 4         # 1 try + 3 retries, never more
    assert sleeps == [1.0, 2.0, 4.0]


def test_recovers_after_transient_errors_and_429_retry_after_is_capped():
    seq = iter([429, 503, 200])

    def h(req):
        code = next(seq)
        return httpx.Response(code, headers={"Retry-After": "100"} if code == 429 else {}, text="ok")

    tr, sleeps = make(h, max_retries=3, backoff_base=1.0, backoff_max=10.0)
    res = tr.get("https://api.test/x")
    assert res.ok and res.attempts == 3 and sleeps == [10.0, 2.0]


def test_no_retry_on_client_errors():
    calls = []
    tr, sleeps = make(lambda req: (calls.append(1), httpx.Response(404, text="nf"))[1], max_retries=3)
    assert tr.get("https://api.test/x").status == 404 and len(calls) == 1 and sleeps == []


def test_connect_errors_retried_then_raised_as_retriable():
    calls = []

    def h(req):
        calls.append(1)
        raise httpx.ConnectError("boom")

    tr, sleeps = make(h, max_retries=2)
    with pytest.raises(FetchError) as e:
        tr.get("https://api.test/x")
    assert e.value.retriable and len(calls) == 3 and len(sleeps) == 2


def test_proxy_denial_is_not_retried_inside_one_call():
    calls = []

    def h(req):
        calls.append(1)
        raise httpx.ProxyError("403 Forbidden")

    tr, sleeps = make(h, max_retries=3)
    with pytest.raises(FetchError) as e:
        tr.get("https://api.test/x")
    assert len(calls) == 1 and sleeps == [] and "proxy_error" in e.value.reason


def test_descriptive_user_agent_and_headers_subset():
    seen = {}

    def h(req):
        seen["ua"] = req.headers["user-agent"]
        return httpx.Response(200, headers={"Content-Type": "application/json", "Set-Cookie": "a=b", "ETag": "x"}, json={"a": 1})

    tr, _ = make(h)
    res = tr.get("https://api.test/x")
    assert seen["ua"].startswith("EGXQuantLab-SourceScout/") and "contact" in seen["ua"]
    assert set(res.headers) == {"content-type", "content-length", "etag"} and res.content_type == "application/json"
    assert res.final_url == "https://api.test/x" and res.elapsed >= 0 and res.fetched_at.tzinfo is not None


def test_per_host_min_interval():
    tr, sleeps = make(lambda req: httpx.Response(200, text="x"), min_interval=2.0)
    tr.get("https://a.test/1")
    tr.get("https://a.test/2")
    tr.get("https://b.test/1")
    assert sleeps == [2.0]                                                      # only the second request to the same host waited


ROBOTS = "User-agent: *\nDisallow: /private\n"


def test_robots_disallow_is_respected_for_pages_and_cached():
    paths = []

    def h(req):
        paths.append(req.url.path)
        return httpx.Response(200, text=ROBOTS if req.url.path == "/robots.txt" else "page")

    tr, _ = make(h)
    with pytest.raises(RobotsDisallowed):
        tr.get("https://site.test/private/doc", respect_robots=True)
    assert "/private/doc" not in paths                                          # never requested
    assert tr.get("https://site.test/public/doc", respect_robots=True).ok
    assert paths.count("/robots.txt") == 1                                      # cached per origin
    assert tr.get("https://site.test/private/api", respect_robots=False).ok     # APIs/feeds are not subject to the page check


@pytest.mark.parametrize("code,allowed", [(404, True), (500, False)])
def test_robots_missing_allows_server_error_disallows(code, allowed):
    def h(req):
        return httpx.Response(code, text="") if req.url.path == "/robots.txt" else httpx.Response(200, text="page")

    tr, _ = make(h)
    if allowed:
        assert tr.get("https://s.test/a", respect_robots=True).ok
    else:
        with pytest.raises(RobotsDisallowed):
            tr.get("https://s.test/a", respect_robots=True)


def test_oversized_body_rejected_by_header_and_by_stream():
    tr, _ = make(lambda req: httpx.Response(200, content=b"x" * 500), max_bytes=100)
    with pytest.raises(BodyTooLarge):
        tr.get("https://a.test/big")
    chunked = lambda req: httpx.Response(200, content=iter([b"x" * 60, b"x" * 60]))          # no content-length header
    tr2, _ = make(chunked, max_bytes=100)
    with pytest.raises(BodyTooLarge):
        tr2.get("https://a.test/stream")
    assert tr2.get("https://a.test/stream", max_bytes=1000).body == b"x" * 120                # per-call override


def test_fixture_transport_replay_unknown_url_and_canonical_fallback():
    t = FixtureTransport(FIX)
    assert t.origin == C.Origin.FIXTURE
    r = t.get("https://news.example.test/markets/fixture-alpha-bank-profit?utm_medium=feed&utm_source=gdelt#x")      # same canonical URL
    assert r.ok and b"Fixture Alpha Bank" in r.body and r.fetched_at == t.fetched_at
    with pytest.raises(FixtureMissing) as e:
        t.get("https://never-recorded.example.test/")
    assert isinstance(e.value, KeyError) and "never-recorded" in str(e.value)
    with pytest.raises(RobotsDisallowed):
        t.get("https://blocked.example.test/markets/robots-disallowed", respect_robots=True)
    assert t.get("https://blocked.example.test/markets/robots-disallowed").ok
    t.add("https://big.test/x", b"x" * 50)
    with pytest.raises(BodyTooLarge):
        t.get("https://big.test/x", max_bytes=10)


def test_recording_transport_enforces_budget():
    t = FixtureTransport(FIX)
    rt = RecordingTransport(t, Limits(max_fetches=2, max_bytes=10**6))
    rt.get("https://feeds.example.test/business.xml")
    rt.get("https://feeds.example.test/business.xml")
    with pytest.raises(BudgetExhausted):
        rt.get("https://feeds.example.test/business.xml")
    assert rt.requests == 2 and len(rt.drain()) == 2 and rt.bytes > 0
    rb = RecordingTransport(t, Limits(max_fetches=99, max_bytes=100))
    rb.get("https://feeds.example.test/business.xml")                            # over the byte budget after this response
    with pytest.raises(BudgetExhausted):
        rb.get("https://feeds.example.test/business.xml")
