"""Adapter: the owner's local research collector (``egx_collection_v1``) -> source staging (RESEARCH_ONLY).

The collector (separate package, own Windows task) acquires and preserves evidence; this module only READS its state
directory and stages each capture through the existing staging API (``put_series`` / ``put_issue``). It never writes to
the collector's folders, never merges sources and never fills missing fields.

Per capture (``captures/<capture_id>/{provenance.json, quality.json, rows.csv, events.json}``):

* EGX ``price-volume-points`` history  -> one ``EGX_PUBLIC_BETA`` series (close + volume only; OHLC stays missing).
* Yahoo chart history                  -> one ``YAHOO_CHART`` series (OHLC, close, adj_close kept as reported).
* EGX market-watch snapshot            -> one ``EGX_PUBLIC_BETA_QUOTE`` single-bar series per row, labelled exactly as the
  source labelled it (``lastTradeDate``); the session it describes is analysed, never shifted. Each capture is its own
  acquisition observation: the series identity binds the capture, the page's fetch time, its raw sha256, the full provenance,
  the source row, the calendar and the capture's quality record (``QUOTE_DERIVATION_VERSION``), so a byte-identical page fetched
  again in a later capture is a second retained observation carrying an explicit ``REPEATED_RAW_PAGE`` note (not new market
  data), never a conflict with, an overwrite of, or a stand-in for the first.

Raw bytes are re-hashed from the collector's content-addressed store (``raw/<aa>/<sha256>.bin``); a capture whose raw
file is missing or does not match is staged with ``raw_verified`` False (admission then blocks it). The app then re-parses
the raw payload itself and reconciles it with the staged rows in BOTH directions (``reconcile``): every usable raw record
staged exactly once, every staged bar backed by one, every field equal with strict null semantics, and no field the source
does not provide. A price the raw record itself shows as unusable — not a finite, strictly positive number — is expected as
missing, because the collector refuses it too (``source_value``, the mirrored ``_number`` rule), and the number of such
values is reported per field; a value the source does give as a usable price must still be staged, so the rule never
excuses a collector error. Capture-level and row-level quality states are read together (``quality_state``): quarantine at either
level, contradictory states and unrecognised states each block the series.

Provenance (capture and attempt ids, URL, fetch time, HTTP date, mapping hash, parser/quality state) is kept in the series
payload. A series is identified by its raw source (source, symbol, raw sha256, price field) PLUS a hash of every derivation
input (adapter and parser versions, the full basis determination, the effective calendar, the complete provenance, quality
and collector-event records, the derived CSV bytes and the tested events). Re-running with identical inputs is idempotent
(an existing id must carry identical content, else ``StagedSeriesConflict``); a revised input yields a new derived series
that becomes current while the previous one is kept. Where the collector folder was read from is an occurrence record,
not content. An interrupted import resumes by re-running. Quote series staged before the quote derivation existed (no
derivation; identity = source, symbol, basis, raw sha256, field) are never rewritten: re-importing adds the derived series
beside them.

Issues raised here are scoped to the series they concern (``evidence["series_ids"]``), so a quarantined Yahoo capture or a
quote's unresolved date label does not block a clean EGX history series of the same ISIN. ISIN-wide problems stay
ISIN-wide.

The three Kaggle archives the collector normalised are byte-identical to the ones ``staging import-pilot`` already stages
(sha256 checked in ``archive_overlap``), so their derived views are not staged a second time.
"""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterator

from egxlab.config import ROOT
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.staging.core import EgxCalendar, StagedBar, StagedIssue, StagedSeries, put_issue, put_series
from egxlab.staging.pilot import SRC_HISTORY, SRC_QUOTE, SRC_YAHOO, _ccy, _put_bar, _Rejects, ohlc_violation

ADAPTER_VERSION = "collection-adapter/4"
REPARSE_VERSION = "egxlab-reparse/3"         # the app's own parser of the collector's raw payloads (independent of the collector)
# /3: the expected value of a price field now follows the collector's source-value rule (``source_value``), so a price the raw
# record itself shows as unusable is expected-missing instead of expected-verbatim. The re-parse's claim about a payload
# changed, so it is a new derivation input: a home staged under /2 keeps its series and a re-import derives new ones.
QUOTE_DERIVATION_VERSION = "quote-derivation/1"   # how a market-watch row becomes a quote series; a new version derives new series (old kept)
BASIS_PATH = ROOT / "config" / "basis_determinations.json"
ROW_STATES_STAGED = {"PARSED_RESEARCH_ONLY", "QUARANTINED"}
# Event-fit heuristic (error rates NOT validated; documented in docs/research/collection_integration_2026-10-06.md):
EVENT_Z_FIT = 4.0                            # a hypothesis "fits" when the residual is within 4 sigma*sqrt(sessions spanned)
EVENT_MAX_GAP_SESSIONS = 5                   # more sessions between the two bars (suspension, missing data) -> INCONCLUSIVE
EVENT_OVERLAP_DAYS = 10                      # another split/bonus within this many days -> INCONCLUSIVE for both


# --------------------------------------------------------------------------- reading the collector's state (read-only)
@dataclass
class Capture:
    path: Path
    provenance: dict[str, Any]
    quality: dict[str, Any] | None
    rows: list[dict[str, str]]
    events: list[dict[str, Any]]

    @property
    def source(self) -> str:
        return str(self.provenance.get("source", ""))

    @property
    def kind(self) -> str:
        return str(self.provenance.get("kind", ""))


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def iter_captures(root: Path, *, problems: list[dict[str, Any]] | None = None) -> Iterator[Capture]:
    """Every capture folder with a provenance record, in folder (time) order. Missing optional files read as empty.

    An unreadable ``provenance.json`` cannot describe a capture, so by default the enumeration refuses it (import must not
    pretend it read the record). A read-only consumer such as the market builder passes ``problems``: the rest of the
    captures are still enumerated and the unreadable folder is named as a gap, instead of one bad record killing the build.
    """
    caps = Path(root) / "captures"
    if not caps.is_dir():
        return
    for d in sorted(caps.iterdir()):
        p = d / "provenance.json"
        if not d.is_dir() or not p.exists():
            continue
        try:
            provenance = _json(p)
        except (OSError, ValueError) as e:
            if problems is None:
                raise
            problems.append({"capture": d.name, "code": "PROVENANCE_UNREADABLE",
                             "error": f"{type(e).__name__}: {e}"})
            continue
        if not isinstance(provenance, dict):
            if problems is None:
                raise ValueError(f"{d.name}: provenance.json is not a JSON object")
            problems.append({"capture": d.name, "code": "PROVENANCE_NOT_AN_OBJECT",
                             "error": "provenance.json is not a JSON object"})
            continue
        rows: list[dict[str, str]] = []
        if (d / "rows.csv").exists():
            with (d / "rows.csv").open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
        yield Capture(d, provenance, _json(d / "quality.json") if (d / "quality.json").exists() else None, rows,
                      _json(d / "events.json") if (d / "events.json").exists() else [])


def raw_path(root: Path, sha: str) -> Path:
    """The collector's content-addressed raw file for ``sha`` (independent of the absolute path it recorded)."""
    return Path(root) / "raw" / sha[:2] / f"{sha}.bin"


def verify_raw(root: Path, sha: str | None) -> tuple[bool, str]:
    if not sha:
        return False, "NO_RAW_SHA"
    p = raw_path(root, sha)
    if not p.exists():
        return False, "RAW_MISSING"
    ok = hashlib.sha256(p.read_bytes()).hexdigest() == sha
    return ok, ("MATCH" if ok else "MISMATCH")


