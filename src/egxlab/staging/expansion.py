"""Read-only bridge from the expanded research data package (``egx_data_expansion``) into a separate review home.

What it does, and nothing more:

* reads ``verification/derivation_index.json`` and, per symbol, only the selected immutable derivation
  (``authoritative_rows_path`` under ``data/captures/derivations/<selected id>/``). Convenience mirrors
  (``yahoo_<SYMBOL>``) are not evidence and are never read;
* verifies, before staging anything: the rows, metadata and events hashes against the index *and* the package's own
  derivation ledger; the metadata fields; the raw capture's bytes against its recorded hash; the raw capture's
  observation record; the stable identity (ISIN) and currency in the package's security master; and that the package
  granted the close-only descriptive use class. Any failure rejects that symbol with a reason; nothing is repaired;
* stages *closing prices only*, price basis ``UNKNOWN``, as research-only series through the existing staging writer
  (idempotent, append-only, conflicting content refused), with one ``SourceObservation`` per raw capture observation:
  the same bytes captured on different dates stay distinct observations, and importing the same observation again
  changes nothing. Provider open/high/low, adjusted close and volume are not staged; provider corporate actions are kept
  as stated, never applied;
* records the derivation identity (selected derivation, all three hashes, implementation fingerprint) so a changed file
  can never be read as the same series.

It writes only into the review home it is given, refuses a home that holds reports or ledger records, and never writes
to the package (its ledger is read from a temporary copy). The package's own permission (close-only descriptive) is not
an admission: the review home's existing gates (``staging.matrix``, ``admission_report``) decide each use separately.
Yahoo-derived histories from other packages share the same upstream and are not independent corroboration.
"""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import sqlite3
import tempfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.staging.core import StagedBar, StagedIssue, StagedSeries, put_issue, put_series

ADAPTER_VERSION = "expansion-adapter/1"
SOURCE = "YAHOO_CHART_VIA_EXPANSION"
SOURCE_ID = "yahoo.chart:egx_data_expansion"
UPSTREAM = "Yahoo Finance chart API (shared upstream with other Yahoo-derived copies; not independent corroboration)"
USE_CLASS = "close_only_descriptive"
REQUIRED_META = ("currency", "symbol", "raw_sha256", "derivation_id", "parser_version", "price_basis")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Rejection:
    symbol: str
    code: str
    detail: str


@dataclass
class Verified:
    symbol: str
    isin: str
    currency: str
    derivation_id: str
    rows_path: Path
    rows_sha256: str
    meta: dict[str, Any]
    meta_sha256: str
    events: list[dict[str, Any]]
    events_sha256: str
    raw_sha256: str
    observations: list[dict[str, Any]]
    impl_fingerprint: str
    master: dict[str, Any]
    notes: list[str] = field(default_factory=list)


