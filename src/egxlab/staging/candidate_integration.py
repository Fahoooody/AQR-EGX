"""Integration of the price-candidate histories (``staging.price_candidate``) into a separate research home.

Three append-only steps, each one transaction, none of which touches the candidate, the collector or an earlier record:

* ``verify_raw_evidence``: the application's OWN raw check. The collector's manifest is read only through
  ``collector_bridge.snapshot`` (a private read-only copy); the payload only by its content address
  (``collector_bridge.verify_blob``), re-hashed here and copied into this home's ``candidate_evidence/`` folder. The
  manifest must link that exact payload to the candidate's capture folder, call time and URL, and the app's own parser
  (``collection.parse_raw_payload``, ``egxlab-reparse/2``) must reconcile with every staged row in both directions
  (``collection.reconcile``, strict NULL semantics). Only then is a NEW derivation staged with ``raw_verified`` and a
  ``parse_check`` of MATCH (it becomes the current derivative of the same raw capture; the trial's series is kept).
  Missing evidence leaves the flag unset; a contradiction also opens a BLOCKING issue on the series. Price basis stays
  UNKNOWN and no basis determination is made: the package's empirical drop tests are not a certification.
* ``reconcile_sources``: each current candidate history against every current ``EGX_PUBLIC_BETA`` history of the same
  ISIN (the collection adapter's), on their overlapping sessions: exact decimal closes, volumes with NULL distinct from
  zero, after explicit currency, basis and knowledge-time compatibility. IDENTICAL pairs get a lineage record (the
  candidate is then a second copy of evidence already staged, never an independent confirmation); a CONFLICT is recorded
  AND opens a BLOCKING ``CROSS_SOURCE_CONFLICT`` issue on both series (quarantine: neither value is chosen).
* ``record_provenance_clarification``: an appended record separating the v4 manifest's historical base field from the
  reviewed service checkpoint and the pinned builder/input hashes. The frozen v4 package is never rewritten.

Nothing here admits a series for any use: ``admission_report`` and ``staging.matrix`` decide as before.
"""
from __future__ import annotations

import hashlib
import json
import tarfile
from dataclasses import asdict, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import Field

from egxlab import contracts as C
from egxlab.contracts import content_hash, utcnow
from egxlab.db.store import Store
from egxlab.staging import collector_bridge as B
from egxlab.staging import price_candidate as PC
from egxlab.staging.collection import Capture, parse_raw_payload, reconcile
from egxlab.staging.core import (CAIRO, StagedBar, StagedIssue, StagedSeries, bars_of, is_current, issue_applies, issues,
                                 put_issue, put_series, series_rows)
from egxlab.staging.expansion import _is_review_home

RAW_VERIFIER = "candidate-raw-verification/1"
RECONCILER = "candidate-cross-source/1"
PEER_SOURCE = "EGX_PUBLIC_BETA"
EVIDENCE_DIR = "candidate_evidence"


class _Rec(C.Record):
    origin: C.Origin = C.Origin.REAL
    recorded_at_utc: str


class CandidateRawVerification(_Rec):
    """One outcome of the application's raw check of one candidate series (a later different outcome is a new record)."""

    verification_id: str
    verifier: str = RAW_VERIFIER
    series_id: str
    isin: str
    capture_id: str
    raw_sha256: str
    status: str                       # VERIFIED | RAW_MISSING | RAW_UNREADABLE | RAW_HASH_MISMATCH | PROVENANCE_MISMATCH |
    #                                   PARSE_MISMATCH | PARSE_UNSUPPORTED
    blob: dict[str, Any]
    manifest_checks: dict[str, Any]
    parse_check: dict[str, Any] | None = None
    materialised_relative_path: str | None = None
    verified_series_id: str | None = None
    collector_snapshot_taken_at_utc: str


