"""DR-013 v1: owner-captured corporate-action NOTICES as append-only, versioned, research-only records, plus a read-only
local-consistency report (``egxlab staging ca-notice ...``).

A notice page arrives only through the DR-012 owner capture (rule id ``ca-notice``); every quote is checked verbatim against the
re-hashed page. Records never change coverage, eligibility or admission. The host and URL are owner-supplied labels: the lab
cannot confirm a page came from that host. DROP_SEEN / NO_DROP in the report are outcomes of the existing event heuristic, not
proof of the price basis or of corporate-action correctness.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date, datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

from egxlab.config import ROOT
from egxlab.ops.owner_capture import OWNER_CAPTURE_ROOT, OwnerCaptureRefused, _host, load_owner_capture
from egxlab.ops.rules_evidence import MIN_QUOTE_CHARS, dates_in, norm_text, page_text, value_in_quote

CA_NOTICE_ROOT = ROOT / "data" / "verification" / "ca_notices"
SOURCES_PATH = ROOT / "config" / "ca_notice_sources.json"
TEMPLATES_PATH = ROOT / "config" / "ratio_templates.json"
NUMBER_WORDS_PATH = ROOT / "config" / "number_words.json"
FRACTIONAL_KEYWORDS_PATH = ROOT / "config" / "fractional_keywords.json"
RULE_ID = "ca-notice"
SCHEMA = "ca-notice/2"          # v1 lines (no quote_basis) still load; absent quote_basis means CAPTURE_BYTES
ATTESTATION = ("OWNER_ASSERTED origin: the host and URL are owner-supplied capture metadata; the lab cannot confirm the page "
               "came from that host")
HEURISTIC_NOTE = ("DROP_SEEN and NO_DROP are outcomes of the existing event heuristic (4 sigma x sqrt(sessions spanned); error "
                  "rates not validated), not proof of the true price basis or of corporate-action correctness. DROP_SEEN does "
                  "not confirm the exact ratio. NOT_TESTED and INCONCLUSIVE are missing or unresolved evidence, not contradictions.")
KINDS = ("RECORD", "CORRECTION", "WITHDRAWAL")
ACTION_TYPES = ("BONUS", "SPLIT", "REVERSE_SPLIT", "CASH_DIVIDEND", "RIGHTS", "OTHER")
CONVENTIONS = {"bonus-b-per-n/1": ("bonus_shares", "per_held"), "bonus-percent/1": ("bonus_percent",),
               "split-after-before/1": ("shares_after", "shares_before")}
T2_CONVENTIONS = ("bonus-words/1", "bonus-decimal-per-share/1")
FRACTIONAL_HANDLINGS = (
    "NONE_STATED",
    "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED",
    "ROUNDED_PER_HOLDER",
    "CASH_IN_LIEU",
    "SOLD_PROCEEDS_DISTRIBUTED",
    "OTHER_STATED",
)
FRACTIONAL_HANDLINGS_ALL = ("NOT_RECORDED", *FRACTIONAL_HANDLINGS)
TYPE_CONVENTIONS = {"BONUS": ("bonus-b-per-n/1", "bonus-percent/1") + T2_CONVENTIONS, "SPLIT": ("split-after-before/1",),
                    "REVERSE_SPLIT": ("split-after-before/1",)}
_SLOTS = {"bonus-words/1": ("b", "n"), "bonus-decimal-per-share/1": ("d",)}
_SLOT_RE = {"b": "([a-z]+)", "n": "([a-z]+)", "d": r"([0-9]+\.[0-9]+)"}
_CONNECTORS = ("and", "point", "zero", "dot", "minus")     # a word ratio slot right after these is part of a longer number
DATE_KINDS = ("ex_date_stated", "entitlement_cutoff_stated", "distribution_date_stated", "notice_published_stated")
LINKAGES = ("ISIN_IN_NOTICE", "ISSUER_AND_CLASS_IN_NOTICE")
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ISIN = re.compile(r"[A-Z0-9]{12}")
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?")


class CaNoticeRefused(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _id(rec: dict[str, Any], key: str) -> str:
    return hashlib.sha256(_canon({k: v for k, v in rec.items() if k != key}).encode("utf-8")).hexdigest()


# ------------------------------------------------------------------------------------------------ hosts and captures
def check_host(host: str) -> str:
    """The host exactly as it will be compared: lowercase ASCII, no punycode label, no trailing dot. Match = string equality."""
    if not host or host != host.lower() or host.endswith(".") or not _HOST.fullmatch(host) or ".." in host:
        raise CaNoticeRefused(f"host {host!r} is not an exact lowercase ASCII host (no IDN, trailing dot or empty label)")
    if any(label.startswith("xn--") for label in host.split(".")):
        raise CaNoticeRefused(f"host {host!r} is a punycode (IDN) host; not supported in v1")
    return host


def load_sources(path: Path | None = None) -> tuple[list[str], str]:
    """(exchange/depository hosts, sha256 of the config file)."""
    p = Path(path or SOURCES_PATH)
    raw = p.read_bytes()
    hosts = [check_host(h) for h in json.loads(raw.decode("utf-8")).get("exchange_or_depository_hosts", [])]
    return hosts, hashlib.sha256(raw).hexdigest()


def load_fractional_keywords(path: Path | None = None) -> dict[str, Any]:
    """Load and hash the fractional-entitlement keyword scanner config (DR-013A stage T3)."""
    p = Path(path or FRACTIONAL_KEYWORDS_PATH)
    raw = p.read_bytes()
    cfg = json.loads(raw.decode("utf-8"))
    if cfg.get("version") != "fractional-keywords/1":
        raise CaNoticeRefused("fractional keywords config must carry version 'fractional-keywords/1'")
    for key in ("keywords_en", "keywords_ar"):
        vals = cfg.get(key)
        if not isinstance(vals, list) or not all(isinstance(v, str) and v.strip() for v in vals):
            raise CaNoticeRefused(f"fractional keywords config requires non-empty string list {key!r}")
    return {**cfg, "config_sha256": hashlib.sha256(raw).hexdigest()}


def _capture(capture_root: Path | None, rule_id: str, evidence: str) -> tuple[dict[str, Any], str]:
    try:
        meta, body = load_owner_capture(Path(capture_root or OWNER_CAPTURE_ROOT), rule_id, evidence)
    except OwnerCaptureRefused as e:
        raise CaNoticeRefused(f"capture does not load: {e}") from e
    if not str(meta.get("url", "")).isascii() or not str(meta.get("host", "")).isascii():
        raise CaNoticeRefused("capture url or host is not pure ASCII (case folding could turn a look-alike into a listed host)")
    if _host(str(meta.get("url", ""))) != meta.get("host"):
        raise CaNoticeRefused("capture host is inconsistent with its url")
    check_host(str(meta["host"]))
    return meta, norm_text(page_text(body))


def _verbatim(page: str, quote: Any, what: str) -> str:
    q = norm_text(str(quote or ""))
    if len(q) < MIN_QUOTE_CHARS:
        raise CaNoticeRefused(f"{what} quote is missing or shorter than {MIN_QUOTE_CHARS} characters")
    if q not in page:
        raise CaNoticeRefused(f"{what} quote does not occur verbatim in the captured page")
    return q


def _text_basis(root: Path, capture_root: Path | None, meta: dict[str, Any], page: str, transcripts: list[str] | None):
    """(quote checker, quote_basis, transcript_ids, verification_ids, verified_at list). Without transcripts every quote is checked
    against the capture bytes exactly as in v1; with them, only against the listed verified transcripts (DR-013A)."""
    qb: dict[str, dict[str, Any]] = {}
    ids = list(dict.fromkeys(transcripts or []))
    if not ids:
        sources = [(page, {"kind": "CAPTURE_BYTES"})]
        vids: list[str] = []
        known: list[str] = []
    else:
        from egxlab.ops.ca_transcript import load_transcript_for_use

        sources, vids, known = [], [], []
        for tid in ids:
            t, v, text = load_transcript_for_use(root, tid, capture_root)
            if t["source_sha256"] != meta["sha256"]:
                raise CaNoticeRefused(f"transcript {tid} is a transcript of another capture")
            sources.append((text, {"kind": "TRANSCRIPT", "transcript_id": tid, "verification_id": v["verification_id"], "page": t["page"]}))
            vids.append(v["verification_id"])
            known.append(v["verified_at"])

    def quote(q: Any, what: str, field: str | None = None) -> str:
        n = norm_text(str(q or ""))
        if len(n) < MIN_QUOTE_CHARS:
            raise CaNoticeRefused(f"{what} quote is missing or shorter than {MIN_QUOTE_CHARS} characters")
        for text, entry in sources:
            if n in text:
                qb[field or what] = entry
                return n
        raise CaNoticeRefused(f"{what} quote does not occur verbatim in " + ("any listed transcript" if ids else "the captured page"))
    quote.where = lambda n: [text for text, _ in sources if n in text]          # every text basis holding a checked quote (T2)
    quote.texts = [text for text, _ in sources]
    return quote, qb, ids, vids, known


def _known_at(recorded_at: str, known: list[str]) -> str:
    return max([recorded_at, *known], key=datetime.fromisoformat)


# --------------------------------------------------------------------------------------------- append-only JSONL files
def _read(path: Path, key: str) -> list[dict[str, Any]]:
    out = []
    if path.exists():
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                rec = json.loads(line)
                ok = isinstance(rec, dict) and rec.get(key) == _id(rec, key)
            except ValueError:
                ok = False
            if not ok:
                raise CaNoticeRefused(f"{path.name} line {n} fails to parse or its {key} does not match its content: modified")
            out.append(rec)
    return out


def _append(path: Path, rec: dict[str, Any], key: str) -> bool:
    """Append one record line. Re-appending an identical id is a no-op (False). Lines are never rewritten."""
    if any(r[key] == rec[key] for r in _read(path, key)):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(_canon(rec) + "\n")
    return True


# ---------------------------------------------------------------------------------------------------- issuer registry
def load_registry(root: Path) -> list[dict[str, Any]]:
    return _read(Path(root) / "issuer_registry.jsonl", "entry_id")


def registered_entry(root: Path, isin: str, host: str) -> dict[str, Any] | None:
    """The latest registry entry for (isin, host) when it is a REGISTER; None when absent or revoked."""
    last = None
    for e in load_registry(root):
        if e["isin"] == isin and e["host"] == host:
            last = e
    return last if last and last["kind"] == "REGISTER" else None


def register_issuer(root: Path, *, isin: str, issuer_name: str, host: str, evidence: str, quote: str, recorded_by: str,
                    revoke: bool = False, capture_root: Path | None = None,
                    transcripts: list[str] | None = None) -> tuple[dict[str, Any], bool]:
    if not _ISIN.fullmatch(isin or "") or not (issuer_name or "").strip() or not (recorded_by or "").strip():
        raise CaNoticeRefused("isin, issuer_name and recorded_by are required")
    check_host(host)
    meta, page = _capture(capture_root, RULE_ID, evidence)
    vq, qb, tids, vids, known = _text_basis(Path(root), capture_root, meta, page, transcripts)
    if host not in vq(quote, "registry"):
        raise CaNoticeRefused(f"registry quote does not contain the host {host!r}")
    now = _now()
    e = {"kind": "REVOKE" if revoke else "REGISTER", "isin": isin, "issuer_name": issuer_name.strip(), "host": host,
         "evidence_sha256": meta["sha256"], "quote": quote, "quote_basis": qb, "transcript_ids": tids, "verification_ids": vids,
         "text_known_at": _known_at(now, known), "registered_at": now, "recorded_by": recorded_by}
    e["entry_id"] = _id(e, "entry_id")
    return e, _append(Path(root) / "issuer_registry.jsonl", e, "entry_id")


# -------------------------------------------------------------------------------------------------- versions and terms
def load_versions(root: Path, isin: str) -> list[dict[str, Any]]:
    return _read(Path(root) / f"{isin}.jsonl", "record_id")


def current_versions(versions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per action_key: ``current`` (versions nothing supersedes), ``superseded`` ids and ``status`` (CURRENT, or AMBIGUOUS when
    the current versions are not exactly one). Relations come only from the explicit ``supersedes`` field."""
    gone = {v["supersedes"] for v in versions if v.get("supersedes")}
    out: dict[str, dict[str, Any]] = {}
    for v in versions:
        a = out.setdefault(v["action_key"], {"current": [], "superseded": [], "all_ids": []})
        a["all_ids"].append(v["record_id"])
        if v["record_id"] in gone:
            a["superseded"].append(v["record_id"])
        else:
            a["current"].append(v)
    for a in out.values():
        a["status"] = "CURRENT" if len(a["current"]) == 1 else "AMBIGUOUS"
    return out


