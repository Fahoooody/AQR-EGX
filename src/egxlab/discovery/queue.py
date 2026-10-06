"""Persistent discovery queue on the canonical store (append-only ``docs`` records).

``DiscoveryLead`` is the immutable identity; ``LeadStatusEvent`` rows are the history. A lead's current
state is its highest-``seq`` event. Event ids are ``<lead_id>:<seq>`` so replays are idempotent and a
resumed run cannot fork a lead's history. Dedupe: a re-discovered lead whose keys overlap an existing
lead (same origin) creates nothing; any new keys it brings are recorded as an event on the old lead.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.discovery.canon import lead_keys
from egxlab.discovery.models import (DiscoveryLead, Lead, LeadState, LeadStatus, LeadStatusEvent, Limits, TERMINAL, entry_hash)
from egxlab.extract.common import normalize_title

MIN_TITLE_NORM = 12      # shorter normalised titles are too generic for near-duplicate matching


def make_lead_id(origin: C.Origin, primary_key: str) -> str:
    return "ld_" + content_hash({"o": origin.value, "k": primary_key})[:20]


class DiscoveryQueue:
    def __init__(self, store: Store):
        self.store = store

    # ------------------------------------------------------------------ lookup
    def find_by_keys(self, origin: C.Origin, keys: list[str]) -> str | None:
        """lead_id of an existing lead (same origin) sharing any key, either from its own keys or keys merged later."""
        if not keys:
            return None
        ph = ",".join("?" * len(keys))
        row = self.store.conn.execute(
            f"""SELECT json_extract(payload,'$.lead_id') FROM docs
                WHERE kind='DiscoveryLead' AND origin=? AND EXISTS (SELECT 1 FROM json_each(payload,'$.keys') WHERE value IN ({ph}))
                UNION
                SELECT json_extract(e.payload,'$.lead_id') FROM docs e JOIN docs l ON l.kind='DiscoveryLead' AND l.id=json_extract(e.payload,'$.lead_id')
                WHERE e.kind='LeadStatusEvent' AND l.origin=? AND EXISTS (SELECT 1 FROM json_each(e.payload,'$.add_keys') WHERE value IN ({ph}))
                ORDER BY 1 LIMIT 1""", [origin.value, *keys, origin.value, *keys]).fetchone()
        return row[0] if row else None

    def get(self, lead_id: str) -> DiscoveryLead | None:
        return self.store.get(DiscoveryLead, lead_id)

    def events(self, lead_id: str) -> list[LeadStatusEvent]:
        evs = self.store.query(LeadStatusEvent, where="json_extract(payload,'$.lead_id')=?", params=(lead_id,))
        return sorted(evs, key=lambda e: e.seq)

    @staticmethod
    def _fold(events: list[LeadStatusEvent]) -> LeadState:
        last = events[-1]
        return LeadState(last.lead_id, last.status, last.seq, last.attempts, last.next_attempt_at, last.last_error, last.observation_id,
                         last.content_hash, last.duplicate_of, last.lane)

    def state(self, lead_id: str) -> LeadState | None:
        evs = [e for e in self.events(lead_id)]
        # keys-merge events keep the status of the event they follow, so the last event is always authoritative
        return self._fold(evs) if evs else None

    def all_states(self) -> dict[str, LeadState]:
        by: dict[str, list[LeadStatusEvent]] = {}
        for e in self.store.query(LeadStatusEvent):
            by.setdefault(e.lead_id, []).append(e)
        return {lid: self._fold(sorted(evs, key=lambda e: e.seq)) for lid, evs in by.items()}

    def leads(self, *, origin: C.Origin | None = None) -> list[DiscoveryLead]:
        """Leads in insertion order (append-only ``docs`` rowid). Duplicate detection means "an EARLIER lead", which must not
        depend on clock resolution: leads created within one clock tick (common on Windows) would otherwise fall back to id order."""
        rows = self.store.conn.execute("SELECT payload FROM docs WHERE kind=? ORDER BY rowid", (DiscoveryLead.__name__,)).fetchall()
        out = [DiscoveryLead.model_validate_json(r[0]) for r in rows]
        return [x for x in out if origin is None or x.origin == origin]

    # ------------------------------------------------------------------- write
    def add(self, lead: Lead, *, origin: C.Origin, run_id: str, now: datetime, observation_id: str | None) -> tuple[str, bool]:
        """Create a lead unless one with an overlapping key exists. Returns (lead_id, created)."""
        keys = lead_keys(lead.canonical_url, lead.external_ids)
        existing = self.find_by_keys(origin, keys)
        if existing is not None:
            known = self.get(existing)
            have = set(known.keys) if known else set()
            for e in self.events(existing):
                have.update(e.add_keys)
            new_keys = [k for k in keys if k not in have]
            if new_keys:
                self._append(existing, run_id=run_id, now=now, status=None, add_keys=new_keys, note="keys merged from re-discovery")
            return existing, False
        lid = make_lead_id(origin, keys[0])
        rec = DiscoveryLead(
            lead_id=lid, origin=origin, keys=keys, url=lead.url, canonical_url=lead.canonical_url, title=lead.title,
            title_norm=normalize_title(lead.title), kind=lead.kind, source_id=lead.source_id, query=lead.query,
            discovered_at=lead.discovered_at, published_at=lead.published_at, external_ids=lead.external_ids, summary=lead.summary,
            inline=lead.inline, meta=lead.meta, discovery_observation_id=observation_id, run_id=run_id, entry_hash=entry_hash(lead))
        with self.store.tx():
            self.store.put(rec, id_field="lead_id")
            self._append(lid, run_id=run_id, now=now, status=LeadStatus.NEW)
        return lid, True

    def _append(self, lead_id: str, *, run_id: str, now: datetime, status: LeadStatus | None, **kw) -> LeadStatusEvent:
        cur = self.state(lead_id)
        seq = 0 if cur is None else cur.seq + 1
        base = {} if cur is None else dict(attempts=cur.attempts, next_attempt_at=cur.next_attempt_at, last_error=cur.last_error,
                                          observation_id=cur.observation_id, content_hash=cur.content_hash, duplicate_of=cur.duplicate_of, lane=cur.lane)
        st = status or (cur.status if cur else LeadStatus.NEW)
        if status is not None:       # a real transition: carry nothing stale except what the caller passes
            base = dict(attempts=cur.attempts if cur else 0, observation_id=cur.observation_id if cur else None,
                        content_hash=cur.content_hash if cur else None)
        base.update(kw)
        ev = LeadStatusEvent(event_id=f"{lead_id}:{seq:05d}", lead_id=lead_id, seq=seq, status=st, at=now, run_id=run_id, **base)
        self.store.put(ev, id_field="event_id")
        return ev

    def transition(self, lead_id: str, status: LeadStatus, *, run_id: str, now: datetime, **kw) -> LeadStatusEvent:
        return self._append(lead_id, run_id=run_id, now=now, status=status, **kw)

    def fail(self, lead_id: str, error: str, *, retriable: bool, run_id: str, now: datetime, limits: Limits) -> LeadStatusEvent:
        """FAILED with bounded exponential backoff; ``next_attempt_at=None`` once attempts are exhausted or the error is permanent."""
        cur = self.state(lead_id)
        attempts = (cur.attempts if cur else 0) + 1
        nxt = None
        if retriable and attempts < limits.max_attempts:
            nxt = now + timedelta(seconds=min(limits.backoff_base_s * 2 ** (attempts - 1), limits.backoff_cap_s))
        return self._append(lead_id, run_id=run_id, now=now, status=LeadStatus.FAILED, attempts=attempts, next_attempt_at=nxt, last_error=error[:500])

    # ----------------------------------------------------------------- queries
    def pending(self, now: datetime, *, origin: C.Origin, source_ids: set[str] | None = None) -> list[tuple[DiscoveryLead, LeadState]]:
        states = self.all_states()
        out = []
        for lead in self.leads(origin=origin):          # creation order
            if source_ids is not None and lead.source_id not in source_ids:
                continue
            st = states.get(lead.lead_id)
            if st is None or st.status in TERMINAL:
                continue
            if st.status == LeadStatus.FAILED and (st.next_attempt_at is None or st.next_attempt_at > now):
                continue
            out.append((lead, st))
        return out

    def counts(self, *, origin: C.Origin | None = None, source_ids: set[str] | None = None) -> dict[str, int]:
        states = self.all_states()
        c: dict[str, int] = {}
        for lead in self.leads(origin=origin):
            if source_ids is not None and lead.source_id not in source_ids:
                continue
            st = states.get(lead.lead_id)
            if st:
                c[st.status.value] = c.get(st.status.value, 0) + 1
        return c

    def title_duplicate_of(self, lead: DiscoveryLead) -> str | None:
        """An earlier lead of the same origin+kind with the same normalised title that was fetched/extracted/admitted."""
        if len(lead.title_norm) < MIN_TITLE_NORM:
            return None
        states = self.all_states()
        for other in self.leads(origin=lead.origin):
            if other.lead_id == lead.lead_id:
                break                                    # only earlier leads can be the original
            st = states.get(other.lead_id)
            if other.title_norm == lead.title_norm and other.kind == lead.kind and st and st.status in (
                    LeadStatus.FETCHED, LeadStatus.EXTRACTED, LeadStatus.ADMITTED):
                return other.lead_id
        return None

    def content_duplicate_of(self, lead: DiscoveryLead, chash: str) -> str | None:
        """An earlier lead whose fetched content had the same hash."""
        states = self.all_states()
        for other in self.leads(origin=lead.origin):
            if other.lead_id == lead.lead_id:
                break
            st = states.get(other.lead_id)
            if st and st.content_hash == chash and st.status in (LeadStatus.FETCHED, LeadStatus.EXTRACTED, LeadStatus.ADMITTED):
                return other.lead_id
        return None


def lead_to_row(lead: DiscoveryLead, st: LeadState | None) -> dict:
    return {"lead_id": lead.lead_id, "state": st.status.value if st else "?", "kind": lead.kind, "source": lead.source_id, "origin": lead.origin.value,
            "title": lead.title[:80], "url": lead.canonical_url, "attempts": st.attempts if st else 0, "last_error": st.last_error if st else None,
            "lane": st.lane if st else None}