class CrossSourceReconciliation(_Rec):
    reconciliation_id: str
    reconciler: str = RECONCILER
    isin: str
    candidate_series_id: str
    peer_series_id: str
    peer_source: str
    status: str                       # IDENTICAL | CONFLICT | NO_OVERLAP | INCOMPATIBLE
    compatibility: dict[str, Any]
    overlap_sessions: int
    overlap_first: str | None = None
    overlap_last: str | None = None
    equal_sessions: int
    differences: list[dict[str, Any]] = Field(default_factory=list)
    differences_total: int = 0
    lineage: str


class ProvenanceClarification(_Rec):
    clarification_id: str
    package_version: str
    manifest_sha256: str
    manifest_field_service_git_base_checkpoint: str | None
    meaning_of_that_field: str
    reviewed_service_checkpoint: str
    reviewed_service_review: str
    pinned_service_files: dict[str, str]
    reviewed_source_comparison: dict[str, Any]
    input_source_file_count: int
    input_source_file_digest: str
    statement: str


def _put_once(store: Store, rec: C.Record, id_field: str) -> bool:
    """Append ``rec`` unless its content-derived id exists (identical evidence)."""
    if store.get(type(rec), getattr(rec, id_field)) is not None:
        return False
    store.put(rec, id_field=id_field)
    return True


def _rows_to_bars(rows: list[dict[str, Any]]) -> list[StagedBar]:
    return [StagedBar(session=date.fromisoformat(r["session"]), close=r["close"], volume=r["volume"], open=r["open"],
                      high=r["high"], low=r["low"], adj_close=r["adj_close"], value_traded=r["value_traded"],
                      source_date_label=r["source_date_label"], flags=json.loads(r["flags"] or "[]")) for r in rows]


def _series_obj(store: Store, row: dict[str, Any]) -> StagedSeries:
    meta = json.loads(row["payload"])
    return StagedSeries(**{**meta, "bars": _rows_to_bars(bars_of(store, row["series_id"]))})


def lineage(store: Store, row: dict[str, Any]) -> set[str]:
    """Every staged copy of one candidate history: the trial series and each application-verified derivation of it."""
    ids = {row["series_id"]}
    origin = (json.loads(row["payload"]).get("derivation") or {}).get("verifies_series")
    if origin:
        ids.add(origin)
    for r in candidate_rows(store, current_only=False):
        if (json.loads(r["payload"]).get("derivation") or {}).get("verifies_series") in ids:
            ids.add(r["series_id"])
    return ids


def candidate_rows(store: Store, *, current_only: bool = True) -> list[dict[str, Any]]:
    rows = [dict(r) for r in store.conn.execute("SELECT * FROM staged_series WHERE source=? ORDER BY source_symbol, recorded_at",
                                                (PC.SOURCE,))]
    return [r for r in rows if is_current(store, r)] if current_only else rows


# --------------------------------------------------------------------------------------------------- raw verification
def _manifest_checks(conn: Any, capture_id: str, sha: str, captured_at: str, url: str | None) -> dict[str, Any]:
    atts = [dict(r) for r in conn.execute("SELECT * FROM attempts") if Path(str(r["capture_path"]).replace("\\", "/")).name
            == capture_id]
    out: dict[str, Any] = {"capture_folder": capture_id, "attempts_for_folder": len(atts)}
    if len(atts) != 1:
        out["ok"] = False
        return out
    a = atts[0]
    caps = [dict(r) for r in conn.execute("SELECT * FROM captures WHERE attempt_id=?", (a["id"],))]
    calls = [dict(r) for r in conn.execute("SELECT * FROM provider_calls WHERE attempt_id=?", (a["id"],))]
    call = next((c for c in calls if c["raw_sha256"] == sha), None)
    out.update({"attempt_id": a["id"], "attempt_status": a["status"], "attempt_raw_sha256_matches": a["raw_sha256"] == sha,
                "capture_rows": len(caps), "capture_raw_sha256_matches": len(caps) == 1 and caps[0]["raw_sha256"] == sha,
                "provider_call_with_this_payload": call is not None,
                "call_started_at_equals_candidate_capture_time": call is not None and call["started_at_utc"] == captured_at,
                "source_url_matches": url is not None and a["source_url"] == url,
                "declared_bytes": a["bytes"]})
    out["ok"] = all(out[k] for k in ("attempt_raw_sha256_matches", "capture_raw_sha256_matches", "provider_call_with_this_payload",
                                     "call_started_at_equals_candidate_capture_time", "source_url_matches"))
    return out