def _terms(action_type: str, convention: str | None, terms: dict[str, Any], terms_quote: str | None,
           vq) -> tuple[dict[str, int], str | None, str | None]:
    if action_type not in ACTION_TYPES:
        raise CaNoticeRefused(f"unknown action_type {action_type!r}")
    if action_type not in TYPE_CONVENTIONS:                      # dividends, rights, other: recorded, never a factor
        if convention or terms:
            raise CaNoticeRefused(f"{action_type} takes no convention or terms in v1")
        return {}, None, None
    if convention not in CONVENTIONS or convention not in TYPE_CONVENTIONS[action_type]:
        raise CaNoticeRefused(f"convention {convention!r} is unknown or does not fit {action_type}")
    if set(terms) != set(CONVENTIONS[convention]):
        raise CaNoticeRefused(f"{convention} needs exactly the terms {', '.join(CONVENTIONS[convention])}")
    for k, v in terms.items():
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise CaNoticeRefused(f"term {k}={v!r} must be a positive integer")
    q = vq(terms_quote, "terms")
    for k, v in terms.items():
        leaf = str(Decimal(v) / 100) if convention == "bonus-percent/1" else str(v)
        if not value_in_quote(leaf, q):
            hint = " (a percentage must appear with its % sign)" if convention == "bonus-percent/1" else ""
            raise CaNoticeRefused(f"term {k}={v} is not in the terms quote{hint}; words-only or non-integer terms cannot be "
                                  "recorded as terms: record the action as OTHER")
    if convention == "bonus-percent/1" and not re.search(rf"(?<![\d.]){terms['bonus_percent']}\s*%", q):
        raise CaNoticeRefused(f"bonus_percent={terms['bonus_percent']} needs the integer written with its % sign in the terms quote")
    if convention == "bonus-b-per-n/1":
        share = 1 + Fraction(terms["bonus_shares"], terms["per_held"])
    elif convention == "bonus-percent/1":
        share = 1 + Fraction(terms["bonus_percent"], 100)
    else:
        a, c = terms["shares_after"], terms["shares_before"]
        if (action_type == "SPLIT" and not a > c) or (action_type == "REVERSE_SPLIT" and not a < c):
            raise CaNoticeRefused(f"{action_type} needs shares_after {'>' if action_type == 'SPLIT' else '<'} shares_before")
        share = Fraction(a, c)
    f = lambda x: f"{x.numerator}/{x.denominator}"               # noqa: E731
    return dict(terms), f(share), f(1 / share)


