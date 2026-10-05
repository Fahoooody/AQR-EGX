"""URL canonicalisation and external-id keys: the dedupe vocabulary of the discovery queue.

Pure functions, no I/O. A lead's *keys* are every identifier that proves two leads are the same
thing: external-id keys (``doi:``, ``arxiv:``, ``github:`` ...) plus the canonical URL (``url:``).
"""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

_TRACKING_EXACT = {"fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid", "igshid", "yclid"}
_DEFAULT_PORTS = {"http": 80, "https": 443}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ARXIV_NEW = re.compile(r"^\d{4}\.\d{4,5}$")


def _is_tracking(key: str) -> bool:
    k = key.lower()
    return k.startswith("utm_") or k in _TRACKING_EXACT


def canonicalize_url(url: str) -> str:
    """Lower-case scheme/host, drop fragment, tracking params and default port, sort the remaining
    query params, strip the trailing slash (a bare root becomes ``scheme://host``)."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if ":" in host:                       # IPv6 literal
        host = f"[{host}]"
    port = parts.port
    netloc = host if port is None or _DEFAULT_PORTS.get(scheme) == port else f"{host}:{port}"
    if parts.username:
        netloc = f"{parts.username}@{netloc}"
    path = parts.path
    if path.endswith("/"):
        path = path.rstrip("/")
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not _is_tracking(k))
    return urlunsplit((scheme, netloc, path, urlencode(query, quote_via=quote), ""))


def normalize_doi(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    return s.strip().lower()


def normalize_arxiv(s: str) -> str:
    """arXiv id without version and without URL/``arXiv:`` prefix (``2401.01234v2`` -> ``2401.01234``)."""
    s = s.strip()
    s = re.sub(r"^(?:https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/|arxiv:\s*)", "", s, flags=re.I)
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    s = re.sub(r"v\d+$", "", s)
    return s.lower()


def normalize_github(s: str) -> str:
    s = s.strip()
    s = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", s, flags=re.I)
    s = re.sub(r"\.git$", "", s.rstrip("/"))
    return "/".join(s.split("/")[:2]).lower()


_NORMALIZERS = {"doi": normalize_doi, "arxiv": normalize_arxiv, "github": normalize_github}
_PRIORITY = ["doi", "arxiv", "github"]


def ids_from_url(url: str) -> dict[str, str]:
    """External ids recognisable from the URL itself (so a news link to an arXiv page dedupes with the paper)."""
    p = urlsplit(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    out: dict[str, str] = {}
    if host in ("doi.org", "dx.doi.org") and p.path.strip("/"):
        out["doi"] = p.path.strip("/")
    elif host in ("arxiv.org", "export.arxiv.org") and re.match(r"^/(abs|pdf)/", p.path):
        out["arxiv"] = p.path.split("/", 2)[2]
    elif host == "github.com" and len([x for x in p.path.split("/") if x]) == 2:
        out["github"] = p.path
    return out


def external_keys(ids: dict[str, str]) -> list[str]:
    """Normalised ``scheme:value`` keys, doi/arxiv/github first, then other ids sorted."""
    keys = []
    for name in sorted(ids, key=lambda n: (_PRIORITY.index(n) if n in _PRIORITY else len(_PRIORITY), n)):
        v = ids[name]
        if not v or not str(v).strip():
            continue
        norm = _NORMALIZERS.get(name, lambda x: x.strip().lower())(str(v))
        if norm:
            keys.append(f"{name}:{norm}")
    return keys


def lead_keys(canonical_url: str, ids: dict[str, str]) -> list[str]:
    merged = {**ids_from_url(canonical_url), **{k: v for k, v in ids.items() if v}}
    return external_keys(merged) + [f"url:{canonical_url}"]


def sanitize_text(s: str | None, limit: int = 600) -> str | None:
    """Retrieved text is data: strip control characters, collapse whitespace, truncate. Never interpreted."""
    if s is None:
        return None
    s = " ".join(_CTRL.sub(" ", s).split())
    return s[:limit] or None
