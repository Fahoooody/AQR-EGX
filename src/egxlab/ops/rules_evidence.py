"""Public market-rule EVIDENCE collection (``rules verify-public``) and operator confirmation (``rules confirm``).

A keyword match on a web page is not regulatory verification: it establishes neither applicability, nor
exceptions, nor the effective date. So this module is split in two steps and the machine step never verifies:

1. ``egxlab rules verify-public`` (:func:`collect_evidence`): for each check in ``config/market_rules_checks.json``
   fetch the primary URL through the discovery transport (robots.txt honoured, bounded retries, stop on
   401/403/429), **archive the raw bytes** as ``<evidence_dir>/<rule_id>/<sha256>.<ext>`` with a JSON sidecar
   ``<sha256>.json`` (url, final_url, http status, content-type, retrieved_at, sha256, transport LIVE|FIXTURE, robots
   result), extract the **passages** around each phrase match, and write ``<rule_id>/candidates.json`` with status
   ``CANDIDATE`` / ``NO_MATCH`` / ``BLOCKED`` / ``NO_PRIMARY_URL`` / ``ERROR``. It never emits VERIFIED.
2. ``egxlab rules confirm`` (:func:`confirm_rule`): promotes ONE rule from ONE archived evidence item, and only when
   the operator supplies verbatim quotes for the value, the units, the scope/applicability and the effective date.
   The archive is re-hashed, every quote must occur verbatim (whitespace/case/digit-normalised) in the archived page
   text, the rule's numeric value must appear in the value quote, and a placeholder effective date can only be
   replaced by an operator-given ``--effective-from`` that is itself present in the effective-date quote.
   Evidence fetched through ``FixtureTransport`` stays FIXTURE: the output provenance says ``"origin": "FIXTURE"``,
   so the real RuleBook never uses it.

Whether a quote means what the operator says it means is the operator's judgement; this code proves only that the
quoted text exists in the archived primary page, that the numbers/date match, and records who-quoted-what.
"""
from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from egxlab.discovery.models import DiscoveryError, RobotsDisallowed

CONTEXT_CHARS = 300
MAX_PASSAGES_PER_PHRASE = 5
MIN_QUOTE_CHARS = 8
STOP_STATUSES = (401, 403, 429)
NEVER_VERIFIED_NOTE = "CANDIDATE is not verification: run `egxlab rules confirm` with verbatim quotes to promote a rule."

_DIGITS = str.maketrans({**{chr(0x0660 + i): str(i) for i in range(10)}, **{chr(0x06F0 + i): str(i) for i in range(10)},
                         "٫": ".", "٬": ",", "٪": "%"})


# ---------------------------------------------------------------------------------------------- text helpers
def norm_text(text: str) -> str:
    """Whitespace-collapsed, lower-cased, Arabic-Indic digits mapped to ASCII. Applied to pages AND quotes."""
    return re.sub(r"\s+", " ", text.translate(_DIGITS)).strip().lower()


def page_text(body: bytes) -> str:
    raw = body.decode("utf-8", errors="replace")
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<!--.*?-->", " ", raw)
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def _ext(content_type: str, body: bytes) -> str:
    ct = content_type.split(";")[0].strip().lower()
    for key, ext in (("html", "html"), ("pdf", "pdf"), ("json", "json"), ("xml", "xml"), ("text/plain", "txt")):
        if key in ct:
            return ext
    return "html" if body.lstrip()[:1] == b"<" else "bin"


def _is_text_type(ext: str) -> bool:
    return ext in ("html", "json", "xml", "txt")


