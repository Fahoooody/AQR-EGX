"""The owner's saved question: what they asked, under which lens, what it points at, and what they concluded.

Two vocabularies, kept apart on purpose, because they answer different questions and a page that merges them into
one badge would misreport both:

* **join** - ``verified_join`` decides whether free text names exactly one security: ``JOINED``, ``AMBIGUOUS`` or
  ``NOT_A_KEY``. Only a 12-character alphanumeric key is even tried, and only an exact-ISIN match joins.
* **pointer** - ``check_ref`` decides whether a stored pointer still reaches a record: ``RESOLVED``, ``NOT_FOUND``
  or ``NOT_CHECKED``. It says nothing about identity quality, only about reachability.

R-36 also keeps this record off the other registers: saving a conclusion validates no strategy, changes no gate
and authorises no trade, and nothing here computes a number. ``identity\\master.py`` stays read-only; this module
only filters what it already returns.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.identity import master as M

JOIN_STATUSES = ("JOINED", "AMBIGUOUS", "NOT_A_KEY")
POINTER_STATUSES = ("RESOLVED", "NOT_FOUND", "NOT_CHECKED")

# The kinds that make up the research address space, by the name each is stored under in `docs`
# (`Store.put` keys on `type(rec).__name__`). The same string-literal style as memory.py's own raw read.
_MEMORY_KINDS = ("ResearchMemoryEntry", "ResearchCampaign", "ProposalRecord", "ExperimentResult", "CritiqueRecord",
                 "TrialRecord", "EvidencePacket")


def verified_join(store: Store, text: str | None, on_date: date) -> tuple[str | None, str]:
    """Join free text to one ``security_id``, or refuse.

    ``master.resolve()`` is text-first: ISIN, then ticker, then name, then a fuzzy suggestion that can auto-resolve
    at a >= 99 score with a clear margin (``master.py:303``). That is right for a search box and wrong for a saved
    record, where a join becomes a ``security_id`` on the row and later reads treat it as fact. So the shape gate
    runs first - a name or a ticker never enters the resolver - and the ``match == "isin"`` filter then refuses even
    a ``RESOLVED`` that arrived by ticker, alias or fuzziness.
    """
    q = (text or "").strip()
    if len(q) != 12 or not q.isalnum():
        return None, "NOT_A_KEY"
    res = M.resolve(store, q, on_date)
    if res.status is M.ResolutionStatus.RESOLVED and res.candidates and all(c.match == "isin" for c in res.candidates):
        return res.security_id, "JOINED"
    if res.status is M.ResolutionStatus.AMBIGUOUS:
        return None, "AMBIGUOUS"
    return None, "NOT_A_KEY"          # unknown on that lens, or a RESOLVED that did not come from an ISIN


def _stored(store: Store, kind: str, ref_id: str) -> bool:
    return store.conn.execute("SELECT 1 FROM docs WHERE kind=? AND id=? LIMIT 1", (kind, ref_id)).fetchone() is not None


def check_ref(store: Store, ref: C.Ref, *, quant_home: Any | None = None) -> str:
    """Is this pointer reachable from here right now?

    Checked where its home is reachable: the main store for ``report``/``security``/``library``/``memory``, the
    separate quant database for ``quant`` - and only if a quant home was handed in. Absent means ``NOT_CHECKED``,
    never ``NOT_FOUND``: saving must not fail because a second file is missing, and showing a pointer must never
    imply a check that did not happen.

    ``ref_digest`` is not re-compared. It pins which version of the record was meant, and the ``docs`` triggers
    (``schema_001.sql:134-137``) refuse UPDATE, so a stored row cannot drift away from the digest recorded against
    it; inventing a fourth status to report an impossible state would only blur the three real ones.
    """
    kind = ref.ref_kind
    if kind == "report":
        return "RESOLVED" if _stored(store, "DailyReport", ref.ref_id) else "NOT_FOUND"
    if kind == "library":
        return "RESOLVED" if _stored(store, "LibraryVersion", ref.ref_id) else "NOT_FOUND"
    if kind == "memory":
        return ("RESOLVED" if any(_stored(store, k, ref.ref_id) for k in _MEMORY_KINDS) else "NOT_FOUND")
    if kind == "security":
        return "RESOLVED" if M.versions_for(store, ref.ref_id) else "NOT_FOUND"
    if kind == "quant":
        if quant_home is None:
            return "NOT_CHECKED"
        return "RESOLVED" if quant_home.get(ref.ref_id) is not None else "NOT_FOUND"
    raise ValueError(f"no pointer check for ref_kind {kind!r}: add a checker, do not report NOT_FOUND for it")
