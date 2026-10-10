# Egyptian macro export: application-side import, eligibility and display contract

Date: 2026-10-10. Status: **DOCUMENTED ONLY. NOT IMPLEMENTED.** There is no importer, no schema code, no fixture and no
test for it in this repository. This milestone added none. It is a specification for a future milestone.

## 0. Why this exists and what it does not claim

The owner wants the full available Egyptian macroeconomic catalogue and history (handoff `EGYPT_MACRO_ACQUISITION.md`,
9 October 2026). The separate Antigravity service owns that acquisition. This application must not run a duplicate LSE
collector, call LSE, or hold its key.

- **No real export is integrated.** The Antigravity exports stay unintegrated here. They are not genuine macro context.
- **Why.** The independent audit of Antigravity at `375bc15` (`...\outputs\independent_audit_antigravity_375bc15_20261009\AUDIT.md`)
  reproduces 13 residual failures. It states that no genuine authenticated LSE download, upstream catalogue size or
  historical predictive eligibility was established, and that its exports are to be withheld from this application. This
  document cites the audit; it does not act on it.
- **Who verifies what.**
  - **Antigravity** is responsible for collector completeness, request accounting against provider allowances and
    resumability. This application cannot verify those from an export alone.
  - **This application** is responsible for checking what it receives (identity, hashes, timing, eligibility) and for what it
    displays and lets any research use.
- **Counts.** 74 is the number of datasets the handoff saw in a public catalogue view. It is not a target and is never
  hard-coded. Unique series are counted after overlaps between category listings are removed.

## 1. Export identity (a manifest per export)

The application would accept an export only with a manifest that records:

1. an export id, a manifest schema version and the creation time (UTC);
2. the producing service name and exact revision (a commit hash), and the parser/configuration versions;
3. every file with its byte size and SHA-256;
4. for every observation, the identity of the raw capture it came from (raw file hash, capture id, capture time) so that
   normalised values trace back to source bytes;
5. a provenance class per capture: `PROVIDER_CAPTURE` or `CONSTRUCTED` (generated or fixture). A missing or unknown class is
   treated as `CONSTRUCTED`, never as a provider capture. `CONSTRUCTED` rows are excluded from every coverage count and from
   every research use, and are labelled wherever shown.

The application recomputes every hash. Any mismatch, missing file, unknown file or missing manifest field refuses the export
with the reason. Nothing is partly admitted by default. An export is immutable: a later one has a new id and never replaces
or edits an earlier one.

## 2. Catalogue and series identity

- **Retrieval identity** is the provider's dataset and symbol exactly as supplied: no case change, no prefix rule, no
  normalisation. The application derives its own stable series id from (provider, dataset, exact symbol). A display label is
  separate and never part of the identity.
- **Country and dataset** must be supported by explicit evidence in the export (an economics dataset and a documented country
  mapping). A symbol that merely looks Egyptian (for example by prefix) is not enough. Ambiguous entries are quarantined and
  shown as such.
- **Distinct transformations are distinct series.** A CPI level, year-on-year inflation and month-on-month inflation are
  three series. So are seasonally adjusted and unadjusted forms.
- **Overlapping listings** (the same series under two categories) are reconciled to one series id, and both listings are kept
  as metadata.

## 3. What each series must carry

| Field | Rule |
|---|---|
| Original units | as published (for example percent, index points, EGP millions). Never silently converted. Unknown stays `UNKNOWN`. |
| Frequency | as published. Not inferred from spacing alone. |
| Seasonal adjustment, base year, transformation | as documented; `UNKNOWN` if not. |
| Original publisher | recorded where documented. |
| Observation period | the period the value describes (start and end date). |
| Value | the delivered value, as text and as a number. A missing value stays missing: no zero, no fill. |
| Release time | when the value was first published, if documented; else `UNKNOWN`. |
| Vintage | which revision of the value this is, if documented; else `UNKNOWN`. |
| Capture time | when this application's producer fetched it (UTC). Always known. |

The observation period, the release time, the vintage and the capture time are four different things. An observation for
April released in May cannot enter an April decision. Capture time is not release time.

## 4. Eligibility per use

