"""Documented CSV import route (``csv:owner``): securities, prices, corporate actions, market rules, ledger.

See ``docs/schemas/csv_import.md`` for the column contracts and ``templates/`` for headers.

Rules enforced here:

* Every file needs provenance (sidecar ``<file>.provenance.json`` or a ``# key: value`` header
  block); without it the import is refused (``ProvenanceError``) and nothing is written.
* Row-level problems (unknown/ambiguous security, non-ISO or ambiguous date, missing or non-EGP
  currency, unrecognised unit, malformed numbers, conflicting duplicates) go to the quarantine
  table; they never block the good rows and are never guessed at.
* ``available_at`` for price bars = the row's source-certified publication time if the provenance
  declares ``published_at_policy = column:<name>`` and the cell is present, valid and consistent
  (not before the session, not after retrieval); otherwise the conservative ``retrieved_at``.
* Re-importing an identical file is a no-op; changed values become a new bar *version*.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.identity import master
from egxlab.ingest.coverage import coverage_report
from egxlab.marketdata import Bar, put_bars, validate_bar

PARSER_VERSION = "csv_import/1"
CAIRO = ZoneInfo("Africa/Cairo")
KINDS = ("securities", "prices", "corporate_actions", "market_rules", "ledger")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_UNIT_OK = {"egp", "egp/share", "egp_per_share", "pound", "egp per share"}
_POLICY_RE = re.compile(r"^(unknown|column:[A-Za-z0-9_]+)$")
_SEC_COLS = ("security_ref", "ticker", "isin", "symbol", "security")


class ProvenanceError(ValueError):
    """Import refused: provenance missing or invalid."""


class CsvSchemaError(ValueError):
    """Import refused: file-level schema problem (missing required column, unknown kind)."""


class ImportRefused(ValueError):
    pass


class _RowError(Exception):
    pass


# ------------------------------------------------------------------------ provenance
@dataclass(frozen=True)
class Provenance:
    origin: C.Origin
    source_identity: str
    retrieved_at: datetime
    published_at_policy: str            # "unknown" | "column:<name>"
    retention_basis: str
    source_url: str | None = None
    notes: str = ""
    source_id: str = "csv:owner"
    date_format: str | None = None      # strptime format for non-ISO dates, declared by the owner
    default_currency: str | None = None
    dataset: str | None = None

    @property
    def published_column(self) -> str | None:
        return self.published_at_policy.split(":", 1)[1] if self.published_at_policy.startswith("column:") else None

    def canonical(self) -> dict[str, Any]:
        return {"origin": self.origin.value, "source_identity": self.source_identity, "retrieved_at": self.retrieved_at.isoformat(),
                "published_at_policy": self.published_at_policy, "retention_basis": self.retention_basis, "source_url": self.source_url,
                "notes": self.notes, "source_id": self.source_id, "date_format": self.date_format,
                "default_currency": self.default_currency, "dataset": self.dataset}


_REQUIRED_PROV = ("origin", "source_identity", "retrieved_at", "published_at_policy", "retention_basis")


def parse_provenance(raw: dict[str, Any]) -> Provenance:
    missing = [k for k in _REQUIRED_PROV if raw.get(k) in (None, "")]
    if missing:
        raise ProvenanceError(f"provenance missing required field(s): {', '.join(missing)}")
    try:
        origin = C.Origin(str(raw["origin"]).upper())
    except ValueError as e:
        raise ProvenanceError(f"invalid origin {raw['origin']!r}; expected one of {[o.value for o in C.Origin]}") from e
    try:
        retrieved = datetime.fromisoformat(str(raw["retrieved_at"]).replace("Z", "+00:00"))
    except ValueError as e:
        raise ProvenanceError(f"retrieved_at is not ISO-8601: {raw['retrieved_at']!r}") from e
    if retrieved.tzinfo is None:
        raise ProvenanceError("retrieved_at must be timezone-aware (e.g. 2026-01-05T09:30:00+02:00)")
    policy = str(raw["published_at_policy"]).strip()
    if not _POLICY_RE.match(policy):
        raise ProvenanceError("published_at_policy must be 'unknown' or 'column:<column_name>'")
    return Provenance(origin=origin, source_identity=str(raw["source_identity"]).strip(), retrieved_at=retrieved,
                      published_at_policy=policy, retention_basis=str(raw["retention_basis"]).strip(),
                      source_url=(str(raw["source_url"]).strip() or None) if raw.get("source_url") else None,
                      notes=str(raw.get("notes") or ""), source_id=str(raw.get("source_id") or "csv:owner"),
                      date_format=raw.get("date_format") or None, default_currency=(raw.get("default_currency") or None),
                      dataset=raw.get("dataset") or None)


def sidecar_path(path: Path) -> Path:
    return path.with_name(path.name + ".provenance.json")


def _split_header(text: str) -> tuple[dict[str, str], list[str], int]:
    """Leading ``# key: value`` lines -> dict; returns (header, remaining lines, n_header_lines)."""
    lines = text.splitlines()
    hdr: dict[str, str] = {}
    n = 0
    while n < len(lines) and (lines[n].startswith("#") or not lines[n].strip()):
        m = re.match(r"^#\s*([A-Za-z_]+)\s*:\s*(.*)$", lines[n])
        if m:
            hdr[m.group(1)] = m.group(2).strip()
        n += 1
    return hdr, lines[n:], n


