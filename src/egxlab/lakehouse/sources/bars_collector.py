"""Bars from the owner's collector, read only through staging.collection.iter_captures (nothing is written there).

Every capture row is one version of a bar (no deduplication: the store's as-of read picks the latest observed).
Quarantine never drops a row: the collector's own labels travel in source_flags. Yahoo's history mixes split-adjusted and raw stretches,
so each split event is tested on the vendor's own prices (_event_basis): only events whose ex-date shows no price drop are
multiplied back onto earlier bars; untestable or ambiguous events leave the bars unchanged and flagged. adj_close is
never read."""
import json
import math
from datetime import date, datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pandas as pd

from egxlab.staging.collection import _split_events, iter_captures
from egxlab.staging.core import CAIRO, EgxCalendar

from ._common import BAR_COLUMNS, Q6, dec, sha_files
from .timing import make_available_at

SOURCES = {"egx": "EGX_OFFICIAL", "yahoo": "YAHOO_CHART"}
CAPTURE_FILES = ("provenance.json", "quality.json", "rows.csv", "events.json")


def _observed(c) -> datetime:
    ts = c.provenance.get("fetched_at_utc")
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{c.path.name}: provenance has no readable fetched_at_utc ({ts!r}); observed_at cannot be guessed")
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _labels(c, row) -> str:
    q, p = c.quality or {}, c.provenance
    parts = [q.get("status") or p.get("parser_quality_status"), *(q.get("errors") or []), *(q.get("flags") or []),
             row.get("record_status")]
    rq = row.get("quality_flags")
    try:
        parts += json.loads(rq) if rq else []
    except ValueError:
        parts.append(rq)
    parts.append(row.get("row_notes"))
    return ",".join(dict.fromkeys(str(x) for x in parts if x))


def _split_table(c, observed_day: date, problems: list) -> list[tuple[date, Fraction | None]]:
    """(ex_date, factor) of the capture's own splits up to its observation date; factor None when the ratios conflict."""
    out = []
    for ex, ratios in _split_events(c.events).items():
        try:
            d = date.fromisoformat(ex)
        except ValueError:
            problems.append({"capture": c.path.name, "code": "SPLIT_DATE_UNREADABLE", "value": ex})
            continue
        if d <= observed_day:
            out.append((d, next(iter(ratios)) if len(ratios) == 1 else None))
    return out


DROP_TEST_MAX_ERR = 0.25   # the ex-date price ratio must sit within 25% of the explained value to decide a basis
DROP_TEST_MIN_LOG = math.log(1.5)  # factors under 1.5: the RAW and ADJUSTED hypotheses are too close relative to daily moves
DROP_TEST_MAX_GAP_DAYS = 5         # the first bar on/after the ex-date must be this close to it, else its move is not the ex-date move


def _event_basis(closes: list[tuple[date, Decimal]], splits) -> dict[date, str]:
    """Per split event, decide from the vendor's own prices whether its closes before the ex-date are already
    split-adjusted: ADJUSTED (no drop on the ex-date: multiply earlier bars back), RAW (the price drops by the factor:
    leave them), AMBIGUOUS/UNTESTABLE/GAP (leave them, flag). Yahoo's history mixes both (T-143 inventory)."""
    out: dict[date, str] = {}
    for ex, f in splits:
        if f is None:
            continue
        before = [c for d, c in closes if d < ex]
        on = [(d, c) for d, c in closes if d >= ex]
        if not before or not on or before[-1] <= 0:
            out[ex] = "UNTESTABLE"
            continue
        if (on[0][0] - ex).days > DROP_TEST_MAX_GAP_DAYS:
            out[ex] = "GAP"
            continue
        if abs(math.log(float(f))) < DROP_TEST_MIN_LOG:
            out[ex] = "UNTESTABLE"
            continue
        r = float(on[0][1]) / float(before[-1])
        raw_err, adj_err = abs(r * float(f) - 1), abs(r - 1)
        if raw_err < adj_err and raw_err <= DROP_TEST_MAX_ERR:
            out[ex] = "RAW"
        elif adj_err <= raw_err and adj_err <= DROP_TEST_MAX_ERR:
            out[ex] = "ADJUSTED"
        else:
            out[ex] = "AMBIGUOUS"
    return out


