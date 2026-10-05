"""Security master: dated identity versions + Arabic/English aliases.

Names and tickers always resolve *as of a date* through ``SecurityVersion`` rows, never
through today's list. A version is valid on ``d`` iff ``valid_from <= d < valid_to``
(``valid_to`` exclusive, ``None`` = open).

* rename  = close the open version (``valid_to = effective``) and open a new version with
  the same ``security_id``. Older dates keep resolving to the old ticker/name.
* delist  = close the open version and open a ``DELISTED`` version, so the security stays
  resolvable for history/news but leaves ``universe()`` from the effective date on.
* ``add_version`` refuses overlapping versions of one security, so loading today's listing
  can never silently rewrite what was true in the past.

Only ``valid_to`` of an *open* version is ever updated (``security_versions`` has no
append-only trigger); every other change is a new row.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from rapidfuzz import fuzz, process

from egxlab import contracts as C
from egxlab.contracts import canonical_json, utcnow
from egxlab.db.store import IdempotencyConflict, Store

# --------------------------------------------------------------------- normalisation
_ARABIC_RE = re.compile(r"[؀-ۿ]")
_TASHKEEL_RE = re.compile("[ً-ٰٟۖ-ۭ]")  # harakat, dagger alef, Quranic marks
_AR_MAP = str.maketrans({
    "ـ": None,                       # tatweel
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي",
    "ة": "ه",
    **{chr(0x0660 + i): str(i) for i in range(10)},   # Arabic-Indic digits
    **{chr(0x06F0 + i): str(i) for i in range(10)},   # Extended Arabic-Indic digits
    "،": " ", "؛": " ", "؟": " ", "٪": " percent ",
})
_PUNCT_RE = re.compile(r"[^\w\s]|_", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def normalize_alias(text: str) -> str:
    """Canonical comparison form: NFKC, case-folded, Arabic normalised, punctuation -> space."""
    t = unicodedata.normalize("NFKC", text or "")
    t = t.replace("&", " and ")
    t = _TASHKEEL_RE.sub("", t)
    t = t.translate(_AR_MAP)
    t = t.casefold()
    t = _PUNCT_RE.sub(" ", t)
    return _WS_RE.sub(" ", t).strip()


def detect_lang(text: str) -> str:
    return "ar" if _ARABIC_RE.search(text or "") else "en"


# ------------------------------------------------------------------------- results
class ResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    NOT_FOUND = "NOT_FOUND"


@dataclass(frozen=True)
class Candidate:
    security_id: str
    ticker: str
    name: str | None
    match: str            # "isin" | "ticker" | "alias" | "fuzzy"
    score: float = 100.0  # 100 for exact matches; fuzzy similarity otherwise


@dataclass(frozen=True)
class Resolution:
    security_id: str | None
    status: ResolutionStatus
    candidates: tuple[Candidate, ...] = field(default_factory=tuple)
    query: str = ""
    on_date: date | None = None
    reason: str = ""

    @property
    def resolved(self) -> bool:
        return self.status == ResolutionStatus.RESOLVED


class IdentityError(ValueError):
    pass


# ---------------------------------------------------------------------------- writes
def _row_payload(v: C.SecurityVersion) -> str:
    return canonical_json(v.model_dump(mode="json"))


def versions_for(store: Store, security_id: str) -> list[C.SecurityVersion]:
    rows = store.conn.execute("SELECT payload FROM security_versions WHERE security_id=? ORDER BY valid_from", (security_id,))
    return [C.SecurityVersion.model_validate_json(r[0]) for r in rows]


def _overlaps(a_from: date, a_to: date | None, b_from: date, b_to: date | None) -> bool:
    return (b_to is None or a_from < b_to) and (a_to is None or b_from < a_to)


def add_alias(store: Store, security_id: str, alias: str, valid_from: date, valid_to: date | None = None,
              origin: C.Origin = C.Origin.MANUAL, lang: str | None = None) -> bool:
    """Insert one alias row. Returns False if the identical row exists."""
    norm = normalize_alias(alias)
    if not norm:
        raise IdentityError("empty alias")
    cur = store.conn.execute("SELECT valid_to FROM security_aliases WHERE alias_norm=? AND security_id=? AND valid_from=?",
                             (norm, security_id, valid_from.isoformat()))
    row = cur.fetchone()
    if row is not None:
        return False
    store.conn.execute("INSERT INTO security_aliases VALUES (?,?,?,?,?,?,?)",
                       (norm, alias, lang or detect_lang(alias), security_id, valid_from.isoformat(),
                        valid_to.isoformat() if valid_to else None, origin.value))
    return True


def _version_aliases(v: C.SecurityVersion, extra: tuple[str, ...] = ()) -> list[str]:
    out = [v.ticker, *(a for a in (v.isin, v.name_en, v.name_ar) if a), *extra]
    seen, uniq = set(), []
    for a in out:
        n = normalize_alias(a)
        if n and n not in seen:
            seen.add(n)
            uniq.append(a)
    return uniq


def add_version(store: Store, v: C.SecurityVersion, aliases: tuple[str, ...] = ()) -> bool:
    """Insert a SecurityVersion and its aliases (ticker, ISIN, English/Arabic names + ``aliases``).

    Identical re-insert returns False. A different row with the same key, or any date overlap
    with another version of the same security, raises ``IdentityError``.
    """
    with store.tx():
        return _insert_version(store, v, aliases)


def _insert_version(store: Store, v: C.SecurityVersion, aliases: tuple[str, ...] = ()) -> bool:
    """add_version body; caller must hold a transaction."""
    payload = _row_payload(v)
    c = store.conn
    existing = c.execute("SELECT payload FROM security_versions WHERE security_id=? AND valid_from=?",
                         (v.security_id, v.valid_from.isoformat())).fetchone()
    if existing is not None:
        if json.loads(existing[0]) == json.loads(payload):
            return False
        raise IdentityError(f"{v.security_id} already has a different version starting {v.valid_from}")
    for other in versions_for(store, v.security_id):
        if _overlaps(v.valid_from, v.valid_to, other.valid_from, other.valid_to):
            raise IdentityError(f"{v.security_id}: version {v.valid_from}..{v.valid_to} overlaps "
                                f"{other.valid_from}..{other.valid_to}")
    c.execute("INSERT INTO security_versions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
              (v.security_id, v.valid_from.isoformat(), v.valid_to.isoformat() if v.valid_to else None, v.ticker,
               v.isin, v.name_en, v.name_ar, v.status.value, v.origin.value, payload, utcnow().isoformat()))
    for a in _version_aliases(v, aliases):
        add_alias(store, v.security_id, a, v.valid_from, v.valid_to, v.origin)
    return True


def _open_version(store: Store, security_id: str) -> C.SecurityVersion:
    opens = [v for v in versions_for(store, security_id) if v.valid_to is None]
    if len(opens) != 1:
        raise IdentityError(f"{security_id}: expected exactly one open version, found {len(opens)}")
    return opens[0]


def _close_version(store: Store, v: C.SecurityVersion, effective: date) -> None:
    if effective <= v.valid_from:
        raise IdentityError("effective date must be after the open version's valid_from")
    closed = v.model_copy(update={"valid_to": effective})
    store.conn.execute("UPDATE security_versions SET valid_to=?, payload=? WHERE security_id=? AND valid_from=?",
                       (effective.isoformat(), _row_payload(closed), v.security_id, v.valid_from.isoformat()))
    store.conn.execute("UPDATE security_aliases SET valid_to=? WHERE security_id=? AND valid_from=? AND valid_to IS NULL",
                       (effective.isoformat(), v.security_id, v.valid_from.isoformat()))


def rename(store: Store, security_id: str, effective: date, *, ticker: str | None = None, name_en: str | None = None,
           name_ar: str | None = None, origin: C.Origin | None = None, observation_id: str | None = None,
           extra_aliases: tuple[str, ...] = ()) -> C.SecurityVersion:
    """Close the open version at ``effective`` and open a new one (same security_id)."""
    with store.tx():
        old = _open_version(store, security_id)
        new = old.model_copy(update={
            "valid_from": effective, "valid_to": None, "ticker": ticker or old.ticker,
            "name_en": name_en or old.name_en, "name_ar": name_ar or old.name_ar,
            "origin": origin or old.origin, "observation_id": observation_id or old.observation_id})
        _close_version(store, old, effective)
        _insert_version(store, new, extra_aliases)
    return new


def delist(store: Store, security_id: str, effective: date, *, origin: C.Origin | None = None,
           observation_id: str | None = None) -> C.SecurityVersion:
    """Close the open version and open a DELISTED one: history stays resolvable, universe() drops it."""
    with store.tx():
        old = _open_version(store, security_id)
        new = old.model_copy(update={"valid_from": effective, "valid_to": None, "status": C.ListingStatus.DELISTED,
                                     "origin": origin or old.origin, "observation_id": observation_id or old.observation_id})
        _close_version(store, old, effective)
        _insert_version(store, new)
    return new


def set_status(store: Store, security_id: str, effective: date, status: C.ListingStatus, *,
               origin: C.Origin | None = None) -> C.SecurityVersion:
    """Generic status change (e.g. SUSPENDED/LISTED) as close + open."""
    with store.tx():
        old = _open_version(store, security_id)
        new = old.model_copy(update={"valid_from": effective, "valid_to": None, "status": status,
                                     "origin": origin or old.origin})
        _close_version(store, old, effective)
        _insert_version(store, new)
    return new


# ----------------------------------------------------------------------------- reads
def versions_on(store: Store, on_date: date) -> list[C.SecurityVersion]:
    d = on_date.isoformat()
    rows = store.conn.execute(
        "SELECT payload FROM security_versions WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to) ORDER BY security_id", (d, d))
    return [C.SecurityVersion.model_validate_json(r[0]) for r in rows]


def version_on(store: Store, security_id: str, on_date: date) -> C.SecurityVersion | None:
    for v in versions_on(store, on_date):
        if v.security_id == security_id:
            return v
    return None


def universe(store: Store, on_date: date, *, include_suspended: bool = False) -> list[str]:
    """Security ids with a LISTED (optionally also SUSPENDED) version valid on ``on_date``.
    Depends only on versions valid that day, so later renames/delistings never change it."""
    ok = {C.ListingStatus.LISTED} | ({C.ListingStatus.SUSPENDED} if include_suspended else set())
    return sorted({v.security_id for v in versions_on(store, on_date) if v.status in ok})


def _cand(v: C.SecurityVersion, match: str, score: float = 100.0) -> Candidate:
    return Candidate(v.security_id, v.ticker, v.name_en or v.name_ar, match, score)


def resolve(store: Store, text: str, on_date: date, *, fuzzy_limit: int = 5, fuzzy_floor: float = 80.0,
            auto_threshold: float = 99.0) -> Resolution:
    """Resolve an ISIN, ticker or (Arabic/English) name valid on ``on_date``.

    Exact ISIN, then exact ticker, then exact normalised alias. Fuzzy matches (rapidfuzz) are
    *suggestions only* (status NOT_FOUND, ``candidates`` filled) unless a single security scores
    >= ``auto_threshold`` (default 99, i.e. effectively identical) with a clear margin.
    """
    q = (text or "").strip()
    if not q:
        return Resolution(None, ResolutionStatus.NOT_FOUND, (), q, on_date, "empty query")
    versions = versions_on(store, on_date)
    by_sid = {v.security_id: v for v in versions}

    def verdict(cands: list[Candidate], kind: str) -> Resolution | None:
        ids = sorted({c.security_id for c in cands})
        if len(ids) == 1:
            return Resolution(ids[0], ResolutionStatus.RESOLVED, tuple(cands), q, on_date, f"exact {kind}")
        if len(ids) > 1:
            return Resolution(None, ResolutionStatus.AMBIGUOUS, tuple(cands), q, on_date, f"{len(ids)} securities share this {kind}")
        return None

    up = q.upper()
    if len(up) == 12 and up.isalnum():
        r = verdict([_cand(v, "isin") for v in versions if v.isin and v.isin.upper() == up], "ISIN")
        if r:
            return r
    r = verdict([_cand(v, "ticker") for v in versions if v.ticker.upper() == up], "ticker")
    if r:
        return r
    norm = normalize_alias(q)
    d = on_date.isoformat()
    rows = store.conn.execute(
        "SELECT DISTINCT security_id FROM security_aliases WHERE alias_norm=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)",
        (norm, d, d)).fetchall()
    r = verdict([_cand(by_sid[x[0]], "alias") for x in rows if x[0] in by_sid], "name")
    if r:
        return r

    # fuzzy: suggestions only
    arows = store.conn.execute(
        "SELECT alias_norm, security_id FROM security_aliases WHERE valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (d, d)).fetchall()
    choices = {i: (a[0], a[1]) for i, a in enumerate(arows) if a[1] in by_sid}
    best: dict[str, float] = {}
    for _, score, idx in process.extract(norm, {i: c[0] for i, c in choices.items()}, scorer=fuzz.ratio,
                                         limit=fuzzy_limit * 4, score_cutoff=fuzzy_floor):
        sid = choices[idx][1]
        best[sid] = max(best.get(sid, 0.0), score)
    ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[:fuzzy_limit]
    cands = tuple(_cand(by_sid[sid], "fuzzy", round(sc, 1)) for sid, sc in ranked)
    if cands and cands[0].score >= auto_threshold and (len(cands) == 1 or cands[0].score - cands[1].score >= 5):
        return Resolution(cands[0].security_id, ResolutionStatus.RESOLVED, cands, q, on_date,
                          f"near-identical fuzzy match ({cands[0].score})")
    return Resolution(None, ResolutionStatus.NOT_FOUND, cands, q, on_date,
                      "no exact match" + ("; fuzzy suggestions only, not auto-resolved" if cands else ""))


def resolve_or_quarantine(store: Store, text: str, on_date: date, *, record_kind: str, payload: dict,
                          observation_id: str | None = None) -> tuple[Resolution, str | None]:
    """Resolve; AMBIGUOUS / NOT_FOUND rows go to the quarantine table. Returns (resolution, quarantine_id)."""
    res = resolve(store, text, on_date)
    if res.resolved:
        return res, None
    reason = (f"ambiguous security '{text}' on {on_date}: " + ", ".join(sorted({c.security_id for c in res.candidates}))
              if res.status == ResolutionStatus.AMBIGUOUS else f"unknown security '{text}' on {on_date}")
    body = {**payload, "_suggestions": [{"security_id": c.security_id, "ticker": c.ticker, "score": c.score} for c in res.candidates]}
    return res, store.quarantine(record_kind, reason, body, observation_id)


__all__ = ["normalize_alias", "detect_lang", "Resolution", "ResolutionStatus", "Candidate", "IdentityError", "add_version",
           "add_alias", "rename", "delist", "set_status", "resolve", "resolve_or_quarantine", "universe", "versions_on",
           "version_on", "versions_for", "IdempotencyConflict"]
