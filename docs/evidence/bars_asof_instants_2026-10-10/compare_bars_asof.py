"""Before/after comparison of marketdata.bars_asof on one synthetic DEMO home (scratch only).

usage: python compare_bars_asof.py build <home>
       python compare_bars_asof.py measure <home> <out.json> [replay_sessions]
The egxlab imported is whichever src is first on PYTHONPATH (old HEAD export or the repair worktree).
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import egxlab
from egxlab import contracts as C
from egxlab.config import Settings
from egxlab.db.store import Store
from egxlab.execution.definition import decision_cutoff
from egxlab.marketdata import bars_asof, sessions

CAIRO = ZoneInfo("Africa/Cairo")
DEMO = [C.Origin.DEMO]


def h(df, cols=("security_id", "session", "version", "close")):
    rows = [[str(v) for v in r] for r in df[list(cols)].itertuples(index=False, name=None)] if len(df) else []
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]


def build(home: Path) -> None:
    from egxlab.ops import demo
    demo.build(Settings(home=home, mode="demo"), with_strategy=True)


def measure(home: Path, out: Path, replay_n: int) -> None:
    from egxlab.ops import demo
    settings = Settings(home=home, mode="demo")
    store = Store.open(settings.db_path)
    cal = sessions(store)
    last = cal[-60:]
    res: dict = {"egxlab": egxlab.__file__, "sessions": len(cal), "first": str(cal[0]), "last": str(cal[-1]),
                 "decision_cutoff": {}, "snapshot_utc_cutoff": {}, "issued_cairo_cutoff": {}}
    for s in last:
        cut = decision_cutoff(s)
        for clock in ("available", "recorded"):
            df = bars_asof(store, cut, knowledge=clock, origins=DEMO)
            res["decision_cutoff"][f"{s}/{clock}"] = [len(df), h(df)]
        issued = datetime.combine(s, time(17, 0), tzinfo=CAIRO)
        df = bars_asof(store, issued.astimezone(timezone.utc), knowledge="available", origins=DEMO, end=s)
        res["snapshot_utc_cutoff"][str(s)] = [len(df), int((df["session"] == s).sum()) if len(df) else 0, h(df)]
        df = bars_asof(store, issued, knowledge="available", origins=DEMO, end=s)
        res["issued_cairo_cutoff"][str(s)] = [len(df), int((df["session"] == s).sum()) if len(df) else 0, h(df)]
    runs = demo.replay(store, settings, replay_sessions=replay_n)
    res["replay"] = [{"as_of": str(r.report.as_of_session), "status": r.status, "report_id": r.report.report_id,
                      "numeric_hash": r.report.numeric_hash} for r in runs]
    snaps = list(store.query(C.FeatureSnapshot))
    by: dict[str, list] = {}
    for sn in snaps:
        d = sn.model_dump(mode="json")
        by.setdefault(str(d.get("as_of_session")), []).append(d.get("input_hash"))
    res["feature_snapshots"] = {k: [len(v), hashlib.sha256(json.dumps(sorted(map(str, v))).encode()).hexdigest()[:16]]
                                for k, v in sorted(by.items())}
    store.close()
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print("wrote", out, "egxlab from", egxlab.__file__)


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build(Path(sys.argv[2]))
    else:
        measure(Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 10)