class Package:
    """The package, opened read-only. Its ledger is copied to a temporary folder first, so nothing in it is touched."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        idx = self.root / "verification" / "derivation_index.json"
        if not idx.is_file():
            raise FileNotFoundError(f"no verification/derivation_index.json under {self.root}")
        self.index_path = idx
        self.index_sha256 = sha256_file(idx)
        self.index = json.loads(idx.read_text(encoding="utf-8"))
        self._tmp = Path(tempfile.mkdtemp(prefix="egx-expansion-ledger-"))
        ledger = self.root / "data" / "ledger.sqlite"
        self.ledger: sqlite3.Connection | None = None
        if ledger.is_file():
            for suffix in ("", "-wal", "-shm"):
                src = Path(str(ledger) + suffix)
                if src.exists():
                    shutil.copy2(src, self._tmp / ("ledger.sqlite" + suffix))
            self.ledger = sqlite3.connect(f"file:{(self._tmp / 'ledger.sqlite').as_posix()}?mode=ro", uri=True)
            self.ledger.row_factory = sqlite3.Row
        self.master = {r["primary_ticker"]: r for r in self._csv(self.root / "data" / "security_master" / "securities.csv")}
        rel = self.root / "data" / "security_master" / "relationships.json"
        self.relationships = json.loads(rel.read_text(encoding="utf-8")).get("relationships", []) if rel.is_file() else []
        acc = self.root / "verification" / "acceptance_by_use.json"
        self.acceptance = json.loads(acc.read_text(encoding="utf-8")) if acc.is_file() else {}

    @staticmethod
    def _csv(p: Path) -> list[dict[str, str]]:
        if not p.is_file():
            return []
        with open(p, encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    def close(self) -> None:
        if self.ledger is not None:
            self.ledger.close()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def __enter__(self) -> "Package":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ lookups
    def derivation_row(self, derivation_id: str) -> dict[str, Any] | None:
        if self.ledger is None:
            return None
        r = self.ledger.execute("SELECT * FROM derivations WHERE derivation_id=?", (derivation_id,)).fetchone()
        return dict(r) if r else None

    def granted(self, symbol: str) -> tuple[bool, list[str]]:
        for e in self.acceptance.get("entries", []):
            if e.get("security") == symbol and str(e.get("source", "")).startswith("yahoo"):
                a = (e.get("acceptance") or {}).get(USE_CLASS) or {}
                return bool(a.get("allowed")), list(a.get("reasons") or [])
        return False, ["no acceptance entry for this symbol"]

    def raw_observations(self, sha: str) -> list[dict[str, Any]]:
        """Every recorded observation of these raw bytes: the capture record beside the blob plus any ledger rows."""
        out: list[dict[str, Any]] = []
        meta = self.root / "data" / "raw" / sha[:2] / f"{sha}.meta.json"
        if meta.is_file():
            m = json.loads(meta.read_text(encoding="utf-8"))
            out.append({"observed_at_utc": m.get("observed_at_utc"), "url": m.get("url"), "status": m.get("status"),
                        "content_sha256": m.get("content_sha256"), "provenance": "raw capture record"})
        if self.ledger is not None:
            for r in self.ledger.execute("SELECT observed_at_utc, url, status, sha256 FROM observations WHERE sha256=?", (sha,)):
                out.append({"observed_at_utc": r["observed_at_utc"], "url": r["url"], "status": r["status"],
                            "content_sha256": r["sha256"], "provenance": "package ledger observation"})
        seen, uniq = set(), []
        for o in out:
            k = (o["observed_at_utc"], o["url"], o["content_sha256"])
            if k not in seen:
                seen.add(k)
                uniq.append(o)
        return uniq


def _inside(p: Path, folder: Path) -> bool:
    try:
        p.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


def verify_entry(pkg: Package, e: dict[str, Any]) -> Verified | Rejection:
    sym = str(e.get("security") or "")
    did = str(e.get("selected_derivation_id") or "")
    if not sym or not did:
        return Rejection(sym or "?", "INDEX_INCOMPLETE", "index entry lacks a security or selected derivation")
    folder = pkg.root / "data" / "captures" / "derivations" / did
    paths = {k: Path(str(e.get(k) or "")) for k in ("authoritative_rows_path", "authoritative_meta_path",
                                                     "authoritative_events_path")}
    for k, p in paths.items():
        if not str(p) or not _inside(p, folder):
            return Rejection(sym, "OUTSIDE_SELECTED_DERIVATION", f"{k} is not inside the selected immutable derivation {did}")
        if not p.is_file():
            return Rejection(sym, "FILE_MISSING", f"{k} does not exist")
    rows_p, meta_p, ev_p = paths["authoritative_rows_path"], paths["authoritative_meta_path"], paths["authoritative_events_path"]
    rows_sha, meta_sha, ev_sha = sha256_file(rows_p), sha256_file(meta_p), sha256_file(ev_p)
    if rows_sha != e.get("rows_sha256"):
        return Rejection(sym, "HASH_MISMATCH", "rows file does not match the hash recorded in the derivation index")
    led = pkg.derivation_row(did)
    if led is None:
        return Rejection(sym, "LINEAGE_MISSING", f"derivation {did} is not in the package ledger")
    for name, got, want in (("rows", rows_sha, led.get("rows_sha256")), ("metadata", meta_sha, led.get("meta_sha256")),
                            ("events", ev_sha, led.get("events_sha256"))):
        if got != want:
            return Rejection(sym, "HASH_MISMATCH", f"{name} file does not match the package ledger's recorded hash")
    if str(led.get("integrity")) != "verified":
        return Rejection(sym, "LINEAGE_UNVERIFIED", f"package ledger integrity is {led.get('integrity')!r}")
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except ValueError:
        return Rejection(sym, "METADATA_INVALID", "metadata is not valid JSON")
    missing = [k for k in REQUIRED_META if meta.get(k) in (None, "")]
    if missing:
        return Rejection(sym, "METADATA_MISSING", f"metadata lacks {', '.join(missing)}")
    raw = str(e.get("raw_sha256") or "")
    for k, want in (("symbol", sym), ("raw_sha256", raw), ("derivation_id", did)):
        if meta.get(k) != want:
            return Rejection(sym, "METADATA_MISMATCH", f"metadata {k} {meta.get(k)!r} differs from the index ({want!r})")
    if led.get("raw_sha256") != raw:
        return Rejection(sym, "LINEAGE_MISMATCH", "the ledger's raw hash differs from the index")
    blob = pkg.root / "data" / "raw" / raw[:2] / f"{raw}.bin"
    if not blob.is_file():
        return Rejection(sym, "RAW_MISSING", "the raw capture these rows were derived from is not in the package")
    if sha256_file(blob) != raw:
        return Rejection(sym, "RAW_HASH_MISMATCH", "the raw capture's bytes do not match its recorded hash")
    obs = [o for o in pkg.raw_observations(raw) if o["observed_at_utc"] and o["url"] and o["content_sha256"] == raw]
    if not obs:
        return Rejection(sym, "OBSERVATION_MISSING", "no observation record (time and address) for the raw capture")
    if not (e.get("impl_fingerprint_matches_current") and e.get("replayable_by_current_implementation")):
        return Rejection(sym, "NOT_REPLAYABLE", "the selected derivation is not replayable by the package's current parser")
    m = pkg.master.get(sym)
    if m is None or not m.get("isin"):
        return Rejection(sym, "IDENTITY_UNRESOLVED", "no stable identity (ISIN) for this symbol in the security master")
    if (m.get("currency_code") or "").upper() != str(meta.get("currency")).upper():
        return Rejection(sym, "CURRENCY_MISMATCH", f"capture currency {meta.get('currency')!r} differs from the security "
                                                   f"master's {m.get('currency_code')!r} for {m['isin']}")
    ok, why = pkg.granted(sym)
    if not ok:
        return Rejection(sym, "USE_NOT_GRANTED", f"the package did not grant {USE_CLASS}: {'; '.join(why) or 'no reason'}")
    with open(ev_p, encoding="utf-8", newline="") as fh:
        events = list(csv.DictReader(fh))
    notes = []
    for r in pkg.relationships:
        if sym in (r.get("tickers") or []):
            notes.append(f"{r.get('action')}: {r.get('reading')}")
    return Verified(sym, m["isin"], str(meta["currency"]).upper(), did, rows_p, rows_sha, meta, meta_sha, events, ev_sha,
                    raw, obs, str(e.get("impl_fingerprint") or ""), dict(m), notes)


def _closes(rows_path: Path) -> list[StagedBar]:
    bars = []
    with open(rows_path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            c = (r.get("close") or "").strip()
            if not c:
                continue
            notes = [x for x in (r.get("row_notes") or "").split(";") if x.strip()]
            bars.append(StagedBar(session=date.fromisoformat(r["date"]), close=c, source_date_label=r.get("date_utc") or None,
                                  flags=notes))
    return bars


MAX_CLOSE = Decimal(10_000_000)         # far above any EGX share price; anything larger is a parsing or source error


def close_problem(bars: list[StagedBar]) -> str | None:
    """Why a staged close history cannot be kept as stated (one bad row refuses the whole history), or None."""
    seen: set[date] = set()
    for b in bars:
        try:
            c = Decimal(b.close)
        except (InvalidOperation, ValueError):
            return f"close {b.close!r} on {b.session} is not a number"
        if not c.is_finite() or c <= 0 or c > MAX_CLOSE:
            return f"close {b.close!r} on {b.session} is not a plausible price"
        if b.session in seen:
            return f"two closes are stated for {b.session}"
        seen.add(b.session)
    return None


def build_series(pkg: Package, v: Verified) -> StagedSeries:
    first = min(v.observations, key=lambda o: o["observed_at_utc"])
    return StagedSeries(
        source=SOURCE, source_symbol=v.symbol, isin=v.isin, currency=v.currency, price_basis="UNKNOWN",
        raw_sha256=v.raw_sha256, fetched_at=first["observed_at_utc"], bars=_closes(v.rows_path),
        basis_evidence=str(v.meta.get("adjustment_basis") or "UNKNOWN"),
        price_field="close (provider-stated; adjustment basis unknown)", licence=None, source_url=first["url"],
        notes=[UPSTREAM, "Closing prices only: provider open/high/low, adjusted close and volume are not staged."] + v.notes,
        provider_actions=[{**ev, "applied": False} for ev in v.events], raw_verified=True,
        provenance={"package": "egx_data_expansion", "derivation_index_sha256": pkg.index_sha256,
                    "observations": v.observations, "identity": {"isin": v.isin, "master_source": v.master.get("source"),
                                                                 "listing_status": v.master.get("listing_status"),
                                                                 "identity_confidence": v.master.get("identity_confidence")},
                    "instrument_type_reported_by_provider": v.meta.get("instrument_type_reported")},
        derivation={"adapter": ADAPTER_VERSION, "selected_derivation_id": v.derivation_id, "rows_sha256": v.rows_sha256,
                    "meta_sha256": v.meta_sha256, "events_sha256": v.events_sha256, "impl_fingerprint": v.impl_fingerprint,
                    "parser_version": v.meta.get("parser_version"), "fields_staged": ["close"], "use_class": USE_CLASS},
        occurrence={"package_root": pkg.root.as_posix()})


def observation_records(v: Verified) -> list[C.SourceObservation]:
    out = []
    for o in v.observations:
        oid = "obs_" + content_hash([SOURCE_ID, o["url"], o["content_sha256"], o["observed_at_utc"]])[:20]
        out.append(C.SourceObservation(
            observation_id=oid, origin=C.Origin.REAL, source_id=SOURCE_ID, source_url=o["url"], source_identity=UPSTREAM,
            fetched_at=datetime.fromisoformat(str(o["observed_at_utc"]).replace("Z", "+00:00")),
            content_hash=o["content_sha256"], parser_version=str(v.meta.get("parser_version")),
            evidence_span=f"{v.symbol} chart capture", retention_basis="research-only staging; provider terms not established",
            response_status=o.get("status"), verification=C.Verification.UNVERIFIED,
            notes=f"{o['provenance']}; derivation {v.derivation_id}"))
    return out


def _is_review_home(store: Store) -> tuple[bool, str]:
    n_rep = store.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='DailyReport'").fetchone()[0]
    n_led = store.conn.execute("SELECT COUNT(*) FROM docs WHERE kind='LedgerEvent'").fetchone()[0]
    if n_rep or n_led:
        return False, (f"this home holds {n_rep} daily reports and {n_led} ledger records; import the package into a "
                       f"separate review home instead")
    return True, ""


def import_package(store: Store, root: Path) -> dict[str, Any]:
    """Verify every index entry and stage the ones that pass. Idempotent; writes only to ``store``."""
    ok, why = _is_review_home(store)
    if not ok:
        raise PermissionError(why)
    staged, unchanged, observations_new = [], [], 0
    rejected: list[dict[str, str]] = []
    with Package(root) as pkg:
        for e in pkg.index.get("entries", []):
            v = verify_entry(pkg, e)
            if not isinstance(v, Rejection):
                bad = close_problem(_closes(v.rows_path))
                if bad:
                    v = Rejection(v.symbol, "INVALID_CLOSES", bad)
            if isinstance(v, Rejection):
                rejected.append({"symbol": v.symbol, "code": v.code, "detail": v.detail})
                put_issue(store, StagedIssue(kind=f"EXPANSION_{v.code}", severity="BLOCKING", detail=v.detail,
                                             evidence={"symbol": v.symbol, "adapter": ADAPTER_VERSION,
                                                       "derivation_index_sha256": pkg.index_sha256},
                                             isin=(pkg.master.get(v.symbol) or {}).get("isin") or None))
                continue
            with store.tx():
                for o in observation_records(v):
                    observations_new += 1 if store.put_observation(o) else 0
            s = build_series(pkg, v)
            (staged if put_series(store, s) else unchanged).append({"symbol": v.symbol, "isin": v.isin, "series_id": s.series_id,
                                                                     "rows": len(s.bars)})
        summary = {"adapter": ADAPTER_VERSION, "package_root": pkg.root.as_posix(), "derivation_index_sha256": pkg.index_sha256,
                   "index_entries": len(pkg.index.get("entries", [])), "staged_new": len(staged), "unchanged": len(unchanged),
                   "rejected": rejected, "observations_new": observations_new, "series": staged + unchanged,
                   "fields_staged": ["close"], "price_basis": "UNKNOWN",
                   "note": "Research-only descriptive staging. Not admitted for any use by this import."}
    return summary


def review_decision(store: Store, *, now: datetime, out_dir: Path | None = None) -> dict[str, Any]:
    """The review home's own decision for each use of the staged package series, made by the existing gates
    (``staging.matrix.usage_matrix`` and its ``admission_report``), not by the package's permission file. Written to
    ``out_dir`` (JSON and Markdown) when given."""
    from egxlab.staging.core import EgxCalendar
    from egxlab.staging.matrix import usage_matrix

    rows = [r for r in usage_matrix(store, now=now, calendar=EgxCalendar.load()) if r.get("source") == SOURCE]
    count = lambda key, val: sum(1 for r in rows if r.get(key) == val)  # noqa: E731
    reasons: dict[str, int] = {}
    for r in rows:
        for x in (r.get("reasons") or {}).get("recommendation", []):
            head = str(x).split(":", 1)[0]
            reasons[head] = reasons.get(head, 0) + 1
    decision = {
        "decided_at": now.isoformat(), "adapter": ADAPTER_VERSION, "series": len(rows),
        "uses": {
            "descriptive_display": {"decision": "ALLOWED_LABELLED", "count": len(rows),
                                    "basis": "shown only as dated closing prices with source, currency, coverage and an "
                                             "UNKNOWN price-basis warning, in a separate research-only view"},
            "research_close_only": {"decision_counts": {"SUITABLE_LIMITED": count("research_close_only", "SUITABLE_LIMITED")},
                                    "not_suitable": len(rows) - count("research_close_only", "SUITABLE_LIMITED"),
                                    "basis": "staging.matrix: needs an event-consistent basis on the series' own data"},
            "research_ohlc": {"decision": "NOT_ALLOWED", "basis": "no open/high/low staged (provider OHLC not admitted)"},
            "execution_backtest": {"decision_counts": {"ENABLED": count("execution_backtest", "ENABLED")},
                                   "basis": "needs verified tick, lot and settlement rules and raw OHLC"},
            "recommendation": {"admitted": count("recommendation", "ADMITTED"), "not_admitted":
                               len(rows) - count("recommendation", "ADMITTED"), "reasons": dict(sorted(reasons.items())),
                               "basis": "admission_report (calendar, freshness, permission, identity, basis)"},
        },
        "note": ("The package's 'close-only descriptive' permission was not treated as admission. Production homes and "
                 "issued reports were not touched."),
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        (out_dir / f"expansion_review_{stamp}.json").write_text(json.dumps({"decision": decision, "rows": rows}, indent=1,
                                                                           ensure_ascii=False, default=str), encoding="utf-8")
        u = decision["uses"]
        md = [f"# Review decision for the expansion package ({now.date()})", "",
              f"Series reviewed: {len(rows)} (closing prices only, price basis UNKNOWN).", "",
              "| Use | Decision |", "|---|---|",
              f"| Descriptive display (separate research-only view) | allowed with labels for {len(rows)} |",
              f"| Close-only research | {u['research_close_only']['decision_counts']['SUITABLE_LIMITED']} suitable (limited); "
              f"{u['research_close_only']['not_suitable']} not suitable |",
              "| OHLC research | not allowed (no open/high/low staged) |",
              f"| Execution backtest | {u['execution_backtest']['decision_counts']['ENABLED']} enabled |",
              f"| Recommendation | {u['recommendation']['admitted']} admitted; {u['recommendation']['not_admitted']} not "
              f"admitted |", "", "Most common recommendation blockers: " +
              (", ".join(f"{k} ({v})" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])[:8]) or "none"), "",
              decision["note"]]
        (out_dir / f"expansion_review_{stamp}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return decision


__all__ = ["Package", "Rejection", "Verified", "verify_entry", "build_series", "observation_records", "import_package",
           "review_decision", "ADAPTER_VERSION", "SOURCE", "SOURCE_ID", "USE_CLASS"]
