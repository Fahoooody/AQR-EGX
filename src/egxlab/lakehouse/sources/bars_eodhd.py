"""Bars from the owner's EODHD state folder (<root>/<UTC day>/<TICKER>/{eodhd.json, case.json}), read only.
Raw `close` is used; `adjusted_close` is never read. Every day folder is one version of its bars."""
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from egxlab.staging.core import EgxCalendar

from ._common import BAR_COLUMNS, Q6, dec, sha_files
from .timing import make_available_at

CURRENCY = "EGP"  # case.json records the instrument as an EGP equity in the EODHD catalogue; the bars carry no currency field


def eodhd_bars(eodhd_root, *, calendar: EgxCalendar | None = None, problems: list | None = None):
    """-> (bars_raw rows, securities-hint rows, provenance with the files read)."""
    problems = problems if problems is not None else []
    root = Path(eodhd_root)
    avail = make_available_at(calendar)
    rows, hints, prov = [], {}, []
    for folder in sorted(root.glob("*/*")):
        bars_f, case_f = folder / "eodhd.json", folder / "case.json"
        if not (bars_f.is_file() and case_f.is_file()):
            continue
        case = json.loads(case_f.read_text(encoding="utf-8-sig"))
        isin = case.get("isin")
        try:
            observed = datetime.fromisoformat(str(case.get("captured_at")).replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"{case_f}: no readable captured_at; observed_at cannot be guessed")
        if observed.tzinfo is None:
            observed = observed.replace(tzinfo=timezone.utc)
        if not isin:
            problems.append({"capture": f"{folder.parent.name}/{folder.name}", "code": "NO_ISIN"})
            continue
        out, bad = [], 0
        for r in json.loads(bars_f.read_text(encoding="utf-8-sig")):
            try:
                d = date.fromisoformat(str(r.get("date"))[:10])
            except ValueError:
                bad += 1
                continue
            px = {k: dec(r.get(k)) for k in ("open", "high", "low", "close")}
            if px["close"] is None or any(px[k] is None and r.get(k) is not None for k in px):
                bad += 1
                continue
            vol = dec(r.get("volume"))
            out.append({"source_id": "EODHD", "isin": isin, "ticker": folder.name, "trade_date": d,
                        **{k: None if v is None else v.quantize(Q6) for k, v in px.items()},
                        "volume": None if vol is None else int(round(vol)), "value": None, "currency": CURRENCY,
                        "price_basis": "RAW", "source_flags": None, "available_at": avail(d), "observed_at": observed})
        hints.setdefault(isin, {"isin": isin, "ticker": folder.name, "name": None})
        if bad:
            problems.append({"capture": f"{folder.parent.name}/{folder.name}", "code": "ROWS_SKIPPED", "source": "eodhd",
                             "isin": isin, "counts": {"date_or_price": bad}})
        rows += out
        prov.append({"capture": f"{folder.parent.name}/{folder.name}", "source_id": "EODHD", "rows_out": len(out),
                     "observed_at": observed.isoformat(), "files": sha_files(root, [bars_f, case_f])})
    return (pd.DataFrame(rows, columns=BAR_COLUMNS), pd.DataFrame(list(hints.values()), columns=["isin", "ticker", "name"]), prov)
