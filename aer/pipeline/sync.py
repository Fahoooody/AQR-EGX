"""Backward-compatible module alias to ``egxlab.market.live_feed.sync``."""
from __future__ import annotations

import sys

import pipeline as _aer_pkg  # noqa: F401
from egxlab.market.live_feed import sync as _impl

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_impl.main())

sys.modules[__name__] = _impl