def find_passages(text_norm: str, phrases: list[str]) -> tuple[list[dict[str, Any]], list[str]]:
    """Every phrase match (up to a cap) with +-CONTEXT_CHARS of normalised text and offsets into ``text_norm``."""
    passages: list[dict[str, Any]] = []
    missing: list[str] = []
    for ph in phrases:
        p = norm_text(ph)
        found = 0
        pos = text_norm.find(p) if p else -1
        while pos >= 0 and found < MAX_PASSAGES_PER_PHRASE:
            lo, hi = max(0, pos - CONTEXT_CHARS), min(len(text_norm), pos + len(p) + CONTEXT_CHARS)
            passages.append({"phrase": ph, "offset": pos, "match_end": pos + len(p), "context_start": lo, "context_end": hi,
                             "text": text_norm[lo:hi]})
            found += 1
            pos = text_norm.find(p, pos + len(p))
        if not found:
            missing.append(ph)
    return passages, missing


# ------------------------------------------------------------------------------------------ evidence collection
@dataclass
class CheckResult:
    rule_id: str
    url: str | None
    status: str                    # CANDIDATE | NO_MATCH | BLOCKED | NO_PRIMARY_URL | ERROR   (never VERIFIED)
    missing: list[str]
    sha256: str | None = None
    http_status: int | None = None
    detail: str = ""
    evidence_id: str | None = None
    transport: str | None = None   # LIVE | FIXTURE
    robots: str | None = None      # allowed | disallowed | unavailable | not_checked
    archive_path: str | None = None
    passages: list[dict[str, Any]] = field(default_factory=list)


def _transport_kind(transport: Any) -> str:
    """LIVE only for a transport that declares REAL origin; anything else (fixtures, stubs, unknown) is FIXTURE."""
    return "LIVE" if getattr(getattr(transport, "origin", None), "value", "") == "REAL" else "FIXTURE"