def archive_overlap(root: Path, pilot_dir: Path | None) -> list[dict[str, Any]]:
    """Each collector archive folder vs the pilot's Kaggle zips: same sha256 -> already staged by import-pilot."""
    pilot_hashes: dict[str, str] = {}
    if pilot_dir and Path(pilot_dir).exists():
        for z in Path(pilot_dir).rglob("*.zip"):
            pilot_hashes[hashlib.sha256(z.read_bytes()).hexdigest()] = z.name
    out = []
    adir = Path(root) / "archives"
    for d in sorted(adir.glob("*")) if adir.exists() else []:
        prefix = d.name.rsplit("_", 1)[-1]
        match = next((n for h, n in pilot_hashes.items() if h.startswith(prefix)), None)
        out.append({"archive": d.name, "sha256_prefix": prefix, "same_as_pilot_zip": match})
    return out


# --------------------------------------------------------------------------- basis determinations
def load_basis(path: Path | None = None) -> dict[str, dict[str, Any]]:
    doc = _json(path or BASIS_PATH)
    return {d["source"]: {**d, "version": doc.get("version")} for d in doc.get("determinations", [])}


def _dec(x: Any) -> Decimal | None:
    if x in (None, ""):
        return None
    try:
        v = Decimal(str(x))
    except InvalidOperation:
        return None
    return v if v.is_finite() else None


