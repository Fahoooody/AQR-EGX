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
TYPE_CONVENTIONS = {"BONUS": ("bonus-b-per-n/1", "bonus-percent/1"), "SPLIT": ("split-after-before/1",),
                    "REVERSE_SPLIT": ("split-after-before/1",)}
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


def record_notice(root: Path, *, isin: str, action_key: str, kind: str = "RECORD", supersedes: str | None = None,
                  reason: str | None = None, relation_quote: str | None = None, evidence: str,
                  linkage_basis: str, linkage_quote: str, action_type: str, convention: str | None = None,
                  terms: dict[str, Any] | None = None, terms_quote: str | None = None, dates: dict[str, dict[str, str]],
                  interpreted_by: str, recorded_by: str, republisher: bool = False, capture_root: Path | None = None,
                  sources_path: Path | None = None, transcripts: list[str] | None = None) -> tuple[dict[str, Any], bool]:
    """Validate and append one notice version for ``isin``. Returns (record, newly_appended). On a WITHDRAWAL the action type,
    terms and dates are provenance only: the action leaves the tested set whatever they say."""
    root = Path(root)
    if not _ISIN.fullmatch(isin or "") or not _PLAIN.fullmatch(action_key or ""):
        raise CaNoticeRefused("isin must be 12 upper-case letters/digits and action_key a plain id")
    if kind not in KINDS:
        raise CaNoticeRefused(f"unknown kind {kind!r}")
    if not (interpreted_by or "").strip() or not (recorded_by or "").strip():
        raise CaNoticeRefused("interpreted_by and recorded_by are required")
    meta, page = _capture(capture_root, RULE_ID, evidence)
    vq, qb, tids, vids, known = _text_basis(root, capture_root, meta, page, transcripts)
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
    t, share, price = _terms(action_type, convention, dict(terms or {}), terms_quote, vq)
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
    if "notice_published_stated" not in ds:
        raise CaNoticeRefused("notice_published_stated is required (a version without it can never be decision-time available)")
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
    now = _now()
    rec = {"schema": SCHEMA, "isin": isin, "action_key": action_key, "kind": kind, "supersedes": supersedes if kind != "RECORD" else None,
           "reason": reason, "relation_quote": relation_quote, "evidence_sha256": meta["sha256"], "rule_id": RULE_ID, "host": host,
           "url": meta["url"], "captured_at": meta["captured_at"], "tier": tier, "registry_entry_id": reg_id,
           "host_list_sha256": host_sha, "linkage_basis": linkage_basis, "linkage_quote": linkage_quote, "issuer_name": issuer,
           "share_class_basis": "OWNER_ASSERTED" if issuer else None, "action_type": action_type,
           "convention": convention if t else None, "terms": t, "terms_quote": terms_quote if t else None,
           "share_multiplier": share, "price_multiplier": price, "dates": ds, "interpreted_by": interpreted_by,
           "quote_basis": qb, "transcript_ids": tids, "verification_ids": vids, "text_known_at": _known_at(now, known),
           "recorded_at": now, "recorded_by": recorded_by, "attestation": ATTESTATION, "research_only": True}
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
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False), encoding="utf-8")
    return doc


# ------------------------------------------------------------------------------------------------------------- CLI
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
            dates = {d: {"date": getattr(a, d), "quote": getattr(a, d + "_quote")} for d in DATE_KINDS if getattr(a, d)}
            rec, new = record_notice(Path(a.root), isin=a.isin, action_key=a.action_key, kind=kind,
                                     supersedes=getattr(a, "supersedes", None), reason=getattr(a, "reason", None),
                                     relation_quote=getattr(a, "relation_quote", None), evidence=a.evidence,
                                     linkage_basis=a.linkage_basis, linkage_quote=a.linkage_quote, action_type=a.action_type,
                                     convention=a.convention, terms=terms, terms_quote=a.terms_quote, dates=dates,
                                     interpreted_by=a.interpreted_by, recorded_by=a.recorded_by, republisher=a.republisher,
                                     capture_root=Path(a.evidence_root), sources_path=Path(a.sources),
                                     transcripts=a.transcript)
            print(f"{'recorded' if new else 'already recorded'}: {kind} {rec['isin']} {rec['action_key']} tier {rec['tier']} "
                  f"({rec['record_id']})")
    except (CaNoticeRefused, ValueError) as e:
        print(f"REFUSED: {e}")
        return 2
    return 0
