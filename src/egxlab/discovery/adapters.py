"""Source adapters: each parses one real public response format into ``Lead`` objects.

Adapters discover *leads* (candidate sources). They never retain full text, never follow links and
never decide admission; the runner/queue do that. Registry metadata (status, terms note, retention
basis) mirrors ``egxlab.ingest.sources``: nothing here is CERTIFIED, and DISABLED adapters run only
against fixtures. Published times are set only when the response states them.
"""
from __future__ import annotations

import calendar
import json
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlencode, urljoin, urlsplit

import feedparser

from egxlab.discovery.canon import canonicalize_url, sanitize_text
from egxlab.discovery.models import FetchError, FetchResult, Lead, ParseError
from egxlab.discovery.transport import Transport
from egxlab.extract.common import end_of_day_cairo
from egxlab.extract.feeds import _plain
from egxlab.ingest.sources import SourceStatus


@runtime_checkable
class SourceAdapter(Protocol):
    source_id: str
    kind: str
    status: SourceStatus
    terms_note: str
    retention_basis: str
    source_identity: str
    parser_version: str

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]: ...


PAGE = 25      # fixed request page size; the caller's limit trims client-side so request URLs stay stable and replayable


class BaseAdapter:
    source_id = ""
    kind = ""
    status = SourceStatus.UNCERTIFIED
    terms_note = ""
    retention_basis = ""
    source_identity = ""
    parser_version = ""
    query_help = ""

    @property
    def runnable_live(self) -> bool:
        return self.status != SourceStatus.DISABLED

    # -------------------------------------------------------------- helpers
    def _get(self, transport: Transport, url: str, *, accept: str = "application/json", robots: bool = False) -> FetchResult:
        res = transport.get(url, headers={"Accept": accept}, respect_robots=robots)
        if not res.ok:
            raise FetchError(url, f"http_{res.status}", retriable=res.status == 429 or res.status >= 500, status=res.status)
        return res

    def _json(self, res: FetchResult) -> Any:
        try:
            return json.loads(res.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ParseError(f"{self.source_id}: response is not JSON ({res.body[:60]!r})") from e

    def _lead(self, res: FetchResult, query: str, *, url: str, title: str, kind: str | None = None, published_at: datetime | None = None,
              ids: dict[str, str] | None = None, summary: str | None = None, inline: bool = False, meta: dict[str, str] | None = None) -> Lead:
        title = sanitize_text(title, 300) or "(untitled)"
        return Lead(url=url, canonical_url=canonicalize_url(url), title=title, kind=kind or self.kind, source_id=self.source_id,  # type: ignore[arg-type]
                    query=query, discovered_at=res.fetched_at, published_at=published_at, external_ids=ids or {},
                    summary=sanitize_text(summary), inline=inline, via=res.requested_url, meta={k: v for k, v in (meta or {}).items() if v})

    @staticmethod
    def _since(leads: list[Lead], since: datetime | None, limit: int) -> list[Lead]:
        if since is not None:
            leads = [x for x in leads if x.published_at is None or x.published_at >= since]
        return leads[:limit]


def _day_end(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return end_of_day_cairo(date.fromisoformat(s[:10]))      # date-only stamps are end of day (conservative)
    except ValueError:
        return None


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else None


class OpenAlexAdapter(BaseAdapter):
    source_id, kind = "openalex.api", "paper"
    terms_note = "OpenAlex data is CC0 per its documentation; API usage/rate terms not yet reviewed in this project. Metadata only."
    retention_basis = "bibliographic metadata (title, ids, date) from the OpenAlex works API; no abstracts or full text retained"
    source_identity = "OpenAlex works API"
    parser_version = "discovery/openalex/1"
    query_help = "free-text works search, e.g. 'momentum emerging markets'"
    BASE = "https://api.openalex.org/works"

    def __init__(self, mailto: str | None = None):
        self.mailto = mailto             # optional polite-pool contact; never hard-coded

    def request_url(self, query: str, since: datetime | None, limit: int) -> str:
        p: dict[str, Any] = {"search": query, "per-page": PAGE, "sort": "publication_date:desc"}
        if since:
            p["filter"] = f"from_publication_date:{since.date().isoformat()}"
        if self.mailto:
            p["mailto"] = self.mailto
        return f"{self.BASE}?{urlencode(p)}"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        data = self._json(res)
        if not isinstance(data, dict) or "results" not in data:
            raise ParseError("openalex: missing 'results'")
        out = []
        for w in data["results"]:
            doi = w.get("doi") or (w.get("ids") or {}).get("doi")
            loc = w.get("primary_location") or {}
            url = doi or loc.get("landing_page_url") or w.get("id")
            title = w.get("title") or w.get("display_name")
            if not url or not title:
                continue
            ids = {"openalex": (w.get("id") or "").rsplit("/", 1)[-1], "doi": doi or ""}
            out.append(self._lead(res, query, url=url, title=title, published_at=_day_end(w.get("publication_date")), ids=ids, inline=True,
                                  meta={"year": str(w.get("publication_year") or ""), "cited_by": str(w.get("cited_by_count") or ""), "type": w.get("type") or ""}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        res = self._get(transport, self.request_url(query, since, limit))
        return self._since(self.parse(res, query), since, limit)


class ArxivAdapter(BaseAdapter):
    source_id, kind = "arxiv.api", "paper"
    terms_note = "arXiv API terms of use (rate limit: <= 1 request per 3 seconds) apply; not yet reviewed in this project. Metadata only."
    retention_basis = "bibliographic metadata (title, arXiv id, submission date) from the arXiv API; no abstracts or PDFs retained"
    source_identity = "arXiv API"
    parser_version = "discovery/arxiv/1"
    query_help = "arXiv 'all:' search, e.g. 'cross-sectional momentum'"
    BASE = "https://export.arxiv.org/api/query"

    def request_url(self, query: str, limit: int) -> str:
        p = {"search_query": f"all:{query}", "start": 0, "max_results": PAGE, "sortBy": "submittedDate", "sortOrder": "descending"}
        return f"{self.BASE}?{urlencode(p)}"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        feed = feedparser.parse(res.body)
        if feed.bozo and not feed.entries:
            raise ParseError(f"arxiv: not an Atom feed ({feed.bozo_exception})")
        out = []
        for e in feed.entries:
            eid = e.get("id", "")
            if "arxiv.org/abs/" not in eid:
                continue                                  # arXiv reports API errors as a single non-abs entry
            struct = e.get("published_parsed")
            pub = datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc) if struct else None
            ids = {"arxiv": eid.split("/abs/", 1)[1], "doi": e.get("arxiv_doi", "")}
            out.append(self._lead(res, query, url=eid.replace("http://", "https://"), title=e.get("title", ""), published_at=pub, ids=ids, inline=True,
                                  meta={"primary_category": (e.get("arxiv_primary_category") or {}).get("term", "")}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        res = self._get(transport, self.request_url(query, limit), accept="application/atom+xml")
        return self._since(self.parse(res, query), since, limit)


class SemanticScholarAdapter(BaseAdapter):
    source_id, kind = "semanticscholar.api", "paper"
    terms_note = "Semantic Scholar API license/rate terms not yet reviewed (unauthenticated use is heavily rate-limited). Metadata only."
    retention_basis = "bibliographic metadata (title, ids, year/date) from the Semantic Scholar Graph API; no abstracts retained"
    source_identity = "Semantic Scholar Graph API"
    parser_version = "discovery/semanticscholar/1"
    query_help = "paper search, e.g. 'volatility targeting'"
    BASE = "https://api.semanticscholar.org/graph/v1/paper/search"

    def request_url(self, query: str, limit: int) -> str:
        p = {"query": query, "limit": PAGE, "fields": "title,year,externalIds,url,publicationDate,venue"}
        return f"{self.BASE}?{urlencode(p)}"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        data = self._json(res)
        if not isinstance(data, dict) or "data" not in data:
            raise ParseError("semanticscholar: missing 'data'")
        out = []
        for p in data["data"] or []:
            ext = p.get("externalIds") or {}
            url = p.get("url") or (f"https://www.semanticscholar.org/paper/{p['paperId']}" if p.get("paperId") else None)
            if not url or not p.get("title"):
                continue
            ids = {"s2": p.get("paperId") or "", "doi": ext.get("DOI") or "", "arxiv": ext.get("ArXiv") or ""}
            out.append(self._lead(res, query, url=url, title=p["title"], published_at=_day_end(p.get("publicationDate")), ids=ids, inline=True,
                                  meta={"year": str(p.get("year") or ""), "venue": p.get("venue") or ""}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        res = self._get(transport, self.request_url(query, limit))
        return self._since(self.parse(res, query), since, limit)


class GdeltAdapter(BaseAdapter):
    source_id, kind = "gdelt.api", "news"
    status = SourceStatus.BLOCKED_BY_NETWORK
    terms_note = "GDELT terms not yet reviewed in this project. 'seendate' is GDELT's crawl time, not publication time."
    retention_basis = "article URL, headline and crawl metadata from GDELT DOC 2.0 artlist; article pages are fetched separately (robots.txt honoured)"
    source_identity = "GDELT DOC 2.0 API"
    parser_version = "discovery/gdelt/1"
    query_help = "GDELT DOC query, e.g. 'Egypt stock exchange'"
    BASE = "https://api.gdeltproject.org/api/v2/doc/doc"

    def request_url(self, query: str, since: datetime | None, limit: int) -> str:
        p: dict[str, Any] = {"query": query, "mode": "artlist", "format": "json", "maxrecords": PAGE, "sort": "datedesc"}
        if since:
            p["startdatetime"] = since.astimezone(timezone.utc).strftime("%Y%m%d%H%M%S")
        return f"{self.BASE}?{urlencode(p)}"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        data = self._json(res)            # on a bad query GDELT answers 200 with plain text -> ParseError
        if not isinstance(data, dict):
            raise ParseError("gdelt: unexpected JSON")
        out = []
        for a in data.get("articles") or []:
            if not a.get("url") or not a.get("title"):
                continue
            # published_at stays None: seendate is when GDELT saw the page, not when it was published
            out.append(self._lead(res, query, url=a["url"], title=a["title"], inline=False,
                                  meta={"domain": a.get("domain") or "", "language": a.get("language") or "", "country": a.get("sourcecountry") or "",
                                        "gdelt_seendate": a.get("seendate") or ""}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        res = self._get(transport, self.request_url(query, since, limit))
        return self._since(self.parse(res, query), None, limit)


_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")


class GithubRepoAdapter(BaseAdapter):
    """Watches NAMED repositories only (owner/repo). There is deliberately no search."""
    source_id, kind = "github.repos", "repo"
    terms_note = "GitHub REST API terms apply; unauthenticated limit is 60 requests/hour. Metadata only; no code or README retained."
    retention_basis = "public repository metadata and release listing from the GitHub REST API; no source code, README or release notes retained"
    source_identity = "GitHub REST API"
    parser_version = "discovery/github/1"
    query_help = "a named repository 'owner/repo' (no search)"
    BASE = "https://api.github.com"
    HEADERS_ACCEPT = "application/vnd.github+json"

    def parse_repo(self, res: FetchResult, query: str) -> Lead:
        d = self._json(res)
        if not isinstance(d, dict) or "full_name" not in d:
            raise ParseError("github: not a repository object")
        return self._lead(res, query, url=d["html_url"], title=f"{d['full_name']}: {d.get('description') or 'repository'}", ids={"github": d["full_name"]},
                          inline=True, meta={"stars": str(d.get("stargazers_count", "")), "pushed_at": d.get("pushed_at") or "", "license": ((d.get("license") or {}).get("spdx_id") or ""),
                                             "archived": str(d.get("archived", "")), "default_branch": d.get("default_branch") or ""})

    def parse_releases(self, res: FetchResult, query: str, full_name: str) -> list[Lead]:
        d = self._json(res)
        if not isinstance(d, list):
            raise ParseError("github: releases response is not a list")
        out = []
        for r in d:
            if r.get("draft") or not r.get("html_url"):
                continue
            tag = r.get("tag_name") or ""
            out.append(self._lead(res, query, url=r["html_url"], title=f"{full_name} release {r.get('name') or tag}", published_at=_iso(r.get("published_at")),
                                  ids={"github": f"{full_name}@{tag}".lower()}, inline=True, meta={"prerelease": str(r.get("prerelease", "")), "tag": tag}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        if not _REPO.match(query.strip()):
            raise ValueError(f"github.repos watches named repositories only ('owner/repo'); got {query!r}")
        slug = query.strip()
        h = {"Accept": self.HEADERS_ACCEPT, "X-GitHub-Api-Version": "2022-11-28"}
        res = transport.get(f"{self.BASE}/repos/{slug}", headers=h)
        if not res.ok:
            raise FetchError(res.requested_url, f"http_{res.status}", retriable=res.status == 429 or res.status >= 500, status=res.status)
        repo = self.parse_repo(res, slug)
        res2 = transport.get(f"{self.BASE}/repos/{slug}/releases?per_page=5", headers=h)
        if not res2.ok:
            raise FetchError(res2.requested_url, f"http_{res2.status}", retriable=res2.status == 429 or res2.status >= 500, status=res2.status)
        rel = self._since(self.parse_releases(res2, slug, repo.external_ids["github"]), since, 5)
        return [repo, *rel][:limit]


class _Rows(HTMLParser):
    """Collects ``<tr>`` rows of a disclosure list table: cell text by class plus the first link."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict[str, str]] = []
        self._row: dict[str, str] | None = None
        self._cell: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "tr":
            self._row = {}
        elif tag == "td" and self._row is not None:
            self._cell = a.get("class", "").split()[0] if a.get("class") else f"c{len(self._row)}"
            self._row.setdefault(self._cell, "")
        elif tag == "a" and self._row is not None and a.get("href"):
            self._row.setdefault("href", a["href"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "td":
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append({k: " ".join(v.split()) for k, v in self._row.items()})
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._row is not None and self._cell:
            self._row[self._cell] += data


class EgxDisclosureListAdapter(BaseAdapter):
    """DISABLED. Parser written against a hand-made fixture; the real page layout has NOT been characterised."""
    source_id, kind = "egx.disclosures", "disclosure"
    status = SourceStatus.DISABLED
    terms_note = "EGX terms of use / redistribution not reviewed; no entitlement assumed. Layout assumed from a fixture, not from the live site."
    retention_basis = "disclosure list entries (date, issuer, headline, link) only; documents are fetched separately with robots.txt honoured"
    source_identity = "EGX disclosure list page (unverified layout)"
    parser_version = "discovery/egx_disclosures/0-fixture"
    query_help = "optional list-page URL; default is a placeholder path (layout unverified)"
    DEFAULT_URL = "https://www.egx.com.eg/en/disclosures"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        p = _Rows()
        p.feed(res.body.decode("utf-8", errors="replace"))
        out = []
        for r in p.rows:
            if not r.get("href") or not r.get("title"):
                continue
            out.append(self._lead(res, query, url=urljoin(res.final_url, r["href"]), title=f"{r['issuer']}: {r['title']}" if r.get("issuer") else r["title"],
                                  published_at=_day_end(r.get("date")), inline=False, meta={"issuer_text": r.get("issuer", "")}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        url = query if urlsplit(query).scheme in ("http", "https") else self.DEFAULT_URL
        res = self._get(transport, url, accept="text/html", robots=True)
        return self._since(self.parse(res, query), since, limit)


class RssFeedAdapter(BaseAdapter):
    """Publisher RSS/Atom feed. ``query`` is the feed URL; entries become headline-level news leads."""
    source_id, kind = "rss.publisher", "news"
    terms_note = "Per-publisher terms; the retention basis must be reviewed per feed before enabling."
    retention_basis = "headline and short summary from a publisher-provided RSS/Atom feed, retained as provenance/evidence span only"
    source_identity = "publisher RSS/Atom feed"
    parser_version = "discovery/rss/1"
    query_help = "the feed URL (http/https)"

    def parse(self, res: FetchResult, query: str) -> list[Lead]:
        feed = feedparser.parse(res.body)
        if not feed.entries:
            raise ParseError(f"rss: no entries ({feed.get('bozo_exception')})")
        out = []
        for e in feed.entries:
            link, title = e.get("link"), _plain(e.get("title"))
            if not link or not title:
                continue
            struct = e.get("published_parsed") or e.get("updated_parsed")
            pub = datetime.fromtimestamp(calendar.timegm(struct), tz=timezone.utc) if struct else None
            out.append(self._lead(res, query, url=link, title=title, published_at=pub, summary=_plain(e.get("summary") or e.get("description")), inline=True,
                                  meta={"feed": feed.feed.get("title", "")}))
        return out

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        if urlsplit(query).scheme not in ("http", "https"):
            raise ValueError(f"rss.publisher needs a feed URL as the query; got {query!r}")
        res = self._get(transport, query, accept="application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5")
        return self._since(self.parse(res, query), since, limit)


class GitRefsAdapter(BaseAdapter):
    """Watches NAMED repositories' tags through git's smart-HTTP ref advertisement (no API, no search).

    ``GET https://github.com/{owner}/{repo}.git/info/refs?service=git-upload-pack`` returns pkt-lines
    "<sha> <ref>". Each tag becomes a lead (newest-looking tags first, by version sort). It detects new upstream
    releases of admitted components so they can be re-reviewed. It never downloads code.
    """
    source_id, kind = "git.refs", "repo"
    terms_note = "Public git ref advertisement over HTTPS; metadata only (ref names and commit ids)."
    retention_basis = "public git ref names and commit ids of named repositories; no source code retained"
    source_identity = "git smart-HTTP ref advertisement (github.com)"
    parser_version = "discovery/git-refs/1"
    query_help = "a named repository 'owner/repo'"
    BASE = "https://github.com"

    @staticmethod
    def parse_refs(body: bytes) -> list[tuple[str, str]]:
        """Parse pkt-line ref advertisement into (sha, ref) pairs; peeled '^{}' entries are dropped."""
        out, i = [], 0
        while i + 4 <= len(body):
            try:
                n = int(body[i:i + 4], 16)
            except ValueError as e:
                raise ParseError("git.refs: malformed pkt-line length") from e
            if n == 0:
                i += 4
                continue
            line = body[i + 4:i + n].split(b"\0")[0].strip().decode("utf-8", "replace")
            i += n
            if line.startswith("#"):
                continue
            parts = line.split(" ", 1)
            if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{40}", parts[0]) and not parts[1].endswith("^{}"):
                out.append((parts[0], parts[1]))
        if not out:
            raise ParseError("git.refs: no refs advertised")
        return out

    @staticmethod
    def _vkey(tag: str) -> tuple:
        semver = bool(re.fullmatch(r"v?\d+(\.\d+)*", tag))         # release-shaped tags before arbitrary names
        nums = [int(x) for x in re.findall(r"\d+", tag)]
        return (semver, nums, tag)

    def discover(self, transport: Transport, query: str, since: datetime | None, limit: int) -> list[Lead]:
        if not _REPO.match(query.strip()):
            raise ValueError(f"git.refs watches named repositories only ('owner/repo'); got {query!r}")
        slug = query.strip()
        res = self._get(transport, f"{self.BASE}/{slug}.git/info/refs?service=git-upload-pack",
                        accept="application/x-git-upload-pack-advertisement")
        refs = self.parse_refs(res.body)
        head = next((sha for sha, ref in refs if ref == "HEAD"), None)
        tags = sorted(((sha, ref[len("refs/tags/"):]) for sha, ref in refs if ref.startswith("refs/tags/")),
                      key=lambda t: self._vkey(t[1]), reverse=True)
        leads = [self._lead(res, slug, url=f"{self.BASE}/{slug}/releases/tag/{tag}", title=f"{slug} tag {tag}",
                            ids={"github": f"{slug}@{tag}".lower()}, inline=True, meta={"commit": sha, "tag": tag})
                 for sha, tag in tags[: max(limit - 1, 0)]]
        if head:
            leads.insert(0, self._lead(res, slug, url=f"{self.BASE}/{slug}", title=f"{slug} HEAD {head[:12]}",
                                       ids={"github": slug.lower()}, inline=True, meta={"commit": head, "ref": "HEAD"}))
        return leads[:limit]


def default_adapters() -> dict[str, BaseAdapter]:
    ads = [OpenAlexAdapter(), ArxivAdapter(), SemanticScholarAdapter(), GdeltAdapter(), GithubRepoAdapter(), GitRefsAdapter(), EgxDisclosureListAdapter(), RssFeedAdapter()]
    return {a.source_id: a for a in ads}


def resolve_adapter(name: str, adapters: dict[str, BaseAdapter] | None = None) -> BaseAdapter:
    """Exact source id, or its first dotted segment (``openalex`` -> ``openalex.api``)."""
    adapters = adapters or default_adapters()
    if name in adapters:
        return adapters[name]
    hits = [a for sid, a in adapters.items() if sid.split(".")[0] == name]
    if len(hits) == 1:
        return hits[0]
    raise KeyError(f"unknown source {name!r}; known: {', '.join(sorted(adapters))}")