def _write_json(path: Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def _archive(root: Path, rule_id: str, res: Any, kind: str, robots: str) -> tuple[str, Path, str]:
    """Write raw bytes + sidecar. Returns (sha256, archive path, effective transport kind)."""
    sha = hashlib.sha256(res.body).hexdigest()
    d = root / rule_id
    d.mkdir(parents=True, exist_ok=True)
    ext = _ext(res.headers.get("content-type", ""), res.body)
    path = d / f"{sha}.{ext}"
    if not path.exists():
        path.write_bytes(res.body)
    side = d / f"{sha}.json"
    retrieved = res.fetched_at.isoformat()
    meta: dict[str, Any] = {}
    if side.exists():
        try:
            meta = json.loads(side.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
    if meta.get("transport") == "FIXTURE" or kind == "FIXTURE":
        kind = "FIXTURE"                                      # FIXTURE is sticky: byte-identical pages never upgrade
    retrievals = list(meta.get("retrievals", []))
    retrievals.append({"retrieved_at": retrieved, "transport": kind, "attempts": res.attempts})
    meta = {"rule_id": rule_id, "evidence_id": f"{rule_id}/{sha}", "url": res.requested_url, "final_url": res.final_url,
            "http_status": res.status, "content_type": res.headers.get("content-type", ""), "retrieved_at": meta.get("retrieved_at", retrieved),
            "sha256": sha, "bytes": len(res.body), "archive_file": path.name, "transport": kind, "robots": robots,
            "retrievals": retrievals}
    _write_json(side, meta)
    return sha, path, kind


def collect_evidence(checks: list[dict[str, Any]], transport: Any, evidence_root: Path) -> list[CheckResult]:
    """Fetch, archive and extract passages. Writes ``<evidence_root>/<rule_id>/candidates.json`` per check."""
    evidence_root = Path(evidence_root)
    kind = _transport_kind(transport)
    stopped: dict[str, str] = {}                              # host -> reason (401/403/429 seen: stop hammering it)
    out: list[CheckResult] = []
    for c in checks:
        r = _collect_one(c, transport, evidence_root, kind, stopped)
        d = evidence_root / c["rule_id"]
        d.mkdir(parents=True, exist_ok=True)
        _write_json(d / "candidates.json", {
            "rule_id": r.rule_id, "url": r.url, "status": r.status, "transport": r.transport or kind, "robots": r.robots,
            "http_status": r.http_status, "evidence_id": r.evidence_id, "sha256": r.sha256, "archive_path": r.archive_path,
            "phrases": list(c.get("phrases", [])), "missing_phrases": r.missing, "passages": r.passages, "detail": r.detail,
            "collected_at": datetime.now(timezone.utc).isoformat(), "note": NEVER_VERIFIED_NOTE})
        out.append(r)
    return out


def _collect_one(c: dict[str, Any], transport: Any, root: Path, kind: str, stopped: dict[str, str]) -> CheckResult:
    rid, url, phrases = c["rule_id"], c.get("url"), list(c.get("phrases", []))
    if not url:
        return CheckResult(rid, None, "NO_PRIMARY_URL", phrases, detail=c.get("note", ""), transport=kind, robots="not_checked")
    host = urlsplit(url).netloc
    if host in stopped:
        return CheckResult(rid, url, "BLOCKED", phrases, detail=f"not fetched: {stopped[host]}", transport=kind, robots="not_checked")
    try:
        res = transport.get(url, headers={"Accept": "text/html"}, respect_robots=True)
    except RobotsDisallowed as e:
        unavailable = "robots_unavailable" in str(e)
        return CheckResult(rid, url, "BLOCKED", phrases, detail=f"{type(e).__name__}: {e}", transport=kind,
                           robots="unavailable" if unavailable else "disallowed")
    except DiscoveryError as e:
        return CheckResult(rid, url, "BLOCKED", phrases, detail=f"{type(e).__name__}: {e}", transport=kind, robots="allowed")
    except Exception as e:  # network stack errors are reported, not raised
        return CheckResult(rid, url, "ERROR", phrases, detail=f"{type(e).__name__}: {e}", transport=kind, robots="not_checked")
    sha, path, kind = _archive(root, rid, res, kind, "allowed")
    base = dict(sha256=sha, http_status=res.status, evidence_id=f"{rid}/{sha}", transport=kind, robots="allowed",
                archive_path=str(path))
    if res.status in STOP_STATUSES:
        stopped[host] = f"HTTP {res.status} from {host}; stopping requests to this host"
        return CheckResult(rid, url, "BLOCKED", phrases, detail=f"HTTP {res.status}; host marked stopped", **base)
    if not res.ok:
        return CheckResult(rid, url, "BLOCKED", phrases, detail=f"non-2xx response ({res.status})", **base)
    if not _is_text_type(path.suffix.lstrip(".")):
        return CheckResult(rid, url, "NO_MATCH", phrases, detail=f"content-type {res.headers.get('content-type', '?')!r}: "
                           "no text extraction; read the archived file manually", **base)
    passages, missing = find_passages(norm_text(page_text(res.body)), phrases)
    status = "CANDIDATE" if passages else "NO_MATCH"
    return CheckResult(rid, url, status, missing, passages=passages, **base)


# --------------------------------------------------------------------------------------------- number / date helpers
_NUM = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
                  r"(%|‰|per\s*(?:thousand|mille|mil)\b|per\s*cent\b|percent\b|pct\b|bps\b|basis\s+points?\b)?")
_DATE_LIKE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{2,4}")
_UNIT_DIV = {"%": 100, "‰": 1000, "bps": 10000}


def _unit_div(u: str | None) -> int:
    if not u:
        return 1
    u = re.sub(r"\s+", "", u)
    if u in _UNIT_DIV:
        return _UNIT_DIV[u]
    if u.startswith("perthousand") or u.startswith("permille") or u.startswith("permil"):
        return 1000
    if u.startswith("basispoint"):
        return 10000
    return 100                                                  # percent / per cent / pct


def quote_numbers(quote_norm: str) -> list[tuple[Decimal, int]]:
    """(number, divisor) pairs: 20% -> (20, 100) i.e. 0.2; T+2 -> (2, 1). ISO/slash dates are ignored."""
    s = _DATE_LIKE.sub(" ", quote_norm)
    out = []
    for m in _NUM.finditer(s):
        try:
            out.append((Decimal(m.group(1).replace(",", "")), _unit_div(m.group(2))))
        except InvalidOperation:
            continue
    return out


def numeric_leaves(value: Any) -> list[str]:
    """Non-zero numeric scalars of a rule value (strings like "0.001" included); nulls, booleans and words ignored."""
    out: list[str] = []
    if isinstance(value, dict):
        for v in value.values():
            out += numeric_leaves(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            out += numeric_leaves(v)
    elif isinstance(value, (int, float, str)) and not isinstance(value, bool):
        try:
            d = Decimal(str(value).strip())
        except InvalidOperation:
            return out
        if d.is_finite() and d != 0:
            out.append(str(value).strip())
    return out


def value_in_quote(leaf: str, quote_norm: str) -> bool:
    d = Decimal(leaf)
    return any(Decimal(n) / div == d for n, div in quote_numbers(quote_norm))


_MONTHS = {m: i + 1 for i, names in enumerate([
    ("january", "jan"), ("february", "feb"), ("march", "mar"), ("april", "apr"), ("may",), ("june", "jun"), ("july", "jul"),
    ("august", "aug"), ("september", "sep", "sept"), ("october", "oct"), ("november", "nov"), ("december", "dec")])
    for m in names}
_MONTHS.update({m: i + 1 for i, m in enumerate(["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر",
                                               "أكتوبر", "نوفمبر", "ديسمبر"])})
_MON = "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True))
_D_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_D_DMY = re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\.?,?\s+(\d{{4}})(?!\d)")
_D_MDY = re.compile(rf"(?<!\w)({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\d)")


def dates_in(quote_norm: str) -> set[date]:
    """Dates recognisable in a normalised quote: ISO, ``D Month YYYY``, ``Month D, YYYY`` (English or Arabic month names)."""
    found: set[date] = set()
    for rx, order in ((_D_ISO, "ymd"), (_D_DMY, "dmy"), (_D_MDY, "mdy")):
        for m in rx.finditer(quote_norm):
            g = m.groups()
            try:
                if order == "ymd":
                    y, mo, d = int(g[0]), int(g[1]), int(g[2])
                elif order == "dmy":
                    d, mo, y = int(g[0]), _MONTHS[g[1]], int(g[2])
                else:
                    mo, d, y = _MONTHS[g[0]], int(g[1]), int(g[2])
                found.add(date(y, mo, d))
            except (ValueError, KeyError):
                continue
    return found


# ----------------------------------------------------------------------------------------------------- confirmation
class ConfirmRefused(ValueError):
    """The rule was NOT promoted; the message says which requirement failed."""


def _load_evidence(evidence_root: Path, rule_id: str, evidence: str) -> tuple[dict[str, Any], Path, bytes]:
    ev = evidence.split("/")[-1].strip().lower()
    d = Path(evidence_root) / rule_id
    if not d.is_dir():
        raise ConfirmRefused(f"no archived evidence for rule {rule_id!r} under {evidence_root}")
    cands = sorted(p for p in d.glob("*.json") if p.name != "candidates.json" and p.stem.startswith(ev))
    if len(ev) < 12 or len(cands) != 1:
        raise ConfirmRefused(f"evidence {evidence!r} does not identify exactly one archived item for {rule_id!r} (give the full sha256)")
    side = cands[0]
    try:
        meta = json.loads(side.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfirmRefused(f"evidence sidecar {side.name} is not valid JSON") from e
    sha = str(meta.get("sha256", ""))
    archive = d / str(meta.get("archive_file", ""))
    if sha != side.stem or not archive.is_file() or archive.name.split(".")[0] != sha:
        raise ConfirmRefused(f"evidence sidecar {side.name} is inconsistent with the archive file name")
    body = archive.read_bytes()
    if hashlib.sha256(body).hexdigest() != sha:
        raise ConfirmRefused(f"archived file {archive.name} was modified: its sha256 no longer matches {sha}")
    if meta.get("rule_id") != rule_id:
        raise ConfirmRefused("evidence sidecar belongs to a different rule_id")
    if meta.get("transport") not in ("LIVE", "FIXTURE"):
        raise ConfirmRefused("evidence sidecar has no valid transport kind (LIVE|FIXTURE)")
    if not 200 <= int(meta.get("http_status", 0)) < 300:
        raise ConfirmRefused(f"evidence has HTTP status {meta.get('http_status')}: not a successful fetch of the primary page")
    return meta, archive, body


def confirm_rule(*, rule_id: str, evidence: str, value_quote: str, units_quote: str, scope_quote: str, effective_date_quote: str,
                 effective_from: str | None, exception_quotes: list[str] | None = None, derived_leaves: list[str] | None = None,
                 public_csv: Path, checks_path: Path, evidence_root: Path, out: Path,
                 confirmed_at: str | None = None) -> dict[str, Any]:
    """Promote one rule to VERIFIED (new id ``<rule_id>-verified``) or raise :class:`ConfirmRefused`. Writes ``out`` (CSV),
    ``<out>.provenance.json`` and ``<out>.confirmation.json``."""
    meta, archive, body = _load_evidence(evidence_root, rule_id, evidence)
    sha = meta["sha256"]
    rows = list(csv.DictReader(io.StringIO(Path(public_csv).read_text(encoding="utf-8"))))
    fieldnames = list(rows[0].keys()) if rows else []
    row = next((r for r in rows if r["rule_id"] == rule_id), None)
    if row is None:
        raise ConfirmRefused(f"rule {rule_id!r} is not in {public_csv}")
    check = next((c for c in json.loads(Path(checks_path).read_text(encoding="utf-8"))["checks"] if c["rule_id"] == rule_id), None)
    if check is None or not check.get("url") or check["url"] != meta.get("url"):
        raise ConfirmRefused("the evidence URL is not the primary URL configured for this rule in the checks file")
    ext = archive.suffix.lstrip(".")
    if not _is_text_type(ext):
        raise ConfirmRefused(f"archived page is {ext!r}: text extraction unsupported; quotes cannot be checked mechanically")
    text = norm_text(page_text(body))

    quotes = {"value": value_quote, "units": units_quote, "scope": scope_quote, "effective_date": effective_date_quote}
    exceptions = [q for q in (exception_quotes or [])]
    for name, q in {**quotes, **{f"exception[{i}]": q for i, q in enumerate(exceptions)}}.items():
        qn = norm_text(q or "")
        if not qn:
            raise ConfirmRefused(f"missing {name} quote: value, units, scope/applicability and effective-date quotes are all required")
        if len(qn) < MIN_QUOTE_CHARS:
            raise ConfirmRefused(f"{name} quote is too short ({len(qn)} chars < {MIN_QUOTE_CHARS}); quote the full sentence")
        if qn not in text:
            raise ConfirmRefused(f"{name} quote does not occur verbatim in the archived page {archive.name}")

    # value: every non-zero numeric leaf of value_json must appear in the value quote (20% == 0.2, 0.5 per thousand == 0.0005)
    try:
        value = json.loads(row["value_json"])
    except ValueError as e:
        raise ConfirmRefused(f"rule value_json is not valid JSON: {e}") from e
    derived = {str(x).strip() for x in (derived_leaves or [])}
    leaves = numeric_leaves(value)
    if not leaves:
        raise ConfirmRefused("rule value has no non-zero numeric component to check against the value quote")
    vq = norm_text(value_quote)
    absent = [lf for lf in leaves if lf not in derived and not value_in_quote(lf, vq)]
    if absent:
        raise ConfirmRefused(f"value(s) {absent} from the rule's value_json do not appear in the value quote "
                             "(pass --derived-leaf for values that are an encoding rather than a quoted number)")
    bad_derived = sorted(derived - set(leaves))
    if bad_derived:
        raise ConfirmRefused(f"--derived-leaf {bad_derived} is not a numeric leaf of the rule value")

    # effective date: a placeholder date is never promoted by a matching number on a current page
    basis = (row.get("effective_from_basis") or "placeholder").strip().lower()
    if basis != "stated":
        basis = "placeholder"
    if effective_from:
        try:
            eff = date.fromisoformat(effective_from.strip())
        except ValueError as e:
            raise ConfirmRefused(f"--effective-from must be YYYY-MM-DD, got {effective_from!r}") from e
    elif basis == "stated":
        try:
            eff = date.fromisoformat((row.get("effective_from") or "").strip())
        except ValueError as e:
            raise ConfirmRefused("rule row has no valid stated effective_from; pass --effective-from") from e
    else:
        raise ConfirmRefused("the rule's effective_from is a placeholder: promotion needs --effective-from YYYY-MM-DD, "
                             "quoted in the effective-date passage of the primary page")
    if eff not in dates_in(norm_text(effective_date_quote)):
        raise ConfirmRefused(f"effective date {eff.isoformat()} does not appear in the effective-date quote "
                             "(recognised forms: YYYY-MM-DD, D Month YYYY, Month D, YYYY)")

    now = confirmed_at or datetime.now(timezone.utc).isoformat()
    origin = "FIXTURE" if meta["transport"] == "FIXTURE" else "REAL"
    evidence_id = meta["evidence_id"]
    primary_source = f"{meta['url']} sha256:{sha} retrieved {meta['retrieved_at']} evidence:{evidence_id}"
    confirmation = {
        "rule_id": rule_id, "verified_rule_id": rule_id + "-verified", "origin": origin, "evidence_id": evidence_id, "sha256": sha,
        "url": meta["url"], "final_url": meta.get("final_url"), "retrieved_at": meta["retrieved_at"], "confirmed_at": now,
        "transport": meta["transport"], "robots": meta.get("robots"), "quotes": quotes, "exception_quotes": exceptions,
        "effective_from": eff.isoformat(), "effective_from_basis_before": basis, "derived_leaves": sorted(derived),
        "superseded_notes": row.get("notes") or "",
        "statement": "quotes verified verbatim in the archived page; meaning/applicability asserted by the operator"}
    notes = (f"CONFIRMED by operator against archived primary page evidence:{evidence_id}. "
             f"quotes={json.dumps({**quotes, 'exceptions': exceptions}, ensure_ascii=False)}")
    new_row = {k: row.get(k, "") for k in fieldnames}
    new_row.update({"rule_id": rule_id + "-verified", "verification": "VERIFIED", "primary_source": primary_source,
                    "effective_from": eff.isoformat(), "notes": notes})
    if "effective_from_basis" in new_row:
        new_row["effective_from_basis"] = "stated"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames)
    w.writeheader()
    w.writerow(new_row)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(buf.getvalue(), encoding="utf-8")
    prov_src = Path(str(public_csv) + ".provenance.json")
    prov: dict[str, Any] = json.loads(prov_src.read_text(encoding="utf-8")) if prov_src.exists() else {"dataset": "market_rules"}
    prov.update({
        "origin": origin, "retrieved_at": meta["retrieved_at"], "source_url": meta["url"], "dataset": "market_rules",
        "source_identity": (f"FIXTURE evidence (not a real fetch): {meta['url']} sha256:{sha}" if origin == "FIXTURE"
                            else f"Primary page {meta['url']} sha256:{sha} archived as evidence:{evidence_id}"),
        "retention_basis": prov.get("retention_basis") or "public regulator/broker pages; facts with citations",
        "published_at_policy": prov.get("published_at_policy") or "unknown",
        "notes": ("FIXTURE origin: not usable in real mode. " if origin == "FIXTURE" else "") +
                 "rule confirmed by egxlab rules confirm from operator quotes verified verbatim in the archived page"})
    _write_json(Path(str(out) + ".provenance.json"), prov)
    _write_json(Path(str(out) + ".confirmation.json"), confirmation)
    return confirmation


# ------------------------------------------------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    """``egxlab rules verify-public``: collect and archive evidence (never verifies)."""
    import argparse

    from egxlab.config import ROOT
    from egxlab.discovery.transport import FixtureTransport, HttpTransport

    ap = argparse.ArgumentParser(prog="egxlab rules verify-public",
                                 description="Collect and archive primary-page evidence for public market rules (CANDIDATE only; use `rules confirm` to verify)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--live", action="store_true")
    g.add_argument("--fixtures")
    ap.add_argument("--evidence-dir", default=str(ROOT / "data" / "verification" / "rule_evidence"))
    ap.add_argument("--checks", default=str(ROOT / "config" / "market_rules_checks.json"))
    a = ap.parse_args(argv)
    checks = json.loads(Path(a.checks).read_text(encoding="utf-8"))["checks"]
    transport = HttpTransport(max_retries=1) if a.live else FixtureTransport(Path(a.fixtures))
    results = collect_evidence(checks, transport, Path(a.evidence_dir))
    for r in results:
        d = asdict(r)
        d["passages"] = len(r.passages)
        print(json.dumps(d))
    n = sum(r.status == "CANDIDATE" for r in results)
    print(f"{n} of {len(results)} rules have CANDIDATE passages in {a.evidence_dir}; none is verified. "
          "Review each archived page, then: egxlab rules confirm --rule-id ID --evidence SHA256 --value-quote ... "
          "--units-quote ... --scope-quote ... --effective-date-quote ... [--effective-from YYYY-MM-DD]")
    return 0


def confirm_main(argv: list[str] | None = None) -> int:
    """``egxlab rules confirm``: promote ONE rule from ONE archived evidence item with operator quotes."""
    import argparse

    from egxlab.config import ROOT

    ap = argparse.ArgumentParser(prog="egxlab rules confirm", description="Promote one rule to VERIFIED from archived evidence and verbatim quotes")
    ap.add_argument("--rule-id", required=True, help="rule_id in config/market_rules_public.csv")
    ap.add_argument("--evidence", required=True, help="sha256 (or <rule_id>/<sha256>) of the archived page")
    ap.add_argument("--value-quote", default="")
    ap.add_argument("--units-quote", default="")
    ap.add_argument("--scope-quote", default="", help="passage stating instrument/market/segment/broker applicability")
    ap.add_argument("--effective-date-quote", default="")
    ap.add_argument("--effective-from", help="YYYY-MM-DD; required when the rule's effective_from_basis is placeholder")
    ap.add_argument("--exception-quote", action="append", default=[], help="verbatim exception/carve-out passage (repeatable)")
    ap.add_argument("--derived-leaf", action="append", default=[], help="numeric value_json leaf that is an encoding, not a quoted number (repeatable)")
    ap.add_argument("--out")
    ap.add_argument("--evidence-dir", default=str(ROOT / "data" / "verification" / "rule_evidence"))
    ap.add_argument("--public-csv", default=str(ROOT / "config" / "market_rules_public.csv"))
    ap.add_argument("--checks", default=str(ROOT / "config" / "market_rules_checks.json"))
    a = ap.parse_args(argv)
    out = Path(a.out) if a.out else ROOT / "data" / "verification" / "confirmed" / f"{a.rule_id}-verified.csv"
    try:
        c = confirm_rule(rule_id=a.rule_id, evidence=a.evidence, value_quote=a.value_quote, units_quote=a.units_quote,
                         scope_quote=a.scope_quote, effective_date_quote=a.effective_date_quote, effective_from=a.effective_from,
                         exception_quotes=a.exception_quote, derived_leaves=a.derived_leaf, public_csv=Path(a.public_csv),
                         checks_path=Path(a.checks), evidence_root=Path(a.evidence_dir), out=out)
    except ConfirmRefused as e:
        print(f"REFUSED: {e}")
        return 2
    print(f"{c['verified_rule_id']} VERIFIED origin={c['origin']} effective_from={c['effective_from']} -> {out}")
    if c["origin"] == "FIXTURE":
        print("origin is FIXTURE: this output cannot be used in real mode")
    else:
        print(f"import with: egxlab --mode real import {out}")
    return 0
