"""Run a small REAL-data sample through the documented CSV route, including rejection cases.

Input: a local transcription JSON of vendor values (``data/real_sample/*.json``, git-ignored because vendor data must not
be redistributed). The script writes CSVs + provenance sidecars into a fresh work dir, imports them into a fresh REAL
store, runs the daily report and prints an evidence summary (JSON) with coverage quantification.

    uv run python scripts/real_sample/run_real_sample.py data/real_sample/bigdata_transcription.json --out /tmp/real_sample
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ingest.coverage import coverage_report
from egxlab.ingest.csv_import import ProvenanceError, import_csv
from egxlab.ops.throwaway_home import prepare_home


def prov(dataset: str, t: dict, **kw) -> dict:
    return {"dataset": dataset, "origin": "REAL", "source_id": "bigdata.com:fmp",
            "source_identity": t["channel"], "source_url": "https://bigdata.com", "retrieved_at": t["retrieved_at"],
            "published_at_policy": "unknown", "retention_basis": "owner's Bigdata.com subscription; private local use; not redistributed",
            "default_currency": "EGP", "date_format": None, "notes": "transcribed from connector response", **kw}


def write(work: Path, name: str, header: str, rows: list[str], provenance: dict | None) -> Path:
    p = work / name
    p.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    if provenance is not None:
        (work / (name + ".provenance.json")).write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return p


def sun_thu_days(a: date, b: date) -> int:
    """Upper bound on EGX sessions (Sun–Thu, holidays unknown) — labelled estimate, not a calendar."""
    n, d = 0, a
    while d <= b:
        n += d.weekday() not in (4, 5)
        d += timedelta(days=1)
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("transcription")
    ap.add_argument("--out", default=None, help="work dir (default: a new temporary directory); an existing one is reset only "
                    "if it carries the throwaway marker (egxlab.ops.throwaway_home)")
    a = ap.parse_args()
    t = json.loads(Path(a.transcription).read_text(encoding="utf-8"))
    out = prepare_home(a.out, "real-sample")
    work = out / "csv"
    work.mkdir(parents=True)
    st = load_settings(home=out / "home", mode="real")
    s = Store.open(st.db_path)
    ev: dict = {"retrieved_at": t["retrieved_at"], "imports": {}, "rejections": {}}

    sec_rows = [f'{x["security_id"]},2000-01-01,,{x["ticker"]},{x["isin"]},"{x["name_en"]}",,,{x["sector"]},EGP,LISTED,{x["listing"]}'
                for x in t["securities"]]
    sec = write(work, "securities.csv", "security_id,valid_from,valid_to,ticker,isin,name_en,name_ar,issuer_id,sector,currency,status,aliases",
                sec_rows, prov("securities", t))
    px_rows = []
    for q in t["quotes"]:
        d = datetime.fromisoformat(q["vendor_timestamp"]).astimezone(timezone(timedelta(hours=3))).date()
        # vendor volume 0 on a quote is treated as unknown, not as "no trade"
        px_rows.append(f'{q["ticker"]},{d.isoformat()},,,,{q["close"]},,,,{q["currency"]},EGP,')
    # rejection cases inside an otherwise valid file
    px_rows += ["SWDY,2024-07-23,,,,70.10,,,,EGP,EGP,",          # unknown security (not in master)
                "COMI,23/07/2024,,,,81.20,,,,EGP,EGP,",          # ambiguous date format, none declared
                'COMI,2024-07-24,,,,"1,234.5",,,,EGP,EGP,',     # thousands separator -> ambiguous number
                "COMI,2024-07-25,,,,4.10,,,,USD,USD,"]           # non-EGP currency, no FX conversion
    px = write(work, "prices.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at",
               px_rows, prov("prices", t))
    ca_rows = [f'div_{d["ticker"]}_{d["ex_date"]},{d["ticker"]},CASH_DIVIDEND,,{d["ex_date"]},{d["record_date"]},{d["payment_date"]},,,{d["cash"]},EGP,'
               for d in t["dividends"]]
    ca = write(work, "corporate_actions.csv", "action_id,security_ref,action_type,announced_at,ex_date,record_date,payment_date,ratio_new,ratio_old,cash_per_share,currency,subscription_price",
               ca_rows, prov("corporate_actions", t))
    noprov = write(work, "prices_no_provenance.csv", "security_ref,date,open,high,low,close,volume,value_traded,trades,currency,unit,published_at",
                   ["COMI,2024-07-23,,,,81.20,,,,EGP,EGP,"], None)
    rules = write(work, "market_rules.csv", "rule_id,rule_type,scope,value_json,effective_from,effective_to,adopted_at,published_at,verification,primary_source,notes",
                  ['r_unsourced,COMMISSION,broker:unknown,"{""rate"": ""0.001""}",2026-01-01,,,,VERIFIED,,claimed verified without a source'],
                  prov("market_rules", t))

    for name, p in (("securities", sec), ("prices", px), ("corporate_actions", ca), ("market_rules", rules)):
        rep = import_csv(s, p)
        ev["imports"][name] = {"counts": rep.counts, "quarantined": len(rep.quarantine_ids)}
    try:
        import_csv(s, noprov)
        ev["rejections"]["missing_provenance"] = "NOT REJECTED (bug)"
    except ProvenanceError as e:
        ev["rejections"]["missing_provenance"] = f"refused: {e}"
    ev["quarantine_reasons"] = sorted({q["reason"] for q in s.quarantined()})

    today = date.fromisoformat(t["retrieved_at"][:10])
    cov = coverage_report(s, date(2024, 1, 1), today)
    ev["coverage_observed_calendar"] = [c.as_dict() | {"missing_sessions": len(c.as_dict()["missing_sessions"])} for c in cov]
    first_quote = min(datetime.fromisoformat(q["vendor_timestamp"]).date() for q in t["quotes"]) if t["quotes"] else today
    bound = sun_thu_days(first_quote, today)
    ev["coverage_estimate"] = {
        "basis": "Sun–Thu weekdays from the first quote to retrieval date; EGX holidays unknown, so this is an UPPER bound on sessions",
        "upper_bound_sessions": bound, "bars_held": {x["ticker"]: sum(1 for q in t["quotes"] if q["ticker"] == x["ticker"]) for x in t["securities"]},
        "history_needed_for_empirical_forecast": st.min_history_sessions,
        "securities_with_no_vendor_data": [x["ticker"] for x in t.get("no_data", [])]}
    r = pipeline.run_daily(s, st)
    b = r.report.body
    ev["daily_report"] = {"status": r.status, "as_of": b["as_of_session"], "flags": b["coverage"]["flags"],
                          "cards": [{k: c[k] for k in ("ticker", "price", "price_session", "stale", "action", "reason", "coverage_flags")} for c in b["cards"]],
                          "verify_report": pipeline.verify_report(s, r.report.report_id, r.paths["json"])}
    s.close()
    (out / "evidence.json").write_text(json.dumps(ev, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(ev, indent=2, default=str, ensure_ascii=False))


if __name__ == "__main__":
    main()