def verify_raw_evidence(store: Store, collector_root: Path | str) -> dict[str, Any]:
    """Re-hash and re-parse each current, not yet verified candidate history's raw payload (see the module docstring)."""
    ok, why = _is_review_home(store)
    if not ok:
        raise PermissionError(why)
    home = Path(store.path).parent
    base = B._collector_base(collector_root)
    B._guard_destination(home, base, ())      # evidence is copied into the home: never inside the collector
    results = []
    with B.snapshot(collector_root) as snap:
        B._check_schema(snap.conn)
        todo = [r for r in candidate_rows(store) if json.loads(r["payload"]).get("raw_verified") is not True]
        with store.tx():
            for row in todo:
                results.append(_verify_one(store, snap, base, home, row))
    return {"verifier": RAW_VERIFIER, "checked": len(results), "verified": sum(r["status"] == "VERIFIED" for r in results),
            "results": results}


def _verify_one(store: Store, snap: B.Snapshot, base: Path, home: Path, row: dict[str, Any]) -> dict[str, Any]:
    s = _series_obj(store, row)
    prov = s.provenance
    capture_id, sha, captured_at = str(prov.get("capture_id")), s.raw_sha256, str(prov.get("captured_at_utc"))
    checks = _manifest_checks(snap.conn, capture_id, sha, captured_at, s.source_url)
    blob, data = B.verify_blob(base, sha, keep=True)
    blob_d = {k: v for k, v in asdict(blob).items() if k != "declared"}
    status, parse, rel, new_id = None, None, None, None
    if blob.status == "MISSING":
        status = "RAW_MISSING"
    elif blob.status in ("UNREADABLE", "HASH_INVALID"):
        status = "RAW_UNREADABLE"
    elif blob.status == "HASH_MISMATCH":
        status = "RAW_HASH_MISMATCH"
    elif not checks["ok"]:
        status = "PROVENANCE_MISMATCH"
    else:
        assert data is not None
        mat = B._materialise_blob(home / EVIDENCE_DIR, sha, data)
        rel = f"{EVIDENCE_DIR}/blobs/{sha[:2]}/{sha}.bin" if mat in ("new", "existing") else None
        raw = parse_raw_payload("egx", data)
        fetched = datetime.fromisoformat(captured_at.replace("Z", "+00:00")).astimezone(CAIRO).date()
        cap = Capture(Path(capture_id), {"source": "egx", "raw_sha256": sha}, None, [], [])
        parse = reconcile(cap, s.bars, raw, isin=s.isin, fetched=fetched)
        status = {"MATCH": "VERIFIED", "UNSUPPORTED": "PARSE_UNSUPPORTED"}.get(parse["status"], "PARSE_MISMATCH")
        if mat == "corrupt":
            status = "RAW_HASH_MISMATCH"
    vid = "crv_" + content_hash([RAW_VERIFIER, row["series_id"], sha, status, blob_d, checks, parse])[:20]
    if status == "VERIFIED":
        derived = replace(
            s, raw_verified=True,
            provenance={**prov, "raw_rehashed_by_application": True, "parse_check": parse,
                        "raw_verification": {"verifier": RAW_VERIFIER, "verification_id": vid, "evidence_path": rel,
                                             "route": "collector_bridge.snapshot + verify_blob (content address)"}},
            derivation={**s.derivation, "raw_verification": RAW_VERIFIER, "verifies_series": row["series_id"]},
            occurrence={"verified_from_series": row["series_id"]})
        put_series(store, derived)
        new_id = derived.series_id
        # the verified copy is the same evidence: a quarantine scoped to the series it verifies applies to it too
        for i in issues(store, s.isin):
            scoped = json.loads(i["evidence"]).get("series_ids") if i.get("evidence") else None
            if i["severity"] == "BLOCKING" and scoped and row["series_id"] in scoped:
                put_issue(store, StagedIssue(kind=i["kind"], severity="BLOCKING", isin=s.isin, detail=i["detail"],
                                             session=date.fromisoformat(i["session"]) if i["session"] else None,
                                             evidence={"series_ids": [new_id], "carried_from_issue": i["issue_id"]}))
    elif status in ("RAW_HASH_MISMATCH", "PARSE_MISMATCH", "PROVENANCE_MISMATCH"):
        kind = {"RAW_HASH_MISMATCH": "RAW_HASH_MISMATCH", "PARSE_MISMATCH": "RAW_PARSE_MISMATCH",
                "PROVENANCE_MISMATCH": "RAW_PROVENANCE_MISMATCH"}[status]
        put_issue(store, StagedIssue(kind=kind, severity="BLOCKING", isin=s.isin,
                                     detail=f"application raw check of candidate history {row['series_id']}: {status}",
                                     evidence={"series_ids": [row["series_id"]], "verification_id": vid}))
    rec = CandidateRawVerification(
        verification_id=vid, series_id=row["series_id"], isin=str(s.isin), capture_id=capture_id, raw_sha256=sha,
        status=status, blob=blob_d, manifest_checks=checks, parse_check=parse, materialised_relative_path=rel,
        verified_series_id=new_id, collector_snapshot_taken_at_utc=snap.taken_at_utc, recorded_at_utc=utcnow().isoformat())
    _put_once(store, rec, "verification_id")
    return {"series_id": row["series_id"], "symbol": s.source_symbol, "status": status, "verification_id": vid,
            "verified_series_id": new_id, "parse": None if parse is None else {k: parse.get(k) for k in
                                                                              ("status", "raw_records", "raw_usable",
                                                                               "staged_rows", "row_mismatches",
                                                                               "examples")}}


