"""The daily market collection as a portable, restartable job.

Why this exists
---------------
The owner's daily collection runs from a Windows scheduled task that calls ``Run-Collection.ps1`` in the collector folder
and then ``scripts/Run-Market-Pipeline.ps1`` in this repository. It cannot run while the PC is off, and a missed window
is not caught up. This package is the same run expressed as a process that a Linux container can execute: the same
steps, the same arguments, the same request caps and cooldowns, and the same outcome vocabulary, with its evidence and
its state kept in private durable storage instead of on one machine.

What it deliberately does not do
--------------------------------
* It does not change the collector's source permissions, caps, cooldowns or same-day reuse. Those live in
  ``collect.py`` and are passed through unchanged; this package only decides the order and records what happened.
* It does not admit anything. Every record it writes is ``RESEARCH_ONLY`` and ``production_eligible: false``.
* It does not turn a failure into a success. A required step that exits non-zero is CRITICAL, an optional-source
  failure is DEGRADED_OPTIONAL_SOURCE, a PARTIAL market build is DEGRADED_MARKET_OUTPUT, and a launcher that could not
  report at all is ERROR. The process exit code and the record always agree.
* It does not decide that a run passed live validation. It reports what this run observed, and nothing more.

Modules
-------
``plan``    the step plan: what runs, in which order, with which limits, optional or required
``runner``  executes the plan, captures evidence per step, and computes the outcome
``store``   a small object-store interface (GCS in the cloud, a directory in tests)
``state``   the lease, the SQLite restore/backup, and the pointers that make the last good state recoverable
``pilot``   the separate acceptance rules for the one-live/one-offline pilot; it never rewrites an exit code
``cli``     ``run``, ``offline-restore``, ``plan``, ``pull`` and ``verify-state``
"""
from __future__ import annotations

VERSION = "1.0"
ADMISSION = "RESEARCH_ONLY"

# The outcome vocabulary and exit codes of Run-Collection.ps1, unchanged. The scheduled task's LastTaskResult and
# run.json's `outcome` are two views of one verdict, and a nonzero code is never converted to success.
HEALTHY = "HEALTHY"                                   # 0
CRITICAL = "CRITICAL"                                 # 1  a required step failed, or the build FAILED/EMPTY/UNAVAILABLE
DEGRADED_OPTIONAL_SOURCE = "DEGRADED_OPTIONAL_SOURCE"  # 2  an optional source failed; required collection succeeded
DEGRADED_MARKET_OUTPUT = "DEGRADED_MARKET_OUTPUT"     # 3  the build published PARTIAL, or its verdict was unreadable
ERROR = "ERROR"                                       # 4  the launcher failed before it could report

EXIT_CODES = {HEALTHY: 0, CRITICAL: 1, DEGRADED_OPTIONAL_SOURCE: 2, DEGRADED_MARKET_OUTPUT: 3, ERROR: 4}

#: A build state that means the market half did not happen at all.
PIPELINE_FATAL_STATES = ("FAILED", "EMPTY", "UNAVAILABLE")

NOTE = "Process completion is separate from per-stock quality and source availability."
