"""Corporate actions for the lakehouse, one source_id per vendor, plus `reconcile_actions`. Read-only on every input.
SPLIT: split_factor = new shares per old share. DIVIDEND: cash_amount per share in the stated currency.
available_at is the announcement/declaration time when the source gives one, else the ex-date 00:00 Cairo.
Vendors that list a bonus or split without a ratio, or a dividend without an ex-date, give no row (counted, never guessed).
Several rows of one vendor for one (isin, ex_date, kind) must carry one value, otherwise none is written (counted)."""
import json
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

from egxlab.staging.collection import _dec, _split_events, is_dividend, iter_captures
from egxlab.staging.core import CAIRO

COLUMNS = ["source_id", "isin", "ex_date", "kind", "split_factor", "cash_amount", "currency", "source_flags",
           "available_at", "observed_at"]
CASH_TOL = 0.01
_Q6, _Q8 = Decimal("1e-6"), Decimal("1e-8")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def _utc(s) -> datetime | None:
    """ISO text or epoch seconds -> aware UTC datetime; None when absent or unreadable."""
    try:
        if s in (None, ""):
            return None
        if isinstance(s, (int, float)):
            return datetime.fromtimestamp(s, tz=timezone.utc)
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if len(str(s)) == 10:  # a bare date: latest moment of that Cairo day, never earlier than it was known
            t = datetime.combine(t.date(), time(23, 59))
        return t.replace(tzinfo=t.tzinfo or CAIRO).astimezone(timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _ex_midnight(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), CAIRO).astimezone(timezone.utc)


def ticker_isin_map(collector_root: Path) -> dict[str, str]:
    """EGX ticker -> ISIN from the collector's capture provenance (read only); a ticker seen with two ISINs is left out."""
    seen: dict[str, set[str]] = {}
    for c in iter_captures(collector_root, problems=[]):
        sym, isin = c.provenance.get("symbol"), c.provenance.get("isin")
        if sym and isin:
            seen.setdefault(str(sym).split(".")[0].upper(), set()).add(isin)
    return {t: next(iter(i)) for t, i in seen.items() if len(i) == 1}


def _rows(source_id: str, items: list[dict], stats: Counter) -> pd.DataFrame:
    """items: isin, ex (date), kind, value (Decimal), currency, flags (list), available_at, observed_at."""
    groups: dict[tuple, list[dict]] = {}
    for it in items:
        groups.setdefault((it["isin"], it["ex"], it["kind"]), []).append(it)
    out = []
    for (isin, ex, kind), g in groups.items():
        if len({i["value"] for i in g}) > 1:
            stats["same_day_values_differ_skipped"] += 1
            continue
        i = max(g, key=lambda x: x["observed_at"])
        split = kind == "SPLIT"
        out.append({"source_id": source_id, "isin": isin, "ex_date": ex, "kind": kind,
                    "split_factor": i["value"] if split else None, "cash_amount": None if split else i["value"],
                    "currency": i["currency"], "source_flags": ",".join(sorted(set(i["flags"]))) or None,
                    "available_at": i["available_at"], "observed_at": i["observed_at"]})
        stats["rows"] += 1
    return pd.DataFrame(out, columns=COLUMNS)


def _load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _need_isin(ticker: str, tmap: dict[str, str], stats: Counter) -> str | None:
    isin = tmap.get(str(ticker).upper())
    if not isin:
        stats["unmapped_ticker_skipped"] += 1
    return isin


def stockanalysis_actions(path: Path, tmap: dict[str, str]) -> tuple[pd.DataFrame, Counter]:
    doc, stats, items = _load(path), Counter(), []
    for t, rec in doc["tickers"].items():
        for h in rec.get("history") or []:
            isin, amount = _need_isin(t, tmap, stats), _dec(h.get("amount_decimal"))
            if not isin or amount is None or amount <= 0 or not h.get("ex_date"):
                stats["unusable_skipped"] += bool(isin)
                continue
            ex = date.fromisoformat(h["ex_date"])
            declared = _utc(h.get("declared_date"))
            flags = [f"{k}={h[k]}" for k in ("record_date", "pay_date", "declared_date") if h.get(k)]
            items.append({"isin": isin, "ex": ex, "kind": "DIVIDEND", "value": amount.quantize(_Q6),
                          "currency": h.get("currency") or "EGP", "flags": flags,
                          "available_at": declared or _ex_midnight(ex),
                          "observed_at": _utc(rec.get("checked_at_utc")) or _utc(doc["updated_at_utc"])})
    return _rows("STOCKANALYSIS", items, stats), stats


