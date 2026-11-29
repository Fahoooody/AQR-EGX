"""Deterministic bilingual Arabic/English EGX disclosure event tagger.

Assigns provisional event categories from disclosure titles and section labels.
Never admits financial figures, certifies source timestamps, or predicts returns.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path
import re
import sqlite3
from typing import Any


class EventTag(str, Enum):
    FINANCIAL_RESULTS = "FINANCIAL_RESULTS"
    DIVIDEND = "DIVIDEND"
    BOARD_DECISION = "BOARD_DECISION"
    GENERAL_ASSEMBLY = "GENERAL_ASSEMBLY"
    CAPITAL_ACTION = "CAPITAL_ACTION"
    TREASURY_SHARES = "TREASURY_SHARES"
    INSIDER_TRADING = "INSIDER_TRADING"
    TRADING_HALT_OR_RESUME = "TRADING_HALT_OR_RESUME"
    LISTING_OR_DELISTING = "LISTING_OR_DELISTING"
    BOND_COUPON_OR_REDEMPTION = "BOND_COUPON_OR_REDEMPTION"
    OTHER = "OTHER"


_RULES: tuple[tuple[EventTag, str, re.Pattern[str]], ...] = (
    (
        EventTag.BOND_COUPON_OR_REDEMPTION,
        "bond_coupon_or_redemption",
        re.compile(
            r"\bbond\s+dividends?\b|\bperiodic\s+partial\s+redemption\b|"
            r"\bsecuritization\b|\btreasury\s+bonds?\b|\bbonds?\b.*\bcoupon\b|"
            r"توريق|استهلاك\s+جزئ|سندات\s+الخزانة|كوبون\s+(?:السند|سندات)|سندات.*كوبون",
            re.I,
        ),
    ),
    (
        EventTag.TRADING_HALT_OR_RESUME,
        "trading_halt_or_resume",
        re.compile(
            r"\bresume\s+of\s+trading\b|\bsuspend(?:ed|sion)?\b|\bhalt\b|\btrading\s+notices?\b|"
            r"إعادة\s+التعامل|ايقاف\s+التعامل|إيقاف\s+التعامل|وقف\s+التداول",
            re.I,
        ),
    ),
    (
        EventTag.TREASURY_SHARES,
        "treasury_shares",
        re.compile(r"\btreasury\s+stocks?\b|\btreasury\s+shares?\b|أسهم\s+خزينة|اسهم\s+خزينه", re.I),
    ),
    (
        EventTag.INSIDER_TRADING,
        "insider_trading",
        re.compile(
            r"\binsider\s+trading\b|\btrading\s+of\s+insiders\b|\bmajor\s+shareholders\b|"
            r"تعاملات\s+الداخليين|المساهمين\s+الرئيسيين",
            re.I,
        ),
    ),
    (
        EventTag.FINANCIAL_RESULTS,
        "financial_results",
        re.compile(
            r"\bfinancial\s+(?:results?|statements?|indicators?)\b|\bfinanical\s+statements?\b|"
            r"نتائج\s+أعمال|نتائج\s+اعمال|القوائم\s+المالية|مؤشرات\s+مالية|النشرة\s+الدورية",
            re.I,
        ),
    ),
    (
        EventTag.DIVIDEND,
        "dividend",
        re.compile(r"\bdividends?\b|\bcash\s+distribution\b|توزيعات\s+نقدية|توزيع\s+أرباح|كوبون\s+نقدي", re.I),
    ),
    (
        EventTag.CAPITAL_ACTION,
        "capital_action",
        re.compile(
            r"\bcapital\s+increase\b|\brights?\s+issue\b|\bbonus\s+shares?\b|\bstock\s+split\b|"
            r"زيادة\s+رأس\s+المال|تجزئة\s+القيمة\s+الاسمية|أسهم\s+مجانية|حق\s+اكتتاب",
            re.I,
        ),
    ),
    (
        EventTag.GENERAL_ASSEMBLY,
        "general_assembly",
        re.compile(
            r"\b(?:agm|egm|general\s+assembly)\b|الجمعية\s+العامة|جمعيه\s+عامه",
            re.I,
        ),
    ),
    (
        EventTag.BOARD_DECISION,
        "board_decision",
        re.compile(r"\bboard\s+of\s+directors\b|\bbod\s+decisions?\b|مجلس\s+الإدارة|مجلس\s+الادارة", re.I),
    ),
    (
        EventTag.LISTING_OR_DELISTING,
        "listing_or_delisting",
        re.compile(
            r"\blisting\s+announcements?\b|\bcommencement\b|\bdelisting\b|"
            r"قيد\s+أسهم|شطب\s+قيد|بدء\s+التداول|لجنة\s+القيد",
            re.I,
        ),
    ),
)


@dataclass(frozen=True)
class TaggedDisclosure:
    code: int
    primary_tag: EventTag
    tags: tuple[EventTag, ...]
    matched_rules: tuple[str, ...]
    source_time_label: str
    title_en: str
    title_ar: str
    section: str
    isin: str | None = None
    recorded_at_utc: str | None = None
    status: str = "PROVISIONAL"
    admits_financial_figures: bool = False


def tag_disclosure(
    *,
    code: int,
    title_en: str = "",
    title_ar: str = "",
    section: str = "",
    source_time_label: str = "",
    isin: str | None = None,
    recorded_at_utc: str | None = None,
) -> TaggedDisclosure:
    """Classify one bilingual EGX disclosure deterministically without admitting figures."""
    combined = "\n".join(part for part in (title_en, title_ar, section) if part)
    tags: list[EventTag] = []
    matched: list[str] = []
    for tag, rule_name, pattern in _RULES:
        if pattern.search(combined):
            tags.append(tag)
            matched.append(rule_name)
    if not tags:
        tags.append(EventTag.OTHER)
    return TaggedDisclosure(
        code=code,
        primary_tag=tags[0],
        tags=tuple(tags),
        matched_rules=tuple(matched),
        source_time_label=source_time_label,
        title_en=title_en,
        title_ar=title_ar,
        section=section.strip(),
        isin=isin,
        recorded_at_utc=recorded_at_utc,
        status="PROVISIONAL",
        admits_financial_figures=False,
    )


def tag_recovery_ledger(sqlite_path: Path, *, sample_limit: int | None = 20) -> dict[str, Any]:
    """Read-only summary of all sightings in ``disclosure_recovery.sqlite``."""
    if sample_limit is not None and (type(sample_limit) is not int or sample_limit < 0):
        raise ValueError("sample_limit must be a non-negative integer or None")
    uri = f"{sqlite_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        rows = conn.execute(
            """SELECT code, source_published_raw, heading_en, heading_ar, captured_at
               FROM recovery_sighting
               ORDER BY source_published_raw DESC, code DESC"""
        ).fetchall()

    counts: Counter[str] = Counter()
    tagged: list[dict[str, Any]] = []
    for code, raw_dt, en, ar, cap_at in rows:
        item = tag_disclosure(
            code=int(code),
            title_en=str(en or ""),
            title_ar=str(ar or ""),
            source_time_label=str(raw_dt or ""),
            recorded_at_utc=str(cap_at or ""),
        )
        counts[item.primary_tag.value] += 1
        if sample_limit is None or len(tagged) < sample_limit:
            d = asdict(item)
            d["primary_tag"] = item.primary_tag.value
            d["tags"] = [t.value for t in item.tags]
            tagged.append(d)

    return {
        "ledger_path": str(sqlite_path),
        "total_sightings": len(rows),
        "status": "PROVISIONAL",
        "admits_financial_figures": False,
        "counts_by_primary_tag": dict(sorted(counts.items())),
        "recent_samples": tagged,
    }


__all__ = [
    "EventTag",
    "TaggedDisclosure",
    "tag_disclosure",
    "tag_recovery_ledger",
]