def collector_bars(collector_root, *, calendar: EgxCalendar | None = None, problems: list | None = None):
    """-> (bars_raw rows, securities-hint rows isin/ticker/name, per-capture provenance with the files read)."""
    problems = problems if problems is not None else []
    root = Path(collector_root)
    data = root / "data" if (root / "data" / "captures").is_dir() else root
    avail = make_available_at(calendar)
    rows, hints, prov = [], {}, []
    for c in iter_captures(data, problems=problems):
        isin = c.provenance.get("isin")
        if c.kind == "snapshot" or not c.rows or not isin:
            continue
        source_id = SOURCES.get(c.source)
        if source_id is None:
            problems.append({"capture": c.path.name, "code": "UNKNOWN_SOURCE", "source": c.source})
            continue
        observed = _observed(c)
        splits = _split_table(c, observed.astimezone(CAIRO).date(), problems) if c.source == "yahoo" else []
        parsed = []
        for r in c.rows:
            try:
                parsed.append((date.fromisoformat(str(r.get("date"))[:10]), dec(r.get("close"))))
            except ValueError:
                pass
        basis = _event_basis(sorted((d, v) for d, v in parsed if v is not None), splits) if splits else {}
        out, bad, adjusted = [], {}, False
        for r in c.rows:
            try:
                d = date.fromisoformat(str(r.get("date"))[:10])
            except ValueError:
                bad["date"] = bad.get("date", 0) + 1
                continue
            ccy = r.get("currency") or c.provenance.get("currency")
            px = {k: dec(r.get(k)) for k in ("open", "high", "low", "close")}
            # close is required; other prices may be blank but must parse when present
            if px["close"] is None or any(px[k] is None and str(r.get(k) or "").strip() for k in px) or not ccy:
                bad["price_or_currency"] = bad.get("price_or_currency", 0) + 1
                continue
            after = [(ex, f) for ex, f in splits if ex > d]
            if any(f is None for _, f in after):
                bad["conflicting_split_ratios"] = bad.get("conflicting_split_ratios", 0) + 1
                continue
            k = Fraction(1)
            for ex, f in after:
                if basis.get(ex) == "ADJUSTED":
                    k *= f
            basis_flags = [f"SPLIT_{basis[ex]}:{ex.isoformat()}" for ex, _ in after if ex in basis]  # every decided event is visible
            adjusted |= k != 1
            vol = dec(r.get("volume"))
            out.append({"source_id": source_id, "isin": isin, "ticker": (r.get("symbol") or c.provenance.get("symbol") or "").removesuffix(".CA") or None,
                        "trade_date": d,
                        **{n: None if v is None else _scale(v, k) for n, v in px.items()},
                        "volume": None if vol is None else int(round(Fraction(vol) / k)), "value": None, "currency": ccy,
                        "price_basis": "RAW", "source_flags": ",".join(x for x in [_labels(c, r), *basis_flags] if x) or None, "available_at": avail(d), "observed_at": observed})
            hints.setdefault(isin, {"isin": isin, "ticker": out[-1]["ticker"], "name": r.get("source_name") or None})
        if adjusted:
            for o in out:
                o["price_basis"] = "UNADJUSTED_FROM_SPLIT_ADJUSTED"
        if bad:
            problems.append({"capture": c.path.name, "code": "ROWS_SKIPPED", "source": c.source, "isin": isin, "counts": bad})
        rows += out
        prov.append({"capture": c.path.name, "source_id": source_id, "rows_in": len(c.rows), "rows_out": len(out),
                     "observed_at": observed.isoformat(),
                     "files": sha_files(data, [c.path / f for f in CAPTURE_FILES if (c.path / f).exists()])})
    hint_df = pd.DataFrame(list(hints.values()), columns=["isin", "ticker", "name"])
    return pd.DataFrame(rows, columns=BAR_COLUMNS), hint_df, prov


def _scale(v: Decimal, k: Fraction) -> Decimal:
    x = Fraction(v) * k
    return (Decimal(x.numerator) / Decimal(x.denominator)).quantize(Q6)
