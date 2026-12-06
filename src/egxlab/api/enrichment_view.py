"""Read-only API views for Egypt macro series, tagged disclosures, and cross-source reconciliation.

All outputs stay strictly ``RESEARCH_ONLY`` with ``production_eligible=False`` and never admit
prices, financial figures, or verified calendar sessions. Missing stores degrade cleanly to
``status="UNAVAILABLE"``.
"""
from __future__ import annotations

from contextlib import closing
import copy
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


class CorporateActionsOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    production_eligible: bool = False
    admits_financial_figures: bool = False
    generated_at_utc: str | None = None
    sources: dict[str, Any] = {}
    upcoming_events: list[dict[str, Any]] = []
    past_events: list[dict[str, Any]] = []
    official_actions: list[dict[str, Any]] = []
    stockanalysis_summary: dict[str, Any] = {}
    eodhd_splits: dict[str, Any] = {}


class FundamentalsOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    production_eligible: bool = False
    admits_financial_figures: bool = False
    fetched_at_utc: str | None = None
    row_count: int = 0
    filtered_count: int = 0
    rows: list[dict[str, Any]] = []


class AdmissionReadinessOverviewPayload(A.Model):
    status: str
    admission: str = "RESEARCH_ONLY"
    production_eligible: bool = False
    calendar_verified: bool = False
    canonical_admitted: bool = False
    generated_at_utc: str | None = None
    snapshot_file: str | None = None
    counts_by_status: dict[str, int] = {}
    securities: list[dict[str, Any]] = []


def macro_overview(svc: ReadService, macro_home: Path | None) -> A.Envelope[MacroOverviewPayload]:
    db_path = (macro_home / "egypt_macro.sqlite") if (svc.mode == "real" and macro_home is not None) else None
    if db_path is None or not db_path.is_file():
        return A.Envelope[MacroOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=MacroOverviewPayload(status="UNAVAILABLE"),
        )
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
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
    except (sqlite3.Error, OSError):
        return A.Envelope[MacroOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=MacroOverviewPayload(status="UNAVAILABLE"),
        )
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
    try:
        summary = _cached_disclosure_tags(db_path)
    except (sqlite3.Error, OSError):
        return A.Envelope[DisclosuresOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=DisclosuresOverviewPayload(status="UNAVAILABLE"),
        )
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


_JSON_FILE_LOCK = threading.Lock()
_JSON_FILE_CACHE: dict[Path, tuple[tuple[int, int], dict[str, Any]]] = {}


