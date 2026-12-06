"""Backward-compatible module alias to ``egxlab.market.live_feed.llm``."""
from __future__ import annotations

import sys

import pipeline as _aer_pkg  # noqa: F401
from egxlab.market.live_feed import llm as _impl

sys.modules[__name__] = _impl