def _robust_sigma(closes: list[float]) -> float | None:
    """1.4826 x median absolute daily log return: a daily-move scale that a few event days cannot inflate."""
    import math
    import statistics
    r = [abs(math.log(b / a)) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    return 1.4826 * statistics.median(r) if len(r) >= 20 else None


def is_dividend(e: dict[str, Any]) -> bool:
    return "DIV" in str(e.get("event_kind") or e.get("type") or e.get("event_type") or "").upper()


def event_drop_tests(bars: list[StagedBar], events: list[dict[str, Any]], cal: EgxCalendar | None = None) -> list[dict[str, Any]]:
    """Event-specific evidence for each provider-reported split/bonus inside the series window. The log move m from the last
    bar before the ex-date to the first bar on/after it is compared with two hypotheses, using s = daily sigma x
    sqrt(sessions spanned):

    * as-traded (price falls by the ratio): residual |m - ln ratio| / s
    * adjusted / no event (price continuous):  residual |m| / s

    DROP_SEEN when only the as-traded hypothesis fits (residual <= EVENT_Z_FIT); NO_DROP when only the continuous one fits;
    INCONCLUSIVE when both fit (event too small for this series' noise), neither fits (e.g. a 10:1 move for a reported 2:1),
    the bars are separated by a gap or suspension, another split/bonus overlaps, or no daily sigma can be estimated. The
    thresholds are a heuristic: their error rates are not validated. A provider's event date is used as reported, never
    searched for a better-fitting day."""
    import math
    cal = cal or EgxCalendar.load()
    by_day = {b.session: b for b in bars}
    days = sorted(by_day)
    sigma = _robust_sigma([float(by_day[d].close) for d in days if _dec(by_day[d].close)])
    splits = []
    for e in events:
        if is_dividend(e):
            continue
        num, den = _dec(e.get("numerator")), _dec(e.get("denominator"))
        try:
            ex = date.fromisoformat(str(e.get("date"))[:10])
        except ValueError:
            continue
        if num and den and num > 0 and den > 0:
            splits.append((ex, num / den))
    out = []
    for ex, ratio in splits:
        if not days or ex <= days[0] or ex > days[-1]:
            continue
        prev = [d for d in days if d < ex]
        on = next((d for d in days if d >= ex), None)
        c0 = _dec(by_day[prev[-1]].close)
        c1 = _dec(by_day[on].close) if on else None
        if not c0 or not c1 or on is None:
            continue
        seen = c0 / c1
        lr, m = math.log(float(ratio)), math.log(float(seen))
        span = len(cal.sessions_between(prev[-1] + timedelta(days=1), on)) or 1
        overlap = [o.isoformat() for o, _ in splits if o != ex and abs((o - ex).days) <= EVENT_OVERLAP_DAYS]
        rec: dict[str, Any] = {"ex_date": ex.isoformat(), "bar_before": prev[-1].isoformat(), "first_bar_on_or_after": on.isoformat(),
                               "sessions_spanned": span, "event_ratio": str(ratio), "close_before": str(c0), "close_on": str(c1),
                               "observed_ratio": str(seen.quantize(Decimal("0.0001"))), "ln_event": round(lr, 4), "ln_observed": round(m, 4),
                               "daily_sigma": None if sigma is None else round(sigma, 4), "z_as_traded": None, "z_continuous": None,
                               "method": f"heuristic z<= {EVENT_Z_FIT} (error rates not validated)"}
        if sigma is None or sigma <= 0:
            rec.update(result="INCONCLUSIVE", reason="no daily sigma (fewer than 20 returns)")
        elif span > EVENT_MAX_GAP_SESSIONS:
            rec.update(result="INCONCLUSIVE", reason=f"gap: {span} sessions between the bars (suspension or missing data)")
        elif overlap:
            rec.update(result="INCONCLUSIVE", reason=f"overlapping provider actions on {', '.join(overlap)}")
        else:
            scale = sigma * math.sqrt(span)
            z_t, z_c = abs(m - lr) / scale, abs(m) / scale
            rec.update(z_as_traded=round(z_t, 2), z_continuous=round(z_c, 2))
            fit_t, fit_c = z_t <= EVENT_Z_FIT, z_c <= EVENT_Z_FIT
            if fit_t and not fit_c:
                rec.update(result="DROP_SEEN", reason="only the as-traded hypothesis fits")
            elif fit_c and not fit_t:
                rec.update(result="NO_DROP", reason="only the continuous (adjusted or no-event) hypothesis fits")
            elif fit_t and fit_c:
                rec.update(result="INCONCLUSIVE", reason="both hypotheses fit: the event is small relative to this series' noise")
            else:
                rec.update(result="INCONCLUSIVE", reason="neither hypothesis fits: the move is not explained by this event")
        out.append(rec)
    return out


def basis_from_tests(det: dict[str, Any], tests: list[dict[str, Any]]) -> tuple[str, str]:
    """(price_basis, basis_status) for one series under the route determination ``det``. The determination holds only
    EVENT-SPECIFIC evidence, so the staged price_basis is always UNKNOWN (no provider statement; dividend treatment and the
    convention between events are not established). basis_status records what this series' own data shows:
    EVENT_CONSISTENT (at least one DROP_SEEN, no NO_DROP), CONTRADICTED (any NO_DROP), ROUTE_INFERRED (nothing conclusive)."""
    if not det or det.get("status") != "EMPIRICAL_EVENT_EVIDENCE":
        return "UNKNOWN", "NO_DETERMINATION"
    results = {t["result"] for t in tests}
    if "NO_DROP" in results:
        return "UNKNOWN", "CONTRADICTED"
    if "DROP_SEEN" in results:
        return "UNKNOWN", "EVENT_CONSISTENT"
    return "UNKNOWN", "ROUTE_INFERRED"


EVENT_SOURCE_POLICY = "event-source/1"
DIAGNOSTIC_LABEL = "DIAGNOSTIC_ONLY: not used for eligibility"


def _fetched_instant(ts: Any) -> datetime:
    """The acquisition instant (UTC) for ordering; unreadable times sort last (such captures are never acceptable)."""
    try:
        from datetime import timezone
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        from datetime import timezone
        return datetime.max.replace(tzinfo=timezone.utc)


def _split_events(events: list[dict[str, Any]]) -> dict[str, set[Fraction]]:
    """{ex_date: exact ratios} of the split/bonus events of one list (dividends and unusable ratios are not corporate-action splits)."""
    out: dict[str, set[Fraction]] = {}
    for e in events:
        num, den = _dec(e.get("numerator")), _dec(e.get("denominator"))
        if is_dividend(e) or not (num and den and num > 0 and den > 0):
            continue
        out.setdefault(str(e.get("date"))[:10], set()).add(Fraction(num) / Fraction(den))
    return out


def select_event_source(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Policy ``event-source/1``: which Yahoo capture of an ISIN, if any, may supply the corporate-action events that establish
    research eligibility. Pure; the order of ``candidates`` never matters (they are sorted by fetched_at_utc, capture_id).
    Each candidate: capture_id, raw_sha256, fetched_at_utc, acceptable, reasons, events (the app's own parse of its raw payload).
    Statuses: SELECTED (the latest acceptable capture that lists a split/bonus, no two acceptable captures conflict);
    AMBIGUOUS (two acceptable captures disagree about an event dated on or before the earlier one's fetch day);
    NO_EVENTS_LISTED (acceptable captures, none lists a split/bonus: not evidence of "no actions");
    NO_ACCEPTABLE_SOURCE (no acceptable capture). Only SELECTED yields events; the others leave the eligibility unresolved."""
    ordered = sorted(candidates, key=lambda c: (_fetched_instant(c.get("fetched_at_utc")), str(c.get("fetched_at_utc")), str(c["capture_id"])))
    recs = [{"capture_id": c["capture_id"], "raw_sha256": c.get("raw_sha256"), "fetched_at_utc": c.get("fetched_at_utc"),
             "acceptable": bool(c["acceptable"]), "reasons": list(c["reasons"]),
             "n_split_events": sum(len(v) for v in _split_events(c.get("events") or []).values())} for c in ordered]
    ok = [(r, _split_events(c.get("events") or [])) for r, c in zip(recs, ordered) if r["acceptable"]]
    conflicts: list[dict[str, Any]] = []
    for i, (ra, ea) in enumerate(ok):
        cutoff = _fetched_day(ra["fetched_at_utc"])                       # events dated after the earlier fetch may simply be newer
        for rb, eb in ok[i + 1:]:
            for d in sorted(d for d in set(ea) | set(eb) if cutoff is not None and d <= cutoff.isoformat() and ea.get(d, set()) != eb.get(d, set())):
                conflicts.append({"capture_ids": [ra["capture_id"], rb["capture_id"]], "ex_date": d,
                                  "ratios": [sorted(str(x.numerator) + "/" + str(x.denominator) for x in e.get(d, set())) for e in (ea, eb)]})
    listing = [(r, e) for r, e in ok if e]
    status = ("NO_ACCEPTABLE_SOURCE" if not ok else "NO_EVENTS_LISTED" if not listing else "AMBIGUOUS" if conflicts else "SELECTED")
    sel = listing[-1][0] if status == "SELECTED" else None
    return {"policy": EVENT_SOURCE_POLICY, "status": status,
            "selected_capture_id": sel and sel["capture_id"], "selected_raw_sha256": sel and sel["raw_sha256"],
            "selected_fetched_at_utc": sel and sel["fetched_at_utc"],
            "agreeing_capture_ids": [r["capture_id"] for r, _ in ok] if status == "SELECTED" else [],
            "candidates": recs, "conflicts": conflicts}


def _event_candidates(caps: list[Capture], root: Path) -> dict[str, list[dict[str, Any]]]:
    """Every Yahoo capture of each ISIN as a ``select_event_source`` candidate. Acceptable only when the raw file re-hashes, the app's
    own parse succeeds, ``quality_state`` finds it neither quarantined, unrecognised nor contradictory, quality.json carries no
    ``instrument_type_mismatch`` (provider identity unresolved) and the fetch time is readable."""
    out: dict[str, list[dict[str, Any]]] = {}
    for c in caps:
        isin = c.provenance.get("isin")
        if c.source != "yahoo" or not isin:
            continue
        ok, raw_status = verify_raw(root, c.provenance.get("raw_sha256"))
        raw = reparse_raw(root, c) if ok else None
        reasons: list[str] = []
        if not ok:
            reasons.append(f"raw file {raw_status}")
        elif raw is None or "events" not in raw:
            reasons.append("raw payload not parsed")
        qs = quality_state(c, len(raw["records"]) if raw else None)
        if qs["quarantined"]:
            reasons.append(f"quarantined (capture {qs['capture_status']}, {qs['quarantined_rows']} rows)")
        reasons += [f"quality state unrecognised: {x}" for x in qs["unrecognised"]]
        reasons += [f"quality inputs contradict: {x}" for x in qs["contradictions"]]
        if provider_identity_unresolved(c.quality):
            reasons.append("instrument_type_mismatch: provider identity unresolved")
        if _fetched_day(c.provenance.get("fetched_at_utc")) is None:
            reasons.append("fetch time unreadable")
        out.setdefault(isin, []).append({"capture_id": c.path.name, "raw_sha256": c.provenance.get("raw_sha256"),
                                         "fetched_at_utc": c.provenance.get("fetched_at_utc"), "acceptable": not reasons,
                                         "reasons": reasons, "events": (raw or {}).get("events") or []})
    return out


# --------------------------------------------------------------------------- independent re-parse of the raw payloads
BAR_FIELDS = ("open", "high", "low", "close", "adj_close", "volume", "value_traded")
# Fields each raw format actually provides. Anything else on a staged bar was not in the source and fails reconciliation.
FORMAT_FIELDS = {"egx price-volume-points": ("close", "volume"),
                 "yahoo chart": ("open", "high", "low", "close", "adj_close", "volume")}
# The fields the collector validates as a TRADED PRICE (its ``_number`` refuses a non-positive or non-finite price); ``volume``
# has its own rule there (non-negative, integral) and is not a price, so it is re-parsed as the source gives it.
SOURCE_PRICE_FIELDS = ("open", "high", "low", "close", "adj_close")


def source_value(field: str, value: Any) -> tuple[Any, bool]:
    """One raw field value under the collector's own validity rule: (expected staged value, refused by the rule).

    THE RULE IS MIRRORED, NOT RE-INVENTED. The collector's ``_number`` (``egx_collection_v1/inspect_data.py``, ~line 94)
    accepts a price field ONLY as a finite, strictly positive Decimal: a null is flagged ``missing_<field>``; a non-numeric
    value, NaN/Infinity, a zero or a negative price is refused, becomes None in the collector's row and is counted in the
    capture's ``quality.json`` as ``invalid_<field>`` (a zero also as ``non_positive_<field>``). Staging therefore holds None
    for exactly those values, so the independent re-parse must expect None for them too — otherwise the provider's negative
    adjusted close reads as a difference the collector never made (capture ``20261023T173017779980Z_314``: 258 negative
    ``adj_close`` values, ``quality.json`` ``issue_counts.invalid_adj_close == 258``).

    The rule is applied to the RAW value only, so it can never excuse a collector error: a value the raw record shows as a
    usable price must still be staged exactly, and a collector that dropped it is still a mismatch. A null stays a null and is
    not counted (it is missing, not refused). ``volume`` and ``value_traded`` are passed through unchanged.
    """
    if field not in SOURCE_PRICE_FIELDS or value is None:
        return value, False
    v = _dec(value)
    return (value, False) if v is not None and v > 0 else (None, True)


def _num_eq(a: Any, b: Any) -> bool:
    """Strict null semantics: missing equals only missing (an observed 0 is not missing; an unparseable value is never equal)."""
    if a in (None, "") or b in (None, ""):
        return a in (None, "") and b in (None, "")
    x, y = _dec(a), _dec(b)
    if x is None or y is None:
        return False
    return x == y or abs(x - y) <= abs(y) * Decimal("1e-9")


def reparse_raw(root: Path, c: Capture) -> dict[str, Any] | None:
    """The app's own reading of a capture's raw payload: one record per source row (index, date label, ISIN where the
    format states one, and every field the format provides, None where the source omits it) plus provider split events
    (Yahoo). None when the payload is missing or not a known format."""
    sha = c.provenance.get("raw_sha256")
    rp = raw_path(root, sha) if sha else None
    if rp is None or not rp.exists():
        return None
    return parse_raw_payload(c.source, rp.read_bytes())


def parse_raw_payload(source: str, payload: bytes) -> dict[str, Any] | None:
    """``reparse_raw``'s parser applied to raw bytes already in hand (e.g. re-hashed through the collector bridge's
    content-addressed route). None when the bytes are not a known format for ``source``."""
    try:
        doc = json.loads(payload)
    except ValueError:
        return None
    from egxlab.staging.core import CAIRO
    records: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    if source == "egx" and isinstance(doc, dict) and isinstance(doc.get("data"), list):
        for i, r in enumerate(doc["data"]):
            records.append({"index": i, "date": str(r.get("tradeDate") or "")[:10], "isin": r.get("isinCode"),
                            "close": r.get("closePrice"), "volume": r.get("tradeVolume")})
        return {"format": "egx price-volume-points", "records": records, "events": events}
    res = ((doc.get("chart") or {}).get("result") or [None])[0] if isinstance(doc, dict) else None
    if source == "yahoo" and isinstance(res, dict):
        ts = res.get("timestamp") or []
        q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
        adj = ((res.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose")

        def col(xs: list[Any] | None, i: int) -> Any:
            return xs[i] if xs is not None and i < len(xs) else None
        for i, t in enumerate(ts):
            records.append({"index": i, "date": datetime.fromtimestamp(int(t), tz=CAIRO).date().isoformat(), "isin": None,
                            "open": col(q.get("open"), i), "high": col(q.get("high"), i), "low": col(q.get("low"), i),
                            "close": col(q.get("close"), i), "adj_close": col(adj, i), "volume": col(q.get("volume"), i)})
        for t, e in sorted(((res.get("events") or {}).get("splits") or {}).items()):
            events.append({"event_kind": "SPLIT", "date": datetime.fromtimestamp(int(t), tz=CAIRO).date().isoformat(),
                           "numerator": e.get("numerator"), "denominator": e.get("denominator"), "source": "raw payload"})
        return {"format": "yahoo chart", "records": records, "events": events}
    return None


def expected_from_raw(raw: dict[str, Any], isin: str | None, fetched: date | None
                      ) -> tuple[dict[str, dict[str, Any]], dict[str, int], list[str], dict[str, int]]:
    """What staging SHOULD contain, from the raw payload alone, under the adapter's own row rules: {date: fields} for every
    usable record; rejected-record counts by reason (each reason shown by the raw record itself); conflicts (several records
    for one date with different values); and, per field, how many source values ``source_value`` refused (the collector's
    ``_number`` rule) — that last count is taken over every record of the payload, exactly as ``quality.json`` counts its
    ``invalid_<field>`` flags, so the two parsers' numbers can be compared directly. Identical duplicates are staged once."""
    usable: dict[str, dict[str, Any]] = {}
    rejected: dict[str, int] = {}
    conflicts: list[str] = []
    invalid: dict[str, int] = {}
    supported = FORMAT_FIELDS[raw["format"]]
    for r in raw["records"]:
        why = None
        try:
            d: date | None = date.fromisoformat(r["date"])
        except ValueError:
            d = None
        # What this record would contribute, every price value the rule refuses already nulled (and counted).
        vals: dict[str, Any] = {}
        for f in supported:
            v, refused = source_value(f, r.get(f))
            vals[f] = v
            if refused:
                invalid[f] = invalid.get(f, 0) + 1
        if r.get("isin") is not None and r["isin"] != isin:
            why = "row_identity_mismatch"
        elif d is None:
            why = "bad_date"
        elif fetched is not None and d > fetched:
            why = "date_after_fetch"
        elif (_dec(r.get("close")) or 0) <= 0:
            why = "missing_or_nonpositive_close"
        if why is None and r["date"] in usable:
            same = all(_num_eq(usable[r["date"]][f], vals[f]) for f in supported)
            why = "duplicate_session" if same else "duplicate_session_conflict"
            if not same:
                conflicts.append(f"{r['date']}: raw records {r['index']} and an earlier one disagree")
        if why:
            rejected[why] = rejected.get(why, 0) + 1
            continue
        usable[r["date"]] = vals
    return usable, rejected, conflicts, invalid


def reconcile(c: Capture, staged: list[StagedBar], raw: dict[str, Any] | None, *, isin: str | None = None,
              fetched: date | None = None, csv_fate: dict[str, str] | None = None) -> dict[str, Any]:
    """Do the staged rows equal what the raw payload says, in BOTH directions? MATCH only when:

    * every usable raw record is staged exactly once, and every raw record not staged is rejected for a reason the raw
      record itself shows (foreign ISIN, bad date, date after fetch, missing/non-positive close, identical duplicate);
    * every staged bar comes from a usable raw record;
    * every field of every staged bar equals the raw value with strict null semantics (missing is not 0), and fields the
      source format does not provide are absent (no open/high/low/adj_close on the EGX close/volume route);
    * a price field the raw record itself shows as unusable (not a finite, strictly positive number) is expected as missing,
      because the collector refuses it too (``source_value``); those values are counted per field in
      ``invalid_source_values``. A price the raw record gives as usable must still be staged, so a collector that dropped one
      is still a mismatch;
    * the raw payload has no conflicting duplicate dates, and the collector's split events equal the raw ones.

    ``csv_fate`` (date -> why the derived CSV row was not staged) only describes an omission; it never excuses one."""
    if raw is None:
        return {"parser": REPARSE_VERSION, "status": "UNSUPPORTED", "detail": "raw payload missing or format unknown"}
    usable, rejected, conflicts, invalid = expected_from_raw(raw, isin, fetched)
    supported = set(FORMAT_FIELDS[raw["format"]])
    mism: list[str] = []
    by_day = {b.session.isoformat(): b for b in staged}
    omitted = sorted(set(usable) - set(by_day))
    unexpected = sorted(set(by_day) - set(usable))
    mism += [f"{d}: usable raw record not staged ({(csv_fate or {}).get(d, 'no derived row')})" for d in omitted]
    mism += [f"{d}: staged but not a usable raw record" for d in unexpected]
    # For the difference messages only (never for the verdict): the raw record a staged date came from, so a value the source
    # gives but the rule refuses is reported as "unusable <value>", not as "missing".
    raw_by_date: dict[str, dict[str, Any]] = {}
    for rec in raw["records"]:
        if rec.get("isin") is None or rec.get("isin") == isin:
            raw_by_date.setdefault(rec["date"], rec)
    unsupported_seen: set[str] = set()
    for d in sorted(set(by_day) & set(usable)):
        b, r = by_day[d], usable[d]
        for f in BAR_FIELDS:
            mine = getattr(b, f)
            if f not in supported:
                if mine not in (None, ""):
                    unsupported_seen.add(f)
                    mism.append(f"{d}: {f} {mine} not provided by the source ({raw['format']})")
            elif not _num_eq(mine, r.get(f)):
                # ``r`` already carries the expected value under the source-value rule, so a positive price the collector
                # dropped is still reported here (the rule nulls only what the raw record itself shows as unusable).
                want, given = r.get(f), raw_by_date[d].get(f)
                shown = "missing" if want is None and given is None else str(want) if want is not None else f"unusable {given}"
                mism.append(f"{d}: {f} {'missing' if mine in (None, '') else mine} vs raw {shown}")
    ev_mism: list[str] = []
    if raw["format"] == "yahoo chart":
        mine_ev = sorted((e["date"], str(_dec(e["numerator"])), str(_dec(e["denominator"]))) for e in raw["events"])
        theirs = sorted((str(e.get("date"))[:10], str(_dec(e.get("numerator"))), str(_dec(e.get("denominator"))))
                        for e in c.events if not is_dividend(e))
        if mine_ev != theirs:
            ev_mism.append(f"collector split events {theirs[:3]} vs raw {mine_ev[:3]}")
    raw_dates = {r["date"] for r in raw["records"]}
    return {"parser": REPARSE_VERSION, "format": raw["format"], "status": "MISMATCH" if (mism or ev_mism or conflicts) else "MATCH",
            "raw_records": len(raw["records"]), "raw_usable": len(usable), "raw_rejected": rejected, "staged_rows": len(staged),
            "invalid_source_values": invalid, "csv_rows": len(c.rows),
            "csv_rows_without_raw_date": sum(1 for r in c.rows if (r.get("date") or "")[:10] not in raw_dates),
            "omitted": len(omitted), "unexpected": len(unexpected), "unsupported_fields": sorted(unsupported_seen),
            "row_mismatches": len(mism), "raw_conflicts": conflicts[:5], "examples": mism[:5], "event_mismatches": ev_mism}


# --------------------------------------------------------------------------- staging one capture
@dataclass
class _Out:
    series: list[StagedSeries] = field(default_factory=list)
    issues: list[StagedIssue] = field(default_factory=list)


def _provenance(c: Capture, root: Path, raw_status: str) -> dict[str, Any]:
    p, q = c.provenance, c.quality or {}
    return {"adapter": ADAPTER_VERSION, "capture_id": c.path.name, "attempt_id": p.get("call_id"),
            "source_url": p.get("final_url") or p.get("url"), "fetched_at_utc": p.get("fetched_at_utc"), "http_date": p.get("http_date"),
            "http_status": p.get("http_status"), "origin": p.get("origin"), "mapping_sha256": p.get("mapping_sha256"),
            "mapping_observed_at_utc": p.get("mapping_observed_at_utc"), "universe_status": p.get("universe_status"),
            "raw_sha256": p.get("raw_sha256"), "raw_file": f"raw/{(p.get('raw_sha256') or '')[:2]}/{p.get('raw_sha256')}.bin",
            "raw_status": raw_status, "parser_quality_status": q.get("status") or p.get("parser_quality_status"),
            "quality_flags": q.get("flags", []), "quality_errors": q.get("errors", []), "admission": "RESEARCH_ONLY"}


def _fetched_day(ts: Any) -> date | None:
    """The Cairo calendar day of an acquisition timestamp (UTC ISO). A source label later than this day is impossible."""
    try:
        from egxlab.staging.core import CAIRO
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(CAIRO).date()
    except (TypeError, ValueError):
        return None


CAPTURE_STATES = {"PARSED_RESEARCH_ONLY", "QUARANTINED"}


def provider_identity_unresolved(quality: dict[str, Any] | None) -> bool:
    """quality.json records ``instrument_type_mismatch`` (errors or flags): the provider's identity of the instrument is unresolved.
    The one test used by the Yahoo series' blocking issue and by the event-source selection, so the two cannot drift apart."""
    return "instrument_type_mismatch" in json.dumps((quality or {}).get("errors") or []) + json.dumps((quality or {}).get("flags") or [])


def quality_state(c: Capture, n_raw_records: int | None) -> dict[str, Any]:
    """The capture's effective quality state from EVERY quality input: quality.json (status, counts, errors), the
    provenance's parser status and the rows' own states. ``quarantined`` when the capture OR any row is quarantined;
    ``unrecognised`` when there is no quality record or its state is unknown (acceptance is never inferred from the absence of
    flagged rows); ``contradictions`` when the inputs disagree with each other."""
    q, p = c.quality, c.provenance
    q_status = (q or {}).get("status")
    p_status = p.get("parser_quality_status")
    rows = [r for r in c.rows if r.get("isin") == p.get("isin")]
    n_q_rows = sum(1 for r in rows if r.get("record_status") == "QUARANTINED")
    n_p_rows = sum(1 for r in rows if r.get("record_status") == "PARSED_RESEARCH_ONLY")
    unrecognised = []
    if q is None:
        unrecognised.append("no quality.json")
    elif q_status not in CAPTURE_STATES:
        unrecognised.append(f"quality.json status {q_status!r}")
    if p_status is not None and p_status not in CAPTURE_STATES:
        unrecognised.append(f"provenance parser_quality_status {p_status!r}")
    contra = []
    if q_status and p_status and q_status != p_status:
        contra.append(f"quality.json {q_status} vs provenance {p_status}")
    if "QUARANTINED" in (q_status, p_status) and n_p_rows:
        contra.append(f"capture QUARANTINED but {n_p_rows} rows PARSED_RESEARCH_ONLY")
    if q_status == "PARSED_RESEARCH_ONLY" and n_q_rows:
        contra.append(f"capture PARSED_RESEARCH_ONLY but {n_q_rows} rows QUARANTINED")
    if q_status == "PARSED_RESEARCH_ONLY" and (q or {}).get("errors"):
        contra.append(f"capture PARSED_RESEARCH_ONLY with errors {q['errors'][:3]}")
    for key, n in (("quarantined_row_count", n_q_rows), ("parsed_row_count", n_p_rows)):
        if q and q.get(key) is not None and q[key] != n:
            contra.append(f"quality.json {key} {q[key]} vs {n} rows")
    if q and q.get("row_count") is not None and n_raw_records is not None and q["row_count"] != n_raw_records:
        contra.append(f"quality.json row_count {q['row_count']} vs {n_raw_records} raw records")
    return {"capture_status": q_status, "provenance_status": p_status, "quarantined_rows": n_q_rows, "parsed_rows": n_p_rows,
            "quarantined": "QUARANTINED" in (q_status, p_status) or n_q_rows > 0, "unrecognised": unrecognised,
            "contradictions": contra, "errors": (q or {}).get("errors", [])}


def _history(c: Capture, root: Path, basis: dict[str, dict[str, Any]], rej: _Rejects,
             selection: dict[str, Any] | None = None, selected_events: list[dict[str, Any]] | None = None,
             diagnostics: list[tuple[str, list[dict[str, Any]]]] | None = None, mask_event_dates: list[dict[str, Any]] | None = None,
             cal: EgxCalendar | None = None) -> _Out:
    out = _Out()
    cal = cal or EgxCalendar.load()
    p = c.provenance
    src = SRC_HISTORY if c.source == "egx" else SRC_YAHOO
    isin, symbol = p.get("isin"), p.get("symbol") or p.get("isin")
    ok, raw_status = verify_raw(root, p.get("raw_sha256"))
    fetched = _fetched_day(p.get("fetched_at_utc"))
    bars: dict[date, StagedBar] = {}
    quarantined = 0
    ident_bad: list[str] = []
    ccys: set[str | None] = set()
    csv_fate: dict[str, str] = {}                     # date -> why the derived row was not staged (explains omissions)
    for r in c.rows:
        where = f"{c.path.name}#{r.get('source_record_index')}"
        day = (r.get("date") or "")[:10]
        if r.get("isin") != isin or (r.get("source_isin") and r.get("source_isin") != isin):
            ident_bad.append(where)
            rej.add("row_identity_mismatch", where)
            csv_fate.setdefault(day, "derived row carries another ISIN")
            continue
        if r.get("record_status") not in ROW_STATES_STAGED:
            rej.add(f"row_state:{r.get('record_status')}", where)
            csv_fate.setdefault(day, f"derived row state {r.get('record_status')}")
            continue
        try:
            d = date.fromisoformat(day)
        except ValueError:
            rej.add("bad_date", where)
            continue
        if fetched is not None and d > fetched:
            rej.add("date_after_fetch", where)                       # a label after acquisition is future information
            csv_fate.setdefault(day, "derived row dated after the fetch")
            continue
        close = _dec(r.get("close"))
        if close is None or close <= 0:
            rej.add("missing_or_nonpositive_close", where)          # never substituted
            csv_fate.setdefault(day, "derived row has no positive close")
            continue
        ccys.add(r.get("currency") or None)
        flags = json.loads(r.get("quality_flags") or "[]")
        if r.get("record_status") == "QUARANTINED":
            quarantined += 1
            flags = sorted(set(flags) | {"QUARANTINED_BY_COLLECTOR"})
        b = StagedBar(d, str(close), r.get("volume") or None, r.get("open") or None, r.get("high") or None, r.get("low") or None,
                      adj_close=r.get("adj_close") or None, source_date_label=f"date={r.get('date')};source_timestamp={r.get('source_timestamp')}",
                      flags=flags)
        _put_bar(bars, b, rej, where)
    if not bars:
        rej.add("capture:no_usable_rows", c.path.name)
        return out
    det = basis.get(src, {})
    ordered = sorted(bars.values(), key=lambda b: b.session)
    raw = reparse_raw(root, c) if ok else None
    parse_check = reconcile(c, ordered, raw, isin=isin, fetched=fetched, csv_fate=csv_fate)
    qs = quality_state(c, len(raw["records"]) if raw else None)
    # eligibility events come ONLY from the ISIN's selected event source (event-source/1: the app's own parse of an acceptable,
    # unquarantined Yahoo capture, chosen by fetch time and never by folder order). Without a SELECTED source the tests are not
    # run on any event and the basis is unresolved: an empty or missing list never means "no actions".
    selection = selection or select_event_source([])
    resolved = selection["status"] == "SELECTED"
    tested = (selected_events or []) if resolved else []
    tests = event_drop_tests(ordered, tested, cal)
    if src != SRC_HISTORY:
        s_basis, basis_status = "UNKNOWN", det.get("status") or "NO_DETERMINATION"
    elif not resolved:
        s_basis, basis_status = "UNKNOWN", "EVENT_EVIDENCE_UNRESOLVED"
    else:
        s_basis, basis_status = basis_from_tests(det, tests)
    rows_sha = hashlib.sha256((c.path / "rows.csv").read_bytes()).hexdigest() if (c.path / "rows.csv").exists() else None
    ccy = next(iter(ccys)) if len(ccys) == 1 else None
    s = StagedSeries(src, symbol, isin, ccy, s_basis, p.get("raw_sha256") or "", p.get("fetched_at_utc"),
                     ordered,
                     basis_evidence=(f"{basis_status} under {det.get('status')} determination {det.get('version')}: {det.get('meaning')}"
                                     if det else "no determination"),
                     price_field="close", source_url=p.get("final_url") or p.get("url"), raw_verified=ok,
                     notes=([f"{quarantined} of {len(bars)} rows quarantined by the collector"] if quarantined else [])
                     + (["close and volume only; open/high/low not provided by this route"] if src == SRC_HISTORY else []),
                     provider_actions=c.events, provenance=_provenance(c, root, raw_status),
                     # EVERY input that can change the bars, the event evidence, the issues or admission. A revision of any of
                     # them is a new derived series (the previous one is kept and stops being current).
                     derivation={"adapter": ADAPTER_VERSION, "reparse": REPARSE_VERSION, "row_states_staged": sorted(ROW_STATES_STAGED),
                                 "determination_version": det.get("version"), "determination_sha256": content_hash(det),
                                 "event_test": f"z{EVENT_Z_FIT}/gap{EVENT_MAX_GAP_SESSIONS}/overlap{EVENT_OVERLAP_DAYS}",
                                 "calendar_sha256": content_hash(cal.fingerprint()),
                                 "provenance_sha256": content_hash({k: v for k, v in p.items() if k != "meta_currency"}),
                                 "quality_sha256": content_hash(c.quality) if c.quality is not None else None,
                                 "collector_events_sha256": content_hash(c.events), "mapping_sha256": p.get("mapping_sha256"),
                                 "event_selection_sha256": content_hash(selection),
                                 "rows_csv_sha256": rows_sha, "quality_status": (c.quality or {}).get("status"),
                                 "events_sha256": hashlib.sha256(json.dumps(tested, sort_keys=True, default=str).encode()).hexdigest()},
                     occurrence={"collector_root": Path(root).as_posix()})
    s.provenance["event_drop_tests"] = tests
    s.provenance["parse_check"] = parse_check
    s.provenance["quality_state"] = qs
    s.provenance["basis_status"] = basis_status
    s.provenance["basis_version"] = det.get("version")
    s.provenance["event_selection"] = selection
    s.provenance["event_source"] = (f"{selection['policy']} {selection['status']}: capture {selection['selected_capture_id']}"
                                    if resolved else f"{selection['policy']} {selection['status']}: no event source")
    # quarantined or otherwise unacceptable captures: labelled diagnostics only; they never reach basis_status, issues or masks
    diag = [{"label": DIAGNOSTIC_LABEL, "capture_id": cid, "tests": event_drop_tests(ordered, evs, cal)} for cid, evs in (diagnostics or [])]
    if diag:
        s.provenance["diagnostic_event_tests"] = diag
    # MASKS ONLY (conservative withholding, unchanged): ex-dates in the raw payload of EVERY raw-verified Yahoo capture of the ISIN,
    # quarantined or ambiguous included. ``matrix.isin_event_dates`` reads this; eligibility (basis_status) never does.
    if mask_event_dates:
        s.provenance["mask_event_dates"] = mask_event_dates
    out.series.append(s)
    sid = [s.series_id]
    if not ok:
        out.issues.append(StagedIssue("RAW_HASH_MISMATCH" if raw_status == "MISMATCH" else "RAW_MISSING", "BLOCKING",
                                      f"collector raw file {raw_status} for {c.path.name}",
                                      {"series_ids": sid, "raw_status": raw_status, "raw_sha256": p.get("raw_sha256")}, isin))
    if parse_check["status"] == "MISMATCH":
        out.issues.append(StagedIssue("RAW_PARSE_MISMATCH", "BLOCKING",
                                      f"staged rows of {c.path.name} differ from the app's parse of the preserved raw payload "
                                      f"({parse_check['row_mismatches']} row differences: {parse_check['omitted']} omitted, "
                                      f"{parse_check['unexpected']} unexpected, unsupported fields {parse_check['unsupported_fields'] or 'none'}; "
                                      f"{len(parse_check['event_mismatches'])} event lists; {len(parse_check['raw_conflicts'])} raw conflicts)",
                                      {"series_ids": sid, **parse_check}, isin))
    # capture-level OR row-level quarantine blocks the derivative; so do contradictory or unrecognised quality states
    if qs["quarantined"]:
        out.issues.append(StagedIssue("COLLECTOR_QUARANTINE", "BLOCKING",
                                      f"{c.path.name} is quarantined by the collector (capture {qs['capture_status']}, "
                                      f"{qs['quarantined_rows']} of {len(c.rows)} rows QUARANTINED)",
                                      {"series_ids": sid, "capture": c.path.name, **qs}, isin))
    if qs["contradictions"]:
        out.issues.append(StagedIssue("QUALITY_INCONSISTENT", "BLOCKING",
                                      f"quality inputs of {c.path.name} contradict each other: {'; '.join(qs['contradictions'][:3])}",
                                      {"series_ids": sid, "capture": c.path.name, **qs}, isin))
    if qs["unrecognised"]:
        out.issues.append(StagedIssue("QUALITY_STATE_UNRECOGNISED", "BLOCKING",
                                      f"quality state of {c.path.name} not recognised: {'; '.join(qs['unrecognised'])}",
                                      {"series_ids": sid, "capture": c.path.name, **qs}, isin))
    if len(ccys) > 1:
        out.issues.append(StagedIssue("CURRENCY_CONFLICT", "BLOCKING", f"rows of {c.path.name} carry several currencies",
                                      {"series_ids": sid, "currencies": sorted(str(x) for x in ccys)}, isin))
    if ident_bad:
        # the rows themselves were rejected; an isolated stray row (<= 1% of the capture) does not taint the rest of the series
        share = len(ident_bad) / max(len(c.rows), 1)
        out.issues.append(StagedIssue("IDENTITY", "WARNING" if share <= 0.01 else "BLOCKING",
                                      f"{len(ident_bad)} of {len(c.rows)} rows of {c.path.name} carry another ISIN than the capture's (rejected)",
                                      {"series_ids": sid, "examples": ident_bad[:5], "share": f"{share:.4f}"}, isin))
    if src == SRC_YAHOO:
        if quarantined or provider_identity_unresolved(c.quality):
            out.issues.append(StagedIssue("PROVIDER_INSTRUMENT_TYPE", "BLOCKING",
                                          "Yahoo labels this Cairo listing MUTUALFUND (as it does every .CA name captured); EGX lists it with "
                                          "symbol type C. Kept quarantined: no metadata exception has been approved",
                                          {"series_ids": sid, "capture": c.path.name}, isin))
        if det.get("status") == "INCONSISTENT":
            out.issues.append(StagedIssue("BASIS_INCONSISTENT", "BLOCKING", f"Yahoo close basis is inconsistent ({det.get('version')})",
                                          {"series_ids": sid, "determination": det.get("evidence", "")[:300]}, isin))
        meta_ccy = p.get("meta_currency")
        if meta_ccy and ccy and meta_ccy != ccy:
            out.issues.append(StagedIssue("CURRENCY_CONFLICT", "BLOCKING", f"Yahoo metadata currency {meta_ccy} differs from the mapped {ccy}",
                                          {"series_ids": sid, "yahoo": meta_ccy, "mapped": ccy}, isin))
    if src == SRC_HISTORY:
        for t in tests:
            if t["result"] == "NO_DROP":
                # the series contradicts the route's RAW determination (or the provider event is wrong): block until resolved
                out.issues.append(StagedIssue("BASIS_CONTRADICTED", "BLOCKING",
                                              f"provider-reported event on {t['ex_date']} (ratio {t['event_ratio']}) shows no matching drop in this close",
                                              {"series_ids": sid, **t}, isin, date.fromisoformat(t["ex_date"])))
    return out


def _yahoo_meta_currency(root: Path, c: Capture) -> str | None:
    sha = c.provenance.get("raw_sha256")
    p = raw_path(root, sha) if sha else None
    if not p or not p.exists():
        return None
    try:
        res = (json.loads(p.read_bytes()).get("chart") or {}).get("result") or []
        return (res[0].get("meta") or {}).get("currency") if res else None
    except (ValueError, AttributeError):
        return None


def label_finding(label: date, write_date: date | None, quote_close: Decimal, prev_close: Decimal | None, trades: Decimal | None,
                  history: dict[date, StagedBar], cal: EgxCalendar) -> dict[str, Any]:
    """Which session does a quote labelled ``label`` describe? Evidence only (the quote keeps its label). The quote is taken to
    describe the next session only when ALL hold: the history has a bar at the label and its close equals the quote's
    prevClose; the quote traded; its write date is exactly the next calendar session after the label (no session skipped,
    none missing); and, if the history already has that next session, its close equals the quote's close."""
    at_label = history.get(label)
    if at_label is None:
        return {"finding": "NO_HISTORY_AT_LABEL"}
    h = _dec(at_label.close)
    if h == quote_close:
        return {"finding": "QUOTE_EQUALS_HISTORY_AT_LABEL", "history_close_at_label": at_label.close}
    if prev_close is None or prev_close != h or not trades or write_date is None or write_date <= label:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close}
    nxt = cal.next_session(label)
    if write_date != nxt:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close, "why": f"write date {write_date} is not the next session {nxt}"}
    later = history.get(nxt)
    if later is not None and _dec(later.close) != quote_close:
        return {"finding": "UNEXPLAINED", "history_close_at_label": at_label.close,
                "why": f"history close {later.close} on {nxt} differs from the quote close {quote_close}"}
    prov = cal.provisional_reasons(label, nxt)
    return {"finding": "QUOTE_IS_SESSION_AFTER_LABEL", "status": "PROVISIONAL" if prov else "SUPPORTED",
            "history_close_at_label": at_label.close, "candidate_session": nxt.isoformat(),
            "history_at_candidate": "MATCHES" if later is not None else "NOT_YET_PUBLISHED", "provisional_because": prov}


def repeated_page_note(sha: str, earlier: str) -> str:
    """The note a quote series carries when its raw page is byte-identical to one an earlier capture already held."""
    return f"REPEATED_RAW_PAGE: raw page {sha[:16]} is byte-identical to capture {earlier}: not new market data"


def _snapshot(c: Capture, root: Path, histories: dict[str, list[StagedBar]], rej: _Rejects,
              page_first_seen: dict[str, str] | None = None) -> tuple[_Out, list[dict[str, Any]]]:
    """Single-bar quote series as labelled, plus per-instrument evidence about which session each quote describes.

    Each quote series is a derived observation of ONE capture: its identity binds the quote derivation version, the capture, the
    page's fetch time, the raw sha256, the full provenance, the source row, the calendar (label evidence depends on it), the
    capture's quality record and, when the page repeats earlier bytes, the first capture that held them. Nothing in a quote's
    stored content can change without changing its id. ``page_first_seen`` maps a raw page sha256 to the first EARLIER snapshot
    capture (folder order is time order) that carried it: a quote from such a page is kept as its own observation and noted."""
    out, evidence = _Out(), []
    cal = EgxCalendar.load()
    cal_sha = content_hash(cal.fingerprint())
    quality_sha = content_hash(c.quality) if c.quality is not None else None
    raw_ok: dict[str, tuple[bool, str]] = {}
    for r in c.rows:
        sha = r.get("raw_sha256") or ""
        if sha not in raw_ok:
            raw_ok[sha] = verify_raw(root, sha)
        ccy = _ccy(r.get("currShort"))
        label = (r.get("source_last_trade_date") or r.get("lastTradeDate") or "")[:10]
        try:
            d = date.fromisoformat(label)
        except ValueError:
            rej.add("quote:bad_lastTradeDate", r.get("isin", ""))
            continue
        close = _dec(r.get("closePrice"))
        if ccy is None or close is None:
            rej.add("quote:currency_or_close_missing", r.get("isin", ""))
            continue
        wt = r.get("source_write_time") or r.get("writeTime") or ""
        bar = StagedBar(d, str(close), r.get("volume") or None, r.get("openPrice") or None, r.get("high") or None, r.get("low") or None,
                        value_traded=r.get("value") or None, source_date_label=f"lastTradeDate={r.get('lastTradeDate')};writeTime={wt}",
                        flags=["OPEN_SEMANTICS_UNVERIFIED"])
        if ohlc_violation(bar):
            bar.flags.append("OHLC_RANGE")
        prov = {**_provenance(c, root, raw_ok[sha][1]), "raw_sha256": sha, "raw_file": f"raw/{sha[:2]}/{sha}.bin",
                "snapshot_day": c.provenance.get("day_key")}
        earlier = (page_first_seen or {}).get(sha) if sha else None
        if earlier == c.path.name:
            earlier = None
        s = StagedSeries(SRC_QUOTE, r.get("reuters") or r["isin"], r["isin"], ccy, "UNKNOWN", sha, r.get("fetched_at_utc"), [bar],
                         basis_evidence="current quote; basis not stated", price_field="closePrice", source_url=r.get("source_url"),
                         raw_verified=raw_ok[sha][0],
                         notes=["current market-watch snapshot, not a historical bar", "lastPrice is not used as a close"]
                         + ([repeated_page_note(sha, earlier)] if earlier else []),
                         provenance=prov,
                         derivation={"quote_derivation": QUOTE_DERIVATION_VERSION, "capture": c.path.name,
                                     "fetched_at_utc": r.get("fetched_at_utc"), "raw_sha256": sha,
                                     "provenance_sha256": content_hash(prov),
                                     "row_sha256": content_hash({"" if k is None else str(k): v for k, v in r.items()}),
                                     "calendar_sha256": cal_sha, "quality_sha256": quality_sha, "repeats_capture": earlier})
        out.series.append(s)
        # Which session does this quote describe? Evidence only; the bar keeps the source's own label.
        ev: dict[str, Any] = {"isin": r["isin"], "label": label, "writeTime": wt, "prevClose": r.get("prevClose"), "closePrice": r.get("closePrice"),
                              "trades": r.get("trades"), "volume": r.get("volume"), "currency": ccy}
        hb = {b.session: b for b in histories.get(r["isin"], [])}
        try:
            wdate: date | None = datetime.strptime(wt[:12], "%Y%m%d%H%M").date()     # writeTime has no stated timezone
        except ValueError:
            wdate = None
        ev.update(label_finding(d, wdate, close, _dec(r.get("prevClose")), _dec(r.get("trades")), hb, cal))
        at_label = hb.get(d)
        evidence.append(ev)
        out.issues.append(StagedIssue("SESSION_LABEL_UNVERIFIED", "BLOCKING",
                                      f"quote labelled {label} written {wt}: {ev['finding']}; the label is kept as the source gave it",
                                      {"series_ids": [s.series_id], **ev}, r["isin"], d))
        if ev["finding"] == "UNEXPLAINED":
            out.issues.append(StagedIssue("DATE_CONFLICT", "BLOCKING",
                                          f"quote close {close} labelled {label} differs from the history close {at_label.close if at_label else '-'} "
                                          f"and its prevClose {r.get('prevClose')} does not explain it", {"evidence": ev}, r["isin"], d))
    return out, evidence


def import_collection(store: Store, root: Path, *, pilot_dir: Path | None = None, basis_path: Path | None = None) -> dict[str, Any]:
    """Stage every capture of the collector's state directory ``root`` (its ``data`` folder). Idempotent; read-only on ``root``."""
    root = Path(root)
    basis = load_basis(basis_path)
    rej = _Rejects()
    caps = list(iter_captures(root))
    counts = {"inserted": 0, "existing": 0, "issues": 0}
    by_kind: dict[str, int] = {}
    histories: dict[str, list[StagedBar]] = {}
    empty: list[dict[str, Any]] = []
    staged: list[dict[str, Any]] = []

    def stage(o: _Out) -> None:
        for s in o.series:
            counts["inserted" if put_series(store, s) else "existing"] += 1
        for i in o.issues:
            counts["issues"] += put_issue(store, i)

    cal = EgxCalendar.load()
    cands = _event_candidates(caps, root)              # event-source/1 per ISIN, from EVERY Yahoo capture (fetch time, not folder order)
    selections = {isin: select_event_source(cs) for isin, cs in cands.items()}
    for c in caps:                                     # histories first: the snapshot analysis compares against them
        if c.kind == "snapshot":
            continue
        key = f"{c.source}:{c.kind}"
        by_kind[key] = by_kind.get(key, 0) + 1
        if not c.rows:
            empty.append({"capture": c.path.name, "source": c.source, "symbol": c.provenance.get("symbol"),
                          "http_status": c.provenance.get("http_status"), "state": (c.quality or {}).get("status")})
            continue
        if c.source == "yahoo":
            c.provenance["meta_currency"] = _yahoo_meta_currency(root, c)
        isin_c = cands.get(c.provenance.get("isin") or "", [])
        sel = selections.get(c.provenance.get("isin") or "")
        chosen = next((x["events"] for x in isin_c if sel and x["capture_id"] == sel["selected_capture_id"]), [])
        diagnostics = [(x["capture_id"], x["events"]) for x in isin_c if not x["acceptable"] and x["events"]]
        masks = [{"capture_id": x["capture_id"], "dates": sorted({str(e.get("date"))[:10] for e in x["events"] if not is_dividend(e)})}
                 for x in isin_c if x["events"]]
        o = _history(c, root, basis, rej, sel, chosen, sorted(diagnostics), masks, cal)
        for s in o.series:
            if s.source == SRC_HISTORY:
                prev = histories.get(s.isin or "")
                if prev is None or s.bars[-1].session >= prev[-1].session:
                    histories[s.isin or ""] = s.bars
            staged.append({"capture": c.path.name, "source": s.source, "symbol": s.source_symbol, "isin": s.isin, "currency": s.currency,
                           "rows": len(s.bars), "first": s.bars[0].session.isoformat(), "last": s.bars[-1].session.isoformat(),
                           "basis": s.price_basis, "basis_status": s.provenance.get("basis_status"), "raw_verified": s.raw_verified,
                           "parse_check": s.provenance.get("parse_check", {}).get("status"), "series_id": s.series_id,
                           "event_drop_tests": s.provenance.get("event_drop_tests", [])})
        stage(o)
    label_evidence: list[dict[str, Any]] = []
    page_first_seen: dict[str, str] = {}               # raw page sha256 -> first snapshot capture (folder order) that carried those bytes
    for c in caps:
        if c.kind != "snapshot":
            continue
        by_kind["egx:snapshot"] = by_kind.get("egx:snapshot", 0) + 1
        pages = sorted({r.get("raw_sha256") or "" for r in c.rows} - {""})
        repeated = {sha[:16]: page_first_seen[sha] for sha in pages if sha in page_first_seen}
        o, ev = _snapshot(c, root, histories, rej, page_first_seen)
        label_evidence.append({"capture": c.path.name, "fetched_at_utc": c.provenance.get("fetched_at_utc"), "rows": len(c.rows),
                               "repeated_raw_pages": repeated, "instruments": ev})
        for sha in pages:
            page_first_seen.setdefault(sha, c.path.name)
        stage(o)
    findings: dict[str, int] = {}
    for le in label_evidence:
        for e in le["instruments"]:
            findings[e["finding"]] = findings.get(e["finding"], 0) + 1
    return {"adapter": ADAPTER_VERSION, "collector_root": str(root), "captures": len(caps), "captures_by_kind": by_kind,
            "series_inserted": counts["inserted"], "series_already_present": counts["existing"], "issues_added": counts["issues"],
            "empty_captures": empty, "history_series": staged, "rejects": rej.as_dict(), "snapshot_label_findings": findings,
            "snapshot_label_evidence": label_evidence, "archive_overlap": archive_overlap(root, pilot_dir),
            "basis_version": next(iter(basis.values()), {}).get("version")}


__all__ = ["ADAPTER_VERSION", "QUOTE_DERIVATION_VERSION", "REPARSE_VERSION", "Capture", "archive_overlap", "basis_from_tests",
           "event_drop_tests", "select_event_source", "import_collection", "is_dividend", "iter_captures", "label_finding", "load_basis", "raw_path", "reconcile",
           "repeated_page_note", "reparse_raw", "verify_raw"]
