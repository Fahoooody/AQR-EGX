"""Isolated loader trial for the frozen price-integration candidate (``egx_price_integration_candidate_v4_20261016``).

Contract: the candidate's ``CLAUDE_LOADER_CONTRACT.md``. What this adapter does, and nothing more:

* refuses the whole candidate unless ``HASH_MANIFEST.json`` has the pinned sha256, and reads every other file only after
  its bytes match the manifest's size and sha256 (nothing outside the manifest is read);
* refuses the whole batch (nothing is written) if any requested history fails: pinned (symbol, ISIN) in the index, the
  validation record and every row; ``bars_csv_sha256``; saved-original origin, raw bytes verified by the service, not
  point-in-time labelled; versions, source, capture and raw hash agreeing in every row; open/high/low/adjusted close
  empty; price basis ``UNKNOWN``; Sun-Thu session dates strictly increasing; plausible closes; integer volume or empty
  (empty stays NULL, ``0`` stays zero); the accepted-bar count and date range; the per-use eligibility agreeing between the
  index and the validation record, with OHLC replay and recommendations denied; close-only research allowed; and ONE
  return-mask set stated identically by the index, the validation record, the research permission and the row flags
  (a missing or an extra mask refuses); and, before any write, a conflict with what is already staged (an existing id
  with different content, or another candidate capture with a different close or volume on a shared session). The
  whole batch is ONE transaction (``Store.tx``; nested helper blocks are savepoints): a write error or an interruption
  between two histories leaves nothing of the batch, and an earlier committed batch is untouched;
* stages each history through the existing staging writer as a RESEARCH_ONLY series (idempotent; differing content for
  an existing id is refused): closes and volume as stated, OHLC and adjusted close NULL, price basis ``UNKNOWN``, the
  capture time as ``fetched_at``. Nothing is dated by its trading session as if it had been known then: these are
  historical downloads, not point-in-time evidence, and no ``price_bars`` row (the table with ``available_at``) is
  written. The raw payload was hashed by the service, not by this application, so ``raw_verified`` stays unset.

The package's own eligibility is not an admission. ``admission_report`` and ``staging.matrix`` decide every use as before;
``research_returns`` serves only the package's isolated close-only diagnostic (which the matrix does not admit), with every
required package mask and every matrix extreme-move mask withheld.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.staging.core import (EgxCalendar, StagedBar, StagedSeries, _bar_tuples, _content, bars_of, is_current,
                                 issue_applies, issues, put_series, series_rows)
from egxlab.staging.expansion import _inside, _is_review_home
from egxlab.staging.matrix import isin_event_dates, masked_sessions

ADAPTER_VERSION = "price-candidate-adapter/1"
SOURCE = "EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE"     # not "EGX_PUBLIC_BETA": never supersedes the collection adapter's series
PACKAGE_VERSION = "egx_price_integration_candidate_v4_20261016"
PINNED_MANIFEST_SHA256 = "dc143aa5db273abfa92b0f0a35b934403475d59edfc7a81f94edf0b6a091bcf3"
VALIDATOR_VERSION = "egx-price-validator/1.0.0"
REPARSE_VERSION = "egxlab-reparse/2"
PROVIDER_SOURCE_ID = "EGX_PUBLIC_BETA"
INDEX = "validated_histories/LATEST_CANDIDATE_SERIES_INDEX.json"
# Exact identities for this trial, from the loader contract (section 1).
TRIAL_IDENTITIES = {"COMI": ("COMI.CA", "EGS60121C018"), "INFI": ("INFI.CA", "EGS01041C010")}
BAR_COLUMNS = ["symbol", "isin", "date", "open", "high", "low", "close", "adj_close", "volume", "currency", "price_basis",
               "mask_return_on_date", "row_flags", "source_id", "capture_id", "input_raw_sha256", "validator_version",
               "reparse_version"]
USES = ("descriptive_charts", "close_only_research", "ohlc_replay", "recommendations")
ALWAYS_DENIED = frozenset({"ohlc_replay", "recommendations"})
RESEARCH_USE = "close_only_research"
MAX_CLOSE = Decimal(1_000_000)
LABEL = "RESEARCH_ONLY historical download (not point-in-time; price basis UNKNOWN; close and volume only)"


class CandidateRefused(RuntimeError):
    def __init__(self, code: str, detail: str, key: str | None = None):
        super().__init__(f"{code}{f' [{key}]' if key else ''}: {detail}")
        self.code, self.detail, self.key = code, detail, key


class UseDenied(PermissionError):
    pass


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class Candidate:
    """The frozen candidate, read-only. Only files listed in the pinned manifest, with matching bytes, are ever read."""

    def __init__(self, root: Path, *, expected_manifest_sha256: str = PINNED_MANIFEST_SHA256):
        self.root = Path(root).resolve()
        mp = self.root / "HASH_MANIFEST.json"
        if not mp.is_file():
            raise CandidateRefused("MANIFEST_MISSING", f"no HASH_MANIFEST.json under {self.root}")
        b = mp.read_bytes()
        self.manifest_sha256 = _sha(b)
        if self.manifest_sha256 != expected_manifest_sha256:
            raise CandidateRefused("MANIFEST_DIGEST_MISMATCH", f"manifest sha256 {self.manifest_sha256} is not the pinned "
                                                               f"{expected_manifest_sha256}")
        m = json.loads(b.decode("utf-8"))
        for k, want in (("package_version", PACKAGE_VERSION), ("validator_version", VALIDATOR_VERSION),
                        ("reparse_version", REPARSE_VERSION), ("live_requests_sent", 0), ("external_sqlite_files_opened", 0)):
            if m.get(k) != want:
                raise CandidateRefused("MANIFEST_FIELD", f"manifest {k} is {m.get(k)!r}, expected {want!r}")
        self.manifest = m
        self.files: dict[str, dict[str, Any]] = m.get("package_files") or {}
        self.read_sha256: dict[str, str] = {}

    def read(self, rel: str, key: str | None = None) -> bytes:
        e = self.files.get(rel)
        if not isinstance(e, dict):
            raise CandidateRefused("NOT_IN_MANIFEST", f"{rel} is not listed in the manifest", key)
        p = self.root / rel
        if not _inside(p, self.root):
            raise CandidateRefused("OUTSIDE_CANDIDATE", f"{rel} resolves outside the candidate", key)
        if not p.is_file():
            raise CandidateRefused("FILE_MISSING", f"{rel} does not exist", key)
        b = p.read_bytes()
        if len(b) != e.get("size_bytes") or _sha(b) != e.get("sha256"):
            raise CandidateRefused("FILE_HASH_MISMATCH", f"{rel} does not match its manifest size and sha256", key)
        self.read_sha256[rel] = e["sha256"]
        return b

    def json(self, rel: str, key: str | None = None) -> Any:
        return json.loads(self.read(rel, key).decode("utf-8"))


def require_use(eligibility: dict[str, Any], use: str) -> dict[str, Any]:
    """The package's decision for ``use``, or ``UseDenied``. OHLC replay and recommendations are refused whatever a file
    says; an unknown use (portfolio valuation, orders, production backtests, ...) is refused: fail closed."""
    if use in ALWAYS_DENIED:
        raise UseDenied(f"{use} is denied for every candidate history")
    e = eligibility.get(use)
    if not isinstance(e, dict):
        raise UseDenied(f"{use} is not a use the candidate decides; refused")
    if e.get("allowed") is not True:
        raise UseDenied(f"{use} is denied by the candidate ({e.get('decision')})")
    return e


@dataclass
class Verified:
    key: str
    symbol: str
    isin: str
    currency: str
    validation: dict[str, Any]
    index_entry: dict[str, Any]
    bars: list[StagedBar]
    masks: list[str]
    files: dict[str, str] = field(default_factory=dict)


def _masks(x: Any) -> list[str] | None:
    if not isinstance(x, list) or not all(isinstance(d, str) for d in x) or len(set(x)) != len(x):
        return None
    return sorted(x)


def _rows(raw: bytes, key: str, symbol: str, isin: str, v: dict[str, Any]) -> tuple[list[StagedBar], list[str]]:
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
    if reader.fieldnames != BAR_COLUMNS:
        raise CandidateRefused("SCHEMA_MISMATCH", f"columns {reader.fieldnames} differ from the contract", key)
    want = {"symbol": symbol, "isin": isin, "currency": v["currency"], "price_basis": "UNKNOWN", "source_id": v["source_id"],
            "capture_id": v["capture_id"], "input_raw_sha256": v["raw_sha256"], "validator_version": VALIDATOR_VERSION,
            "reparse_version": REPARSE_VERSION}
    bars: list[StagedBar] = []
    masked: list[str] = []
    prev: date | None = None
    for n, r in enumerate(reader, start=2):
        if None in r or any(x is None for x in r.values()):
            raise CandidateRefused("SCHEMA_MISMATCH", f"line {n} has more or fewer fields than the header", key)
        for k, w in want.items():
            if r[k] != w:
                raise CandidateRefused("ROW_MISMATCH", f"line {n}: {k} {r[k]!r}, expected {w!r}", key)
        for k in ("open", "high", "low", "adj_close"):
            if r[k] != "":
                raise CandidateRefused("OHLC_PRESENT", f"line {n}: {k} is {r[k]!r}; the source has none and none is made", key)
        try:
            d = date.fromisoformat(r["date"])
        except ValueError:
            raise CandidateRefused("DATE_INVALID", f"line {n}: date {r['date']!r}", key) from None
        if d.weekday() in (4, 5):
            raise CandidateRefused("NON_SESSION_DATE", f"line {n}: {d} is a Friday or Saturday", key)
        if prev is not None and d <= prev:
            raise CandidateRefused("DATES_NOT_INCREASING", f"line {n}: {d} after {prev}", key)
        prev = d
        try:
            c = Decimal(r["close"])
        except (InvalidOperation, ValueError):
            raise CandidateRefused("CLOSE_INVALID", f"line {n}: close {r['close']!r}", key) from None
        if not c.is_finite() or c <= 0 or c > MAX_CLOSE:
            raise CandidateRefused("CLOSE_INVALID", f"line {n}: close {r['close']!r} is not a plausible price", key)
        vol = r["volume"]
        if vol != "" and not re.fullmatch(r"[0-9]+", vol):
            raise CandidateRefused("VOLUME_INVALID", f"line {n}: volume {vol!r} is not a non-negative integer", key)
        if r["mask_return_on_date"] not in ("True", "False"):
            raise CandidateRefused("MASK_FLAG_INVALID", f"line {n}: mask_return_on_date {r['mask_return_on_date']!r}", key)
        flags = [x for x in r["row_flags"].split("|") if x]
        if r["mask_return_on_date"] == "True":
            masked.append(d.isoformat())
            flags.append("mask_return_on_date")
        bars.append(StagedBar(session=d, close=r["close"], volume=vol or None, flags=flags))
    return bars, masked


def verify_history(cand: Candidate, index: dict[str, Any], key: str, identity: tuple[str, str]) -> Verified:
    symbol, isin = identity
    e = index.get(key)
    if not isinstance(e, dict):
        raise CandidateRefused("INDEX_ENTRY_MISSING", "no index entry", key)
    if (e.get("canonical_symbol"), e.get("canonical_isin")) != (symbol, isin):
        raise CandidateRefused("IDENTITY_MISMATCH", f"index states {e.get('canonical_symbol')}/{e.get('canonical_isin')}, "
                                                    f"pinned {symbol}/{isin}", key)
    vrel = f"validated_histories/{key}_EGX_PUBLIC_BETA_latest_validation.json"
    brel = f"validated_histories/{key}_EGX_PUBLIC_BETA_latest_bars.csv"
    v = cand.json(vrel, key)
    ident = v.get("identity") or {}
    if ident.get("valid") is not True or (ident.get("canonical_symbol"), ident.get("canonical_isin")) != (symbol, isin):
        raise CandidateRefused("IDENTITY_MISMATCH", f"validation identity {ident.get('canonical_symbol')}/"
                                                    f"{ident.get('canonical_isin')} (valid={ident.get('valid')!r})", key)
    if v.get("raw_bytes_verified") is not True:
        raise CandidateRefused("RAW_NOT_VERIFIED", "the service did not verify the raw payload's bytes", key)
    if v.get("origin") != "saved_original":
        raise CandidateRefused("ORIGIN", f"origin {v.get('origin')!r} is not saved_original", key)
    if v.get("is_point_in_time_labeled") is not False:
        raise CandidateRefused("POINT_IN_TIME_LABEL", "a historical download must not be labelled point-in-time", key)
    checks = (("validator_version", v.get("validator_version"), VALIDATOR_VERSION),
              ("reparse_version", v.get("reparse_version"), REPARSE_VERSION),
              ("source_id", v.get("source_id"), PROVIDER_SOURCE_ID),
              ("price_basis", v.get("price_basis"), "UNKNOWN"), ("index price_basis", e.get("price_basis"), "UNKNOWN"),
              ("ohlc_status", v.get("ohlc_status"), "CLOSE_ONLY_NO_OHLC"),
              ("capture_id", v.get("capture_id"), e.get("latest_capture_id")),
              ("raw_sha256", v.get("raw_sha256"), e.get("input_raw_sha256")),
              ("captured_at_utc", v.get("captured_at_utc"), e.get("captured_at_utc")),
              ("currency", v.get("currency"), ident.get("currency_code")), ("currency", v.get("currency"), "EGP"),
              ("bars_csv_file", v.get("bars_csv_file"), Path(brel).name))
    for name, got, want in checks:
        if got != want or got in (None, ""):
            raise CandidateRefused("METADATA_MISMATCH", f"{name} {got!r}, expected {want!r}", key)
    raw = cand.read(brel, key)
    if _sha(raw) != v.get("bars_csv_sha256"):
        raise CandidateRefused("BARS_HASH_MISMATCH", "bars file differs from the validation record's bars_csv_sha256", key)
    # per-use eligibility: the index and the validation record must agree, and the denied uses must say so
    ve, ie = v.get("use_eligibility") or {}, e.get("use_eligibility") or {}
    for use in USES:
        a, b = ve.get(use), ie.get(use)
        if not isinstance(a, dict) or not isinstance(b, dict) or \
                any(a.get(k) != b.get(k) for k in ("decision", "allowed", "required_masks")):
            raise CandidateRefused("ELIGIBILITY_INCONSISTENT", f"{use} differs between the index and the validation record",
                                   key)
        if use in ALWAYS_DENIED and a.get("allowed") is not False:
            raise CandidateRefused("ELIGIBILITY_INCONSISTENT", f"{use} is not denied", key)
    try:
        require_use(ve, RESEARCH_USE)
    except UseDenied as exc:
        raise CandidateRefused("USE_DENIED", str(exc), key) from None
    # one complete mask set, stated identically everywhere
    stated = {"validation masked_return_dates": _masks(v.get("masked_return_dates")),
              "index masked_return_dates": _masks(e.get("masked_return_dates")),
              "research required_masks": _masks(ve[RESEARCH_USE].get("required_masks"))}
    bars, masked = _rows(raw, key, symbol, isin, v)
    stated["row mask_return_on_date"] = sorted(masked)
    ref = stated["validation masked_return_dates"]
    if ref is None or any(m != ref for m in stated.values()):
        detail = "; ".join(f"{k}: {m}" for k, m in stated.items())
        raise CandidateRefused("MASK_SET_MISMATCH", f"return masks are not one identical set ({detail})", key)
    n = len(bars)
    for name, want in (("validation accepted_bar_count", v.get("accepted_bar_count")),
                       ("index accepted_bar_count", e.get("accepted_bar_count"))):
        if n != want:
            raise CandidateRefused("COUNT_MISMATCH", f"{n} rows, {name} {want!r}", key)
    if not bars or (bars[0].session.isoformat(), bars[-1].session.isoformat()) != (v.get("first_date"), v.get("last_date")) \
            or (v.get("first_date"), v.get("last_date")) != (e.get("first_date"), e.get("last_date")):
        raise CandidateRefused("RANGE_MISMATCH", "first/last dates differ between the rows, validation and index", key)
    return Verified(key, symbol, isin, str(v["currency"]), v, e, bars, ref,
                    {r: cand.read_sha256[r] for r in (vrel, brel)})


def build_series(cand: Candidate, x: Verified) -> StagedSeries:
    v = x.validation
    keep = ("capture_id", "captured_at_utc", "cairo_capture_date", "captured_after_cairo_close", "source_id", "source_url",
            "provider_owner", "origin", "is_point_in_time_labeled", "raw_bytes_verified", "suitability_tier",
            "admission_status", "empirical_event_drop_status", "ohlc_status", "rejected_row_count", "total_raw_points",
            "same_day_reparsed_dates", "missing_periods", "jumps", "drop_tests", "series_flags", "use_eligibility",
            "identity", "bars_sha256", "series_sha256")
    return StagedSeries(
        source=SOURCE, source_symbol=x.symbol, isin=x.isin, currency=x.currency, price_basis="UNKNOWN",
        raw_sha256=str(v["raw_sha256"]), fetched_at=str(v["captured_at_utc"]), bars=x.bars,
        basis_evidence=f"UNKNOWN (package: {v.get('empirical_event_drop_status')}, empirical only; not certified)",
        price_field="close (EGX BFF price-volume points via the price-integration candidate; adjustment basis unknown)",
        licence=None, source_url=v.get("source_url"),
        notes=[LABEL, "Open, high, low and adjusted close are NULL as the source states; none is reconstructed.",
               "Known at the capture time (fetched_at), not at each session date.",
               f"Returns on {len(x.masks)} required mask dates must be withheld: {', '.join(x.masks)}."],
        provider_actions=[], raw_verified=None,
        provenance={"package_version": PACKAGE_VERSION, "manifest_sha256": cand.manifest_sha256,
                    "service_git_base_checkpoint": cand.manifest.get("service_git_base_checkpoint"),
                    "files_sha256": {INDEX: cand.read_sha256[INDEX], **x.files},
                    "history_kind": "HISTORICAL_DOWNLOAD", "point_in_time": False,
                    "knowledge_time": "captured_at_utc; no session-dated availability is claimed",
                    "raw_rehashed_by_application": False, **{k: v.get(k) for k in keep}},
        derivation={"adapter": ADAPTER_VERSION, "package_version": PACKAGE_VERSION, "manifest_sha256": cand.manifest_sha256,
                    "capture": v["capture_id"], "bars_csv_sha256": v["bars_csv_sha256"],
                    "validator_version": VALIDATOR_VERSION, "reparse_version": REPARSE_VERSION,
                    "required_return_masks": x.masks, "fields_staged": ["close", "volume"]},
        occurrence={"candidate_root": cand.root.as_posix()})


def observation_record(x: Verified) -> C.SourceObservation:
    v = x.validation
    oid = "obs_" + content_hash([SOURCE, v["source_url"], v["raw_sha256"], v["captured_at_utc"], v["capture_id"]])[:20]
    return C.SourceObservation(
        observation_id=oid, origin=C.Origin.REAL, source_id=f"{PROVIDER_SOURCE_ID}:{PACKAGE_VERSION}",
        source_url=v["source_url"], source_identity=f"{v.get('provider_owner')} capture {v['capture_id']} (via {PACKAGE_VERSION})",
        fetched_at=datetime.fromisoformat(str(v["captured_at_utc"]).replace("Z", "+00:00")), content_hash=v["raw_sha256"],
        parser_version=REPARSE_VERSION, evidence_span=f"{x.symbol} price-volume points",
        retention_basis="research-only loader trial; source permission UNDECIDED", verification=C.Verification.UNVERIFIED,
        notes="raw bytes hashed by the service, not re-hashed by this application")


def preflight(store: Store, key: str, s: StagedSeries, o: C.SourceObservation) -> None:
    """Refuse, before anything of the batch is written, what a write would refuse or what would leave two different
    values for one (ISIN, session): an existing series id or observation id with different content, or another staged
    candidate capture of the same ISIN whose close or volume differs on a shared session (contract section 3)."""
    row = store.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (s.series_id,)).fetchone()
    if row is not None and (_content(json.loads(row[0])) != _content({k: v for k, v in asdict(s).items() if k != "bars"})
                            or _bar_tuples(bars_of(store, s.series_id)) != _bar_tuples(s.bars)):
        raise CandidateRefused("STAGED_CONFLICT", f"{s.series_id} is already staged with different content", key)
    obs = store.conn.execute("SELECT payload FROM observations WHERE observation_id=?", (o.observation_id,)).fetchone()
    if obs is not None and json.loads(obs[0]) != o.model_dump(mode="json"):
        raise CandidateRefused("STAGED_CONFLICT", f"observation {o.observation_id} is already recorded differently", key)
    mine = {b.session.isoformat(): (b.close, b.volume) for b in s.bars}
    for other in store.conn.execute("SELECT series_id FROM staged_series WHERE source=? AND isin=? AND series_id<>?",
                                    (SOURCE, s.isin, s.series_id)):
        for b in bars_of(store, other[0]):
            m = mine.get(b["session"])
            if m is not None and m != (b["close"], b["volume"]):
                raise CandidateRefused("VINTAGE_CONFLICT", f"{b['session']}: close/volume {m} differ from staged series "
                                                           f"{other[0]} ({b['close']}, {b['volume']})", key)


def verified_successor(store: Store, s: StagedSeries) -> str | None:
    """The current derivative of ``s``'s raw capture when it is the application's raw-verified copy of ``s`` itself
    (``staging.candidate_integration``), else None."""
    row = store.conn.execute("SELECT series_id FROM staged_series_selection WHERE raw_key=? ORDER BY seq DESC LIMIT 1",
                             (s.raw_key,)).fetchone()
    if row is None or row[0] == s.series_id:
        return None
    p = store.conn.execute("SELECT payload FROM staged_series WHERE series_id=?", (row[0],)).fetchone()
    return row[0] if p and (json.loads(p[0]).get("derivation") or {}).get("verifies_series") == s.series_id else None


def import_candidates(store: Store, root: Path, keys: tuple[str, ...] = ("COMI", "INFI"), *,
                      expected_manifest_sha256: str = PINNED_MANIFEST_SHA256,
                      identities: dict[str, tuple[str, str]] = TRIAL_IDENTITIES) -> dict[str, Any]:
    """Verify every requested history, then stage all of them, or refuse the batch with nothing written."""
    ok, why = _is_review_home(store)
    if not ok:
        raise PermissionError(why)
    cand = Candidate(root, expected_manifest_sha256=expected_manifest_sha256)
    index = cand.json(INDEX)
    verified = []
    for k in keys:
        if k not in identities:
            raise CandidateRefused("IDENTITY_NOT_PINNED", "no pinned (symbol, ISIN) for this history", k)
        verified.append(verify_history(cand, index, k, identities[k]))
    built = [(x, build_series(cand, x), observation_record(x)) for x in verified]
    for x, s, o in built:
        preflight(store, x.key, s, o)
    series, observations_new = [], 0
    # One batch, one transaction: every history's series, bars, occurrence, current selection and observation become
    # visible together at the commit, or (any error, an interruption) none of them do. put_series' own tx() blocks are
    # savepoints inside it (Store.tx). An earlier committed batch is never touched.
    with store.tx():
        for x, s, o in built:
            # once the application has verified this exact history (a current derivative that names it), a repeat import
            # is a no-op: put_series would otherwise re-select the unverified series as current
            new = False if verified_successor(store, s) else put_series(store, s)
            observations_new += 1 if store.put_observation(o) else 0
            series.append({"key": x.key, "symbol": x.symbol, "isin": x.isin, "series_id": s.series_id, "new": new,
                           "rows": len(s.bars), "masks": x.masks, "capture_id": x.validation["capture_id"],
                           "captured_at_utc": x.validation["captured_at_utc"]})
    return {"adapter": ADAPTER_VERSION, "package_version": PACKAGE_VERSION, "manifest_sha256": cand.manifest_sha256,
            "staged_new": sum(s["new"] for s in series), "unchanged": sum(not s["new"] for s in series),
            "observations_new": observations_new, "series": series, "label": LABEL}


def eligibility_table(root: Path, *, expected_manifest_sha256: str = PINNED_MANIFEST_SHA256) -> dict[str, dict[str, str]]:
    """Every index history's decision per use, through ``require_use`` (hash-verified validation records)."""
    cand = Candidate(root, expected_manifest_sha256=expected_manifest_sha256)
    out: dict[str, dict[str, str]] = {}
    for key in sorted(cand.json(INDEX)):
        v = cand.json(f"validated_histories/{key}_EGX_PUBLIC_BETA_latest_validation.json", key)
        row = {}
        for use in USES + ("portfolio_valuation", "orders", "production_backtest"):
            try:
                require_use(v.get("use_eligibility") or {}, use)
                row[use] = "ALLOWED"
            except UseDenied:
                row[use] = "DENIED"
        out[key] = row
    return out