Eligibility is decided by the application from the export's evidence, series by series and use by use, with a recorded
reason. The export's own flags are claims, not decisions.

| Use | Minimum evidence |
|---|---|
| **DISPLAY** (labelled economic chart or context) | series identity, units, frequency, provider capture, hashes verified, quality checks passed. |
| **EXPLORATORY** research (a clearly labelled study outside promotion evidence) | DISPLAY, plus observation periods. Release and vintage may be unknown. Results are tagged exploratory. |
| **PREDICTIVE FEATURE** in a historical dataset | EXPLORATORY, plus a documented release time (and vintage where values are revised) for every value used, defensible for the decision times in question. |
| **PROMOTION evidence** | not satisfiable from a history downloaded today. Needs prospectively recorded releases: each value captured after its release and dated by that capture. |

Rules:

- **Unknown availability stays unknown.** It is never inferred from the capture date, from the typical publication lag of
  a series, or from a later revision. A value with unknown release time is not eligible for a predictive feature.
- **A completed download is not predictive permission.** A collector state such as "complete as of capture" says the
  collector believes it has the rows. It says nothing about when each value was known.
- **Collecting everything does not mean modelling everything.** Selecting which series enter a model happens inside a
  training fold and is counted as part of the search.

## 5. Joining to decisions: as-of only

- A series value may be used at decision time D only if its release time (where required by the use) is at or before D.
  The value in force is the latest such one, carried forward with its age. This is an as-of lookup.
- **No backward interpolation or back-filling.** A low-frequency value never fills earlier dates. A missing observation is
  not filled from its neighbours. No zero-fill.
- **No use of a later vintage for an earlier decision.** A revised value is a new version with its own times.

## 6. Versions, revisions and frozen inputs

- A revision, a removal or a correction is stored as a new version. The earlier capture and its raw hash stay.
- Anything built on macro data (a dataset, a run, a report) records the exact series versions and export manifest id it
  used. A later vintage or a later export never changes a frozen input. A rebuild with new data is a new id.
- Refuse a repeated capture identity that arrives with a different raw hash or vintage, even if the value is unchanged.

## 7. Missing access and metadata are shown, not hidden

Per series the application would show one explicit state, never a blank:

`PROVIDER_CAPTURE_OK`, `PARTIAL`, `NO_ACCESS_OR_NO_KEY`, `UNAVAILABLE`, `QUARANTINED`, `CONSTRUCTED_ONLY`,
`UNITS_UNKNOWN`, `FREQUENCY_UNKNOWN`, `RELEASE_TIME_UNKNOWN`, `VINTAGE_UNKNOWN`.

A series may carry several. The inventory shows counts per state, the row count, the first and last observation, the last
capture and the eligibility per use, as separate columns. No total or label implies success while any listed item is
unaccounted for. If access was never established, the page says so.

## 8. Display contract (when implemented)

- Each chart or table states: series name and exact provider identity, units, frequency, last observation period, last
  capture time, export id, vintage status and eligibility per use.
- Text near any macro chart: "Economic context. Not a forecast and not evidence of a tradable edge."
- Constructed rows are never drawn as data. If shown at all, they are marked `CONSTRUCTED` and excluded from totals.
- Real and demo homes stay separate: a DEMO home never shows a real export, and a real home never shows constructed rows as
  context.

## 9. Refusal conditions (application side)

Refuse the export, or the series within it, with a recorded reason, on: manifest or file hash mismatch; missing or unknown
provenance class; series without exact provider identity; non-finite value; impossible date; duplicate capture identity with
different content; a release time earlier than the observation period it describes; a vintage that contradicts the
release time. The application never repairs such a row.

## 10. What is not done, and what must come first

- **Not implemented:** manifest parser, series store, as-of join, eligibility computation, inventory page, fixtures, tests.
- **Before any implementation:**
  1. Antigravity's residual failures are fixed and independently re-verified.
  2. A genuine authenticated collection is established, with its coverage and accounting reviewed by someone other than its
     author.
  3. The owner makes an explicit admission decision.
  4. Fixtures for the refusal cases above and tests are written first.
- **Relationship to the workbench:** the pilot (DR-010) reads no macro data. Global and Egyptian macro context is next-step
  2 in DR-010.