# ----------------------------------------------------------------------------------------------- cross-source compare
def _dec(x: Any) -> Decimal | None:
    if x in (None, ""):
        return None
    try:
        d = Decimal(str(x))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _same(a: Any, b: Any) -> tuple[bool, str | None]:
    """Exact numeric equality with strict NULL semantics: missing equals only missing; missing never equals zero."""
    if a in (None, "") or b in (None, ""):
        both = a in (None, "") and b in (None, "")
        return both, None if both else ("NULL_VS_ZERO" if _dec(a if a not in (None, "") else b) == 0 else "NULL_VS_VALUE")
    x, y = _dec(a), _dec(b)
    if x is None or y is None:
        return False, "UNPARSEABLE"
    return x == y, None if x == y else "VALUE_DIFFERS"


def _cairo_day(ts: str | None) -> str | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(CAIRO).date().isoformat()
    except ValueError:
        return None


def compare_pair(store: Store, cand: dict[str, Any], peer: dict[str, Any]) -> CrossSourceReconciliation:
    comp: dict[str, Any] = {"currency": [cand["currency"], peer["currency"]],
                            "price_basis": [cand["price_basis"], peer["price_basis"]],
                            "known_at": [cand["fetched_at"], peer["fetched_at"]],
                            "capture_cairo_day": [_cairo_day(cand["fetched_at"]), _cairo_day(peer["fetched_at"])],
                            "session_labels": "both: the provider's trade-date label (Cairo); neither is point-in-time"}
    problems = []
    if cand["currency"] != peer["currency"] or cand["currency"] != "EGP":
        problems.append("currency differs or is not EGP")
    if cand["price_basis"] != peer["price_basis"]:
        problems.append("price basis differs: stated values are not comparable")
    if None in comp["capture_cairo_day"]:
        problems.append("a knowledge time (capture time) is missing or invalid")
    comp["basis_note"] = ("UNKNOWN on both: equal stated closes say nothing about adjustment" if not problems
                          and cand["price_basis"] == "UNKNOWN" else None)
    comp["problems"] = problems
    mine = {b["session"]: b for b in bars_of(store, cand["series_id"])}
    theirs = {b["session"]: b for b in bars_of(store, peer["series_id"])}
    horizon = min(comp["capture_cairo_day"]) if not problems else None   # a session after either capture day is in one only
    overlap = sorted(d for d in set(mine) & set(theirs) if horizon is None or d <= horizon)
    diffs = []
    if not problems:
        for d in overlap:
            for f in ("close", "volume"):
                same, why = _same(mine[d][f], theirs[d][f])
                if not same:
                    diffs.append({"session": d, "field": f, "candidate": mine[d][f], "peer": theirs[d][f], "kind": why})
    status = "INCOMPATIBLE" if problems else "NO_OVERLAP" if not overlap else "CONFLICT" if diffs else "IDENTICAL"
    lineage = {"IDENTICAL": f"candidate equals {peer['source']} {peer['series_id']} on {len(overlap)} shared sessions: "
                            "a second copy of the same provider evidence, not an independent confirmation",
               "CONFLICT": "conflicting values on shared sessions: both series quarantined (BLOCKING), neither is chosen",
               "NO_OVERLAP": "no shared session to compare", "INCOMPATIBLE": "; ".join(problems)}[status]
    rid = "csr_" + content_hash([RECONCILER, cand["series_id"], peer["series_id"], status, problems, overlap, diffs])[:20]
    return CrossSourceReconciliation(
        reconciliation_id=rid, isin=cand["isin"], candidate_series_id=cand["series_id"], peer_series_id=peer["series_id"],
        peer_source=peer["source"], status=status, compatibility=comp, overlap_sessions=len(overlap),
        overlap_first=overlap[0] if overlap else None, overlap_last=overlap[-1] if overlap else None,
        equal_sessions=len(overlap) - len({x["session"] for x in diffs}), differences=diffs[:50],
        differences_total=len(diffs), lineage=lineage, recorded_at_utc=utcnow().isoformat())


