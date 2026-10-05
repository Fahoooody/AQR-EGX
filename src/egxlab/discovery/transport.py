"""Transports: the only code in the discovery package that can touch the network.

``HttpTransport`` is polite by construction: explicit timeouts, bounded retries with exponential
backoff on 429/5xx/connect errors, a per-host minimum interval, a descriptive User-Agent, robots.txt
for HTML page fetches, and a hard cap on body size. ``FixtureTransport`` replays recorded responses
(no network) and labels everything ``Origin.FIXTURE``.
"""
from __future__ import annotations

import base64
import json
import os
import time
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Protocol, runtime_checkable
from urllib.parse import urlsplit

import httpx

from egxlab import contracts as C
from egxlab.discovery.canon import canonicalize_url
from egxlab.discovery.models import (BodyTooLarge, DiscoveryError, FetchError, FetchResult, FixtureMissing, Limits,
                                     RobotsDisallowed)

FIXTURE_FETCHED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
KEPT_HEADERS = ("content-type", "content-length", "etag", "last-modified", "date", "retry-after", "x-ratelimit-remaining", "x-ratelimit-reset")
RETRY_STATUS = {429}


def default_user_agent() -> str:
    contact = os.environ.get("EGXLAB_CONTACT", "set EGXLAB_CONTACT to your email")
    return f"EGXQuantLab-SourceScout/0.1 (personal research tool; low request rate; manual use; contact: {contact})"


@runtime_checkable
class Transport(Protocol):
    origin: C.Origin

    def get(self, url: str, *, headers: dict[str, str] | None = None, respect_robots: bool = False,
            max_bytes: int | None = None) -> FetchResult: ...


def _subset(h: httpx.Headers | dict[str, str]) -> dict[str, str]:
    return {k: h[k] for k in KEPT_HEADERS if k in h}


