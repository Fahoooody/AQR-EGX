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
import stat
from dataclasses import replace
from datetime import datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory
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


def initialize_desktop(settings: Settings) -> None:
    """Create the desktop's separate demo once, without resetting any existing workspace."""
    home = settings.home
    marker = ".aqr-desktop-demo"
    if settings.mode != "demo":
        raise ValueError("Desktop demo requires its own demo directory.")
    try:
        attributes = getattr(home.lstat(), "st_file_attributes", 0)
    except FileNotFoundError:
        attributes = 0
    if home.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Desktop demo requires its own demo directory.")
    if home.exists():
        if (home / marker).is_file() and settings.db_path.is_file():
            return
        raise ValueError("The desktop demo directory already exists without a completed demo. It was left in place.")

    # Produce a complete workspace on the same volume, then publish it in one rename.
    with TemporaryDirectory(prefix="aqr-seed-", dir=home.parent) as folder:
        staged = replace(settings, home=Path(folder) / "demo")
        with build(staged, fresh=False) as store:
            replay(store, staged, replay_sessions=3)
        (staged.home / marker).write_text("AQR desktop demo\n", encoding="utf-8")
        staged.home.rename(home)


def replay(store: Store, settings: Settings, replay_sessions: int = 60) -> list[pipeline.RunResult]:
    cal = market_sessions(store)
    out = []
    for d in (cal[-replay_sessions:] if replay_sessions > 0 else []):
        issued = datetime.combine(d, time(17, 0), tzinfo=CAIRO)
        out.append(pipeline.run_daily(store, settings, as_of=d, issued_at=issued, knowledge="available"))
    return out
