"""Rule-first event tagging on captured documents.

No model and no judgement: every tag names the rule that fired, the phrases it fired on, and the sentence
those phrases share. Attribution (which security) and status (what stage the event reached) stay in
separate fields, because a document routinely carries one without the other — an EGX announcement can
name the issuer perfectly and give no date, or state an ex-date for a company we cannot match.

Two decisions are deliberate and load-bearing:

* **Status is scoped to the sentence, not to a character window.** An earlier draft used a 120-character
  window and it attached "announced" from one sentence to an unrelated "net profit" mention in the next,
  manufacturing a status the document never stated. A phrase outside the event's sentence is not evidence
  about that event.
* **Deduplication uses only what was known when the tag was written.** A security id learned later changes
  the event key, so the new record *supersedes* the old one; the old row keeps saying UNMATCHED because
  that is what this system knew at the time, and rewriting it would be history edited with hindsight.

One sentence can legitimately carry more than one event ("the Board approved the distribution of free
shares" is both a governance act and a capital action). Both are recorded, each with its own rule id.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

from egxlab import contracts as C
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.identity import master as M
from egxlab.newsdoc import identity as I
from egxlab.newsdoc import records
from egxlab.newsdoc.numbers import detect_period
from egxlab.newsdoc.records import DocumentEvent, EventType, EventStatus, LinkStatus

RULE_VERSION = "newsdoc.events/2"
EXCERPT_WINDOW = 70

# Letter folding comes from the master's own translation table minus its punctuation folding: the master
# throws punctuation away to compare names, but here a full stop is a sentence boundary and a sentence is
# what a status phrase is evidence about. Reusing the master's letters keeps tagging and linking in
# agreement. ``_AR_MAP`` keys are ordinals, so the exclusion test compares ``chr(k)``.
_AR_LETTERS = {k: v for k, v in M._AR_MAP.items() if chr(k) not in "،؛؟٪"}
_SENTENCE_END = re.compile(r"[.!?:;۔؟؛\n]+")
_WS = re.compile(r"\s+")


def fold(text: str) -> str:
    """Comparison form that keeps sentence punctuation: NFKC, casefolded, Arabic letters folded.

    Casefolding is not cosmetic here: without it every English phrase rule silently failed against a
    sentence-initial capital ("Net profit", "The Board of Directors"), while Arabic kept working because
    it has no case — the kind of one-sided bug that makes a rule set look populated but does nothing.
    """
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("&", " and ")
    t = M._TASHKEEL_RE.sub("", t)
    t = t.translate(_AR_LETTERS).casefold()
    return _WS.sub(" ", t).strip()


def _forms(keywords: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """Keyword as published + its folded form, longest first so the most specific phrase wins a tie."""
    out = {(kw, fold(kw)) for kw in keywords}
    return tuple(sorted((f for f in out if f[1]), key=lambda f: (-len(f[1]), f[1])))


# A rule is a set of patterns; a pattern is a set of keyword groups that must all appear *in one
# sentence*. Single-group patterns are plain phrase rules. Groups are alternatives within themselves.
_DIVIDEND = (("توزيع الأرباح", "توزيع أرباح", "توزيع الكوبون", "الأرباح النقدية", "أرباح نقدية", "الكوبون",
              "كوبون", "أحقية", "استحقاق التوزيع"),
             ("dividend", "dividends", "profit distribution", "distribution of profits", "coupon per share",
              "dividend per share", "distribution to shareholders"))
_CAPITAL = (("زيادة رأس المال", "زيادة رأسمال", "تخفيض رأس المال", "أسهم مجانية", "الأسهم المجانية",
             "حقوق أولوية", "تجزئة السهم", "دمج السهم", "تقسيم السهم"),
            ("capital increase", "capital reduction", "bonus shares", "free shares", "rights issue",
             "stock split", "share split", "reverse split", "share consolidation"))
_RESULTS = (("القوائم المالية", "النتائج المالية", "النتائج السنوية", "صافي الربح", "صافي الخسارة",
             "إيرادات النشاط"),
            ("financial statements", "net profit", "net loss", "full year results", "annual results",
             "quarterly results", "revenue for the period"))
_TRADING = (("إيقاف التداول", "وقف التداول", "استئناف التداول", "شريط التداول", "الشطب", "شطب", "منع التداول"),
            ("trading suspension", "suspended", "resumption of trading", "halted", "delisting", "delisted",
             "trading is halted", "no trading"))
_GOV_ACTOR = (("مجلس الإدارة", "الجمعية العامة", "الجمعية العامة العادية", "لجنة المراجعة"),
              ("board of directors", "general assembly", "board", "audit committee", "extraordinary general"))
_GOV_ACTION = (("انعقد", "اجتماع", "انتخاب", "تجديد", "تكوين", "صوتت", "نقلت"),
               ("convened", "election", "renewal", "constituted", "voted", "meeting"))
_GOV_EVENT = (("استقالة", "تعيين", "اعفاء", "إعفاء"), ("resignation", "appointment", "nomination", "removal"))
# An actor plus an approval/recommendation verb is a board act in its own right, not just the subject of
# someone else's sentence — that is the reading Egyptian announcements actually use.
_GOV_VERB = (("اعتمد", "وافق", "أوصى", "قرر", "أقر", "صدق"),
             ("approved", "decided", "resolved", "ratified", "recommended", "has decided"))


def _either(*groups: tuple[str, ...]) -> tuple[str, ...]:
    """Flatten several keyword tuples into one alternative group: any member satisfies it."""
    return tuple(word for group in groups for word in group)


# A rule is a set of patterns; a pattern is a set of keyword groups that must all appear in the SAME
# sentence. Most rules are one pattern of one group (any phrase, either language). Governance needs
# three: an action noun on its own, or an actor noun together with a decision verb, or an actor noun
# together with a meeting/election noun — because "board of directors" as the subject of somebody
# else's dividend sentence is not a separate governance event.
_PATTERNS = (
    ("ev.dividend.v2", EventType.DIVIDEND, ((_either(*_DIVIDEND),),)),
    ("ev.capital_action.v2", EventType.CAPITAL_ACTION, ((_either(*_CAPITAL),),)),
    ("ev.results.v2", EventType.RESULTS, ((_either(*_RESULTS),),)),
    ("ev.trading_status.v2", EventType.TRADING_STATUS, ((_either(*_TRADING),),)),
    ("ev.governance.v2", EventType.GOVERNANCE, (
        (_either(*_GOV_EVENT),),
        (_either(*_GOV_ACTOR), _either(*_GOV_VERB)),
        (_either(*_GOV_ACTOR), _either(*_GOV_ACTION)),
    )),
)


def _prep_rule(rule):
    rule_id, event_type, patterns = rule
    # Each rule has patterns; each pattern has groups; each group is a flat tuple of alternative keywords.
    return rule_id, event_type, tuple(tuple(_forms(tuple(group)) for group in pattern) for pattern in patterns)


TYPE_RULES = tuple(_prep_rule(r) for r in _PATTERNS)

# Priority order, not proximity order: within one sentence, a withdrawal phrase outranks an approval
# phrase, which is the conservative reading of an announcement that mentions both.
_STATUS_PATTERNS = (
    (EventStatus.WITHDRAWN, (("إلغاء", "إيقاف تنفيذ", "تأجيل"),
                             ("withdrawn", "withdrew", "withdraw", "cancel", "cancelled", "canceled", "deferred",
                              "postponed"))),
    (EventStatus.EFFECTIVE, (("تنفيذ", "استحقاق", "أحقية", "اعتباراً من تاريخ", "بدء التداول"),
                             ("ex-date", "record date", "effective date", "payable", "redemption date", "as of"))),
    (EventStatus.APPROVED, (("اعتمد", "وافق", "الموافقة", "موافقة", "اعتماد", "أقر", "صدق"),
                            ("approved", "approval", "ratified", "endorsed"))),
    (EventStatus.ANNOUNCED, (("أوصى", "يوصي", "توصية", "مقترح", "أعلن", "إعلان"),
                             ("recommend", "recommends", "proposal", "proposed", "announc"))),
)
STATUS_RULES = tuple((st, _forms(_either(*kw))) for st, kw in _STATUS_PATTERNS)


@dataclass(frozen=True)
class TagHit:
    rule_id: str
    event_type: EventType
    keyword: str            # as published, not the folded form
    status: EventStatus
    status_basis: str       # how the status was decided, always readable
    position: int           # offset in the comparison text, for the sentence lookup
    sentence: str           # the folded sentence the rule fired on — what both keyword and status share
    excerpt: str


@dataclass(frozen=True)
class TagResult:
    events: tuple[DocumentEvent, ...]
    hits: tuple[TagHit, ...]
    link: I.LinkOutcome | None
    deduplicated: tuple[tuple[str, str, str], ...]   # (event_key, surviving event_id, this observation_id)
    reason: str

    @property
    def tagged_security_ids(self) -> tuple[str, ...]:
        return tuple(sorted({e.security_id for e in self.events if e.security_id}))


def _sentences(folded: str) -> tuple[tuple[int, int], ...]:
    spans, start = [], 0
    for m in _SENTENCE_END.finditer(folded):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(folded)))
    return tuple((a, b) for a, b in spans if folded[a:b].strip())


def _group_match(group: tuple[tuple[str, str], ...], lo: int, hi: int, folded: str) -> tuple[int, str] | None:
    """Earliest alternative in this group within the sentence; ties go to the longer, more specific phrase."""
    best: tuple[int, str, int] | None = None
    for published, form in group:
        idx = folded.find(form, lo, hi)
        if idx < 0:
            continue
        if best is None or (idx, -len(form)) < (best[0], -len(best[2])):
            best = (idx, published, form)
    return (best[0], best[1]) if best else None


def _match_rule(patterns, sents, folded: str):
    """First pattern whose every group appears in one sentence, in document order."""
    for lo, hi in sents:
        for pattern in patterns:
            found = [g for g in (_group_match(grp, lo, hi, folded) for grp in pattern) if g]
            if len(found) == len(pattern):
                position, keyword = min(found)
                return position, keyword, pattern, (lo, hi)
    return None


def _excerpt(original: str, folded: str, published: str, position: int, span: tuple[int, int]) -> str:
    """Evidence a reader can check: the raw window when the phrase is findable verbatim, otherwise the
    comparison-text sentence, plainly labelled so nobody mistakes folded text for the document."""
    try:
        m = re.compile(re.escape(published), re.IGNORECASE).search(original)
    except re.error:
        m = None
    if m:
        lo, hi = max(0, m.start() - EXCERPT_WINDOW), min(len(original), m.end() + EXCERPT_WINDOW)
        return original[lo:hi]
    return "normalized: " + folded[span[0]:span[1]]


def _status_for(folded: str, span: tuple[int, int], sents, hits: int) -> tuple[EventStatus, str]:
    lo, hi = span
    for status, forms in STATUS_RULES:
        near = [(idx, published) for published, form in forms if (idx := folded.find(form, lo, hi)) >= 0]
        if near:
            idx, published = min(near, key=lambda x: (abs(x[0] - lo), -len(x[1])))
            return status, (f"status phrase {published!r} is in the same sentence as the event phrase; rules are "
                            "tried in priority order " + ">".join(s.value for s, _ in STATUS_RULES))
    if hits == 1:
        for status, forms in STATUS_RULES:
            anywhere = [(idx, published) for published, form in forms if (idx := folded.find(form)) >= 0]
            if anywhere:
                idx, published = min(anywhere, key=lambda x: (x[0], -len(x[1])))
                return status, (f"this document has exactly one event phrase, so status phrase {published!r} at offset "
                                f"{idx} (outside the event sentence) was attached to it and recorded as document-level")
        return (EventStatus.UNKNOWN, "no status phrase anywhere in the document; the event stage is unknown, not implied")
    return (EventStatus.UNKNOWN, (f"no status phrase in the event's sentence and this document carries {hits} event "
                                  "phrases; a document-level status would attach to the wrong event, so it stays UNKNOWN"))


def scan(text: str) -> tuple[TagHit, ...]:
    """Every rule that fires on this text, in document order. Deterministic: the same bytes always give
    the same hits, with no model and no threshold to tune."""
    folded = fold(text or "")
    if not folded:
        return ()
    sents = _sentences(folded)
    matched = []
    for rule_id, event_type, patterns in TYPE_RULES:
        hit = _match_rule(patterns, sents, folded)
        if hit:
            position, keyword, _pattern, span = hit
            matched.append((position, rule_id, event_type, keyword, span))
    ordered = sorted(matched, key=lambda h: (h[0], h[1]))
    out = []
    for pos, rid, et, kw, span in ordered:
        status, basis = _status_for(folded, span, sents, len(ordered))
        out.append(TagHit(rule_id=rid, event_type=et, keyword=kw, position=pos, status=status, status_basis=basis,
                          sentence=folded[span[0]:span[1]].strip(), excerpt=_excerpt(text or "", folded, kw, pos, span)))
    return tuple(out)


def event_key(*, event_type: EventType, identity: str, period: str | None) -> str:
    """Which real-world event this tag is about, from tag-time knowledge only."""
    return "ek_" + content_hash({"t": event_type.value, "i": identity, "p": period})[:24]


def _event_id(*, event_key_value: str, event_type: EventType, link_status: LinkStatus, security_id: str | None,
              issuer_id: str | None, event_status: EventStatus, period: str | None, effective_at: datetime | None,
              rule_id: str, origin: C.Origin, doc_key: str | None, observation_id: str) -> str:
    return "de_" + content_hash({"k": event_key_value, "t": event_type.value, "ls": link_status.value,
                                 "s": security_id, "i": issuer_id, "st": event_status.value, "p": period,
                                 "e": effective_at.isoformat() if effective_at else None, "r": rule_id,
                                 "o": origin.value, "d": doc_key, "ob": observation_id})[:24]


def _prior(store: Store, keys: tuple[str, ...], *, as_of: datetime) -> DocumentEvent | None:
    """The event as this system last held it at ``as_of``, seen through every key it is known by.

    An unmatched tag keys on the issuer text; once that text resolves, the tag keys on the security id
    instead. Both keys are searched so the resolved row supersedes the unmatched one rather than orphaning
    it — otherwise the earlier row would keep claiming to be the current state of an event we now attribute
    better. A row that only became available after ``as_of`` is invisible here, so a backfill cannot
    supersede the state that was current at the time.
    """
    rows = [e for key in keys
            for e in store.query(DocumentEvent, where="json_extract(payload,'$.event_key') = ?", params=(key,))
            if e.available_at <= as_of]
    if not rows:
        return None
    return max(rows, key=lambda e: (e.available_at, e.recorded_at, e.event_id))


_SEMANTIC = ("event_type", "link_status", "security_id", "issuer_id", "event_status", "period", "effective_at",
             "rule_id", "rule_version", "origin")


def tag_document(store: Store, *, observation_id: str, text: str, on_date: date, available_at: datetime,
                 recorded_at: datetime, issuer_text: str | None = None, doc_key: str | None = None,
                 origin: C.Origin = C.Origin.FIXTURE, period: str | None = None,
                 effective_at: datetime | None = None, notes: str | None = None) -> TagResult:
    """Tag one captured document: link the issuer as of ``on_date``, then append the events the rules support.

    ``issuer_text`` is never inferred from the body when the caller does not supply it — a document that
    names no issuer is recorded as UNMATCHED rather than matched by a guess taken from a number or a
    mention. ``available_at`` is when this tag became usable; ``recorded_at`` is when the run says it was
    written. The write clock is a third instant and the caller does not supply it: :func:`records.write_clock`
    is read once for the tag run, so a tag re-derived from an old page today carries that page's
    ``available_at`` but today's write clock, and a point-in-time view may not place it before the later of
    the two.
    """
    persisted = records.write_clock()
    hits = scan(text)
    if not hits:
        return TagResult((), (), None, (), "no event rule fired on this text; nothing was tagged and no issuer "
                                          "lookup was attempted, which is a coverage fact rather than a clean bill")

    stated_period, period_note = detect_period(text or "")
    use_period = period or stated_period
    link = I.link(store, issuer_text or "", on_date, record_kind="DocumentEvent",
                  payload={"_observation_id": observation_id, "_doc_key": doc_key,
                           "_rules": [h.rule_id for h in hits], "_issuer_norm": M.normalize_alias(issuer_text or ""),
                           "_period": use_period, "_available_at": available_at.isoformat()},
                  observation_id=observation_id)
    identity = I.identity_component(link)
    # The key this same issuer text would have produced had it stayed unresolved. Searched alongside the
    # live key so a resolution supersedes the unmatched row it replaces.
    norm_query = M.normalize_alias(link.query) if link.security_id else ""

    events: list[DocumentEvent] = []
    deduped: list[tuple[str, str, str]] = []
    for hit in hits:
        key = event_key(event_type=hit.event_type, identity=identity, period=use_period)
        keys = (key,)
        if norm_query:
            keys = (key, event_key(event_type=hit.event_type, identity=f"q:{norm_query}", period=use_period))
        prior = _prior(store, keys, as_of=available_at)
        fields = dict(event_type=hit.event_type, link_status=link.status, security_id=link.security_id,
                      issuer_id=link.issuer_id, event_status=hit.status, period=use_period,
                      effective_at=effective_at, rule_id=hit.rule_id, origin=origin)
        state = {**fields, "rule_version": RULE_VERSION}
        if prior is not None and all(getattr(prior, name) == state[name] for name in _SEMANTIC):
            deduped.append((key, prior.event_id, observation_id))
            events.append(prior)
            continue
        changed = None
        if prior is not None:
            changed = (f"supersedes {prior.event_id} ({prior.event_status.value}"
                       + (f"/{prior.security_id}" if prior.security_id else "/no security id")
                       + f" -> {hit.status.value}" + (f"/{link.security_id}" if link.security_id else "/no security id")
                       + ")")
        event_id = _event_id(event_key_value=key, doc_key=doc_key, observation_id=observation_id, **fields)
        event = DocumentEvent(event_id=event_id, doc_key=doc_key, observation_id=observation_id,
                              event_key=key, rule_version=RULE_VERSION, excerpt=hit.excerpt,
                              available_at=available_at, recorded_at=recorded_at, persisted_at=persisted,
                              supersedes=prior.event_id if prior else None,
                              notes="; ".join(x for x in (notes, f"rule: {hit.rule_id} on {hit.keyword!r}",
                                                           f"status: {hit.status_basis}",
                                                           (f"period note: {period_note}" if period_note else None),
                                                           (f"quarantine: {link.quarantine_id}" if link.quarantine_id else None),
                                                           changed) if x),
                              **fields)
        events.append(records.put_clocked(store, event, id_field="event_id", as_of=available_at.date()))
    return TagResult(tuple(events), hits, link, tuple(deduped),
                     f"{len(hits)} rule(s) fired; issuer '{issuer_text or ''}' -> {link.status.value}"
                     + (f" ({link.security_id})" if link.security_id else "")
                     + (f"; {len(deduped)} tag(s) already held in this state" if deduped else ""))


def visible(store: Store, as_of: datetime, *, security_id: str | None = None) -> tuple[DocumentEvent, ...]:
    """The events the system knew about at ``as_of``, one per event key.

    A superseded row is not shown as the current state, and a row that only became available — or only
    was written — after ``as_of`` never appears, so neither a later correction nor a late backfill can
    leak backwards into an earlier view. ``recorded_at`` is filtered here for the same reason
    ``library.eligible`` filters it (``library.py:575``): a tag whose ``available_at`` was set to a past
    date is not evidence that this system held the tag then. ``usable_at`` is filtered alongside it because
    a re-tag of an old page carries that page's availability and today's write clock, and the later of the
    two is the earliest instant this system may claim to have known the tag.

    Currency follows the ``supersedes`` chain rather than the key, because a resolution *changes* the key
    (the identity component moves from the unresolved query to the security): grouping by ``event_key``
    alone would report one real event twice, once as UNMATCHED and once as MATCHED, and both as current.
    """
    rows = [e for e in store.query(DocumentEvent, security_id=security_id)
            if e.available_at <= as_of and e.usable_at <= as_of]
    superseded = {e.supersedes for e in rows if e.supersedes}
    rows = [e for e in rows if e.event_id not in superseded]
    latest: dict[str, DocumentEvent] = {}
    for e in rows:
        current = latest.get(e.event_key)
        if current is None or (e.available_at, e.recorded_at, e.event_id) > (
                current.available_at, current.recorded_at, current.event_id):
            latest[e.event_key] = e
    return tuple(sorted(latest.values(), key=lambda e: (e.available_at, e.event_key, e.event_id)))


__all__ = ["RULE_VERSION", "EXCERPT_WINDOW", "TYPE_RULES", "STATUS_RULES", "TagHit", "TagResult", "fold", "scan",
           "event_key", "tag_document", "visible"]
