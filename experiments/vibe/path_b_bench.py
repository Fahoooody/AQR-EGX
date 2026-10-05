"""Path B timing: baseline snapshots on a synthetic FIXTURE store (not real data, not evidence).

    uv run python experiments/vibe/path_b_bench.py [n_securities] [n_sessions]
"""
import sys
import tempfile
import time
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

import numpy as np
import pandas as pd

import egxlab.marketdata as md
from egxlab import contracts as C
from egxlab.db.store import Store
from egxlab.features import baseline_feature_set, compute_snapshots
from egxlab.marketdata import Bar, put_bars

n_sec = int(sys.argv[1]) if len(sys.argv) > 1 else 250
n_ses = int(sys.argv[2]) if len(sys.argv) > 2 else 500
T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)
rng = np.random.default_rng(0)
sessions = [d.date() for d in pd.bdate_range("2024-01-01", periods=n_ses)]
with tempfile.TemporaryDirectory() as td:
    store = Store.open(Path(td) / "bench.sqlite")
    md.utcnow = lambda: T0
    obs = C.SourceObservation(observation_id="bench", origin=C.Origin.FIXTURE, source_id="fixture:bench",
                              source_identity="synthetic", fetched_at=T0, content_hash=C.content_hash("bench"),
                              parser_version="bench")
    px = 50 * np.exp(np.cumsum(rng.normal(0, .02, (n_ses, n_sec)), axis=0))
    bars = [Bar(f"S{j:04d}", sessions[i], D(f"{px[i, j]:.4f}"), D(f"{px[i, j]:.4f}"), D(f"{px[i, j]:.4f}"),
                D(f"{px[i, j]:.4f}"), D(1000 + i), D(f"{px[i, j] * (1000 + i):.2f}"))
            for i in range(n_ses) for j in range(n_sec)]
    t = time.perf_counter(); put_bars(store, bars, obs, available_at=T0); t_load = time.perf_counter() - t
    import resource
    t = time.perf_counter()
    snaps = compute_snapshots(store, sessions[-1], T0, baseline_feature_set(), C.Origin.FIXTURE)
    dt = time.perf_counter() - t
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(f"securities={n_sec} sessions={n_ses} rows={len(bars)} load={t_load:.1f}s "
          f"snapshots={len(snaps)} compute={dt:.2f}s peak_rss={peak:.0f}MB")
    store.close()