def reconcile_sources(store: Store) -> dict[str, Any]:
    ok, why = _is_review_home(store)
    if not ok:
        raise PermissionError(why)
    out, new = [], 0
    with store.tx():
        for cand in candidate_rows(store):
            peers = [r for r in series_rows(store, cand["isin"]) if r["source"] == PEER_SOURCE and is_current(store, r)]
            for peer in peers:
                rec = compare_pair(store, cand, peer)
                new += _put_once(store, rec, "reconciliation_id")
                if rec.status == "CONFLICT":
                    put_issue(store, StagedIssue(
                        kind="CROSS_SOURCE_CONFLICT", severity="BLOCKING", isin=cand["isin"],
                        detail=f"{rec.differences_total} differing values between {cand['series_id']} and "
                               f"{peer['series_id']} on shared sessions",
                        evidence={"series_ids": sorted(lineage(store, cand) | {peer["series_id"]}),
                                  "reconciliation_id": rec.reconciliation_id}))
                out.append({"isin": cand["isin"], "symbol": cand["source_symbol"], "candidate_series_id": cand["series_id"],
                            "peer_series_id": peer["series_id"], "peer_known_at": peer["fetched_at"],
                            "status": rec.status, "overlap": rec.overlap_sessions, "equal": rec.equal_sessions,
                            "differences": rec.differences_total, "reconciliation_id": rec.reconciliation_id})
    counts: dict[str, int] = {}
    for r in out:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"reconciler": RECONCILER, "pairs": len(out), "new_records": new, "by_status": counts, "pairs_detail": out}