def load_ratio_config(templates_path: Path | None = None, words_path: Path | None = None) -> dict[str, Any]:
    """Closed template list and English lexicon (DR-013A T2), compiled. Refuses on a BOM, a wrong schema or a bad template."""
    tdoc, tsha = _config_file(Path(templates_path or TEMPLATES_PATH), "ratio-templates/1", "ratio templates file")
    wdoc, wsha = _config_file(Path(words_path or NUMBER_WORDS_PATH), "number-words/1", "number words file")
    templates: dict[str, dict[str, list[tuple[str, Any, tuple[str, ...]]]]] = {}
    for conv in T2_CONVENTIONS:
        by_lang = tdoc.get(conv)
        if not isinstance(by_lang, dict) or not by_lang:
            raise CaNoticeRefused(f"ratio templates file has no templates for {conv}")
        templates[conv] = {}
        for lang, items in by_lang.items():
            if lang not in ("en", "ar"):
                raise CaNoticeRefused(f"ratio templates file: language key {lang!r} for {conv} is outside en and ar")
            if not isinstance(items, list) or not items:
                raise CaNoticeRefused(f"ratio templates file: {conv} {lang} must be a non-empty list of templates")
            templates[conv][lang] = [_compile_template(conv, t) for t in items]
    lex = wdoc.get("en")
    if not isinstance(lex, dict):
        raise CaNoticeRefused("number words file has no en lexicon")
    lexicon: dict[str, int] = {}
    for w, v in lex.items():
        if not re.fullmatch(r"[a-z]+", w) or isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 20:
            raise CaNoticeRefused(f"number words file: entry {w!r}: {v!r} must be a lower-case word mapped to an integer 1..20")
        lexicon[w] = v
    extra = wdoc.get("compound_guard_extra_en", [])
    forbidden = tdoc.get("decimal_forbidden_preceding")
    if not isinstance(extra, list) or not all(isinstance(x, str) for x in extra):
        raise CaNoticeRefused("number words file: compound_guard_extra_en must be a list of words")
    if not isinstance(forbidden, list) or not all(isinstance(x, str) for x in forbidden):
        raise CaNoticeRefused("ratio templates file: decimal_forbidden_preceding must be a list of strings")
    return {"templates": templates, "lexicon": lexicon, "guard": set(lexicon) | set(extra),
            "forbidden": [x.lower() for x in forbidden], "config_sha256": {"ratio_templates": tsha, "number_words": wsha}}


def _config_file(path: Path, schema: str, what: str) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CaNoticeRefused(f"{what} starts with a UTF-8 byte order mark: refused")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except ValueError as e:
        raise CaNoticeRefused(f"{what} is not UTF-8 JSON: {e}") from e
    if not isinstance(doc, dict) or doc.get("schema") != schema:
        raise CaNoticeRefused(f"{what} schema is not {schema}")
    return doc, hashlib.sha256(raw).hexdigest()


def _compile_template(conv: str, t: Any) -> tuple[str, Any, tuple[str, ...]]:
    if not isinstance(t, str) or unicodedata.normalize("NFC", t) != t or t != t.lower():
        raise CaNoticeRefused(f"ratio template {t!r} must be a string in NFC and lower-case")
    names = tuple(re.findall(r"\{([^{}]*)\}", t))
    if t.count("{") != len(names) or t.count("}") != len(names) or sorted(names) != sorted(_SLOTS[conv]):
        raise CaNoticeRefused(f"ratio template {t!r} for {conv} must contain exactly the slots "
                              f"{', '.join('{' + s + '}' for s in _SLOTS[conv])} and no other braces")
    parts = re.split(r"\{([bnd])\}", t)
    rx = "".join(_SLOT_RE[p] if i % 2 else re.escape(p) for i, p in enumerate(parts))
    return t, re.compile(r"(?<![\w.,\-])" + rx + r"(?![\w\-])"), names


def _unit_token(before: str) -> str:
    """The nearest real token before a decimal: skip trailing separators (anything but letters, digits, currency signs and %),
    then take the last whitespace-delimited chunk. "egp/", "egp - ", "egp. " and "ج.م. " all give the unit."""
    i = len(before)
    while i and not (before[i - 1].isalnum() or before[i - 1] == "%" or unicodedata.category(before[i - 1]) == "Sc"):
        i -= 1
    return (before[:i].split() or [""])[-1]


def _bare(tok: str) -> str:
    """A token without punctuation or combining marks (Arabic tanween and harakat), for the unit list comparison."""
    return "".join(c for c in tok if c.isalnum() or c in "$%" or unicodedata.category(c) == "Sc")


def _ratio_matches(convention: str, language: str | None, q: str, text: str, cfg: dict[str, Any],
                   strict: bool = False) -> tuple[list[tuple[int, Fraction, str, str, Any]], bool]:
    """Template matches inside every occurrence of the normalised quote ``q`` in its text basis ``text``, as (position, b/n,
    matched text, template, (b, n) or decimal literal). Boundaries and the decoy checks look at the text basis around the quote,
    so trimming a quote cannot cut off "twenty-", "EGP" or a leading digit. Returns (matches, decoy): ``decoy`` is True when a
    template matched but failed a lexicon, compound, connector or unit check. ``strict``: every occurrence must give a match."""
    found: list[tuple[int, Fraction, str, str, Any]] = []
    decoy = False
    starts = [m.start() for m in re.finditer(re.escape(q), text)] if q else []
    for o in starts:
        here = []
        for tmpl, rx, names in cfg["templates"].get(convention, {}).get(language, []):
            for m in rx.finditer(text, o):
                if m.start() >= o + len(q):
                    break
                if m.end() > o + len(q):                # a template running past the quote's end: never read around it
                    decoy = True
                    continue
                before = text[:m.start()]
                if convention == "bonus-words/1":
                    g = dict(zip(names, m.groups()))
                    prev = re.search(r"([a-z]+)[^a-z0-9]*$", before)
                    if g["b"] not in cfg["lexicon"] or g["n"] not in cfg["lexicon"] \
                            or (prev and prev.group(1) in cfg["guard"] | set(_CONNECTORS)) \
                            or re.search(r"[0-9][\s\-‐-―−/]*$", before):
                        decoy = True
                        continue
                    raw = (cfg["lexicon"][g["b"]], cfg["lexicon"][g["n"]])
                    here.append((m.start(), Fraction(*raw), m.group(0), tmpl, raw))
                else:
                    tok = _unit_token(before)
                    if _bare(tok) in {_bare(f) for f in cfg["forbidden"]} or re.search(r"[0-9%]", tok) \
                            or any(unicodedata.category(c) == "Sc" for c in tok):
                        decoy = True
                        continue
                    here.append((m.start(), Fraction(Decimal(m.group(1))), m.group(0), tmpl, m.group(1)))
        if strict and not here:
            return [], decoy
        found += here
    return found, decoy