def _read_real_json_file(path: Path | None) -> tuple[str, dict[str, Any] | None]:
    if path is None or not path.is_file():
        return "UNAVAILABLE", None
    try:
        resolved = path.resolve()
        st = resolved.stat()
    except OSError:
        return "INVALID", None
    sig = (st.st_mtime_ns, st.st_size)
    with _JSON_FILE_LOCK:
        hit = _JSON_FILE_CACHE.get(resolved)
        if hit is not None and hit[0] == sig:
            return "OK", copy.deepcopy(hit[1])
    try:
        doc = json.loads(resolved.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return "INVALID", None
    if not isinstance(doc, dict):
        return "INVALID", None
    with _JSON_FILE_LOCK:
        try:
            post_st = resolved.stat()
        except OSError:
            post_st = None
        if post_st is not None and (post_st.st_mtime_ns, post_st.st_size) == sig:
            _JSON_FILE_CACHE[resolved] = (sig, doc)
    return "OK", copy.deepcopy(doc)


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or type(val) is bool:
        return default
    if isinstance(val, int):
        return val
    raise ValueError(f"invalid integer: {val!r}")


def _opt_str(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, (str, int, float)) and type(val) is not bool:
        return str(val)
    return None


def corporate_actions_overview(
    svc: ReadService,
    enrichment_home: Path | None,
    *,
    ticker: str | None = None,
    source: str | None = None,
    section: str | None = None,
    limit: int = 50,
) -> A.Envelope[CorporateActionsOverviewPayload]:
    if type(limit) is not int or limit < 1 or limit > 250:
        raise ValueError("limit must be between 1 and 250")
    wanted_section = section.strip().lower() if section and section.strip() else None
    if wanted_section not in (None, "all", "upcoming", "past", "official"):
        raise ValueError("section must be one of: all, upcoming, past, official")
    summary_path = (
        (enrichment_home / "corporate_actions_summary.json")
        if (svc.mode == "real" and enrichment_home is not None)
        else None
    )
    st, doc = _read_real_json_file(summary_path)
    if st != "OK" or doc is None:
        return A.Envelope[CorporateActionsOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=CorporateActionsOverviewPayload(status=st),
        )

    wanted_ticker = ticker.strip().upper().split(".")[0] if ticker and ticker.strip() else None
    wanted_source = source.strip().upper() if source and source.strip() else None

    def _filter_events(raw_list: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_list, list):
            return []
        out: list[dict[str, Any]] = []
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            if wanted_ticker and str(item.get("ticker") or "").upper().split(".")[0] != wanted_ticker:
                continue
            if wanted_source and str(item.get("source") or "").upper() != wanted_source:
                continue
            out.append(item)
            if len(out) >= limit:
                break
        return out

    upcoming = _filter_events(doc.get("upcoming_events")) if wanted_section in (None, "all", "upcoming") else []
    past = _filter_events(doc.get("past_events")) if wanted_section in (None, "all", "past") else []
    official = _filter_events(doc.get("official_actions")) if wanted_section in (None, "all", "official") else []

    sa_summary: dict[str, Any] = {}
    if svc.mode == "real" and enrichment_home is not None:
        sa_st, sa_doc = _read_real_json_file(enrichment_home / "stockanalysis_dividends.json")
        if sa_st == "OK" and sa_doc is not None and isinstance(sa_doc.get("tickers"), dict):
            try:
                raw_tickers = sa_doc["tickers"]
                div_items: list[dict[str, Any]] = []
                for sym, rec in raw_tickers.items():
                    if not isinstance(rec, dict):
                        continue
                    if wanted_ticker and str(sym).upper() != wanted_ticker:
                        continue
                    if rec.get("status") != "OK" and not rec.get("history"):
                        continue
                    info = rec.get("info_table") if isinstance(rec.get("info_table"), dict) else {}
                    raw_hist = rec.get("history") if isinstance(rec.get("history"), list) else []
                    div_items.append({
                        "ticker": str(sym),
                        "yield": _opt_str(info.get("yield")),
                        "annual": _opt_str(info.get("annual")),
                        "exdiv": _opt_str(info.get("exdiv")),
                        "frequency": _opt_str(info.get("frequency")),
                        "payout_ratio": _opt_str(info.get("payout_ratio")),
                        "growth": _opt_str(info.get("growth")),
                        "history_count": _safe_int(rec.get("history_count"), len(raw_hist)),
                        "history": [h for h in raw_hist if isinstance(h, dict)][:15],
                    })
                div_items.sort(key=lambda r: (-r["history_count"], r["ticker"]))
                sa_summary = {
                    "status": _opt_str(sa_doc.get("status")) or "OK",
                    "updated_at_utc": _opt_str(sa_doc.get("updated_at_utc")),
                    "tickers_tracked": _safe_int(sa_doc.get("tickers_tracked"), len(raw_tickers)),
                    "tickers_with_history": _safe_int(sa_doc.get("tickers_with_history"), len(div_items)),
                    "total_dividend_rows": _safe_int(sa_doc.get("total_dividend_rows"), 0),
                    "dividends": div_items[:limit],
                }
            except ValueError:
                sa_summary = {"status": "INVALID", "tickers_tracked": 0, "tickers_with_history": 0, "total_dividend_rows": 0, "dividends": []}
        elif sa_st == "INVALID":
            sa_summary = {"status": "INVALID", "tickers_tracked": 0, "tickers_with_history": 0, "total_dividend_rows": 0, "dividends": []}

    splits_out: dict[str, Any] = {}
    if svc.mode == "real" and enrichment_home is not None:
        sp_st, sp_doc = _read_real_json_file(enrichment_home / "eodhd_splits.json")
        if sp_st == "OK" and sp_doc is not None:
            raw_sp = sp_doc.get("tickers") if isinstance(sp_doc.get("tickers"), dict) else {}
            filtered_sp = (
                {str(k): v for k, v in raw_sp.items() if isinstance(v, dict) and (not wanted_ticker or str(k).upper() == wanted_ticker)}
            )
            raw_cands = sp_doc.get("candidate_tickers")
            splits_out = {
                "status": _opt_str(sp_doc.get("status")) or "OK",
                "updated_at_utc": _opt_str(sp_doc.get("updated_at_utc")),
                "candidate_tickers": [str(x) for x in raw_cands] if isinstance(raw_cands, list) else [],
                "tickers": filtered_sp,
            }
        elif sp_st == "INVALID":
            splits_out = {"status": "INVALID", "candidate_tickers": [], "tickers": {}}

    return A.Envelope[CorporateActionsOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=CorporateActionsOverviewPayload(
            status=str(doc.get("status") or "OK"),
            generated_at_utc=doc.get("generated_at_utc") if isinstance(doc.get("generated_at_utc"), str) else None,
            sources=dict(doc.get("sources") or {}) if isinstance(doc.get("sources"), dict) else {},
            upcoming_events=upcoming,
            past_events=past,
            official_actions=official,
            stockanalysis_summary=sa_summary,
            eodhd_splits=splits_out,
        ),
    )


def fundamentals_overview(
    svc: ReadService,
    enrichment_home: Path | None,
    *,
    q: str | None = None,
    limit: int = 50,
) -> A.Envelope[FundamentalsOverviewPayload]:
    if type(limit) is not int or limit < 1 or limit > 350:
        raise ValueError("limit must be between 1 and 350")
    fund_path = (
        (enrichment_home / "tradingview_egypt_fundamentals.json")
        if (svc.mode == "real" and enrichment_home is not None)
        else None
    )
    st, doc = _read_real_json_file(fund_path)
    if st != "OK" or doc is None:
        return A.Envelope[FundamentalsOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=FundamentalsOverviewPayload(status=st),
        )
    raw_rows = doc.get("rows")
    if not isinstance(raw_rows, list):
        return A.Envelope[FundamentalsOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=FundamentalsOverviewPayload(status="INVALID"),
        )
    all_rows = [r for r in raw_rows if isinstance(r, dict)]
    query = q.strip().lower() if q and q.strip() else None
    if query:
        matched = [
            r for r in all_rows
            if query in str(r.get("symbol") or "").lower()
            or query in str(r.get("description") or "").lower()
            or query in str(r.get("sector") or "").lower()
            or query in str(r.get("industry") or "").lower()
        ]
    else:
        matched = all_rows
    return A.Envelope[FundamentalsOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=FundamentalsOverviewPayload(
            status=str(doc.get("status") or "OK"),
            fetched_at_utc=doc.get("fetched_at_utc") if isinstance(doc.get("fetched_at_utc"), str) else None,
            row_count=len(all_rows),
            filtered_count=len(matched),
            rows=matched[:limit],
        ),
    )


def admission_readiness_overview(
    svc: ReadService,
    enrichment_home: Path | None,
    *,
    status: str | None = None,
    limit: int = 250,
) -> A.Envelope[AdmissionReadinessOverviewPayload]:
    if type(limit) is not int or limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")
    adm_path = (
        (enrichment_home / "ADMISSION_READINESS.json")
        if (svc.mode == "real" and enrichment_home is not None)
        else None
    )
    st, doc = _read_real_json_file(adm_path)
    if st != "OK" or doc is None:
        return A.Envelope[AdmissionReadinessOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AdmissionReadinessOverviewPayload(status=st),
        )
    raw_secs = doc.get("securities")
    raw_counts = doc.get("counts_by_status")
    if not isinstance(raw_secs, list) or (raw_counts is not None and not isinstance(raw_counts, dict)):
        return A.Envelope[AdmissionReadinessOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AdmissionReadinessOverviewPayload(status="INVALID"),
        )
    try:
        counts = {str(k): _safe_int(v, 0) for k, v in (raw_counts or {}).items()}
    except ValueError:
        return A.Envelope[AdmissionReadinessOverviewPayload](
            meta=svc.meta("RESEARCH"),
            data=AdmissionReadinessOverviewPayload(status="INVALID"),
        )
    wanted_status = status.strip().upper() if status and status.strip() else None
    secs = [
        s for s in raw_secs
        if isinstance(s, dict) and (not wanted_status or str(s.get("status") or "").upper() == wanted_status)
    ]
    return A.Envelope[AdmissionReadinessOverviewPayload](
        meta=svc.meta("RESEARCH"),
        data=AdmissionReadinessOverviewPayload(
            status=str(doc.get("status") or "OK"),
            calendar_verified=bool(doc.get("calendar_verified", False)),
            canonical_admitted=bool(doc.get("canonical_admitted", False)),
            generated_at_utc=_opt_str(doc.get("generated_at_utc") or doc.get("evaluated_at_utc")),
            snapshot_file=_opt_str(doc.get("snapshot_file")),
            counts_by_status=counts,
            securities=secs[:limit],
        ),
    )


__all__ = [
    "AdmissionReadinessOverviewPayload",
    "CorporateActionsOverviewPayload",
    "DisclosuresOverviewPayload",
    "FundamentalsOverviewPayload",
    "MacroOverviewPayload",
    "MacroSeriesRow",
    "ReconciliationOverviewPayload",
    "TaggedDisclosureRow",
    "admission_readiness_overview",
    "corporate_actions_overview",
    "disclosures_overview",
    "fundamentals_overview",
    "macro_overview",
    "reconciliation_overview",
]