def load_provenance(path: Path, header: dict[str, str]) -> Provenance:
    sc = sidecar_path(path)
    if sc.exists():
        try:
            raw = json.loads(sc.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ProvenanceError(f"{sc.name} is not valid JSON: {e}") from e
        if not isinstance(raw, dict):
            raise ProvenanceError(f"{sc.name} must contain a JSON object")
        return parse_provenance(raw)
    if header:
        return parse_provenance(header)
    raise ProvenanceError(f"no provenance for {path.name}: add {sc.name} or a '# key: value' header block")


# -------------------------------------------------------------------------- report
@dataclass
class ImportReport:
    kind: str
    path: str
    observation_id: str
    origin: str
    rows_read: int = 0
    counts: dict[str, int] = field(default_factory=lambda: {"inserted": 0, "unchanged": 0, "revised": 0, "quarantined": 0})
    quarantine_ids: list[str] = field(default_factory=list)
    coverage: dict[str, dict[str, Any]] = field(default_factory=dict)   # prices only
    notes: list[str] = field(default_factory=list)

    def bump(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "path": self.path, "observation_id": self.observation_id, "origin": self.origin,
                "rows_read": self.rows_read, "counts": dict(self.counts), "quarantine_ids": list(self.quarantine_ids),
                "coverage": self.coverage, "notes": list(self.notes)}


# --------------------------------------------------------------------- parse helpers
def _dec(s: str | None, name: str, *, required: bool = False) -> Decimal | None:
    s = (s or "").strip()
    if not s:
        if required:
            raise _RowError(f"missing {name}")
        return None
    if "," in s:
        raise _RowError(f"ambiguous number in {name}: '{s}' (thousands separator or decimal comma); use plain decimals")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise _RowError(f"malformed number in {name}: '{s}'") from None
    if not d.is_finite():
        raise _RowError(f"non-finite number in {name}")
    return d


def _date(s: str | None, name: str, fmt: str | None, *, required: bool = True) -> date | None:
    s = (s or "").strip()
    if not s:
        if required:
            raise _RowError(f"missing {name}")
        return None
    try:
        if fmt:
            return datetime.strptime(s, fmt).date()
        if _ISO_DATE.match(s):
            return date.fromisoformat(s)
    except ValueError:
        raise _RowError(f"invalid {name}: '{s}'") from None
    raise _RowError(f"ambiguous {name} '{s}': use ISO YYYY-MM-DD or declare date_format in provenance")


def _aware(s: str | None, name: str) -> datetime | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise _RowError(f"invalid {name}: '{s}'") from None
    if d.tzinfo is None:
        raise _RowError(f"ambiguous {name} '{s}': timezone offset required")
    return d


def _currency(row: dict[str, str], prov: Provenance) -> str:
    cur = (row.get("currency") or "").strip().upper() or (prov.default_currency or "").strip().upper()
    if not cur:
        raise _RowError("ambiguous currency: no currency column value and no default_currency in provenance")
    if cur != "EGP":
        raise _RowError(f"unsupported currency '{cur}' (only EGP; no FX conversion is performed)")
    return cur


def _check_unit(row: dict[str, str]) -> None:
    u = (row.get("unit") or "").strip().lower()
    if u and u not in _UNIT_OK:
        raise _RowError(f"ambiguous unit '{u}': only EGP per share (not piasters / thousands) is accepted")


def _sec_ref(row: dict[str, str]) -> str:
    for c in _SEC_COLS:
        if (row.get(c) or "").strip():
            return row[c].strip()
    raise _RowError("missing security reference")


# ------------------------------------------------------------------------- importer
class _Ctx:
    def __init__(self, store: Store, prov: Provenance, rep: ImportReport, obs: C.SourceObservation, path: Path, hdr_lines: int):
        self.store, self.prov, self.rep, self.obs, self.path, self.hdr_lines = store, prov, rep, obs, path, hdr_lines

    def quarantine(self, kind: str, reason: str, row_no: int, row: dict[str, str]) -> None:
        qid = self.store.quarantine(kind, reason, {"file": self.path.name, "row": row_no, "data": row}, self.obs.observation_id)
        self.rep.quarantine_ids.append(qid)
        self.rep.bump("quarantined")


def import_csv(store: Store, path: str | Path, kind: str | None = None, *,
               ledger_sink: Callable[[C.LedgerEvent], bool] | None = None) -> ImportReport:
    """Import one CSV file. ``kind`` defaults to the provenance ``dataset`` field.

    ``ledger_sink(event) -> bool`` writes a validated owner ledger event (True = newly written, False = the identical event is
    already recorded; it raises ``ValueError`` to refuse the row, which is quarantined, e.g. an event id reused with other content);
    it is required for ``kind='ledger'`` because the hash-chained ledger writer lives outside this module.
    """
    path = Path(path)
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    header, body, n_hdr = _split_header(text)
    prov = load_provenance(path, header)
    kind = kind or prov.dataset
    if kind not in KINDS:
        raise CsvSchemaError(f"unknown import kind {kind!r}; expected one of {KINDS}")
    if kind == "ledger" and prov.origin == C.Origin.REAL:
        raise ProvenanceError("ledger entries are owner-entered: origin must be MANUAL (or FIXTURE/DEMO), not REAL")
    if kind == "ledger" and ledger_sink is None:
        raise ImportRefused("ledger import needs a ledger_sink (the canonical ledger writer); refusing to drop rows silently")

    reader = csv.DictReader(io.StringIO("\n".join(body)))
    cols = [(c or "").strip().lower() for c in (reader.fieldnames or [])]
    reader.fieldnames = cols
    if prov.published_column and kind == "prices" and prov.published_column not in cols:
        raise ProvenanceError(f"published_at_policy names column '{prov.published_column}' which is not in the file")
    _require_columns(kind, cols)

    chash = hashlib.sha256(raw).hexdigest()
    oid = "obs_csv_" + content_hash({"file": chash, "prov": prov.canonical(), "kind": kind})[:24]
    obs = C.SourceObservation(
        observation_id=oid, origin=prov.origin, source_id=prov.source_id, source_url=prov.source_url,
        source_identity=prov.source_identity, published_at=None, fetched_at=prov.retrieved_at, content_hash=chash,
        parser_version=PARSER_VERSION, evidence_span=f"{path.name} ({kind})", retention_basis=prov.retention_basis,
        notes=(prov.notes or None))
    rep = ImportReport(kind=kind, path=str(path), observation_id=oid, origin=prov.origin.value)
    with store.tx():
        store.put_observation(obs)
    ctx = _Ctx(store, prov, rep, obs, path, n_hdr)
    rows = []
    for row in reader:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
        rows.append((reader.line_num + n_hdr, row))
    rep.rows_read = len(rows)
    {"securities": _imp_securities, "prices": _imp_prices, "corporate_actions": _imp_actions,
     "market_rules": _imp_rules, "ledger": lambda c, r: _imp_ledger(c, r, ledger_sink)}[kind](ctx, rows)
    return rep


_REQ: dict[str, tuple[tuple[str, ...], ...]] = {
    "securities": (("security_id",), ("valid_from",), ("ticker",)),
    "prices": (("date", "session"), ("open",), ("high",), ("low",), ("close",), ("volume",), _SEC_COLS),
    "corporate_actions": (("action_id",), ("action_type",), _SEC_COLS),
    "market_rules": (("rule_id",), ("rule_type",), ("scope",), ("value_json",), ("effective_from",)),
    "ledger": (("event_id",), ("account_id",), ("event_type",), ("event_date",)),
}


def _require_columns(kind: str, cols: list[str]) -> None:
    for alts in _REQ[kind]:
        if not any(a in cols for a in alts):
            raise CsvSchemaError(f"{kind} CSV is missing required column (one of: {', '.join(alts)})")


# ----------------------------------------------------------------------- securities
def _imp_securities(ctx: _Ctx, rows: list[tuple[int, dict[str, str]]]) -> None:
    for n, r in rows:
        try:
            vf = _date(r.get("valid_from"), "valid_from", ctx.prov.date_format)
            vt = _date(r.get("valid_to"), "valid_to", ctx.prov.date_format, required=False)
            if not r.get("security_id"):
                raise _RowError("missing security_id")
            v = C.SecurityVersion(
                security_id=r["security_id"], valid_from=vf, valid_to=vt, ticker=r.get("ticker", "").upper(),
                isin=r.get("isin") or None, name_en=r.get("name_en") or None, name_ar=r.get("name_ar") or None,
                issuer_id=r.get("issuer_id") or None, sector=r.get("sector") or None,
                currency=(r.get("currency") or ctx.prov.default_currency or "EGP").upper(),
                status=C.ListingStatus((r.get("status") or "LISTED").upper()), origin=ctx.prov.origin,
                observation_id=ctx.obs.observation_id)
            if not v.ticker:
                raise _RowError("missing ticker")
            extra = tuple(a.strip() for a in (r.get("aliases") or "").split(";") if a.strip())
            ctx.rep.bump("inserted" if master.add_version(ctx.store, v, extra) else "unchanged")
        except (_RowError, ValidationError, ValueError, master.IdentityError) as e:
            ctx.quarantine("security_version", _msg(e), n, r)


def _short(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())


# --------------------------------------------------------------------------- prices
def _imp_prices(ctx: _Ctx, rows: list[tuple[int, dict[str, str]]]) -> None:
    prov = ctx.prov
    pcol = prov.published_column
    cand: dict[tuple[str, date], list[tuple[int, dict[str, str], Bar, datetime]]] = {}
    for n, r in rows:
        try:
            session = _date(r.get("date") or r.get("session"), "date", prov.date_format)
            assert session is not None
            if session > prov.retrieved_at.astimezone(CAIRO).date():
                raise _RowError(f"session {session} is after retrieval time")
            cur = _currency(r, prov)
            _check_unit(r)
            ref = _sec_ref(r)
            bar_vals = {k: _dec(r.get(k), k) for k in ("open", "high", "low", "close", "volume", "value_traded")}
            trades_s = r.get("trades", "")
            trades = int(trades_s) if trades_s else None
            avail = prov.retrieved_at
            if pcol and r.get(pcol):
                pub = _aware(r[pcol], pcol)
                assert pub is not None
                if pub.astimezone(CAIRO).date() < session:
                    raise _RowError(f"published_at {pub.isoformat()} is before session {session}")
                if pub > prov.retrieved_at:
                    raise _RowError(f"published_at {pub.isoformat()} is after retrieved_at")
                avail = pub
            res, qid = master.resolve_or_quarantine(ctx.store, ref, session, record_kind="price_bar",
                                                    payload={"file": ctx.path.name, "row": n, "data": r}, observation_id=ctx.obs.observation_id)
            if qid:
                ctx.rep.quarantine_ids.append(qid)
                ctx.rep.bump("quarantined")
                continue
            bar = Bar(res.security_id, session, **bar_vals, trades=trades, currency=cur)  # type: ignore[arg-type]
            problems = validate_bar(bar)
            if problems:
                raise _RowError("; ".join(problems))
            cand.setdefault((res.security_id, session), []).append((n, r, bar, avail))  # type: ignore[arg-type]
        except (_RowError, ValueError) as e:
            ctx.quarantine("price_bar", str(e), n, r)

    by_avail: dict[datetime, list[Bar]] = {}
    for (_sid, _ses), items in cand.items():
        distinct = {(b.open, b.high, b.low, b.close, b.volume, b.value_traded) for _, _, b, _ in items}
        if len(distinct) > 1:
            for n, r, _, _ in items:
                ctx.quarantine("price_bar", "conflicting duplicate rows for the same security and session", n, r)
            continue
        if len(items) > 1:
            ctx.rep.bump("duplicate_rows_collapsed", len(items) - 1)
        # identical duplicates: keep one, with the latest (most conservative) availability time
        by_avail.setdefault(max(i[3] for i in items), []).append(items[0][2])
    for avail, bars in sorted(by_avail.items()):
        c = put_bars(ctx.store, bars, ctx.obs, available_at=avail)
        for k in ("inserted", "unchanged", "revised"):
            ctx.rep.bump(k, c[k])
        ctx.rep.bump("quarantined", c["quarantined"])
    all_bars = [b for bs in by_avail.values() for b in bs]
    if all_bars:
        sids = sorted({b.security_id for b in all_bars})
        lo, hi = min(b.session for b in all_bars), max(b.session for b in all_bars)
        for cov in coverage_report(ctx.store, lo, hi, security_ids=sids, origins=[ctx.prov.origin]):
            ctx.rep.coverage[cov.security_id] = cov.as_dict()
        ctx.rep.notes.append("coverage is measured against the observed market calendar of this origin, from the security's first to last session in this file")


# --------------------------------------------------------------- corporate actions
def _imp_actions(ctx: _Ctx, rows: list[tuple[int, dict[str, str]]]) -> None:
    fmt = ctx.prov.date_format
    for n, r in rows:
        try:
            ex, rec, pay = (_date(r.get(k), k, fmt, required=False) for k in ("ex_date", "record_date", "payment_date"))
            ann = _aware(r.get("announced_at"), "announced_at")
            ref_date = ex or rec or pay or (ann.astimezone(CAIRO).date() if ann else None)
            if ref_date is None:
                raise _RowError("no date to resolve the security identity (ex_date/record_date/payment_date/announced_at)")
            if not r.get("action_id"):
                raise _RowError("missing action_id")
            res, qid = master.resolve_or_quarantine(ctx.store, _sec_ref(r), ref_date, record_kind="corporate_action",
                                                    payload={"file": ctx.path.name, "row": n, "data": r}, observation_id=ctx.obs.observation_id)
            if qid:
                ctx.rep.quarantine_ids.append(qid)
                ctx.rep.bump("quarantined")
                continue
            ca = C.CorporateAction(
                action_id=r["action_id"], security_id=res.security_id, action_type=C.CorporateActionType(r["action_type"].upper()),  # type: ignore[arg-type]
                origin=ctx.prov.origin, announced_at=ann, ex_date=ex, record_date=rec, payment_date=pay,
                ratio_new=_dec(r.get("ratio_new"), "ratio_new"), ratio_old=_dec(r.get("ratio_old"), "ratio_old"),
                cash_per_share=_dec(r.get("cash_per_share"), "cash_per_share"), currency=_currency(r, ctx.prov),
                subscription_price=_dec(r.get("subscription_price"), "subscription_price"), observation_id=ctx.obs.observation_id)
            ctx.rep.bump("inserted" if ctx.store.put(ca) else "unchanged")
        except IdempotencyConflict:
            ctx.quarantine("corporate_action", "action_id already stored with different content; submit a correction under a new id", n, r)
        except (_RowError, ValueError) as e:   # pydantic ValidationError is a ValueError
            ctx.quarantine("corporate_action", _msg(e), n, r)


def _msg(e: Exception) -> str:
    return _short(e) if isinstance(e, ValidationError) else str(e)


# -------------------------------------------------------------------- market rules
def _rule_verification(r: dict[str, str]) -> C.Verification:
    """VERIFIED only when the row carries primary evidence: ``primary_source`` written by the rules evidence
    tooling ("<url> sha256:<64 hex> retrieved <iso> evidence:<id>"). A bare document name is not evidence."""
    v = (r.get("verification") or "UNVERIFIED").strip().upper()
    if v not in ("VERIFIED", "UNVERIFIED"):
        raise _RowError("verification must be VERIFIED or UNVERIFIED")
    src = (r.get("primary_source") or "").strip()
    if v == "VERIFIED" and not src:
        raise _RowError("VERIFIED rule needs a primary_source (document id/URL of the FRA/EGX/MCDR notice or broker tariff)")
    if v == "VERIFIED" and not C.PRIMARY_EVIDENCE_RE.search(src):
        raise _RowError("VERIFIED rule needs primary evidence: primary_source must carry 'sha256:<64 hex>' of the archived "
                        "primary page (as written by 'egxlab rules confirm')")
    return C.Verification(v)



def _imp_rules(ctx: _Ctx, rows: list[tuple[int, dict[str, str]]]) -> None:
    fmt = ctx.prov.date_format
    for n, r in rows:
        try:
            value = json.loads(r["value_json"])
            if not isinstance(value, dict):
                raise _RowError("value_json must be a JSON object")
            rule = C.MarketRuleVersion(
                rule_id=r["rule_id"], rule_type=C.RuleType(r["rule_type"].upper()), scope=r["scope"], value=value,
                effective_from=_date(r.get("effective_from"), "effective_from", fmt),  # type: ignore[arg-type]
                effective_to=_date(r.get("effective_to"), "effective_to", fmt, required=False),
                adopted_at=_date(r.get("adopted_at"), "adopted_at", fmt, required=False),
                published_at=_date(r.get("published_at"), "published_at", fmt, required=False),
                origin=ctx.prov.origin, observation_id=ctx.obs.observation_id, notes=r.get("notes") or None,
                verification=_rule_verification(r), primary_source=(r.get("primary_source") or "").strip() or None)
            ctx.rep.bump("inserted" if ctx.store.put(rule) else "unchanged")
        except IdempotencyConflict:
            ctx.quarantine("market_rule", "rule_id already stored with different content; publish a new rule version id", n, r)
        except (_RowError, ValueError, KeyError) as e:
            ctx.quarantine("market_rule", _msg(e), n, r)


# ------------------------------------------------------------------------- ledger
def _imp_ledger(ctx: _Ctx, rows: list[tuple[int, dict[str, str]]], sink: Callable[[C.LedgerEvent], bool] | None) -> None:
    assert sink is not None
    fmt = ctx.prov.date_format
    for n, r in rows:
        try:
            ed = _date(r.get("event_date"), "event_date", fmt)
            assert ed is not None
            sec = None
            if (r.get("security_ref") or r.get("ticker") or r.get("isin")):
                res, qid = master.resolve_or_quarantine(ctx.store, _sec_ref(r), ed, record_kind="ledger_event",
                                                        payload={"file": ctx.path.name, "row": n, "data": r}, observation_id=ctx.obs.observation_id)
                if qid:
                    ctx.rep.quarantine_ids.append(qid)
                    ctx.rep.bump("quarantined")
                    continue
                sec = res.security_id
            ev = C.LedgerEvent(
                event_id=r["event_id"], lane=C.Lane((r.get("lane") or "ACTUAL").upper()), account_id=r["account_id"],
                event_type=C.LedgerEventType(r["event_type"].upper()), event_date=ed, recorded_at=utcnow(), security_id=sec,
                quantity=_dec(r.get("quantity"), "quantity"), price=_dec(r.get("price"), "price"), amount=_dec(r.get("amount"), "amount"),
                fees=_dec(r.get("fees"), "fees") or Decimal("0"), currency=_currency(r, ctx.prov),
                settlement_date=_date(r.get("settlement_date"), "settlement_date", fmt, required=False),
                reference_id=r.get("reference_id") or None, note=r.get("note") or None, origin=ctx.prov.origin)
            _check_unit(r)
            # the sink decides duplicates: an identical event already recorded is "unchanged"; the same id with different
            # content raises and the row is quarantined (it is never skipped silently)
            ctx.rep.bump("inserted" if sink(ev) else "unchanged")
        except (_RowError, ValueError, IdempotencyConflict) as e:
            ctx.quarantine("ledger_event", _msg(e), n, r)


__all__ = ["import_csv", "ImportReport", "Provenance", "ProvenanceError", "CsvSchemaError", "ImportRefused", "load_provenance",
           "parse_provenance", "sidecar_path", "coverage_report", "KINDS"]