def _ratio_terms(action_type: str, convention: str | None, terms: dict[str, Any], terms_quote: str | None, vq,
                 language: str | None, cfg: dict[str, Any] | None):
    """(terms, share, price, ratio or None). v1 and T1 conventions go through ``_terms`` unchanged; T2 conventions match the
    closed templates of the version's language on the normalised quote."""
    if convention not in T2_CONVENTIONS:
        t, share, price = _terms(action_type, convention, terms, terms_quote, vq)
        return t, share, price, None
    if action_type not in ACTION_TYPES:
        raise CaNoticeRefused(f"unknown action_type {action_type!r}")
    if action_type not in TYPE_CONVENTIONS or convention not in TYPE_CONVENTIONS[action_type]:
        raise CaNoticeRefused(f"convention {convention!r} is unknown or does not fit {action_type}")
    if language not in cfg["templates"][convention]:
        raise CaNoticeRefused(f"{convention} has no templates for language {language!r}")
    q = vq(terms_quote, "terms")
    # a words quote states no figure; a decimal quote states exactly one number: a second ratio form (v1 digits, a percentage)
    # inside the terms quote is refused rather than ignored
    if convention == "bonus-words/1" and re.search(r"[0-9%]", q):
        raise CaNoticeRefused("a bonus-words/1 terms quote must not contain digits or %: quote only the ratio in words")
    if convention == "bonus-decimal-per-share/1" and (len(re.findall(r"[0-9]+(?:[.,][0-9]+)*", q)) != 1 or "%" in q):
        raise CaNoticeRefused("a bonus-decimal-per-share/1 terms quote must state exactly one number and no %")
    texts = vq.where(q)
    if convention == "bonus-words/1":
        if set(terms) != {"bonus_shares", "per_held"}:
            raise CaNoticeRefused(f"{convention} needs exactly the terms bonus_shares, per_held")
        for k, v in terms.items():
            if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                raise CaNoticeRefused(f"term {k}={v!r} must be a positive integer")
    elif set(terms) != {"entitlement_decimal"} or not isinstance(terms["entitlement_decimal"], str) \
            or not re.fullmatch(r"[0-9]+\.[0-9]+", terms["entitlement_decimal"]):
        raise CaNoticeRefused(f"{convention} needs exactly the term entitlement_decimal, a decimal such as 0.1")
    found, decoy = [], False
    for text in texts:                                     # every source holding the quote is checked, not only the first
        fs, d = _ratio_matches(convention, language, q, text, cfg, strict=True)
        if not fs:
            found = []
            break
        found, decoy = found + fs, decoy or d
    if not found:
        raise CaNoticeRefused(f"no {convention} template matches the terms quote where it stands in its text basis (compounds, "
                              "ordinals, words outside one..twenty, and decimals next to a currency, percent or unit are refused)")
    # every T2 convention of this language is scanned too: a quote that states two different ratios is ambiguous
    others = [_ratio_matches(c, language, q, text, cfg) for c in T2_CONVENTIONS if c != convention for text in texts]
    other = [f for fs, _ in others for f in fs]
    if decoy or any(d for _, d in others):
        raise CaNoticeRefused("the terms quote contains a ratio template next to a compound number, connector, currency or unit, "
                              "or with a word outside one..twenty: refused rather than read around")
    if len({f[1] for f in found + other}) > 1:
        raise CaNoticeRefused("ambiguous: the terms quote states more than one ratio")
    if convention == "bonus-words/1":
        words = {(f[4][0], f[4][1]) for f in found}
        if words != {(terms["bonus_shares"], terms["per_held"])}:
            raise CaNoticeRefused(f"bonus_shares={terms['bonus_shares']} per_held={terms['per_held']} do not match the word ratio "
                                  f"in the terms quote ({', '.join(f'{x} for every {y}' for x, y in sorted(words))})")
        b, n = terms["bonus_shares"], terms["per_held"]
    else:
        literals = {f[4] for f in found}
        if len(literals) > 1:
            raise CaNoticeRefused("ambiguous: the terms quote states more than one decimal per share")
        lit = literals.pop()
        if lit != terms["entitlement_decimal"]:
            raise CaNoticeRefused(f"entitlement_decimal {terms['entitlement_decimal']!r} is not the decimal written in the terms quote "
                                  f"({lit!r}); it is matched literally")
        if not Decimal(0) < Decimal(lit) < Decimal(1):
            raise CaNoticeRefused(f"entitlement_decimal {lit} must be above 0 and below 1")
        b, n = found[0][1].numerator, found[0][1].denominator
    t = dict(terms)
    _, _, matched, tmpl, lit = min(found, key=lambda f: f[0])
    lit = lit if convention != "bonus-words/1" else ""
    share = 1 + Fraction(b, n)
    f = lambda x: f"{x.numerator}/{x.denominator}"               # noqa: E731
    ratio = {"convention": convention, "language": language, "template": tmpl, "matched_text": matched, "b": b, "n": n}
    if lit:
        ratio["decimal_literal"] = lit
    return t, f(share), f(1 / share), ratio


def _dates(dates: dict[str, Any] | None, vq, need_published: bool) -> dict[str, dict[str, str]]:
    ds: dict[str, dict[str, str]] = {}
    for k, v in (dates or {}).items():
        if k not in DATE_KINDS:
            raise CaNoticeRefused(f"unknown date kind {k!r}")
        q = vq(v.get("quote"), k)
        if not _ISO.fullmatch(str(v.get("date", ""))):
            raise CaNoticeRefused(f"{k} date {v.get('date')!r} is not ISO YYYY-MM-DD")
        try:
            d = date.fromisoformat(v["date"])
        except ValueError as e:
            raise CaNoticeRefused(f"{k} date {v['date']!r} is not a real date") from e
        if d not in dates_in(q):
            raise CaNoticeRefused(f"{k} date {v['date']} is not found in its quote")
        ds[k] = {"date": v["date"], "quote": v["quote"]}
    if need_published and "notice_published_stated" not in ds:
        raise CaNoticeRefused("notice_published_stated is required (a version without it can never be decision-time available)")
    return ds


PARALLEL_KEYS = (
    "evidence", "language", "linkage_quote", "transcripts", "convention", "terms", "terms_quote", "dates",
    "dates_not_comparable", "fractional_handling", "fractional_quote", "pooled_exhaustion_stated",
)


def _fractional_terms(fh: str | None, fq: str | None, pooled: bool | None, vq: Any,
                      fk_cfg: dict[str, Any]) -> tuple[str | None, str | None, bool | None]:
    """Validate DR-013A stage T3 fractional-entitlement handling fields and enforce keyword scan on active text basis."""
    if pooled is not None and not isinstance(pooled, bool):
        raise CaNoticeRefused("pooled_exhaustion_stated must be a boolean or None")
    if fh is not None and fh not in FRACTIONAL_HANDLINGS_ALL:
        raise CaNoticeRefused(f"unknown fractional_handling {fh!r}")
    if pooled is True and fh != "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED":
        raise CaNoticeRefused("pooled_exhaustion_stated is only valid with ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED")
    if fh in (None, "NONE_STATED"):
        blob = " ".join(getattr(vq, "texts", []))
        for kw in [*fk_cfg["keywords_en"], *fk_cfg["keywords_ar"]]:
            nkw = norm_text(kw)
            if nkw and nkw in blob:
                raise CaNoticeRefused(
                    f"FRACTIONAL_KEYWORD_FOUND ({kw!r}): notice text mentions fractional handling; "
                    "record explicit fractional_handling and fractional_quote"
                )
    if fh in FRACTIONAL_HANDLINGS and fh != "NONE_STATED":
        vq(fq, "fractional_quote", "fractional_quote")
        return fh, fq, pooled if fh == "ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED" else None
    return fh, None, None


