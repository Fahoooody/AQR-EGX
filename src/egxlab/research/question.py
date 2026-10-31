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

from datetime import date, datetime
from typing import Any, Sequence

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


# --------------------------------------------------------------------------------------------- the write
_REF_KINDS = ("report", "security", "library", "memory", "quant")
_DOC_KIND = {"report": ("DailyReport",), "library": ("LibraryVersion",)}


def _pin(store: Store, kind: str, ref_id: str, as_of_session: date) -> tuple[str, str | None]:
    """What one pointer line can honestly pin from here: the stored row's payload hash (which *is* ``Record.digest()``,
    since ``Store.put`` hashes the same dump), and the security a security line joined to - only when it joined.

    ``docs`` keys on the class name, so the hash lookup is by ``(kind, id)`` exactly as ``Store.get`` reads.
    """
    if kind == "security":
        sid, status = verified_join(store, ref_id, as_of_session)
        if status != "JOINED" or sid is None:
            return "", None                     # unresolved text keeps what the owner typed and pins nothing
        version = M.version_on(store, sid, as_of_session)
        return (version.digest() if version is not None else ""), sid
    if kind == "quant":
        return "", None                         # the second database may move; the id is the whole pin (dep. 7)
    for doc_kind in _DOC_KIND.get(kind, _MEMORY_KINDS):
        row = store.conn.execute("SELECT payload_hash FROM docs WHERE kind=? AND id=? LIMIT 1", (doc_kind, ref_id)).fetchone()
        if row is not None:
            return row[0], None
    return "", None


def _build_refs(store: Store, refs: Sequence[tuple[str, str]], as_of_session: date) -> tuple[list[C.Ref], str | None]:
    """Turn ``[(kind, text), …]`` into pointers, and take the row's ``security_id`` from the joins alone.

    The caller never asserts a ``security_id``: it is whatever ``verified_join`` returns for the security lines. Two
    lines joining to two different securities leave the row unresolved rather than guessed.
    """
    built: list[C.Ref] = []
    joined: list[str] = []
    for kind, ref_id in refs:
        if kind not in _REF_KINDS:
            raise ValueError(f"unknown ref_kind {kind!r}: the five address spaces are {', '.join(_REF_KINDS)}")
        digest, sid = _pin(store, kind, ref_id, as_of_session)
        built.append(C.Ref(ref_kind=kind, ref_id=ref_id, ref_digest=digest))
        if sid is not None:
            joined.append(sid)
    distinct = set(joined)
    return built, (joined[0] if len(distinct) == 1 else None)


def _same_fact(a: C.SavedQuestion, b: C.SavedQuestion) -> bool:
    """A second identical question is the same fact - which is why the thread id is derived from the content and no
    client submission token is needed. A ledger fill would be a different story; a repeat of these five fields is not."""
    return (a.conclusion == b.conclusion and a.disposition == b.disposition and a.disposition_reason == b.disposition_reason
            and a.refs == b.refs and a.security_id == b.security_id)


def save(store: Store, *, question: str, as_of_session: date, conclusion: str, disposition: str, origin: C.Origin,
         refs: Sequence[tuple[str, str]] = (), disposition_reason: str = "") -> tuple[bool, str, C.SavedQuestion]:
    """Append the next revision of this question's thread, or report that nothing changed.

    The head revision is read and the row written inside one transaction, so a restart cannot interleave two
    ``@r2``. ``Store.put`` then decides the retry case on the payload hash (``store.py:177-181``): identical content
    is one row, and the caller gets the stored record back rather than a second copy.
    """
    built, security_id = _build_refs(store, refs, as_of_session)
    thread = C.question_thread_id(question, as_of_session, origin)
    with store.tx():
        head = latest(store, thread)
        revision = 1 if head is None else head.revision + 1
        record = C.SavedQuestion(
            record_key=f"{thread}@r{revision}", thread_id=thread, revision=revision,
            amends=None if head is None else head.record_key, question=question, as_of_session=as_of_session,
            security_id=security_id, refs=tuple(built), conclusion=conclusion, disposition=disposition,
            disposition_reason=disposition_reason, origin=origin)
        if head is not None and _same_fact(head, record):
            return True, (f"Already recorded as {head.record_key}: this question, lens, conclusion and pointers are "
                          "one fact, so the thread shows what is already stored."), head
        newly = store.put(record, id_field="record_key")
    if not newly:
        return True, f"Already recorded as {record.record_key}.", record
    if revision == 1:
        return True, f"Recorded as {record.record_key}.", record
    return True, (f"Recorded as {record.record_key}. Revision {revision} sits beside {record.amends}, "
                  "which stays readable and unchanged."), record


# --------------------------------------------------------------------------------------------- the reads
def revisions_with_stamp(store: Store, thread_id: str) -> list[tuple[C.SavedQuestion, datetime]]:
    """Every revision of one thread beside the ``docs.recorded_at`` it was inserted with, oldest revision first. The
    stamp is a column, not a payload field, so it travels beside the record rather than being copied into it."""
    rows = store.conn.execute("SELECT payload, recorded_at FROM docs WHERE kind='SavedQuestion' "
                              "AND json_extract(payload,'$.thread_id')=?", (thread_id,)).fetchall()
    return sorted(((C.SavedQuestion.model_validate_json(p), datetime.fromisoformat(r)) for p, r in rows),
                  key=lambda t: t[0].revision)


def revisions(store: Store, thread_id: str) -> list[C.SavedQuestion]:
    """Every revision of one thread, oldest first - the history the detail view prints."""
    return [r for r, _stamp in revisions_with_stamp(store, thread_id)]


def latest(store: Store, thread_id: str) -> C.SavedQuestion | None:
    v = revisions(store, thread_id)
    return v[-1] if v else None


def list_latest(store: Store) -> list[tuple[C.SavedQuestion, datetime]]:
    """One entry per thread - its latest revision, newest recording first - beside the ``docs.recorded_at`` the list
    prints as "Recorded when". That stamp is a column filled at insert (``store.py:184``), not a payload field, so it
    travels beside the record instead of being duplicated inside it. The reduce is ``memory.py:227-234``'s."""
    rows = store.conn.execute("SELECT payload, recorded_at FROM docs WHERE kind='SavedQuestion' ORDER BY recorded_at, id")
    heads: dict[str, tuple[C.SavedQuestion, datetime]] = {}
    for payload, recorded in rows:
        rec = C.SavedQuestion.model_validate_json(payload)
        current = heads.get(rec.thread_id)
        if current is None or rec.revision > current[0].revision:
            heads[rec.thread_id] = (rec, datetime.fromisoformat(recorded))
    return sorted(heads.values(), key=lambda t: (t[1], t[0].thread_id), reverse=True)