# --------------------------------------------------------------------------------------------- provenance clarification
def provenance_clarification(candidate_root: Path, *, reviewed_checkpoint: str, review_dir: Path | None = None,
                             expected_manifest_sha256: str = PC.PINNED_MANIFEST_SHA256) -> ProvenanceClarification:
    """Compute the clarification from the pinned manifest (verified by digest) and, when given, the reviewed service
    source archive (``review_dir/source.tar``, read only): each pinned service file's sha256 against the reviewed file,
    exactly and after LF->CRLF normalisation (the service checkout uses CRLF)."""
    cand = PC.Candidate(candidate_root, expected_manifest_sha256=expected_manifest_sha256)
    inputs: dict[str, str] = cand.manifest.get("input_source_file_sha256") or {}
    pinned = {k.replace("\\", "/").split("/package/", 1)[1]: v for k, v in inputs.items()
              if "/package/" in k.replace("\\", "/")}
    comp: dict[str, Any] = {"archive": None}
    if review_dir is not None and (Path(review_dir) / "source.tar").is_file():
        comp = {"archive": (Path(review_dir) / "source.tar").as_posix(), "files": {}}
        with tarfile.open(Path(review_dir) / "source.tar") as t:
            members: dict[str, tarfile.TarInfo] = {}
            for m in t.getmembers():
                if m.isfile():
                    members.setdefault(m.name, m)
                    members.setdefault(m.name.split("/", 1)[-1], m)
            for rel, want in sorted(pinned.items()):
                m = members.get(rel)
                f = t.extractfile(m) if m is not None else None
                if f is None:
                    comp["files"][rel] = "NOT_IN_REVIEWED_SOURCE"
                    continue
                b = f.read()
                crlf = b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                comp["files"][rel] = ("IDENTICAL" if hashlib.sha256(b).hexdigest() == want else
                                      "IDENTICAL_AFTER_CRLF_NORMALISATION" if hashlib.sha256(crlf).hexdigest() == want
                                      else "DIFFERENT")
    base = cand.manifest.get("service_git_base_checkpoint")
    stmt = (f"The v4 manifest field service_git_base_checkpoint={base!r} names the historical base the service build "
            f"started from; it is not the reviewed code checkpoint. The reviewed service checkpoint is {reviewed_checkpoint}. "
            "The package is identified by its pinned manifest digest and its pinned builder/input hashes; the v4 files are "
            "not rewritten, relabelled or rebuilt by this clarification.")
    body = [PC.PACKAGE_VERSION, cand.manifest_sha256, base, reviewed_checkpoint, pinned, comp, len(inputs), content_hash(inputs)]
    return ProvenanceClarification(
        clarification_id="pcl_" + content_hash(body)[:20], package_version=PC.PACKAGE_VERSION,
        manifest_sha256=cand.manifest_sha256, manifest_field_service_git_base_checkpoint=base,
        meaning_of_that_field="historical base of the service build (as named), not the reviewed checkpoint",
        reviewed_service_checkpoint=reviewed_checkpoint,
        reviewed_service_review=(Path(review_dir) / "REVIEW.md").as_posix() if review_dir else "",
        pinned_service_files=pinned, reviewed_source_comparison=comp, input_source_file_count=len(inputs),
        input_source_file_digest=content_hash(inputs), statement=stmt, recorded_at_utc=utcnow().isoformat())


def record_provenance_clarification(store: Store, clar: ProvenanceClarification) -> bool:
    with store.tx():
        return _put_once(store, clar, "clarification_id")