def _parallel(root: Path, capture_root: Path | None, p: Any, action_type: str, host: str, cfg: dict[str, Any],
              fk_cfg: dict[str, Any], seen: set[str], langs: list[str], linkage: tuple[str, str, str | None]):
    """One further language version of the notice (DR-013A T2): (entry, quote checker, known-at list)."""
    if not isinstance(p, dict) or set(p) - set(PARALLEL_KEYS) or not {"evidence", "language"} <= set(p):
        unknown = sorted(set(p) - set(PARALLEL_KEYS)) if isinstance(p, dict) else []
        raise CaNoticeRefused(f"a parallel version needs evidence and language and takes only {', '.join(PARALLEL_KEYS)}"
                              + (f" (unknown keys {unknown})" if unknown else ""))
    shapes = {"transcripts": list, "terms": dict, "dates": dict, "dates_not_comparable": dict}
    bad = [k for k, ty in shapes.items() if p.get(k) is not None and not isinstance(p[k], ty)]
    bad += [k for k in ("dates", "dates_not_comparable") if isinstance(p.get(k), dict) and not all(isinstance(v, dict) for v in p[k].values())]
    bad += ["transcripts"] if isinstance(p.get("transcripts"), list) and not all(isinstance(i, str) for i in p["transcripts"]) else []
    if bad:
        raise CaNoticeRefused(f"a parallel version has malformed {', '.join(sorted(set(bad)))}")
    lang = p["language"]
    if lang not in ("en", "ar"):
        raise CaNoticeRefused(f"parallel language {lang!r} must be en or ar")
    if lang in langs:
        raise CaNoticeRefused(f"language {lang} is listed twice: every captured language version needs its own language")
    meta, page = _capture(capture_root, RULE_ID, p["evidence"])
    if meta["sha256"] in seen:
        raise CaNoticeRefused("a parallel version has the same evidence as another version of the notice")
    if meta["host"] != host:
        raise CaNoticeRefused(f"parallel version host {meta['host']!r} differs from the primary host {host!r}")
    vq, qb, tids, vids, known = _text_basis(root, capture_root, meta, page, p.get("transcripts"))
    basis, isin, issuer = linkage                       # the parallel must link to the same security as the primary, in its own text
    lq = vq(p.get("linkage_quote"), "parallel linkage", "linkage")
    if (basis == "ISIN_IN_NOTICE" and isin.lower() not in lq) or (basis == "ISSUER_AND_CLASS_IN_NOTICE"
                                                                   and not (issuer and norm_text(issuer) in lq)):
        raise CaNoticeRefused(f"the {lang} version's linkage quote does not satisfy {basis} for {isin} in its own text (a host match "
                              "alone does not make a capture a version of this notice)")
    t, share, price, ratio = _ratio_terms(action_type, p.get("convention"), dict(p.get("terms") or {}), p.get("terms_quote"), vq,
                                          lang, cfg)
    pfh, pfq, ppooled = _fractional_terms(p.get("fractional_handling"), p.get("fractional_quote"),
                                          p.get("pooled_exhaustion_stated"), vq, fk_cfg)
    ds = _dates(p.get("dates"), vq, False)
    dnc: dict[str, dict[str, str]] = {}
    for kind, v in (p.get("dates_not_comparable") or {}).items():
        if kind not in DATE_KINDS:
            raise CaNoticeRefused(f"unknown date kind {kind!r}")
        if not isinstance(v, dict) or set(v) != {"quote"}:
            raise CaNoticeRefused(f"dates_not_comparable.{kind} takes exactly a quote")
        q = vq(v["quote"], kind, f"dates_not_comparable.{kind}")
        if dates_in(q):
            raise CaNoticeRefused(f"dates_not_comparable.{kind} quote states a parseable date (dates_in reads it): record it under dates")
        if kind in ds:
            raise CaNoticeRefused(f"{kind} is in both dates and dates_not_comparable of one version")
        dnc[kind] = {"quote": v["quote"]}
    entry = {"evidence_sha256": meta["sha256"], "url": meta["url"], "host": meta["host"], "captured_at": meta["captured_at"],
             "language": lang, "linkage_quote": p["linkage_quote"], "convention": p.get("convention") if t else None, "terms": t,
             "terms_quote": p.get("terms_quote") if t else None, "ratio": ratio, "share_multiplier": share,
             "price_multiplier": price, "dates": ds, "dates_not_comparable": dnc, "quote_basis": qb, "transcript_ids": tids,
             "verification_ids": vids}
    if pfh is not None:
        entry.update({"fractional_handling": pfh, "fractional_quote": pfq, "pooled_exhaustion_stated": ppooled})
    return entry, vq, known


