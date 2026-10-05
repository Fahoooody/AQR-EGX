"""Discovery runner: adapters -> queue -> bounded, resumable fetch/extract/admit, plus the ``discover`` CLI.

Pipeline per lead: NEW -> FETCHED -> EXTRACTED -> ADMITTED | REJECTED | DUPLICATE | FAILED.
Everything durable lives in the store, so an interrupted run is continued by any later run: leads are
found by key (never duplicated) and pending leads are resumed from their last recorded state.
Retrieved text is data: nothing here executes, follows or obeys it.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path

from egxlab import contracts as C
from egxlab.contracts import canonical_json, content_hash
from egxlab.db.store import Store
from egxlab.discovery.adapters import BaseAdapter, default_adapters, resolve_adapter
from egxlab.discovery.models import (EVIDENCE_KINDS, BodyTooLarge, DiscoveryLead, DiscoveryReport, FetchError, FetchResult, LeadState,
                                     LeadStatus, Limits, ParseError, RobotsDisallowed, entry_dict)
from egxlab.discovery.queue import DiscoveryQueue, lead_to_row
from egxlab.discovery.transport import BudgetExhausted, FixtureTransport, HttpTransport, RecordingTransport, Transport
from egxlab.extract.common import ExtractedDocument, ExtractError, make_observation
from egxlab.extract.html import extract_html
from egxlab.extract.pdf import extract_pdf
from egxlab.ingest.sources import SourceStatus
from egxlab.news import ingest_document

ROOT = Path(__file__).resolve().parents[3]
FETCH_PV = "discovery/fetch/1"
LEAD_PV = "discovery/lead-entry/1"


def _obs_with(obs: C.SourceObservation, **kw) -> C.SourceObservation:
    return C.SourceObservation(**{**obs.model_dump(), **kw})


def _discovery_observation(res: FetchResult, a: BaseAdapter, origin: C.Origin, query: str) -> C.SourceObservation:
    obs = make_observation(res.body, kind="discovery", origin=origin, source_id=a.source_id, source_identity=a.source_identity, fetched_at=res.fetched_at,
                           parser_version=a.parser_version, source_url=res.final_url, retention_basis=a.retention_basis, discriminator=f"{origin.value}|{res.requested_url}",
                           notes=f"discovery listing for query {query!r}; publication time not stated for the listing as a whole")
    return _obs_with(obs, response_status=res.status)


def _queries_for(a: BaseAdapter, queries: Sequence[str] | Mapping[str, Sequence[str]]) -> list[str]:
    if isinstance(queries, Mapping):
        return list(queries.get(a.source_id, []))
    return list(queries)


def run_discovery(store: Store, adapters: Sequence[BaseAdapter] | Mapping[str, BaseAdapter], transport: Transport,
                  queries: Sequence[str] | Mapping[str, Sequence[str]], *, limits: Limits | None = None, now: datetime,
                  run_id: str | None = None, since: datetime | None = None) -> DiscoveryReport:
    limits = limits or Limits()
    ads = list(adapters.values()) if isinstance(adapters, Mapping) else list(adapters)
    by_id = {a.source_id: a for a in ads}
    origin = transport.origin
    rid = run_id or "disc_" + content_hash({"now": now.isoformat(), "a": sorted(by_id), "q": queries if isinstance(queries, Mapping) else list(queries), "o": origin.value})[:16]
    report = DiscoveryReport(run_id=rid)
    if not store.start_run(rid, "discovery", as_of=now):
        report.skipped_complete = True            # a COMPLETE run id is never repeated
        return report
    rt = RecordingTransport(transport, limits)
    queue = DiscoveryQueue(store)

    def note(source_id: str, status: LeadStatus) -> None:
        report.states[status.value] = report.states.get(status.value, 0) + 1
        report.bump(source_id, status.value)

    # ---------------------------------------------------------------- phase 1: discover
    for a in ads:
        if origin == C.Origin.REAL and a.status == SourceStatus.DISABLED:
            report.errors.append({"source": a.source_id, "error": f"adapter is DISABLED ({a.terms_note}); it runs only against fixtures"})
            continue
        for q in _queries_for(a, queries):
            leads: list = []
            try:
                leads = a.discover(rt, q, since, limits.max_leads)
            except BudgetExhausted as e:
                report.budget_exhausted = True
                report.errors.append({"source": a.source_id, "query": q, "error": str(e)})
            except (FetchError, ParseError, ValueError) as e:       # incl. FixtureMissing, robots, oversize, bad format
                report.errors.append({"source": a.source_id, "query": q, "error": f"{type(e).__name__}: {e}"})
            obs_by_url: dict[str, str] = {}
            fetched = rt.drain()
            with store.tx():
                for r in fetched:
                    o = _discovery_observation(r, a, origin, q)
                    store.put_observation(o)
                    obs_by_url[r.requested_url] = o.observation_id
            for lead in leads:
                if report.leads_created >= limits.max_leads:
                    report.leads_deferred += 1
                    continue
                _, created = queue.add(lead, origin=origin, run_id=rid, now=now, observation_id=obs_by_url.get(lead.via))
                if created:
                    report.leads_created += 1
                    report.bump(a.source_id, "created")
                    note(a.source_id, LeadStatus.NEW)
                else:
                    report.leads_known += 1
                    report.bump(a.source_id, "known")

    # ----------------------------------------------------------- phase 2: process pending
    for lead, st in queue.pending(now, origin=origin, source_ids=set(by_id)):
        a = by_id[lead.source_id]
        try:
            _process(store, queue, rt, a, lead, st, origin=origin, run_id=rid, now=now, limits=limits, note=note)
        except BudgetExhausted:
            report.budget_exhausted = True           # leave the lead as it is; a later run resumes it
        except Exception as e:                       # one broken lead must not stop the batch; recorded, never silent
            report.errors.append({"source": lead.source_id, "lead": lead.lead_id, "error": f"internal {type(e).__name__}: {e}"})
            queue.fail(lead.lead_id, f"internal {type(e).__name__}: {e}", retriable=False, run_id=rid, now=now, limits=limits)
            note(lead.source_id, LeadStatus.FAILED)

    # per-lead fetch observations are written inside _process; anything left in the recorder (discovery of fetched pages) is already stored
    report.requests, report.bytes = rt.requests, rt.bytes
    report.queue_states = queue.counts(origin=origin, source_ids=set(by_id))
    store.finish_run(rid, "COMPLETE", report.to_dict())
    return report


def _evidence_lane(a: BaseAdapter, lead: DiscoveryLead, origin: C.Origin) -> bool:
    """Issuer linking / EvidenceClaims only for news+disclosure leads from fixtures or CERTIFIED real sources."""
    return lead.kind in EVIDENCE_KINDS and (origin != C.Origin.REAL or a.status == SourceStatus.CERTIFIED)


def _inline_document(lead: DiscoveryLead, a: BaseAdapter, origin: C.Origin) -> ExtractedDocument:
    raw = canonical_json(entry_dict(lead.title, lead.canonical_url, lead.published_at, lead.summary, lead.external_ids)).encode()
    text = "\n".join(x for x in (lead.title, lead.summary) if x)
    obs = make_observation(raw, kind="lead", origin=origin, source_id=a.source_id, source_identity=a.source_identity, fetched_at=lead.discovered_at,
                           parser_version=LEAD_PV, published_at=lead.published_at, source_url=lead.url, retention_basis=a.retention_basis,
                           discriminator=lead.lead_id, notes=None if lead.published_at else "listing states no publication date")
    return ExtractedDocument(obs, lead.title, text, None, (), (), {"lead_id": lead.lead_id})


def _extract(res: FetchResult, lead: DiscoveryLead, a: BaseAdapter, origin: C.Origin) -> ExtractedDocument:
    kw = dict(origin=origin, source_id=a.source_id, source_identity=a.source_identity, fetched_at=res.fetched_at, source_url=res.final_url,
              retention_basis=a.retention_basis)
    ct = res.content_type
    if "pdf" in ct or res.body[:5] == b"%PDF-":
        doc = extract_pdf(res.body, **kw)
    elif "html" in ct or "xhtml" in ct:
        doc = extract_html(res.body, **kw)
    else:
        raise ExtractError(f"unsupported content type {ct or 'unknown'!r} for an evidence page")
    # one observation per fetch: the id is made lead-specific so two leads serving identical bytes never collide
    upd: dict = {"response_status": res.status,
                 "observation_id": doc.observation.observation_id.rsplit("_", 1)[0] + "_" + content_hash({"o": doc.observation.observation_id, "lead": lead.lead_id})[:24]}
    if doc.observation.published_at is None and lead.published_at is not None:      # the listing itself stated the date
        upd.update(published_at=lead.published_at, notes=f"{doc.observation.notes or ''}; published_at stated by the {a.source_id} listing".strip("; "))
    return dataclasses.replace(doc, observation=_obs_with(doc.observation, **upd))


def _process(store: Store, queue: DiscoveryQueue, rt: RecordingTransport, a: BaseAdapter, lead: DiscoveryLead, st: LeadState, *,
             origin: C.Origin, run_id: str, now: datetime, limits: Limits, note) -> None:
    lid = lead.lead_id
    kw = dict(run_id=run_id, now=now)

    def go(status: LeadStatus, **extra) -> None:
        queue.transition(lid, status, **kw, **extra)
        note(lead.source_id, status)

    if st.status == LeadStatus.EXTRACTED:                     # crashed after ingest, before the final transition
        go(LeadStatus.ADMITTED, lane=st.lane)
        return
    if st.status != LeadStatus.FETCHED:
        dup = queue.title_duplicate_of(lead)
        if dup:
            go(LeadStatus.DUPLICATE, duplicate_of=dup, note="near-duplicate normalised title")
            return
    evidence = _evidence_lane(a, lead, origin)
    doc: ExtractedDocument | None = None
    obs_id = lead.discovery_observation_id
    if lead.inline:
        chash = lead.entry_hash
        if evidence:
            doc = _inline_document(lead, a, origin)
            obs_id = doc.observation.observation_id
        with store.tx():
            if doc:
                store.put_observation(doc.observation)
            if st.status != LeadStatus.FETCHED:
                queue.transition(lid, LeadStatus.FETCHED, **kw, observation_id=obs_id, content_hash=chash)
        if st.status != LeadStatus.FETCHED:
            note(lead.source_id, LeadStatus.FETCHED)
    else:
        try:
            res = rt.get(lead.url, headers={"Accept": "text/html, application/pdf;q=0.9, */*;q=0.1"}, respect_robots=True)
        except (RobotsDisallowed, BodyTooLarge) as e:
            go(LeadStatus.REJECTED, last_error=e.reason)
            return
        except FetchError as e:
            queue.fail(lid, e.reason, retriable=e.retriable, run_id=run_id, now=now, limits=limits)
            note(lead.source_id, LeadStatus.FAILED)
            return
        if not res.ok:
            queue.fail(lid, f"http_{res.status}", retriable=res.status == 429 or res.status >= 500, run_id=run_id, now=now, limits=limits)
            note(lead.source_id, LeadStatus.FAILED)
            return
        raw_obs = _obs_with(make_observation(res.body, kind="fetch", origin=origin, source_id=a.source_id, source_identity=a.source_identity,
                                             fetched_at=res.fetched_at, parser_version=FETCH_PV, source_url=res.final_url,
                                             retention_basis=a.retention_basis, discriminator=lid), response_status=res.status)
        chash, obs_id, reject = raw_obs.content_hash, raw_obs.observation_id, None
        if evidence:
            try:
                doc = _extract(res, lead, a, origin)
                obs_id = doc.observation.observation_id
            except ExtractError as e:
                reject = f"extraction_failed: {e}"
        with store.tx():
            store.put_observation(doc.observation if doc else raw_obs)
            if st.status != LeadStatus.FETCHED:
                queue.transition(lid, LeadStatus.FETCHED, **kw, observation_id=obs_id, content_hash=chash)
        if st.status != LeadStatus.FETCHED:
            note(lead.source_id, LeadStatus.FETCHED)
        if reject:
            go(LeadStatus.REJECTED, last_error=reject)
            return
    dup = queue.content_duplicate_of(lead, chash)
    if dup:
        go(LeadStatus.DUPLICATE, duplicate_of=dup, note="identical content hash")
        return
    if evidence and doc is not None:
        n = len(ingest_document(store, doc))                  # issuer linking; claims only for linked securities
        go(LeadStatus.EXTRACTED, lane="evidence", note=f"claims={n}")
        go(LeadStatus.ADMITTED, lane="evidence", note=f"claims={n}")
    else:
        why = "research lead only: no issuer claims" if lead.kind not in EVIDENCE_KINDS else f"source {a.status.value}: no automatic evidence for real origin"
        go(LeadStatus.EXTRACTED, lane="research_lead", note=why)
        go(LeadStatus.ADMITTED, lane="research_lead", note=why)


# ------------------------------------------------------------------------------------- CLI
def _open_store(path: str | None) -> Store:
    if path:
        return Store.open(path)
    from egxlab.config import load_settings
    return Store.open(load_settings().db_path)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="egxlab discover", description="Source Scout discovery queue (leads only; nothing is trusted).")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="discover leads from one source and process the queue within a bounded budget")
    r.add_argument("--source", required=True, help="source id or prefix, e.g. openalex, arxiv, gdelt, github, rss")
    r.add_argument("--query", action="append", required=True, help="search text / 'owner/repo' / feed URL (repeatable)")
    g = r.add_mutually_exclusive_group()
    g.add_argument("--live", action="store_true", help="real network (origin REAL)")
    g.add_argument("--fixtures", metavar="DIR", help="replay recorded responses (origin FIXTURE); default fixtures/http")
    r.add_argument("--max-leads", type=int, default=Limits.max_leads)
    r.add_argument("--max-fetches", type=int, default=Limits.max_fetches)
    r.add_argument("--max-bytes", type=int, default=Limits.max_bytes)
    r.add_argument("--since", help="ISO date; skip leads published earlier")
    r.add_argument("--run-id")
    r.add_argument("--store", help="canonical store path (default: configured data home)")
    q = sub.add_parser("queue", help="list queued leads")
    q.add_argument("--state", choices=[s.value for s in LeadStatus])
    q.add_argument("--store")
    a = p.parse_args(argv)
    if a.cmd == "queue":
        with _open_store(a.store) as store:
            qu = DiscoveryQueue(store)
            states = qu.all_states()
            rows = [lead_to_row(lead, states.get(lead.lead_id)) for lead in qu.leads()]
            rows = [x for x in rows if not a.state or x["state"] == a.state]
            for x in rows:
                print(json.dumps(x, ensure_ascii=False))
            print(json.dumps({"total": len(rows)}))
        return 0
    try:
        adapter = resolve_adapter(a.source)
    except KeyError as e:
        print(e.args[0], file=sys.stderr)
        return 2
    if a.live and not adapter.runnable_live:
        print(f"{adapter.source_id} is {adapter.status.value}: it runs only against fixtures (--fixtures).", file=sys.stderr)
        return 2
    transport: Transport = HttpTransport() if a.live else FixtureTransport(a.fixtures or ROOT / "fixtures" / "http")
    since = datetime.fromisoformat(a.since).replace(tzinfo=timezone.utc) if a.since else None
    limits = Limits(max_leads=a.max_leads, max_fetches=a.max_fetches, max_bytes=a.max_bytes)
    with _open_store(a.store) as store:
        rep = run_discovery(store, [adapter], transport, a.query, limits=limits, now=datetime.now(timezone.utc), run_id=a.run_id, since=since)
    print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
