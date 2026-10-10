# `bars_asof` residuals and the decision cutoff (2026-10-10): synthetic evidence

Synthetic fixtures and in-memory stores only. Nothing here is an investment result and nothing says what real stored
records contain.

Source: the independent audit of `4c66e54` (read-only folder `independent_audit_bars_asof_4c66e54_20261010`, not
modified). The original instant-comparison repair stands; these are three bounded follow-ups to it.

## Reproduction (before)

The audit's probe file (`checks/test_residual_instants.py`, copied and run unchanged) gave **11 failed, 2 passed**
against `4c66e54`; after the repair it gives **13 passed**.

## Findings and repairs

**F1 (P2): a malformed stored offset was normalized.** `_instant` accepted any two digits for offset hours and minutes,
and `datetime.fromisoformat` carried the overflow, so `13:00:00+01:99` was read as 10:21Z and `+00:60` as 12:00Z.
Repair (`src/egxlab/marketdata.py`): the offset is checked as written before a datetime is built: hours 00-23, minutes
00-59, else the existing field-and-value `ValueError`. ASCII-only digits, calendar validation and the exact stored
fraction (`Decimal("0." + digits)`, sub-microsecond digits kept) are unchanged. Valid non-hour offsets (`+05:45`,
`-03:30`), `+00:00`, `-00:00` and `Z` parse as before. Stored text is never rewritten.

**F2 (P3): the cutoff was split before it was converted to UTC.** `_cutoff_instant` dropped the local microseconds,
converted the whole second, and built the fraction with `Decimal(...).scaleb(-6)`. A zone offset with fractional
seconds left a fraction inside the "whole second", so `13:00:00.250000+00:00:00.5` (12:59:59.75Z) admitted a bar at
12:59:59.9Z; and the ambient `decimal` context (precision 3, `ROUND_UP`) turned a `.123456` cutoff into `.124`.
Repair: the complete cutoff is converted to UTC first, then split; the fraction is `Decimal(f"{us}E-6")`, which is
exact in any context. The ambiguous or nonexistent local-time guard on the input is kept.

**F3 (P2): the daily cutoff took the first of two 23:59:59 occurrences.** `decision_cutoff(s)` was
`datetime.combine(s, 23:59:59, CAIRO)`, i.e. `fold=0`. On 2026-10-29, when Cairo's clocks fall back, local 23:59:59
happens at 20:59:59Z and again at 21:59:59Z; the helper chose 20:59:59Z, an hour before the end of the calendar day.
Converting to UTC before calling `bars_asof` had avoided the ambiguity error but did not resolve this choice (see the
correction in `docs/evidence/bars_asof_instants_2026-10-10/README.md`).

## Chosen cutoff policy and versioning (decided by the lead)

- `decision_cutoff(s)` is the last instant of session date `s`'s local calendar day in Africa/Cairo: local 23:59:59,
  and where that wall time occurs twice its **final** occurrence (`fold=1`), converted to UTC. If 23:59:59 does not
  exist that day the helper raises `ValueError` (fail closed). The result must round-trip to `s` 23:59:59 in the zone.
  The rule lives in a module-private `_end_of_local_day(s, zone)` so the gap path is testable (Pacific/Apia, which
  skipped 2011-12-30).
- `DEFINITION_VERSION` is now `execution-definition/2` because the effective decision cutoff changed on repeated-hour
  days. Stored `/1` records are never rewritten; `deployment_problems`, the daily-lane support check and the candidate
  check refuse a `/1` body with `EXECUTION_DEFINITION_UNSUPPORTED`. The hard-coded `/1` strings (pipeline note,
  `CONTINUOUS_KIND`, strategy-binding reasons and messages, runner point-in-time text) now use the constant.
  `CONTINUOUS_KIND` therefore changes with it, so a stored continuous body of kind `/1` no longer verifies.
- The runner's recorded `decision_cutoff` text now states the final-occurrence rule.

## Tests (`tests/invariants/test_bars_asof_residuals.py`, marker `invariant`, 75 cases)

F1: the three malformed offsets (and +/-24:00, +99:00) raise through `bars_asof` on both clocks and through `_instant`;
valid controls and a 9-digit fraction parse to the exact instant; non-ASCII digits and invalid calendar values still
raise. F2: the fractional-offset cutoff excludes 12:59:59.9Z and includes 12:59:59.75Z; under `prec=3` with `ROUND_UP`
and `ROUND_DOWN`, a `.123456Z` cutoff excludes `.123900Z` and `.1234561Z` and includes `.123456Z` and `.1234559Z`;
equivalent instants (UTC, Africa/Cairo, +05:45) agree; ordinary UTC and Cairo cutoffs at equality, -1 us and +1 us
behave. F3: 2026-10-29 gives 21:59:59Z and includes a bar available at 21:29:59Z (the `/1` cutoff excluded it); an
ordinary day equals the plain conversion; the April DST-start day keeps local 23:59:59; round trip to Cairo; the
Apia gap raises; `DEFINITION_VERSION` is `/2` and `deployment_problems` refuses a `/1` body.

Reversal check: with the old `marketdata.py` and `execution/definition.py` copied into an isolated tree, 30 of the 75
cases fail (malformed offsets, fractional-offset cutoff, Decimal-context cases, repeated-hour day, gap, version).

## Focused results

| Run | Result |
|---|---|
| audit probes, unchanged copy | 13 passed (was 11 failed, 2 passed) |
| `tests/invariants/test_bars_asof_residuals.py` | 75 passed |
| `test_bars_asof_instants.py`, `tests/unit/test_ml_workbench.py`, `tests/unit/test_api_ml.py` | 107 passed, 1 warning (as before) |
| the four test files that import `DEFINITION_VERSION` / `decision_cutoff`: `test_continuous_daily_lane.py`, `test_continuous_review_regressions.py`, `test_continuous_runner.py`, `test_dr009_audit_repairs.py` | 116 passed |

The broad suite is run by the lead and is not claimed here.

## Limits

- Evaluations recorded under `execution-definition/1` are not rewritten and are refused for deployment; an evaluation
  that must be used needs a re-run under `/2`. Only repeated-hour days (the October fall-back day) differ in what is
  read; other days' cutoffs are unchanged.
- Other time helpers were deliberately **not** changed: `extract/common.py` `end_of_day_cairo`, library, discovery and
  the calendar. Their repeated-hour behavior was not reviewed here.
- Synthetic fixtures only. This does not show that real EGX bars, stored timestamps or past reports were affected.