def record_notice(root: Path, *, isin: str, action_key: str, kind: str = "RECORD", supersedes: str | None = None,
                  reason: str | None = None, relation_quote: str | None = None, evidence: str,
                  linkage_basis: str, linkage_quote: str, action_type: str, convention: str | None = None,
                  terms: dict[str, Any] | None = None, terms_quote: str | None = None, dates: dict[str, dict[str, str]],
                  interpreted_by: str, recorded_by: str, republisher: bool = False, capture_root: Path | None = None,
                  sources_path: Path | None = None, transcripts: list[str] | None = None, primary_language: str | None = None,
                  all_captured_versions_included: bool | None = None, parallel_versions: list[dict[str, Any]] | None = None,
                  cross_version_discrepancies: list[dict[str, Any]] | None = None, templates_path: Path | None = None,
                  words_path: Path | None = None, fractional_handling: str | None = None,
                  fractional_quote: str | None = None, pooled_exhaustion_stated: bool | None = None,
                  fractional_keywords_path: Path | None = None) -> tuple[dict[str, Any], bool]:
    """Validate and append one notice version for ``isin``. Returns (record, newly_appended). On a WITHDRAWAL the action type,
    terms and dates are provenance only: the action leaves the tested set whatever they say. With T2 features (a T2 convention,
    parallel versions or discrepancies) the record lists every captured language version and can carry TERMS_CONFLICT."""
    root = Path(root)
    if not _ISIN.fullmatch(isin or "") or not _PLAIN.fullmatch(action_key or ""):
        raise CaNoticeRefused("isin must be 12 upper-case letters/digits and action_key a plain id")
    if kind not in KINDS:
        raise CaNoticeRefused(f"unknown kind {kind!r}")
    if not (interpreted_by or "").strip() or not (recorded_by or "").strip():
        raise CaNoticeRefused("interpreted_by and recorded_by are required")
    meta, page = _capture(capture_root, RULE_ID, evidence)
    vq, qb, tids, vids, known = _text_basis(root, capture_root, meta, page, transcripts)
    fk_cfg = load_fractional_keywords(fractional_keywords_path)
    fh, fq, pes = _fractional_terms(fractional_handling, fractional_quote, pooled_exhaustion_stated, vq, fk_cfg)
    host = meta["host"]
    hosts, host_sha = load_sources(sources_path)
    registry = registered_entry(root, isin, host)
    if host in hosts:
        tier, reg_id = "EXCHANGE_OR_DEPOSITORY", None
    elif registry:
        from egxlab.ops.ca_transcript import load_transcript_for_use, transcript_state

        if registry["entry_id"] not in transcript_state(root)["registry"]:
            raise CaNoticeRefused(f"REGISTRY_SUPERSEDED: the registry entry for {isin} on {host!r} rests on a superseded or revoked "
                                  "transcript or verification; re-register the issuer on a currently verified basis")
        for tid in registry.get("transcript_ids") or []:
            try:
                load_transcript_for_use(root, tid, capture_root)
            except CaNoticeRefused as e:
                raise CaNoticeRefused(f"REGISTRY_SUPERSEDED: the registry transcript is no longer usable: {e}") from e
        tier, reg_id = "ISSUER_REGISTERED", registry["entry_id"]
    elif republisher:
        tier, reg_id = "REPUBLISHER", None
    else:
        raise CaNoticeRefused(f"host {host!r} is not on the exchange/depository list or registered for {isin}; "
                              "pass --republisher to record it as corroborating only")
    if linkage_basis not in LINKAGES:
        raise CaNoticeRefused(f"unknown linkage_basis {linkage_basis!r}")
    if linkage_basis == "ISSUER_AND_CLASS_IN_NOTICE" and tier != "ISSUER_REGISTERED":
        raise CaNoticeRefused("ISSUER_AND_CLASS_IN_NOTICE needs an ISSUER_REGISTERED host (a name match alone is refused)")
    lq = vq(linkage_quote, "linkage")
    if linkage_basis == "ISIN_IN_NOTICE" and isin.lower() not in lq:
        raise CaNoticeRefused(f"ISIN_IN_NOTICE: the linkage quote does not contain {isin}")
    issuer = registry["issuer_name"] if linkage_basis == "ISSUER_AND_CLASS_IN_NOTICE" and registry else None
    if issuer and norm_text(issuer) not in lq:
        raise CaNoticeRefused(f"ISSUER_AND_CLASS_IN_NOTICE: the linkage quote does not contain the registered issuer name {issuer!r}")
    if not isinstance(parallel_versions, (list, type(None))) or not isinstance(cross_version_discrepancies, (list, type(None))):
        raise CaNoticeRefused("parallel_versions and cross_version_discrepancies must be lists")
    parallels = list(parallel_versions or [])
    discrepancies = list(cross_version_discrepancies or [])
    t2 = (convention in T2_CONVENTIONS or bool(parallels) or bool(discrepancies)
          or any(isinstance(p, dict) and p.get("convention") in T2_CONVENTIONS for p in parallels))
    cfg = None
    if t2:
        if primary_language not in ("en", "ar"):
            raise CaNoticeRefused("T2 features (ratio forms, parallel versions, discrepancies) need primary_language en or ar")
        if all_captured_versions_included is not True:
            raise CaNoticeRefused("T2 features need all_captured_versions_included: every captured language version of the notice "
                                  "must be listed here and the statement made (False or unstated is refused)")
        cfg = load_ratio_config(templates_path, words_path)
    t, share, price, ratio = _ratio_terms(action_type, convention, dict(terms or {}), terms_quote, vq, primary_language, cfg)
    ds = _dates(dates, vq, True)
    versions = load_versions(root, isin)
    cur = current_versions([v for v in versions if v["action_key"] == action_key])
    if kind == "RECORD":
        if supersedes or any(v["action_key"] == action_key for v in versions):
            raise CaNoticeRefused(f"action_key {action_key!r} already has a version: use CORRECTION or WITHDRAWAL")
    else:
        if not (reason or "").strip():
            raise CaNoticeRefused(f"{kind} needs a reason")
        target = next((v for v in versions if v["record_id"] == supersedes), None)
        if target is None:
            raise CaNoticeRefused(f"supersedes {supersedes!r} is not a recorded version of {isin}")
        if target["action_key"] != action_key:
            raise CaNoticeRefused("supersedes names a record of another action_key")
        if supersedes not in {r["record_id"] for r in cur.get(action_key, {}).get("current", [])}:
            raise CaNoticeRefused("that record is already superseded")
    if relation_quote:
        vq(relation_quote, "relation")
    entries: list[dict[str, Any]] = []
    texts = {"primary": (meta["sha256"], vq), primary_language: (meta["sha256"], vq)} if t2 else {}
    seen, langs = {meta["sha256"]}, [primary_language]
    all_tids, all_vids, all_known = list(tids), list(vids), list(known)
    for p in parallels if t2 else []:
        entry, pvq, pknown = _parallel(root, capture_root, p, action_type, host, cfg, fk_cfg, seen, langs, (linkage_basis, isin, issuer))
        seen.add(entry["evidence_sha256"])
        langs.append(entry["language"])
        texts[entry["language"]] = (entry["evidence_sha256"], pvq)
        entries.append(entry)
        all_tids += [i for i in entry["transcript_ids"] if i not in all_tids]
        all_vids += [i for i in entry["verification_ids"] if i not in all_vids]
        all_known += pknown
    disc: list[dict[str, Any]] = []
    for i, d in enumerate(discrepancies if t2 else []):
        if not isinstance(d, dict) or set(d) != {"description", "quotes"} or not isinstance(d["description"], str) \
                or not d["description"].strip() or not isinstance(d["quotes"], list):
            raise CaNoticeRefused("a cross-version discrepancy takes exactly a non-empty description and a list of quotes")
        for q in d["quotes"]:
            if not isinstance(q, dict) or set(q) != {"version", "quote"}:
                raise CaNoticeRefused("a discrepancy quote takes exactly a version label and a quote")
            if q["version"] not in texts:
                raise CaNoticeRefused(f"unknown version label {q['version']!r}: use primary or a parallel version's language")
        if len(d["quotes"]) < 2 or len({texts[q["version"]][0] for q in d["quotes"]}) < 2:
            raise CaNoticeRefused("a cross-version discrepancy needs at least two quotes from at least two different versions")
        for j, q in enumerate(d["quotes"]):
            texts[q["version"]][1](q["quote"], "discrepancy", f"discrepancy.{i}.{j}")
        disc.append({"description": d["description"], "quotes": [{"version": q["version"], "quote": q["quote"]} for q in d["quotes"]]})
    now = _now()
    rec = {"schema": SCHEMA, "isin": isin, "action_key": action_key, "kind": kind, "supersedes": supersedes if kind != "RECORD" else None,
           "reason": reason, "relation_quote": relation_quote, "evidence_sha256": meta["sha256"], "rule_id": RULE_ID, "host": host,
           "url": meta["url"], "captured_at": meta["captured_at"], "tier": tier, "registry_entry_id": reg_id,
           "host_list_sha256": host_sha, "linkage_basis": linkage_basis, "linkage_quote": linkage_quote, "issuer_name": issuer,
           "share_class_basis": "OWNER_ASSERTED" if issuer else None, "action_type": action_type,
           "convention": convention if t else None, "terms": t, "terms_quote": terms_quote if t else None,
           "share_multiplier": share, "price_multiplier": price, "dates": ds, "interpreted_by": interpreted_by,
           "quote_basis": qb, "transcript_ids": all_tids, "verification_ids": all_vids, "text_known_at": _known_at(now, all_known),
           "recorded_at": now, "recorded_by": recorded_by, "attestation": ATTESTATION, "research_only": True}
    t3_active = fh is not None or any("fractional_handling" in e for e in entries)
    if t3_active:
        rec.update({"fractional_handling": fh, "fractional_quote": fq, "pooled_exhaustion_stated": pes,
                    "fractional_keywords_sha256": fk_cfg["config_sha256"]})
    if t2:
        dates_cmp = []
        for e in entries:
            for k in [k for k in DATE_KINDS if k in ds or k in e["dates"] or k in e["dates_not_comparable"]]:
                pr, pa = ds.get(k), e["dates"].get(k)
                if k in e["dates_not_comparable"]:
                    st = "DATE_NOT_COMPARABLE"
                elif pr and pa:
                    st = "AGREE" if pr["date"] == pa["date"] else "CONFLICT"
                elif pa is None:
                    st = "NOT_STATED_IN_PARALLEL"
                else:
                    st = "NOT_STATED_IN_PRIMARY"
                dates_cmp.append({"language": e["language"], "kind": k, "primary": pr["date"] if pr else None,
                                  "parallel": pa["date"] if pa else None, "status": st})
        terms_cmp = "AGREE" if all(e["share_multiplier"] == share for e in entries) else "CONFLICT"
        vc: dict[str, Any] = {"terms": terms_cmp, "dates": dates_cmp}
        fh_conflict = False
        if t3_active and entries:
            fh_cmp = ("AGREE" if all(e.get("fractional_handling") == fh and e.get("pooled_exhaustion_stated") == pes
                                     for e in entries)
                      else "FRACTIONAL_HANDLING_DISAGREE")
            vc["fractional_handling"] = fh_cmp
            fh_conflict = fh_cmp == "FRACTIONAL_HANDLING_DISAGREE"
        conflict = terms_cmp == "CONFLICT" or fh_conflict or any(x["status"] == "CONFLICT" for x in dates_cmp)
        rec.update({"primary_language": primary_language, "all_captured_versions_included": True, "ratio": ratio,
                    "parallel_versions": entries, "version_comparison": vc,
                    "terms_status": "TERMS_CONFLICT" if conflict else ("AGREE" if entries else "SINGLE_VERSION"),
                    "cross_version_discrepancies": disc, "config_sha256": cfg["config_sha256"]})
    rec["record_id"] = _id(rec, "record_id")
    return rec, _append(root / f"{isin}.jsonl", rec, "record_id")