def _series(store: Store, series_id: str) -> dict[str, Any]:
    r = store.conn.execute("SELECT * FROM staged_series WHERE series_id=? AND source=?", (series_id, SOURCE)).fetchone()
    if r is None:
        raise UseDenied(f"{series_id} is not a candidate history")
    return dict(r)


def research_returns(store: Store, series_id: str, use: str) -> dict[str, Any]:
    """Close-to-close returns for the package's isolated close-only diagnostic only (not the application's research gate,
    ``staging.matrix``, which rates these series NOT_SUITABLE). Refused for any other use and while any BLOCKING issue
    applies to the series. Masks are the union of the package's required masks and the matrix's ONE policy
    (``isin_event_dates`` over every staged series of the ISIN, whatever its source, then ``masked_sessions``: the first
    session on or after each provider event date, and unexplained moves above its threshold). A masked return is
    withheld (``None``), never computed or adjusted; cash-dividend dates are information only, as in the matrix.
    ``gap_sessions`` counts the calendar's sessions strictly between anchor and end (a multi-session return is never
    presented as adjacent; the calendar's own verification status is stated)."""
    row = _series(store, series_id)
    if not is_current(store, row):
        raise UseDenied(f"{series_id} is a superseded derivative of its raw capture; use the current series")
    payload = json.loads(row["payload"])
    require_use((payload.get("provenance") or {}).get("use_eligibility") or {}, use)
    if use != RESEARCH_USE:
        raise UseDenied(f"returns are served only for {RESEARCH_USE}, not {use}")
    blocking = [i["kind"] for i in issues(store, row["isin"]) if i["severity"] == "BLOCKING" and issue_applies(i, series_id)]
    if blocking:
        raise UseDenied(f"open BLOCKING issues apply to {series_id}: {', '.join(sorted(blocking))}")
    package = set((payload.get("derivation") or {}).get("required_return_masks") or [])
    bars = bars_of(store, series_id)
    events, dividends = isin_event_dates(series_rows(store, row["isin"]))
    shared = masked_sessions(bars, events)
    ev, jumps = set(shared["event_ex_dates"]), set(shared["unexplained_jumps"])
    cal = EgxCalendar.load()
    out = []
    for a, b in zip(bars, bars[1:]):
        why = [w for w, hit in (("package_mask", b["session"] in package), ("provider_event_mask", b["session"] in ev),
                                ("app_jump_mask", b["session"] in jumps)) if hit]
        da, db = date.fromisoformat(a["session"]), date.fromisoformat(b["session"])
        gap = len(cal.sessions_between(da + timedelta(days=1), db - timedelta(days=1))) if db > da + timedelta(days=1) else 0
        out.append({"anchor": a["session"], "end": b["session"], "gap_sessions": gap, "masked": bool(why),
                    "mask_reasons": why, "return": None if why else str(Decimal(b["close"]) / Decimal(a["close"]) - 1)})
    first, last = (bars[0]["session"], bars[-1]["session"]) if bars else ("", "")
    return {"series_id": series_id, "use": use, "label": "ISOLATED_DIAGNOSTIC; " + LABEL,
            "app_research_gate": "staging.matrix decides research suitability separately; this output is not admitted",
            "known_at": row["fetched_at"], "masked": sum(r["masked"] for r in out),
            "mask_policy": "package required masks + staging.matrix event and jump masks over every series of the ISIN",
            "dividend_ex_dates_info": sorted(d for d in dividends if first <= d <= last),
            "calendar_verification": cal.verification, "returns": out}


