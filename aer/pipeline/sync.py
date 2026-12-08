"""Backward-compatible module alias to ``egxlab.market.live_feed.sync``."""
from __future__ import annotations

from pathlib import Path
import sys

_ROOT_DIR = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT_DIR / "src"), str(_ROOT_DIR / "aer")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pipeline as _aer_pkg  # noqa: F401,E402
from egxlab.market.live_feed import sync as _impl  # noqa: E402

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