def eodhd_actions(path: Path, tmap: dict[str, str]) -> tuple[pd.DataFrame, Counter]:
    """EODHD split text 'a/b' (e.g. '2.000000/1.000000' = 2 new per 1 old)."""
    doc, stats, items = _load(path), Counter(), []
    for t, rec in doc["tickers"].items():
        isin = _need_isin(t, tmap, stats)
        for s in (rec.get("splits") or []) if isin else []:
            a, _, b = str(s.get("split", "")).partition("/")
            num, den = _dec(a), _dec(b)
            if not (num and den and num > 0 and den > 0 and s.get("date")):
                stats["unusable_skipped"] += 1
                continue
            ex = date.fromisoformat(s["date"])
            items.append({"isin": isin, "ex": ex, "kind": "SPLIT", "value": (num / den).quantize(_Q8), "currency": None,
                          "flags": [f"split={s['split']}"], "available_at": _ex_midnight(ex),
                          "observed_at": _utc(rec.get("checked_at_utc")) or _utc(doc["updated_at_utc"])})
    return _rows("EODHD", items, stats), stats


def _record_date(details: str, event: date) -> date | None:
    """'... record date 25 Nov' -> the latest such date not after the event date (the text has no year)."""
    m = re.search(r"record date (\d{1,2}) ([A-Za-z]{3})", details or "")
    if not m or m.group(2).lower() not in _MONTHS:
        return None
    for year in (event.year, event.year - 1):
        try:
            d = date(year, _MONTHS[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            return None
        if d <= event:
            return d
    return None


def foudalens_actions(path: Path, tmap: dict[str, str]) -> tuple[pd.DataFrame, Counter]:
    """Cash dividends only. event_date is the payment date; the ex-date is DERIVED as record date minus one day (the EGX
    pattern in STOCKANALYSIS rows) and flagged EX_DERIVED_RECORD_MINUS_1D. Bonus shares and stock splits carry no ratio."""
    doc, stats, items = _load(path), Counter(), []
    observed = _utc(doc["fetched_at_utc"])
    for it in doc["items"]:
        if it["event_type"] in ("Bonus shares", "Stock split"):
            stats["split_or_bonus_without_ratio_skipped"] += 1
            continue
        if it["event_type"] != "Cash dividend":
            continue
        isin, amount = _need_isin(it["ticker"], tmap, stats), _dec(it.get("amount_decimal"))
        rec = _record_date(it.get("details"), date.fromisoformat(it["event_date"]))
        if not isin or amount is None or amount <= 0 or rec is None:
            stats["unusable_skipped"] += bool(isin)
            continue
        ex = rec - timedelta(days=1)
        items.append({"isin": isin, "ex": ex, "kind": "DIVIDEND", "value": amount.quantize(_Q6),
                      "currency": it.get("currency") or "EGP", "available_at": _ex_midnight(ex), "observed_at": observed,
                      "flags": ["EX_DERIVED_RECORD_MINUS_1D", f"record_date={rec}", f"pay_date={it['event_date']}",
                                f"status={it['status_label']}", f"section={it['section']}"]})
    return _rows("FOUDALENS", items, stats), stats


def yahoo_actions(collector_root: Path) -> tuple[pd.DataFrame, Counter]:
    """Yahoo dividend/split events of every capture (read only). Per (isin, ex_date, kind) the latest-fetched capture wins;
    the vendor's own record_status and quality flags are kept in source_flags. Yahoo dividend amounts are split-adjusted
    to the vendor's current share basis, so old dividends can legitimately disagree with as-paid sources."""
    stats, latest = Counter(), {}
    for c in iter_captures(collector_root, problems=[]):
        isin = c.provenance.get("isin")
        if c.source != "yahoo" or not isin or not c.events:
            continue
        observed = _utc(c.provenance.get("fetched_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)
        splits = _split_events(c.events)
        per_capture: dict[tuple, list[dict]] = {}
        for e in c.events:
            ex_s = str(e.get("date"))[:10]
            try:
                ex = date.fromisoformat(ex_s)
            except ValueError:
                stats["unusable_skipped"] += 1
                continue
            if is_dividend(e):
                kind, value = "DIVIDEND", _dec(e.get("amount"))
                if value is None or value <= 0:
                    stats["unusable_skipped"] += 1
                    continue
                value = value.quantize(_Q6)
            elif ex_s in splits:
                kind = "SPLIT"
                if len(splits[ex_s]) != 1:
                    stats["ambiguous_split_skipped"] += 1
                    continue
                f = next(iter(splits[ex_s]))
                value = (Decimal(f.numerator) / Decimal(f.denominator)).quantize(_Q8)
            else:
                stats["unusable_skipped"] += 1
                continue
            ann = _utc(e.get("pit_available_timestamp")) or _utc(e.get("announcement_timestamp"))
            flags = [f"record_status={e.get('record_status')}"] + (
                [x for x in json.loads(e["quality_flags"])] if isinstance(e.get("quality_flags"), str) and e["quality_flags"].startswith("[")
                else [])
            per_capture.setdefault((isin, ex, kind), []).append(
                {"isin": isin, "ex": ex, "kind": kind, "value": value, "currency": e.get("currency"), "flags": flags,
                 "available_at": ann or _ex_midnight(ex), "observed_at": observed})
        latest.update(per_capture)  # later capture folders (time order) replace earlier ones for the same key
    items = [i for g in latest.values() for i in g]
    stats["quarantined_rows_kept_flagged"] = sum(1 for i in items if "record_status=QUARANTINED" in i["flags"])
    return _rows("YAHOO_EVENTS", items, stats), stats


def _agree(a: tuple, b: tuple, kind: str) -> bool:
    """(value, currency) pairs: split factors exactly, cash within CASH_TOL of the larger, same currency."""
    if a[1] != b[1]:
        return False
    return a[0] == b[0] if kind == "SPLIT" else abs(a[0] - b[0]) <= Decimal(str(CASH_TOL)) * max(abs(a[0]), abs(b[0]))


def reconcile_actions(actions_asof_df: pd.DataFrame) -> pd.DataFrame:
    """One row per (isin, ex_date, kind). tier AGREE: the largest group of >=2 sources that agree, value = its median, other
    sources listed as DISSENT:<source>. SINGLE_SOURCE: one source, its own value. CONFLICT: sources disagree with no unique
    agreeing group (value NULL, flag ACTION_CONFLICT). Nothing is picked silently."""
    out = []
    for (isin, ex, kind), g in actions_asof_df.groupby(["isin", "ex_date", "kind"], sort=True):
        col = "split_factor" if kind == "SPLIT" else "cash_amount"
        pts = [(r.source_id, (Decimal(str(getattr(r, col))), r.currency)) for r in g.itertuples() if pd.notna(getattr(r, col))]
        srcs = sorted(s for s, _ in pts)
        row = {"isin": isin, "ex_date": ex, "kind": kind, "value": None, "currency": None, "tier": "CONFLICT",
               "n_sources": len(pts), "sources": ",".join(srcs), "flags": "ACTION_CONFLICT"}
        if len(pts) == 1:
            row.update(value=pts[0][1][0], currency=pts[0][1][1], tier="SINGLE_SOURCE", flags="SINGLE_SOURCE")
        elif pts:
            groups = [sorted(s for s, v in pts if _agree(p[1], v, kind)) for p in pts]
            best = max(len(x) for x in groups)
            top = {tuple(x) for x in groups if len(x) == best}
            if best >= 2 and len(top) == 1:
                members = set(next(iter(top)))
                vals = sorted(v[0] for s, v in pts if s in members)
                cur = next(v[1] for s, v in pts if s in members)
                row.update(value=vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2,
                           currency=cur, tier="AGREE",
                           flags=",".join(f"DISSENT:{s}" for s in srcs if s not in members))
        out.append(row)
    return pd.DataFrame(out, columns=["isin", "ex_date", "kind", "value", "currency", "tier", "n_sources", "sources", "flags"])
