"""End-to-end DEMO: fictional securities, assumed rules, labelled everywhere.

1. Build the deterministic demo dataset, ingest fictional news through the real extraction path,
   and seed a small DEMO actual-lane ledger.
2. Optionally register the labelled, unvalidated DEMO strategy so the Buy/Sell and paper-lane
   flows can be seen. It is never visible in real mode.
3. Replay daily runs over the last ``replay_sessions`` sessions on the source-availability clock.
   This is labelled RETROSPECTIVE and DEMO-only. It lets forecasts mature, so confidence and
   paper fills can be demonstrated.
"""
from __future__ import annotations

import shutil
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from egxlab import pipeline
from egxlab.config import ROOT, Settings
from egxlab.db.store import Store
from egxlab.extract.numeric_gate import seed_demo_numeric_facts
from egxlab.ingest.demo import build_demo
from egxlab.marketdata import sessions as market_sessions
from egxlab.library import ingest_demo_library
from egxlab.news import ingest_demo_news

CAIRO = ZoneInfo("Africa/Cairo")


def build(settings: Settings, *, fresh: bool = True, with_strategy: bool = True, seed: int = 7) -> Store:
    assert settings.mode == "demo", "demo build requires mode=demo"
    if fresh and settings.db_path.exists():
        for p in settings.home.glob(settings.db_path.name + "*"):
            p.unlink()
        shutil.rmtree(settings.reports_dir, ignore_errors=True)
    store = Store.open(settings.db_path)
    build_demo(store, seed=seed)
    ingest_demo_news(store, ROOT / "fixtures" / "sources")
    ingest_demo_library(store, settings, ROOT / "fixtures" / "library")
    seed_demo_numeric_facts(store)
    pipeline.seed_demo_ledger(store, settings.account_id)
    if with_strategy:
        pipeline.register_demo_strategy(store)
    return store


def replay(store: Store, settings: Settings, replay_sessions: int = 60) -> list[pipeline.RunResult]:
    cal = market_sessions(store)
    out = []
    for d in (cal[-replay_sessions:] if replay_sessions > 0 else []):
        issued = datetime.combine(d, time(17, 0), tzinfo=CAIRO)
        out.append(pipeline.run_daily(store, settings, as_of=d, issued_at=issued, knowledge="available"))
    return out