# ------------------------------------------------------------------------------------------------------------- views
def candidate_status(store: Store, *, now: datetime | None = None) -> dict[str, Any]:
    """Everything a reviewer needs per candidate history: lineage, verification, reconciliation, masks, issues, and the
    application's own per-use decision with its reasons (``staging.matrix``), next to the package's isolated diagnostic."""
    from egxlab.staging.core import EgxCalendar
    from egxlab.staging.matrix import usage_matrix
    now = now or utcnow()
    matrix = {r["series_id"]: r for r in usage_matrix(store, now=now, calendar=EgxCalendar.load()) if r.get("series_id")}
    verifs = {v.series_id: v for v in store.query(CandidateRawVerification)}
    recs = store.query(CrossSourceReconciliation)
    clar = store.query(ProvenanceClarification)
    out = []
    for r in candidate_rows(store, current_only=False):
        p = json.loads(r["payload"])
        m = matrix.get(r["series_id"], {})
        bars = bars_of(store, r["series_id"])
        open_issues = [{"kind": i["kind"], "severity": i["severity"], "detail": i["detail"]} for i in issues(store, r["isin"])
                       if issue_applies(i, r["series_id"])]
        origin = (p.get("derivation") or {}).get("verifies_series")
        v = verifs.get(r["series_id"]) or (verifs.get(origin) if origin else None)
        out.append({
            "series_id": r["series_id"], "symbol": r["source_symbol"], "isin": r["isin"], "source": r["source"],
            "current": is_current(store, r), "derived_from": origin, "label": PC.LABEL,
            "first_session": r["first_session"], "last_session": r["last_session"], "rows": r["n_rows"],
            "fields": json.loads(r["fields"]), "currency": r["currency"], "price_basis": r["price_basis"],
            "known_at": r["fetched_at"], "capture_id": (p.get("provenance") or {}).get("capture_id"),
            "raw_sha256": r["raw_sha256"], "raw_verified_by_application": p.get("raw_verified") is True,
            "raw_verification": None if v is None else {"status": v.status, "verification_id": v.verification_id,
                                                        "evidence": v.materialised_relative_path},
            "null_volume": sum(1 for b in bars if b["volume"] is None),
            "zero_volume": sum(1 for b in bars if b["volume"] == "0"),
            "required_return_masks": (p.get("derivation") or {}).get("required_return_masks") or [],
            "matrix_masks": m.get("masks"),
            "package_eligibility": {u: ("ALLOWED" if (e or {}).get("allowed") else "DENIED")
                                    for u, e in ((p.get("provenance") or {}).get("use_eligibility") or {}).items()},
            "application_use": {k: m.get(k) for k in ("research_close_only", "research_ohlc", "execution_backtest",
                                                      "recommendation")},
            "application_reasons": m.get("reasons", {}),
            "reconciliation": [{"peer_series_id": x.peer_series_id, "status": x.status, "overlap": x.overlap_sessions,
                                "equal": x.equal_sessions, "differences": x.differences_total, "lineage": x.lineage}
                               for x in recs if x.candidate_series_id in (r["series_id"], origin)],
            "issues": open_issues})
    return {"label": PC.LABEL, "package_version": PC.PACKAGE_VERSION, "manifest_sha256": PC.PINNED_MANIFEST_SHA256,
            "histories": out,
            "provenance_clarifications": [{"reviewed_service_checkpoint": c.reviewed_service_checkpoint,
                                           "manifest_field_service_git_base_checkpoint":
                                               c.manifest_field_service_git_base_checkpoint,
                                           "reviewed_source_comparison": c.reviewed_source_comparison,
                                           "statement": c.statement} for c in clar],
            "forbidden": ["ohlc_replay", "recommendations", "portfolio_valuation", "orders", "production_backtest"]}


__all__ = ["verify_raw_evidence", "reconcile_sources", "compare_pair", "provenance_clarification",
           "record_provenance_clarification", "candidate_status", "candidate_rows", "CandidateRawVerification",
           "CrossSourceReconciliation", "ProvenanceClarification"]
