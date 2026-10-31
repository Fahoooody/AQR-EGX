"""The owner's saved questions served through the local API (T-023).

Reads change nothing: each pointer is checked where its home is reachable, and the join is re-run with
``verified_join`` over the text the owner typed, so the served state is measured now rather than repeated from a
write-time answer. The two vocabularies stay in separate fields - ``join_status`` says what the free text resolved to,
``pointer_status`` says whether a record is reachable - and a pointer that never became an identity is
``NOT_CHECKED``, not ``NOT_FOUND``, because there was nothing to look up.

The one write appends a revision and computes nothing: no price, weight or metric is derived here (R-19 stays unused),
no gate is touched and no approval or order follows (R-36)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from pydantic import ValidationError

from egxlab import contracts as C
from egxlab.api import contracts as A
from egxlab.api.service import NotFound, ReadService
from egxlab.db.store import IdempotencyConflict, Store, WriterLocked
from egxlab.identity import master as M
from egxlab.research import question as Q

SAVED_SENTENCE = "Saved as your conclusion. It does not validate a strategy, change any gate, or authorise trading."
SAVED_EFFECT = ("Nothing else changed: no report, gate, approval or order was touched and no number was computed. The "
                "record is listed under Saved questions.")
# ``ui.actions.LOCKED_MSG`` in shape, its last clause restated: that one thanks a client submission id, and this record
# carries none (extra="forbid" refuses it), so what makes a retry safe here is the thread derived from the question.
LOCKED_MSG = ("The daily job (or another writer) holds the database write lock. Nothing was saved. Wait for it to finish "
              "and submit again; the same question, lens and origin land on the same thread, so the retry cannot "
              "duplicate the record.")
NO_QUANT_NOTE = "This pointer was not checked because no quant home is configured."
NO_JOIN_NOTE = "Free text, not a resolved identity: nothing was looked up here. The join line carries this state."
NOT_STORED_NOTE = "No such record is stored in this home."
NOT_IN_REGISTER_NOTE = "No such experiment in this home's quant register."


class Questions:
    """One home's saved questions. ``quant`` is the workbench register - a second database - and a pointer into it is
    only checked when that file is actually there: an absent register is ``NOT_CHECKED``, never a missing record."""

    def __init__(self, svc: ReadService, quant: Any | None, origin: C.Origin):
        self.svc = svc
        self.quant = quant
        self.origin = origin

    def _quant_home(self) -> Any | None:
        return self.quant if self.quant is not None and self.quant.db.exists() else None

    def _allowed(self) -> set[str]:
        return {o.value for o in self.svc.origins}

    # ------------------------------------------------------------------- one record, projected for the page
    def _ref_row(self, s: Store, ref: C.Ref, rec: C.SavedQuestion, qh: Any | None) -> A.SavedQuestionRefRow:
        if ref.ref_kind == "security":
            sid, joined = Q.verified_join(s, ref.ref_id, rec.as_of_session)
            if joined == "JOINED" and sid is not None:
                status = Q.check_ref(s, C.Ref(ref_kind="security", ref_id=sid))
                note = "" if status == "RESOLVED" else NOT_STORED_NOTE
            else:
                status, note = "NOT_CHECKED", NO_JOIN_NOTE
            return A.SavedQuestionRefRow(ref_kind=ref.ref_kind, ref_id=ref.ref_id, ref_digest=ref.ref_digest,
                                         pointer_status=status, pointer_note=note)
        status = Q.check_ref(s, ref, quant_home=qh)
        note = ("" if status == "RESOLVED" else NO_QUANT_NOTE if status == "NOT_CHECKED" else
                NOT_IN_REGISTER_NOTE if ref.ref_kind == "quant" else NOT_STORED_NOTE)
        return A.SavedQuestionRefRow(ref_kind=ref.ref_kind, ref_id=ref.ref_id, ref_digest=ref.ref_digest,
                                     pointer_status=status, pointer_note=note)

    def _join(self, s: Store, rec: C.SavedQuestion) -> tuple[str | None, str, str | None]:
        """(join status, what to print beside it, the name the key joined to).

        A stored ``security_id`` can only have come from a join, so it answers first. Otherwise the security lines are
        re-filtered: two lines naming two different securities is an ambiguity about *this row*, even though each key
        on its own resolves.
        """
        if rec.security_id:
            v = M.version_on(s, rec.security_id, rec.as_of_session)
            label = (v.name_en or v.name_ar or v.ticker) if v is not None else None
            note = ("Joined from the exact 12-character key you typed." if v is not None else
                    "Joined to this identity, but no version of it is valid on this lens.")
            return "JOINED", note, label
        lines = [r for r in rec.refs if r.ref_kind == "security"]
        if not lines:
            return None, "", None
        out = [Q.verified_join(s, r.ref_id, rec.as_of_session) for r in lines]
        joined = {sid for sid, status in out if status == "JOINED" and sid is not None}
        if any(status == "AMBIGUOUS" for _sid, status in out) or len(joined) > 1:
            return ("AMBIGUOUS", "More than one security answers these keys on this lens, so nothing joined.", None)
        return "NOT_A_KEY", "Only an exact 12-character key joins a security; a ticker or a name stays your text.", None

    def _row(self, s: Store, rec: C.SavedQuestion, recorded_at: datetime, qh: Any | None) -> A.SavedQuestionRow:
        status, note, label = self._join(s, rec)
        return A.SavedQuestionRow(thread_id=rec.thread_id, record_key=rec.record_key, revision=rec.revision,
                                  amends=rec.amends, question=rec.question, as_of_session=rec.as_of_session,
                                  conclusion=rec.conclusion, disposition=rec.disposition,
                                  disposition_reason=rec.disposition_reason, origin=rec.origin.value,
                                  recorded_at=recorded_at, security_id=rec.security_id, security_label=label,
                                  join_status=status, join_note=note,
                                  # The page prints this sentence rather than owning it: one author, so the words the
                                  # owner reads about what the record does not do cannot drift from the route's.
                                  effect_note=SAVED_SENTENCE,
                                  refs=[self._ref_row(s, r, rec, qh) for r in rec.refs])

    # --------------------------------------------------------------------------------------------- the reads
    def list_questions(self) -> A.SavedQuestionList:
        allowed = self._allowed()
        qh = self._quant_home()
        with self.svc.store() as s:
            heads = Q.list_latest(s)
            rows = [self._row(s, r, at, qh) for r, at in heads if r.origin.value in allowed]
        return A.SavedQuestionList(questions=rows, excluded_other_origin=len(heads) - len(rows))

    def detail(self, thread_id: str) -> A.SavedQuestionDetail:
        """The head revision plus its whole history - ``record_key`` carries ``@`` so it cannot ride in the address."""
        allowed = self._allowed()
        qh = self._quant_home()
        with self.svc.store() as s:
            hist = Q.revisions_with_stamp(s, thread_id)
            if not hist or hist[-1][0].origin.value not in allowed:
                raise NotFound(f"question thread {thread_id} is not stored in this home (or belongs to another "
                               "data origin)")
            rows = [self._row(s, r, at, qh) for r, at in hist]
        return A.SavedQuestionDetail(question=rows[-1], history=rows)

    # --------------------------------------------------------------------------------------------- the write
    def record(self, p: A.SavedQuestionIn) -> tuple[bool, str]:
        def go(s: Store) -> tuple[bool, str]:
            ok, msg, _rec = Q.save(s, question=p.question, as_of_session=p.as_of_session, conclusion=p.conclusion,
                                   disposition=p.disposition, origin=self.origin,
                                   refs=[(r.ref_kind, r.ref_id) for r in p.refs],
                                   disposition_reason=p.disposition_reason)
            return ok, (f"{msg} {SAVED_SENTENCE}" if ok else msg)
        return self._write(go)

    def _write(self, go: Callable[[Store], tuple[bool, str]]) -> tuple[bool, str]:
        """The same writer-lock discipline as the ledger actions, restated because this record has no submission id."""
        try:
            store = Store.open(self.svc.settings.db_path)
        except WriterLocked as e:
            return False, f"{LOCKED_MSG} ({e})"
        try:
            return go(store)
        except (ValueError, ValidationError, IdempotencyConflict) as e:
            return False, f"Refused: {e}"
        finally:
            store.close()
