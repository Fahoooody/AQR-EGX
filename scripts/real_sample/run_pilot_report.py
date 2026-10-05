"""Sample REAL-mode daily report over the owner's EGX data pilot, showing research-only abstentions.

Stages the pilot package (``egxlab.staging.pilot``) into a fresh REAL home with an EMPTY actual portfolio, no approved
strategy (so the separate paper lane has nothing to trade) and AI disabled, then runs the daily report at a fixed
issue time just after the owner's capture. Nothing in the pilot is admitted, so every card must abstain and say why.

    uv run python scripts/real_sample/run_pilot_report.py data/pilot_raw/egx_data_pilot --out docs/evidence/pilot_real_report

By default the report covers five sample securities (three with EGX histories and Yahoo/Kaggle backfills, one with the
quote snapshot only, one US$ instrument) so the committed evidence carries only a handful of vendor values. The
coverage manifest covers all 222 snapshot ISINs and contains sessions and reasons, not prices. ``--all`` reports on
every snapshot security (keep that output git-ignored).
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from egxlab import pipeline
from egxlab.config import load_settings
from egxlab.db.store import Store
from egxlab.ops.throwaway_home import prepare_home
from egxlab.ledger import writer as lw
from egxlab import contracts as C
from egxlab.staging.core import EgxCalendar, admission_report
from egxlab.staging.pilot import coverage_manifest, import_pilot, register_snapshot_securities, write_coverage

SAMPLE = {"EGS60121C018": "COMI (history ends 2026-10-04; date conflict with quote)",
          "EGS73541C012": "CCAP (history ends 2026-10-01)",
          "EGS69101C011": "HRHO (history ends 2026-10-01)",
          "EGS691S1C011": "TMGH (quote snapshot only)",
          "EGS60182C010": "EGBE (US$ instrument)"}
ISSUED_AT = datetime(2026, 10, 5, 13, 45, tzinfo=timezone.utc)      # 16:45 Cairo, after the 5 Oct close + publish lag
AS_OF = date(2026, 10, 5)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pilot_dir")
    ap.add_argument("--out", default="docs/evidence/pilot_real_report")
    ap.add_argument("--home", default=None, help="throwaway REAL home (default: a new temporary directory). An existing "
                    "directory is reset only if it carries the throwaway marker; data homes and the repository are refused")
    ap.add_argument("--all", action="store_true", help="report on every snapshot security")
    a = ap.parse_args()
    pilot, out = Path(a.pilot_dir), Path(a.out)
    home = prepare_home(a.home, "pilot-report")
    print(f"throwaway home: {home}")
    out.mkdir(parents=True, exist_ok=True)
    st = load_settings(home=home, mode="real")
    assert st.ai.provider == "none", "sample report must run with AI disabled"
    s = Store.open(st.db_path)
    try:
        t0 = time.monotonic()
        summary = import_pilot(s, pilot)
        again = import_pilot(s, pilot)
        n_sec = register_snapshot_securities(s, pilot, isins=None if a.all else set(SAMPLE))
        import_secs = round(time.monotonic() - t0, 1)

        snapshot = list(csv.DictReader((next(pilot.glob("captures/*/current_security_mapping.csv"))).open(encoding="utf-8-sig")))
        all_isins = sorted({r["isin"] for r in snapshot})
        cal = EgxCalendar.load()
        cov = coverage_manifest(s, all_isins, now=ISSUED_AT, calendar=cal)
        write_coverage(cov, out / "coverage_manifest.json", out / "coverage_manifest.csv")

        actual = lw.events(s, C.Lane.ACTUAL, st.account_id)
        r = pipeline.run_daily(s, st, as_of=AS_OF, issued_at=ISSUED_AT)
        body = r.report.body
        rerun = pipeline.run_daily(s, st, as_of=AS_OF, issued_at=ISSUED_AT)

        (out / "report.md").write_text(Path(r.paths["md"]).read_text(encoding="utf-8"), encoding="utf-8")
        (out / "report.json").write_text(json.dumps(body, indent=1, ensure_ascii=False, default=str), encoding="utf-8")

        decisions = admission_report(s, all_isins, now=ISSUED_AT, calendar=cal)
        reason_counts: dict[str, int] = {}
        for d in decisions:
            for reason in d.reasons:
                k = reason.split(":")[0] + (":" + reason.split(":")[1] if reason.startswith(("CURRENCY", "BASIS", "ISSUE")) else "")
                k = k.split("@")[0]
                reason_counts[k] = reason_counts.get(k, 0) + 1
        cards = body["cards"]
        evidence = {
            "issued_at": ISSUED_AT.isoformat(), "as_of_session": AS_OF.isoformat(),
            "expected_last_completed_session": cal.last_expected_completed_session(ISSUED_AT).isoformat(),
            "calendar_verification": cal.verification,
            "mode": st.mode, "ai_status": body["coverage"]["ai_status"],
            "actual_portfolio_events": len(actual), "paper_lane": "no approved strategy -> no paper proposals or fills",
            "staging_seconds_incl_idempotent_rerun": import_secs,
            "import_summary": summary, "second_import_summary": again,
            "securities_registered_from_current_snapshot": n_sec,
            "snapshot_isins": len(all_isins), "admitted": sum(d.admitted for d in decisions),
            "not_admitted_reason_counts": dict(sorted(reason_counts.items())),
            "report": {"run_id": body["run_id"], "status": r.status, "rerun_reused": rerun.reused,
                       "rerun_same_report": rerun.report.report_id == r.report.report_id,
                       "cards": len(cards), "actions": sorted({c["action"] for c in cards}),
                       "all_abstain": all(c["action"] == "ABSTAIN" for c in cards),
                       "cards_with_research_only_block": sum(1 for c in cards if c.get("research_only")),
                       "coverage_flags": body["coverage"]["flags"]},
            "sample": SAMPLE if not a.all else "all snapshot securities",
        }
        (out / "evidence.json").write_text(json.dumps(evidence, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(json.dumps(evidence["report"], indent=1), "\nadmitted:", evidence["admitted"], "of", len(all_isins))
    finally:
        s.close()


if __name__ == "__main__":
    main()