# ------------------------------------------------------------------------------------------------------------ report
def _refuse_out(out: Path) -> None:
    if out.exists():
        raise CaNoticeRefused(f"--out {out} already exists; the report needs a new folder")
    parts = [p.name.lower() for p in (out, *out.parents)]
    if any(n.startswith(("research_home", "egx_collection")) for n in parts):
        raise CaNoticeRefused("--out is inside a research home or the collector root")
    names = [p.name.lower() for p in reversed(out.parents)] + [out.name.lower()]
    if any(a == "docs" and b == "evidence" for a, b in zip(names, names[1:])):
        raise CaNoticeRefused("--out is inside docs/evidence")


def report(*, store_path: Path, isin: str, out: Path, root: Path | None = None, calendar: Path | None = None) -> dict[str, Any]:
    """Read-only per-ISIN local-consistency report. The store is opened read-only and its file hash must not change."""
    import csv

    from egxlab.db.store import Store
    from egxlab.ops.ca_transcript import lineage, transcript_state
    from egxlab.staging.core import EgxCalendar, StagedBar, bars_of, is_current, series_rows
    from egxlab.staging.notice_events import evaluate
    from egxlab.staging.pilot import SRC_HISTORY

    out = Path(out).resolve()
    _refuse_out(out)
    store_path = Path(store_path)
    cal_path = Path(calendar or ROOT / "config" / "egx_calendar.csv")
    cal_bytes = cal_path.read_bytes()
    cal_rows = list(csv.DictReader(cal_bytes.decode("utf-8").splitlines()))
    cal, cal_sha = EgxCalendar.load(cal_path), hashlib.sha256(cal_bytes).hexdigest()
    versions = load_versions(Path(root or CA_NOTICE_ROOT), isin)
    state = transcript_state(Path(root or CA_NOTICE_ROOT))
    before = hashlib.sha256(store_path.read_bytes()).hexdigest()
    store = Store.open_readonly(store_path)
    try:
        series = []
        for row in series_rows(store, isin):
            if row["source"] != SRC_HISTORY or not is_current(store, row):
                continue
            bars = [StagedBar(session=date.fromisoformat(b["session"]), close=b["close"], volume=b["volume"],
                              flags=json.loads(b["flags"] or "[]")) for b in bars_of(store, row["series_id"])]
            series.append({"series_id": row["series_id"], "source_symbol": row["source_symbol"], "raw_sha256": row["raw_sha256"],
                           "evaluation": evaluate(versions, bars, cal_rows, cal_sha, cal, state)})
    finally:
        store.close()
    if hashlib.sha256(store_path.read_bytes()).hexdigest() != before:
        raise RuntimeError("the staging store changed during a read-only report: aborting")
    root = Path(root or CA_NOTICE_ROOT)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None      # noqa: E731
    doc = {"policy": "ca-notice-report/1", "isin": isin, "store_sha256": before,
           "notice_file_sha256": sha(root / f"{isin}.jsonl"), "issuer_registry_sha256": sha(root / "issuer_registry.jsonl"), "transcript_lineage": lineage(root, versions),
           "calendar_csv_sha256": cal_sha,
           "coverage": "NOT_EVALUATED", "series_suitability": "unchanged (DR-013 v1 changes no eligibility)",
           "heuristic_note": HEURISTIC_NOTE, "attestation": ATTESTATION, "versions": versions, "series": series}
    frozen = sorted({_canon(v["config_sha256"]) for v in versions if v.get("config_sha256")})
    doc["ratio_config_sha256"] = {"current": {"ratio_templates": sha(TEMPLATES_PATH), "number_words": sha(NUMBER_WORDS_PATH)},
                                  "frozen": [json.loads(x) for x in frozen]}
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    return doc


# ------------------------------------------------------------------------------------------------------------- CLI
def _read_versions_file(path: str) -> tuple[list[dict[str, Any]] | None, list[dict[str, Any]] | None]:
    """``--versions-file``: UTF-8 JSON without a BOM, with only parallel_versions and cross_version_discrepancies."""
    raw = Path(path).read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CaNoticeRefused("versions file starts with a UTF-8 byte order mark: write UTF-8 without BOM")
    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict) or set(doc) - {"parallel_versions", "cross_version_discrepancies"}:
        raise CaNoticeRefused("versions file takes only parallel_versions and cross_version_discrepancies")
    return doc.get("parallel_versions"), doc.get("cross_version_discrepancies")


