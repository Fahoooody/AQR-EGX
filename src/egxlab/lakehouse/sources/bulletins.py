"""EGX insider and investor-flow rows from owner-downloaded bulletin PDFs, through the T-141 parser (no parsing here).
available_at is ASSUMED: the session date + 1 calendar day, 00:00 Cairo (every row carries AVAILABILITY_ASSUMED); the report's own
publication time is not on the document. observed_at is the PDF file's mtime. The parser never supplies an ISIN: it is matched
from the company name against the security master by exact normalized name, else NULL + ISIN_UNMATCHED (no fuzzy guess)."""
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

from egxlab.ops.egx_bulletins import parse_bulletin
from egxlab.staging.core import CAIRO

AVAILABILITY_RULE = "session date + 1 day 00:00 Cairo"
GROUPS = {"Insider": "INSIDER_BOARD", "Major Shareholder": "INSIDER_BOARD",
          "related parties for insider": "CONNECTED_GROUP", "related parties for Major Shareholder": "CONNECTED_GROUP"}
INSIDER_COLUMNS = ["source_id", "session_date", "company_name", "isin", "position_raw", "position_group", "side", "shares",
                   "pct_of_company", "document_sha256", "page", "row", "source_flags", "available_at", "observed_at"]
FLOW_COLUMNS = ["source_id", "session_date", "scope", "nationality", "metric", "value_egp", "document_sha256", "available_at",
                "observed_at"]
METRICS = ("buy", "sell", "net_buy", "buy_plus_sell")


def norm_name(name: str) -> str:
    return " ".join(str(name).casefold().split())


def name_to_isin(securities: pd.DataFrame) -> dict[str, str]:
    """normalized name -> isin for names that identify exactly one ISIN (an ambiguous name is left out)."""
    d = securities.dropna(subset=["name", "isin"]).assign(k=lambda x: x["name"].map(norm_name))
    one = d.groupby("k")["isin"].nunique()
    return {k: g["isin"].iloc[0] for k, g in d.groupby("k") if one[k] == 1}


def _available(session: str) -> datetime:
    return datetime.combine(date.fromisoformat(session) + timedelta(days=1), time(0, 0), CAIRO).astimezone(timezone.utc)


def insider_rows(parsed: dict, sha: str, names: dict[str, str], observed_at: datetime) -> pd.DataFrame:
    avail, rows = _available(parsed["session_date"]), []
    for r in parsed["tables"]["insider_trades"]:
        isin = names.get(norm_name(r["reported_company"]))
        flags = ["AVAILABILITY_ASSUMED"] + ([] if isin else ["ISIN_UNMATCHED"])
        rows.append({"source_id": "EGX_BULLETIN", "session_date": date.fromisoformat(parsed["session_date"]),
                     "company_name": r["reported_company"], "isin": isin, "position_raw": r["position"],
                     "position_group": GROUPS[r["position"]], "side": r["side"].upper(), "shares": Decimal(r["shares"]),
                     "pct_of_company": None, "document_sha256": sha, "page": r["pdf_page"], "row": r["table_row"],
                     "source_flags": ",".join(flags), "available_at": avail, "observed_at": observed_at})
    return pd.DataFrame(rows, columns=INSIDER_COLUMNS)


def flow_rows(parsed: dict, sha: str, observed_at: datetime) -> pd.DataFrame:
    avail, rows = _available(parsed["session_date"]), []
    for r in parsed["tables"]["investor_flows"]:
        for m in METRICS:
            if r.get(m) is None:  # a blank cell stays absent, never 0
                continue
            rows.append({"source_id": "EGX_BULLETIN", "session_date": date.fromisoformat(parsed["session_date"]),
                         "scope": f"{r['market_scope']}/{r['trader_category']}", "nationality": r["nationality"], "metric": m,
                         "value_egp": Decimal(r[m]) * 1_000_000, "document_sha256": sha, "available_at": avail,
                         "observed_at": observed_at})
    return pd.DataFrame(rows, columns=FLOW_COLUMNS)


def bulletin_rows(pdfs: list[Path], names: dict[str, str]) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """(insider rows, flow rows, per-PDF accepted/refused list). A PDF the parser refuses is skipped and listed."""
    ins, flows, seen = [], [], []
    for pdf in sorted(pdfs):
        raw = pdf.read_bytes()
        try:
            parsed = parse_bulletin(raw)
        except Exception as e:  # any non-bulletin PDF: skipped and listed, never guessed
            seen.append({"file": pdf.name, "accepted": False, "reason": f"{type(e).__name__}: {e}"[:200]})
            continue
        sha, obs = hashlib.sha256(raw).hexdigest(), datetime.fromtimestamp(pdf.stat().st_mtime, tz=timezone.utc)
        if parsed["document_type"] == "insider_trades":
            ins.append(insider_rows(parsed, sha, names, obs))
        else:
            flows.append(flow_rows(parsed, sha, obs))
        seen.append({"file": pdf.name, "accepted": True, "document_type": parsed["document_type"],
                     "session_date": parsed["session_date"], "sha256": sha})
    cat = lambda fs, cols: pd.concat(fs, ignore_index=True) if fs else pd.DataFrame(columns=cols)
    return cat(ins, INSIDER_COLUMNS), cat(flows, FLOW_COLUMNS), seen
