"""Read-only API views for Egypt macro series, tagged disclosures, and cross-source reconciliation.

All outputs stay strictly ``RESEARCH_ONLY`` with ``production_eligible=False`` and never admit
prices, financial figures, or verified calendar sessions. Missing stores degrade cleanly to
``status="UNAVAILABLE"``.
"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any

from egxlab.api import contracts as A
from egxlab.api.service import ReadService
from egxlab.extract.disclosure_tagger import tag_recovery_ledger

_DISCLOSURE_TAG_LOCK = threading.Lock()
_DISCLOSURE_TAG_CACHE: dict[Path, tuple[tuple[int, int], dict[str, Any]]] = {}


def _copy_disclosure_summary(summary: dict[str, Any]) -> dict[str, Any]:
    counts = summary.get("counts_by_primary_tag")
    samples = summary.get("recent_samples")
    return {
        **summary,
        "counts_by_primary_tag": dict(counts) if isinstance(counts, dict) else {},
        "recent_samples": [dict(s) if isinstance(s, dict) else s for s in samples] if isinstance(samples, list) else [],
    }


def _cached_disclosure_tags(db_path: Path) -> dict[str, Any]:
    resolved = db_path.resolve()
    st = resolved.stat()
    sig = (st.st_mtime_ns, st.st_size)
    with _DISCLOSURE_TAG_LOCK:
        hit = _DISCLOSURE_TAG_CACHE.get(resolved)
        if hit is not None and hit[0] == sig:
            return _copy_disclosure_summary(hit[1])
    summary = tag_recovery_ledger(resolved, sample_limit=None)
    with _DISCLOSURE_TAG_LOCK:
        try:
            post_st = resolved.stat()
        except OSError:
            post_st = None
        if post_st is not None and (post_st.st_mtime_ns, post_st.st_size) == sig:
            _DISCLOSURE_TAG_CACHE[resolved] = (sig, summary)
    return _copy_disclosure_summary(summary)


class MacroSeriesRow(A.Model):
    source: str
    source_tier: str
    indicator: str
    indicator_name: str
    country_or_pair: str
    source_period: str
    value_decimal: str
    unit: str
    recorded_at_utc: str
    available_at_utc: str | None = None
    raw_sha256: str


class MacroOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    production_eligible: bool = False
    observation_count: int = 0
    latest_by_indicator: list[MacroSeriesRow] = []


class TaggedDisclosureRow(A.Model):
    code: int
    primary_tag: str
    tags: list[str]
    source_time_label: str
    title_en: str
    title_ar: str
    recorded_at_utc: str | None = None
    status: str = "PROVISIONAL"
    admits_financial_figures: bool = False


class DisclosuresOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    admits_financial_figures: bool = False
    total_sightings: int = 0
    counts_by_primary_tag: dict[str, int] = {}
    samples: list[TaggedDisclosureRow] = []


class ReconciliationOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    infers_exchange_closure: bool = False
    snapshot_file: str | None = None
    stocks_compared: int = 0
    totals_by_status: dict[str, int] = {}
    stocks: list[dict[str, Any]] = []


def macro_overview(svc: ReadService, macro_home: Path | None) -> A.Envelope[MacroOverviewPayload]:
    db_path = (macro_home / "egypt_macro.sqlite") if (svc.mode == "real" and macro_home is not None) else None
    if db_path is None or not db_path.is_file():
        return A.Envelope[MacroOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=MacroOverviewPayload(status="UNAVAILABLE"),
        )
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        total = int(conn.execute("SELECT count(*) FROM macro_observations").fetchone()[0])
        rows = conn.execute(
            """SELECT source, source_tier, indicator, indicator_name, country_or_pair,
                      source_period, value_decimal, unit, recorded_at_utc, available_at_utc, raw_sha256
               FROM (
                   SELECT source, source_tier, indicator, indicator_name, country_or_pair,
                          source_period, value_decimal, unit, recorded_at_utc, available_at_utc, raw_sha256,
                          ROW_NUMBER() OVER (
                              PARTITION BY source, indicator, country_or_pair
                              ORDER BY
                                  CASE
                                      WHEN source_period GLOB '[0-9][0-9][0-9][0-9]'
                                        OR source_period GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
                                      THEN 1 ELSE 0
                                  END DESC,
                                  CASE
                                      WHEN source_period GLOB '[0-9][0-9][0-9][0-9]'
                                        OR source_period GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'
                                      THEN source_period ELSE ''
                                  END DESC,
                                  recorded_at_utc DESC,
                                  id DESC
                          ) AS rn
                   FROM macro_observations
               )
               WHERE rn = 1
               ORDER BY source, indicator, country_or_pair"""
        ).fetchall()
    items = [
        MacroSeriesRow(
            source=r[0],
            source_tier=r[1],
            indicator=r[2],
            indicator_name=r[3],
            country_or_pair=r[4],
            source_period=r[5],
            value_decimal=r[6],
            unit=r[7],
            recorded_at_utc=r[8],
            available_at_utc=r[9],
            raw_sha256=r[10],
        )
        for r in rows
    ]
    return A.Envelope[MacroOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=MacroOverviewPayload(status="OK", observation_count=total, latest_by_indicator=items),
    )


def disclosures_overview(
    svc: ReadService,
    disclosure_home: Path | None,
    *,
    tag: str | None = None,
    limit: int = 50,
) -> A.Envelope[DisclosuresOverviewPayload]:
    if type(limit) is not int or limit < 1 or limit > 200:
        raise ValueError("limit must be between 1 and 200")
    db_path = (
        (disclosure_home / "disclosure_recovery.sqlite")
        if (svc.mode == "real" and disclosure_home is not None)
        else None
    )
    if db_path is None or not db_path.is_file():
        return A.Envelope[DisclosuresOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=DisclosuresOverviewPayload(status="UNAVAILABLE"),
        )
    summary = _cached_disclosure_tags(db_path)
    samples = summary["recent_samples"]
    if tag:
        wanted = tag.strip().upper()
        samples = [s for s in samples if s["primary_tag"] == wanted or wanted in s["tags"]]
    rows = [
        TaggedDisclosureRow(
            code=s["code"],
            primary_tag=s["primary_tag"],
            tags=list(s["tags"]),
            source_time_label=s["source_time_label"],
            title_en=s["title_en"],
            title_ar=s["title_ar"],
            recorded_at_utc=s.get("recorded_at_utc"),
        )
        for s in samples[:limit]
    ]
    return A.Envelope[DisclosuresOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=DisclosuresOverviewPayload(
            status="OK",
            total_sightings=int(summary["total_sightings"]),
            counts_by_primary_tag=dict(summary["counts_by_primary_tag"]),
            samples=rows,
        ),
    )


def reconciliation_overview(
    svc: ReadService,
    enrichment_home: Path | None,
) -> A.Envelope[ReconciliationOverviewPayload]:
    summary_path = (
        (enrichment_home / "reconciliation_summary.json")
        if (svc.mode == "real" and enrichment_home is not None)
        else None
    )
    if summary_path is None or not summary_path.is_file():
        return A.Envelope[ReconciliationOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=ReconciliationOverviewPayload(status="UNAVAILABLE"),
        )
    try:
        doc = json.loads(summary_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return A.Envelope[ReconciliationOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=ReconciliationOverviewPayload(status="INVALID"),
        )
    if not isinstance(doc, dict):
        return A.Envelope[ReconciliationOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=ReconciliationOverviewPayload(status="INVALID"),
        )
    totals_raw = doc.get("totals_by_status")
    stocks_raw = doc.get("stocks")
    if (totals_raw is not None and not isinstance(totals_raw, dict)) or (
        stocks_raw is not None and not isinstance(stocks_raw, list)
    ):
        return A.Envelope[ReconciliationOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=ReconciliationOverviewPayload(status="INVALID"),
        )
    try:
        raw_compared = doc.get("stocks_compared")
        if type(raw_compared) is bool:
            raise ValueError("bool stocks_compared")
        stocks_compared = int(raw_compared or 0)
        if any(type(v) is bool for v in (totals_raw or {}).values()):
            raise ValueError("bool total value")
        totals_by_status = {str(k): int(v) for k, v in (totals_raw or {}).items()}
    except (TypeError, ValueError):
        return A.Envelope[ReconciliationOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=ReconciliationOverviewPayload(status="INVALID"),
        )
    return A.Envelope[ReconciliationOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=ReconciliationOverviewPayload(
            status=str(doc.get("status") or "OK"),
            snapshot_file=doc.get("snapshot_file") if isinstance(doc.get("snapshot_file"), str) else None,
            stocks_compared=stocks_compared,
            totals_by_status=totals_by_status,
            stocks=[s for s in (stocks_raw or []) if isinstance(s, dict)],
        ),
    )


__all__ = [
    "DisclosuresOverviewPayload",
    "MacroOverviewPayload",
    "MacroSeriesRow",
    "ReconciliationOverviewPayload",
    "TaggedDisclosureRow",
    "disclosures_overview",
    "macro_overview",
    "reconciliation_overview",
]
