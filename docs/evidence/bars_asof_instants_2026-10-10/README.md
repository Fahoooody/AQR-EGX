# `bars_asof` instant comparison (2026-10-10): synthetic evidence

Synthetic DEMO data only. Nothing here is an investment result.

## Cause

`marketdata.bars_asof(store, cutoff, knowledge=...)` filtered with SQL `{col} <= ?` on `cutoff.isoformat()`, which
compares ISO strings as TEXT. Stored `available_at` / `recorded_at` keep their writer's offset, so strings with
different offsets do not order by instant:

- `2025-08-18T15:00:00+02:00` (13:00Z) was excluded at the equal 13:00Z cutoff and at a later 14:00Z cutoff.
  It was correctly excluded at 12:00Z. The suggested-task example was not itself a failure.
- `10:00:00-03:00` (13:00Z) was wrongly included at a 12:00Z cutoff.
- `...13:00:00Z` was excluded at `...13:00:00+00:00`.
- A later correction stored at `19:00-05:00` (00:00Z the next day) became the latest version at a 21:00Z cutoff.

Both clocks were affected whenever the stored and cutoff representations differed. An independent check, with the
reproducer and `results.json` in the owner's `outputs\bars_asof_task_review_20261010`, confirmed this on synthetic
tables.

## Repair (`src/egxlab/marketdata.py`)

- With a cutoff, `SELECT DISTINCT {col}` runs over the same origin, security and date filters. Each distinct stored
  string is parsed exactly: `YYYY-MM-DDTHH:MM:SS[.f...]` with `Z` or `±HH:MM` and ASCII digits only. The value is
  kept as (UTC whole second, Decimal fraction), so the declared precision is kept, including below a microsecond.
- The strings at or before the cutoff instant go back to SQL verbatim as `{col} IN (SELECT value FROM json_each(?))`.
  `MAX(version)` per security and session is therefore taken among eligible versions only.
- No SQLite date function is used: `julianday`/`unixepoch` round to milliseconds.
- Fail closed with `ValueError` in three cases:
  - a stored time without an explicit offset, or one that does not parse;
  - a naive or non-datetime cutoff;
  - a zone-attached cutoff in a DST fold or gap (for example Africa/Cairo 2025-10-30 23:30, or 2025-04-25 00:30).
- `put_bars` refuses a naive `available_at`.
- Unchanged: `cutoff=None`, filters, ordering, output columns, both clocks' meaning, and `sessions()`, which keeps
  the recorded clock. No stored record is rewritten.
- Query cost on the DEMO store, at the decision cutoff of the last session (mean of 20 calls):
  - whole history, 3,250 rows: 35.2 ms before, 29.6 ms after;
  - 20-session window, 154 rows: 4.4 ms before, 4.0 ms after.

## Before/after on one synthetic DEMO home (`compare_bars_asof.py`)

The home was built once with the HEAD `8206568` code (seed 7, 420 sessions, 2024-01-07 to 2025-08-18). Two identical
copies were measured: one with the old `src`, one with the repaired `src`. The last 60 sessions were read and a
10-session DEMO replay was run (`ops.demo.replay`, available clock, issued 17:00 Cairo).

| Read | Callers it stands for | Result |
|---|---|---|
| `decision_cutoff(s)` (23:59:59 Cairo as UTC), both clocks, 120 reads | runner `_Context`, continuous `interval_bars`/`last_close`, regimes, `execution.definition.decision_inputs`, pipeline replay | identical (row counts and hashes) |
| issue time 17:00 Cairo, same offset as DEMO's stored times, 60 reads | `run_daily` bars and calendar, API price chart (`issued_at`) | identical |
| issue time as UTC (14:00Z), `end=s`, 60 reads | `features.snapshots.compute_snapshots` (converts the cutoff to UTC) | **changed**: before, all 7 bars of the as-of session were missing (0 rows dated `s`, every session); after, 7 |
| DEMO daily reports (10) | `pipeline.run_daily` | `report_id` and `numeric_hash` identical; `cards[].coverage_flags` changed on 70 cards (7 securities x 10 sessions) from 9 flags (`stale_last_bar` and 8 `nan:` features) to none |
| feature snapshots (80) | same | 70 changed: the as-of bar is now an input, so the features are computed and `input_hash` and `snapshot_id` change; 10 unchanged |

The before rows show the defect, not a design choice. `compute_snapshots` is documented as reading the `bars_asof`
rows known at its cutoff, and the as-of bar became available at 15:00 Cairo, two hours before the 17:00 issue time.

**Real data.**
- Recorded clock: no change is expected. `recorded_at` is always written by `utcnow()` (`+00:00`), and every cutoff
  on that clock is UTC, so the text and instant orders agree.
- Available clock, used only for retrospective research: CSV `available_at` keeps the source's offset. Text order
  differed from instant order for some stored times; for example, a publication at 23:30+02:00 (21:30Z) on the
  session day was excluded at that day's 21:59:59Z decision cutoff. Such results could change when re-run.
- Real homes were not opened here. Stored evidence, research homes and real data were neither re-run nor rewritten.

## Not changed

- `research/ml/workbench.py` keeps its workaround from DR-010 section 9a, finding 1: one `bars_asof(None)` and the
  maximum parsed `available_at` as the dataset cutoff. With the repair, a second `bars_asof(cutoff)` call would no
  longer drop the last session, but the workaround stays until the workbench owner changes it.
- `cutoff=None` callers: evidence, loop, coverage, CLI, UI helpers, `seed_demo_ledger`, the ML workbench and every
  `sessions()` call without a cutoff (status, campaign, evidence, loop, ops demo, system view).

## Correction (2026-10-10, after the independent audit of `4c66e54`)

An earlier note said that passing a UTC cutoff avoids the repeated-hour problem. That is only half true: it avoids
`_cutoff_instant`'s ambiguity error, but it does not decide which occurrence of a repeated local time is meant.
`decision_cutoff(s)` built local 23:59:59 with `fold=0`, so on 2026-10-29 (Cairo clocks fall back) it returned
20:59:59Z, an hour before the end of that calendar day, and a bar available at 21:29:59Z was excluded. The `decision_cutoff`
row in the before/after table above (identical results) was measured on ordinary DEMO days and does not cover that case.
Corrected by `execution-definition/2` (final occurrence of 23:59:59; a nonexistent day end fails closed). The audit also
found a malformed-offset case (`+00:60`, `+01:99`) and a fractional-offset / Decimal-context cutoff case, both repaired.
See `docs/evidence/bars_asof_residuals_2026-10-10/`. The history above is left as written.
