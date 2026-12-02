"""Source registry. Only ``CERTIFIED`` sources may feed real evidence automatically.

Every live network adapter is a disabled stub: nothing here performs network I/O. Terms notes
record what is *not yet reviewed*; they are not legal conclusions. A source becomes CERTIFIED only
by an owner decision backed by a reviewed terms note and a tested adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable


class SourceStatus(str, Enum):
    """What stands between this source and usable evidence. The label is not a severity ranking.

    ``BLOCKED_BY_NETWORK`` means a request from this machine could not complete against that host — for
    whatever reason the record shows (container policy, a remote TLS reset, or a WAF challenge we do not
    bypass). ``UNCERTIFIED`` means the route was not certified: it may have answered, may have been
    reached only once, or may never have been resolved at all. ``CERTIFIED`` is the owner's to grant.
    """

    CERTIFIED = "CERTIFIED"
    UNCERTIFIED = "UNCERTIFIED"
    DISABLED = "DISABLED"
    BLOCKED_BY_NETWORK = "BLOCKED_BY_NETWORK"


class SourceUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class SourceEntry:
    source_id: str
    kind: str                        # "manual_csv" | "exchange" | "regulator" | "depository" | "issuer" | "prices_api" | "macro_api" | "news_api" | "rss"
    url: str | None
    status: SourceStatus
    terms_note: str
    reason: str
    adapter: Callable[..., Any] | None = None

    @property
    def usable(self) -> bool:
        return self.status == SourceStatus.CERTIFIED and self.adapter is not None


def _disabled(source_id: str) -> Callable[..., Any]:
    def adapter(*_a: Any, **_k: Any) -> Any:
        raise SourceUnavailable(f"{source_id}: live adapter is a disabled stub (no network I/O is implemented or permitted)")
    adapter.__name__ = f"disabled_{source_id.replace(':', '_').replace('.', '_')}"
    return adapter


def _csv_owner(*args: Any, **kwargs: Any) -> Any:
    from egxlab.ingest.csv_import import import_csv  # lazy: avoids import cycle
    return import_csv(*args, **kwargs)


_NET = "Outbound access to this host is blocked by policy in the development container; the adapter could not be exercised."

# Every gap row points at this route. Blocked or unreviewed sources still have to be able to yield
# evidence today, and intake borrows none of a fetch's authority: it records a person handing us a file.
INTAKE_ROUTE = "newsdoc.intake.intake_dir / intake_file"


def _entry(sid: str, kind: str, url: str | None, status: SourceStatus, terms: str, reason: str) -> SourceEntry:
    return SourceEntry(sid, kind, url, status, terms, reason, _disabled(sid))


REGISTRY: dict[str, SourceEntry] = {e.source_id: e for e in [
    SourceEntry("csv:owner", "manual_csv", None, SourceStatus.CERTIFIED,
                "Owner-supplied files; owner is responsible for the right to retain the data (retention_basis is mandatory in provenance).",
                "Documented manual route with mandatory provenance; see docs/schemas/csv_import.md.", _csv_owner),
    _entry("egx.website", "exchange", "https://www.egx.com.eg", SourceStatus.BLOCKED_BY_NETWORK,
           "Terms of use / redistribution not yet reviewed; no entitlement assumed.", _NET + " Publication timestamps unverified."),
    _entry("fra.website", "regulator", "https://www.fra.gov.eg", SourceStatus.UNCERTIFIED,
           "Terms not yet reviewed.", "Document formats and publication-time semantics not yet characterised; no adapter tested."),
    _entry("mcdr.website", "depository", "https://www.mcdr.com.eg", SourceStatus.UNCERTIFIED,
           "Terms not yet reviewed.", "Corporate-action / settlement material format not yet characterised; no adapter tested."),
    _entry("eodhd.free", "prices_api", "https://eodhd.com", SourceStatus.DISABLED,
           "Free-tier terms, rate limits and EGX coverage not reviewed; requires an API key the app does not hold.",
           "Disabled: EGX coverage, adjustment conventions and history depth unverified; adjusted-price feeds must not be mixed with raw bars."),
    _entry("worldbank.api", "macro_api", "https://api.worldbank.org", SourceStatus.BLOCKED_BY_NETWORK,
           "Terms not yet reviewed in this project.", _NET + " Annual/lagged series would need vintage handling before use."),
    _entry("fred.api", "macro_api", "https://fred.stlouisfed.org", SourceStatus.BLOCKED_BY_NETWORK,
           "Requires API key; terms not yet reviewed in this project.", _NET + " Vintage (ALFRED) handling needed for point-in-time use."),
    _entry("gdelt.api", "news_api", "https://api.gdeltproject.org", SourceStatus.BLOCKED_BY_NETWORK,
           "Terms not yet reviewed in this project.", _NET + " Event timestamps are processing times, not necessarily publication times."),
    _entry("rss.publisher", "rss", None, SourceStatus.UNCERTIFIED,
           "Per-publisher terms; headline/summary retention basis must be set per feed before enabling.",
           "No feed selected or reviewed; extract.feeds parses local files only."),
    # --- registered 2026-11-03 from the probes in the task record: each row is the written form of a gap
    _entry("egx.beta_disclosures", "exchange", "https://beta.egx.com.eg/en", SourceStatus.UNCERTIFIED,
           "EGX beta site terms of use and redistribution rights not yet reviewed; a 200 response is not a licence to reuse or redistribute the disclosures it served.",
           f"2026-11-03 probe: /en answered 200 with 376,364 bytes and about twelve dated market disclosures embedded in the SPA payload, and /en/news/296947 answered 200 with a dd/mm/yyyy date and no timezone stated; robots.txt and sitemap.xml both returned the F5 BIG-IP ASM 'Request Rejected' page (246 bytes each), so the discovery layer is gated and the history depth is unknown. Stands in until the owner certifies a route: {INTAKE_ROUTE} on a locally held copy."),
    _entry("egx.xbrl", "exchange", None, SourceStatus.UNCERTIFIED,
           "EGX/EGID XBRL programme terms not yet reviewed — no route was located from which to review them; nothing here establishes that structured filings exist or are publicly accessible.",
           f"Registered as a coverage gap rather than a failed fetch: the research package records only an announcement (02_SOURCE_REGISTER.csv row SRC-040; XBRL International, 2024-01-19, planning XBRL e-disclosure by 2025 with EGID) and marks its current status UNVERIFIABLE, and on 2026-11-03 no XBRL or e-disclosure route was resolved from this machine, so no request to one was made. Stands in: {INTAKE_ROUTE} for statements held locally."),
    _entry("cibeg.ir", "issuer", "https://www.cibeg.com/en/investor-relations", SourceStatus.BLOCKED_BY_NETWORK,
           "CIB investor-relations terms not yet reviewed; issuer disclosure pages are not assumed reusable and no entitlement is claimed here.",
           f"2026-11-03 probe: www.cib.eg/en/investor-relations redirected to a cibeg.com not-found page (host migrated, path unmapped) and www.cibeg.com/en/investor-relations returned a 212-byte Imperva Incapsula JS-challenge stub instead of the page; that host's robots.txt returned the Incapsula block page. The challenge is an access control and is not bypassed, so this route is a recorded gap. Stands in: {INTAKE_ROUTE} with an owner-held PDF or HTML."),
    _entry("mubasher.api", "news_api", "https://www.mubasher.info/api/", SourceStatus.UNCERTIFIED,
           "Mubasher terms of use and redistribution rights not yet reviewed; robots permission for a page is not a licence to reuse what it shows.",
           f"2026-11-03 probe: robots.txt answered 200 with 3,391 bytes, asks for a five-second crawl delay and carries a Disallow for /api/, so no request was made to /api/ and the site was not crawled further. The feed is an unexercised route, not a working source. Stands in for a specific document: {INTAKE_ROUTE}."),
    _entry("enterpriseam.wp_rest", "news_api", "https://enterpriseam.com/egypt/wp-json/wp/v2/posts", SourceStatus.UNCERTIFIED,
           "Enterprise AM terms not yet reviewed; a WordPress REST endpoint that answers and a robots file that does not disallow it are accessibility, not a licence to reuse or redistribute.",
           f"2026-11-03 probe: /egypt/wp-json/wp/v2/posts answered 200 as JSON at ten posts per page with X-WP-Total 70,150 and a date plus date_gmt on each post, behind Cloudflare with no challenge served; the apex robots.txt disallows only /wp-admin/ and /egypt/robots.txt 404'd. Unverified: issuer coverage, whether posts are issuer-authored or third-party commentary, and how far back the route serves. Nothing reads it automatically. Stands in today: {INTAKE_ROUTE}."),
]}


def get_source(source_id: str) -> SourceEntry:
    try:
        return REGISTRY[source_id]
    except KeyError:
        raise KeyError(f"unregistered source {source_id!r}") from None


def certified_sources() -> list[SourceEntry]:
    return [e for e in REGISTRY.values() if e.usable]


def run_adapter(source_id: str, *args: Any, **kwargs: Any) -> Any:
    """Call an adapter only if its source is CERTIFIED; everything else is refused with the reason."""
    e = get_source(source_id)
    if e.status != SourceStatus.CERTIFIED or e.adapter is None:
        raise SourceUnavailable(f"{source_id} is {e.status.value}: {e.reason}")
    return e.adapter(*args, **kwargs)