def main(argv: list[str] | None = None) -> int:
    """``egxlab staging ca-notice record|correct|withdraw|register-issuer|transcribe|verify-transcript|revoke-verification|report``."""
    import argparse

    ap = argparse.ArgumentParser(prog="egxlab staging ca-notice", description="DR-013 v1 notice records and read-only report")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=str(CA_NOTICE_ROOT))

    r = sub.add_parser("register-issuer")
    common(r)
    r.add_argument("--isin", required=True)
    r.add_argument("--issuer-name", required=True)
    r.add_argument("--host", required=True)
    r.add_argument("--evidence", required=True)
    r.add_argument("--quote", required=True)
    r.add_argument("--recorded-by", required=True)
    r.add_argument("--revoke", action="store_true")
    r.add_argument("--evidence-root", default=str(OWNER_CAPTURE_ROOT))
    r.add_argument("--transcript", action="append")
    for cmd in ("record", "correct", "withdraw"):
        p = sub.add_parser(cmd)
        common(p)
        for a in ("isin", "action-key", "evidence", "linkage-basis", "linkage-quote", "action-type", "interpreted-by", "recorded-by"):
            p.add_argument(f"--{a}", required=True)
        p.add_argument("--evidence-root", default=str(OWNER_CAPTURE_ROOT))
        p.add_argument("--sources", default=str(SOURCES_PATH))
        p.add_argument("--republisher", action="store_true")
        p.add_argument("--transcript", action="append")
        p.add_argument("--convention")
        p.add_argument("--terms-quote")
        for t in ("bonus-shares", "per-held", "bonus-percent", "shares-after", "shares-before"):
            p.add_argument(f"--{t}")
        p.add_argument("--entitlement-decimal")
        p.add_argument("--primary-language")
        p.add_argument("--all-captured-versions-included", action="store_true")
        p.add_argument("--versions-file")
        p.add_argument("--fractional-handling")
        p.add_argument("--fractional-quote")
        p.add_argument("--pooled-exhaustion-stated", action="store_true")
        p.add_argument("--fractional-keywords")
        for d in DATE_KINDS:
            p.add_argument(f"--{d.replace('_', '-')}")
            p.add_argument(f"--{d.replace('_', '-')}-quote")
        if cmd != "record":
            p.add_argument("--supersedes", required=True)
            p.add_argument("--reason", required=True)
            p.add_argument("--relation-quote")
    x = sub.add_parser("transcribe")
    common(x)
    x.add_argument("--evidence-root", default=str(OWNER_CAPTURE_ROOT))
    for a in ("evidence", "language", "text-file", "method", "produced-by"):
        x.add_argument(f"--{a}", required=True)
    x.add_argument("--page", type=int, required=True)
    x.add_argument("--method-detail")
    x.add_argument("--machine-transcript-file")
    x.add_argument("--omitted-region", action="append", default=[])
    x.add_argument("--completeness-confirmed", action="store_true")
    x.add_argument("--supersedes")
    vt = sub.add_parser("verify-transcript", help="interactive, owner only")
    common(vt)
    vt.add_argument("--transcript", required=True)
    vt.add_argument("--verified-by", required=True)
    rv = sub.add_parser("revoke-verification", help="interactive, owner only")
    common(rv)
    rv.add_argument("--verification", required=True)
    rv.add_argument("--reason", required=True)
    rv.add_argument("--verified-by", required=True)
    q = sub.add_parser("report")
    q.add_argument("--store", required=True)
    q.add_argument("--isin", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--root", default=str(CA_NOTICE_ROOT))
    q.add_argument("--calendar")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "register-issuer":
            e, new = register_issuer(Path(a.root), isin=a.isin, issuer_name=a.issuer_name, host=a.host, evidence=a.evidence,
                                     quote=a.quote, recorded_by=a.recorded_by, revoke=a.revoke,
                                     capture_root=Path(a.evidence_root), transcripts=a.transcript)
            print(f"{'recorded' if new else 'already recorded'}: {e['kind']} {e['isin']} {e['host']} ({e['entry_id']})")
        elif a.cmd == "transcribe":
            from egxlab.ops.ca_transcript import transcribe

            t, new = transcribe(Path(a.root), source_sha256=a.evidence, capture_root=Path(a.evidence_root), page=a.page,
                                language=a.language, text_path=Path(a.text_file), method=a.method, method_detail=a.method_detail,
                                omitted_regions=a.omitted_region, completeness_confirmed=a.completeness_confirmed,
                                produced_by=a.produced_by, supersedes=a.supersedes,
                                machine_transcript_path=Path(a.machine_transcript_file) if a.machine_transcript_file else None)
            print(f"{'recorded' if new else 'already recorded'}: transcript {t['transcript_id']} (unverified until the owner runs "
                  "verify-transcript)")
        elif a.cmd == "verify-transcript":
            from egxlab.ops.ca_transcript import verify_transcript

            print(f"verified (OWNER_ASSERTED): {verify_transcript(Path(a.root), a.transcript, a.verified_by)['verification_id']}")
        elif a.cmd == "revoke-verification":
            from egxlab.ops.ca_transcript import revoke_verification

            print(f"revoked: {revoke_verification(Path(a.root), a.verification, a.reason, a.verified_by)['verification_id']}")
        elif a.cmd == "report":
            doc = report(store_path=Path(a.store), isin=a.isin, out=Path(a.out), root=Path(a.root),
                         calendar=Path(a.calendar) if a.calendar else None)
            print(f"report written to {Path(a.out) / 'report.json'}: {len(doc['series'])} series, {len(doc['versions'])} versions")
            print("coverage: NOT EVALUATED; series suitability: unchanged")
            print(HEURISTIC_NOTE)
        else:
            kind = {"record": "RECORD", "correct": "CORRECTION", "withdraw": "WITHDRAWAL"}[a.cmd]
            terms = {k: int(v) for k, v in ((k, getattr(a, k)) for k in
                     ("bonus_shares", "per_held", "bonus_percent", "shares_after", "shares_before")) if v is not None}
            if a.entitlement_decimal is not None:
                terms["entitlement_decimal"] = a.entitlement_decimal
            dates = {d: {"date": getattr(a, d), "quote": getattr(a, d + "_quote")} for d in DATE_KINDS if getattr(a, d)}
            parallel, discrepancies = _read_versions_file(a.versions_file) if a.versions_file else (None, None)
            rec, new = record_notice(Path(a.root), isin=a.isin, action_key=a.action_key, kind=kind,
                                     supersedes=getattr(a, "supersedes", None), reason=getattr(a, "reason", None),
                                     relation_quote=getattr(a, "relation_quote", None), evidence=a.evidence,
                                     linkage_basis=a.linkage_basis, linkage_quote=a.linkage_quote, action_type=a.action_type,
                                     convention=a.convention, terms=terms, terms_quote=a.terms_quote, dates=dates,
                                     interpreted_by=a.interpreted_by, recorded_by=a.recorded_by, republisher=a.republisher,
                                     capture_root=Path(a.evidence_root), sources_path=Path(a.sources),
                                     transcripts=a.transcript, primary_language=a.primary_language,
                                     all_captured_versions_included=True if a.all_captured_versions_included else None,
                                     parallel_versions=parallel, cross_version_discrepancies=discrepancies,
                                     fractional_handling=a.fractional_handling, fractional_quote=a.fractional_quote,
                                     pooled_exhaustion_stated=True if a.pooled_exhaustion_stated else None,
                                     fractional_keywords_path=Path(a.fractional_keywords) if a.fractional_keywords else None)
            print(f"{'recorded' if new else 'already recorded'}: {kind} {rec['isin']} {rec['action_key']} tier {rec['tier']} "
                  f"({rec['record_id']})")
    except (CaNoticeRefused, ValueError, OSError) as e:
        print(f"REFUSED: {e}")
        return 2
    return 0