class HttpTransport:
    origin = C.Origin.REAL

    def __init__(self, *, user_agent: str | None = None, timeout: float = 15.0, max_retries: int = 3, backoff_base: float = 1.0,
                 backoff_max: float = 30.0, min_interval: float = 1.0, max_bytes: int = 2_000_000,
                 client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep,
                 monotonic: Callable[[], float] = time.monotonic, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.user_agent = user_agent or default_user_agent()
        self.max_retries, self.backoff_base, self.backoff_max = max_retries, backoff_base, backoff_max
        self.min_interval, self.max_bytes = min_interval, max_bytes
        self._sleep, self._mono, self._now = sleep, monotonic, now
        self._client = client or httpx.Client(timeout=httpx.Timeout(timeout), follow_redirects=True, max_redirects=5)
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}   # None = robots unavailable -> disallow
        self._robots_err: dict[str, str] = {}

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------ helpers
    def _throttle(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            wait = self.min_interval - (self._mono() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[host] = self._mono()

    def _backoff(self, attempt: int, retry_after: str | None = None) -> float:
        d = self.backoff_base * (2 ** (attempt - 1))
        if retry_after and retry_after.strip().isdigit():
            d = max(d, float(retry_after))
        return min(d, self.backoff_max)

    def _robots_ok(self, url: str) -> bool:
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            rp: urllib.robotparser.RobotFileParser | None
            try:
                self._throttle(p.netloc)
                r = self._client.get(f"{origin}/robots.txt", headers={"User-Agent": self.user_agent})
                if r.status_code >= 500:
                    rp = None                                   # RFC 9309: server error -> assume disallow
                    self._robots_err[origin] = f"robots_unavailable: HTTP {r.status_code} for robots.txt"
                else:
                    rp = urllib.robotparser.RobotFileParser()
                    if 400 <= r.status_code < 500:
                        rp.parse([])                           # no robots.txt -> allowed
                    else:
                        rp.parse(r.text.splitlines())
            except httpx.HTTPError as e:
                rp = None                                       # unreachable -> conservative
                self._robots_err[origin] = f"robots_unavailable: {type(e).__name__}: {e}"
            self._robots[origin] = rp
        rp = self._robots[origin]
        return rp is not None and rp.can_fetch(self.user_agent, url)

    def _once(self, url: str, headers: dict[str, str] | None, limit: int) -> tuple[httpx.Response, bytes]:
        hdrs = {"User-Agent": self.user_agent, "Accept": "*/*", **(headers or {})}
        with self._client.stream("GET", url, headers=hdrs) as r:
            cl = r.headers.get("content-length")
            if cl and cl.isdigit() and int(cl) > limit:
                raise BodyTooLarge(url, limit)
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > limit:
                    raise BodyTooLarge(url, limit)
            return r, bytes(buf)

    # --------------------------------------------------------------------- api
    def get(self, url: str, *, headers: dict[str, str] | None = None, respect_robots: bool = False,
            max_bytes: int | None = None) -> FetchResult:
        limit = max_bytes or self.max_bytes
        if respect_robots and not self._robots_ok(url):
            p = urlsplit(url)
            raise RobotsDisallowed(url, self._robots_err.get(f"{p.scheme}://{p.netloc}", "robots_disallowed"))
        t0 = self._mono()
        host = urlsplit(url).netloc
        attempt = 0
        while True:
            attempt += 1
            self._throttle(host)
            try:
                resp, body = self._once(url, headers, limit)
            except BodyTooLarge:
                raise
            except httpx.ProxyError as e:                       # egress policy denial: immediate retries cannot help
                raise FetchError(url, f"proxy_error: {e}", retriable=True) from e   # may clear later; not retried inside one call
            except httpx.TransportError as e:
                if attempt <= self.max_retries:
                    self._sleep(self._backoff(attempt))
                    continue
                raise FetchError(url, f"{type(e).__name__}: {e}", retriable=True) from e
            if (resp.status_code in RETRY_STATUS or resp.status_code >= 500) and attempt <= self.max_retries:
                self._sleep(self._backoff(attempt, resp.headers.get("retry-after")))
                continue
            return FetchResult(url, str(resp.url), resp.status_code, _subset(resp.headers), body, self._now(),
                               self._mono() - t0, attempt)


class FixtureTransport:
    """Replays ``<dir>/*.json`` recordings: ``{url, status, headers, body | body_file | body_base64}``.

    Optional keys: ``robots: "disallow"`` (honoured when ``respect_robots``), ``error: "connect"``.
    Unknown URL -> ``FixtureMissing``. Matching is exact first, then by canonical URL.
    """
    origin = C.Origin.FIXTURE

    def __init__(self, directory: str | Path, *, fetched_at: datetime = FIXTURE_FETCHED_AT, max_bytes: int = 2_000_000):
        self.directory = Path(directory)
        self.fetched_at, self.max_bytes = fetched_at, max_bytes
        self.requests: list[str] = []
        self._by_url: dict[str, dict] = {}
        self._by_canon: dict[str, dict] = {}
        for p in sorted(self.directory.glob("*.json")):
            if p.name.endswith(".body.json"):
                continue                                       # a body file, not a recording
            spec = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(spec, dict) or "url" not in spec:
                continue                                       # not a recording
            spec["_dir"] = p.parent
            self._by_url[spec["url"]] = spec
            self._by_canon[canonicalize_url(spec["url"])] = spec

    def add(self, url: str, body: bytes | str, *, status: int = 200, headers: dict[str, str] | None = None, **extra) -> None:
        """Register an in-memory recording (tests)."""
        spec = {"url": url, "status": status, "headers": headers or {}, "_body": body.encode() if isinstance(body, str) else body, **extra}
        self._by_url[url] = spec
        self._by_canon[canonicalize_url(url)] = spec

    @staticmethod
    def _body(spec: dict) -> bytes:
        if "_body" in spec:
            return spec["_body"]
        if "body_file" in spec:
            return (spec["_dir"] / spec["body_file"]).read_bytes()
        if "body_base64" in spec:
            return base64.b64decode(spec["body_base64"])
        return str(spec.get("body", "")).encode("utf-8")

    def get(self, url: str, *, headers: dict[str, str] | None = None, respect_robots: bool = False,
            max_bytes: int | None = None) -> FetchResult:
        self.requests.append(url)
        spec = self._by_url.get(url) or self._by_canon.get(canonicalize_url(url))
        if spec is None:
            raise FixtureMissing(url)
        if respect_robots and spec.get("robots") == "disallow":
            raise RobotsDisallowed(url)
        if spec.get("error") == "connect":
            raise FetchError(url, "ConnectError: fixture-simulated", retriable=True)
        body = self._body(spec)
        limit = max_bytes or self.max_bytes
        if len(body) > limit:
            raise BodyTooLarge(url, limit)
        h = {k.lower(): str(v) for k, v in (spec.get("headers") or {}).items()}
        return FetchResult(url, spec.get("final_url", url), int(spec.get("status", 200)), _subset(h), body, self.fetched_at, 0.0, 1)


class BudgetExhausted(DiscoveryError):
    pass


class RecordingTransport:
    """Wraps a transport for one run: counts requests/bytes, enforces the budget, remembers every
    successful exchange (so the runner can write one SourceObservation per fetch)."""

    def __init__(self, inner: Transport, limits: Limits):
        self.inner, self.limits = inner, limits
        self.origin = inner.origin
        self.requests = 0
        self.bytes = 0
        self.results: list[FetchResult] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None, respect_robots: bool = False,
            max_bytes: int | None = None) -> FetchResult:
        if self.requests >= self.limits.max_fetches or self.bytes >= self.limits.max_bytes:
            raise BudgetExhausted(f"run budget exhausted (requests={self.requests}, bytes={self.bytes})")
        self.requests += 1
        cap = min(max_bytes or self.limits.max_body_bytes, self.limits.max_body_bytes)
        res = self.inner.get(url, headers=headers, respect_robots=respect_robots, max_bytes=cap)
        self.bytes += len(res.body)
        self.results.append(res)
        return res

    def drain(self) -> list[FetchResult]:
        out, self.results = self.results, []
        return out

    @property
    def exhausted(self) -> bool:
        return self.requests >= self.limits.max_fetches or self.bytes >= self.limits.max_bytes
