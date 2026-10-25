"""The market-data view of AQR: collected observations, assembled into one inspectable snapshot.

What this package is for
------------------------
The collector already records whole-market quotes, close/volume history and failed attempts; the information service adds
Mubasher statements, quotes and dated announcements. None of that was reachable from the application. ``egxlab.market``
assembles it into ONE append-only JSON snapshot that the API serves and the screen displays.

What it is not
--------------
This is descriptive data. Nothing in this package admits a price to a report, a forecast, a portfolio value, a backtest
or a recommendation, and no function here changes an admission status. Every number carries its own source, its own
observation time and its own state, and a missing value stays missing.

Modules
-------
``mubasher``  reads a hash-verified capture exported by the information service (no network, no JavaScript execution).
``build``     assembles the snapshot from the collector's retained state plus that export.
"""
from __future__ import annotations

SCHEMA = "aqr.market.snapshot/1"
BUILDER = "egxlab.market.build/1"

# Display labels (see CONTRACT.md §2). They describe the evidence for a displayed value; they never replace the
# analytical admission status, which is reported separately on every card.
OBSERVED = "Observed"
CHECKED = "Checked"
NEEDS_REVIEW = "Needs review"

DISPLAY_LABELS = (OBSERVED, CHECKED, NEEDS_REVIEW)

__all__ = ["SCHEMA", "BUILDER", "OBSERVED", "CHECKED", "NEEDS_REVIEW", "DISPLAY_LABELS"]