def history_view(store: Store) -> list[dict[str, Any]]:
    """The staged candidate histories, labelled, with NULL/zero counts as stored."""
    out = []
    for r in store.conn.execute("SELECT * FROM staged_series WHERE source=? ORDER BY source_symbol", (SOURCE,)):
        p = json.loads(r["payload"])
        bars = bars_of(store, r["series_id"])
        nulls = {f: sum(1 for b in bars if b[f] is None) for f in ("open", "high", "low", "adj_close", "volume")}
        out.append({"symbol": r["source_symbol"], "isin": r["isin"], "series_id": r["series_id"], "label": LABEL,
                    "current": is_current(store, dict(r)),
                    "admission": r["admission"], "price_basis": r["price_basis"], "currency": r["currency"],
                    "rows": r["n_rows"], "first_session": r["first_session"], "last_session": r["last_session"],
                    "fields": json.loads(r["fields"]), "null_counts": nulls,
                    "zero_volume": sum(1 for b in bars if b["volume"] == "0"),
                    "capture_id": p["provenance"]["capture_id"], "known_at": r["fetched_at"],
                    "raw_sha256": r["raw_sha256"], "raw_verified_by_application": p.get("raw_verified"),
                    "required_return_masks": p["derivation"]["required_return_masks"],
                    "masked_rows": sum(1 for b in bars if "mask_return_on_date" in json.loads(b["flags"]))})
    return out


__all__ = ["Candidate", "CandidateRefused", "UseDenied", "require_use", "verify_history", "build_series",
           "import_candidates", "eligibility_table", "research_returns", "history_view", "ADAPTER_VERSION", "SOURCE",
           "PINNED_MANIFEST_SHA256", "TRIAL_IDENTITIES"]
