# COMI / INFI research blockers: evidence and resolution plan (2026-10-17)

Scope: what stops close-only research on the COMI (EGS60121C018) and INFI price histories in the newest home
`data/research_home_v11_candidate_20261016`, what evidence or decision is missing, and an order of work. This is a plan:
no gate is weakened, no real record is changed, no data is collected and nothing here is implemented. Evidence was
gathered read-only (docs, config, source; Haiku `egx-scout`), and the lead re-read the enforcing code. The v11 home
itself was not opened.

## What the research gate checks
`staging/matrix.py:130-162`: `research_close_only` is SUITABLE_LIMITED only when `why_close` is empty. It requires a
current dated history (not a quote), `basis_status` EVENT_CONSISTENT on the series' own data, EGP, `raw_verified`,
parse MATCH, close and volume, enough sessions, and no open BLOCKING issue applying to the series. The calendar, source
permission, identity and staleness gates are **admission** gates (recommendation), not research gates
(`matrix.py:12-13`; `staging/core.py:345-365, 426-446`).

In the real run (`docs/evidence/loader_integration_2026-10-16/real_run.json`), the candidate series are raw VERIFIED and
parse MATCH. Two research blockers remain: the DATE_CONFLICT issue and the missing basis determination.

## 1. DATE_CONFLICT (research blocker, ISIN-wide)
- **State.** `real_run.json`: "quote close 122.7 labelled 2026-10-07 differs from the history close 124.65 and its
  prevClose 124.65 does not explain it" (BLOCKING). It was raised by the collection adapter
  (`staging/collection.py:722-725`) when `label_finding` returns UNEXPLAINED.
- **Rule** (`collection.py:624-637`). A quote labelled D is taken to describe the next session only when four things
  hold:
  - the history close at D equals the quote's prevClose;
  - the quote traded;
  - its write date is exactly the calendar's next session after D;
  - a history bar for that next session, if it exists, has the quote's close.

  Here prevClose equals the history close (124.65), so the failing condition is one of three: no trades, a missing or
  early write date, or a write date that is not the calendar's next session after 7 Oct. The calendar lists 8 Oct 2026
  as `uncertain, CONFLICT` (a possible substitute holiday, `config/egx_calendar.csv`), so the next-session test depends
  on an unverified row.
- **Scope.** The issue's evidence names no `series_ids`, so `issue_applies` (`core.py:217-220`) applies it to every
  series of the ISIN, the histories included.
- **No resolution path exists.** Issues are content-addressed and insert-only (`core.py:100-102, 197-203`). The table's
  `resolved` column is read (`core.py:229`) but no code sets it, and there is no override or resolution record. In an
  existing home, an issue can only stop blocking through code that does not exist yet. A new home imported with better
  evidence would simply not raise it.
- **Missing evidence.**
  - (a) The stored issue's `why` field and the quote's write time and trades, to name the failing condition exactly.
    The committed `real_run.json` omits them. They are a read-only query of `staged_issues` in the v11 home, and the
    owner should allow that read.
  - (b) Whether EGX held a session on 8 Oct 2026 (the same evidence as the calendar item below).
  - (c) The history bar for the next session after 7 Oct, and whether its close is 122.7. Only a capture by the
    owner's existing collector can supply it; we collect nothing.
- **Decisions missing (owner).**
  - (i) Whether to re-import into a new home (v12) once (a)-(c) explain the quote. Old homes are never edited.
  - (ii) Whether the lab should have an append-only, evidence-bound issue resolution record. That needs its own
    decision record and independent review; it is not proposed here as a shortcut.
  - (iii) Whether a quote-labelling conflict should keep blocking the dated histories of the same ISIN. The current
    rule keeps them blocked; changing that would narrow a gate, so it needs an explicit owner decision with review.
    The default is no change.

## 2. Price basis (research blocker for the candidate series)
- **State.** `config/basis_determinations.json` (version 2026-10-06.3) gives EGX_PUBLIC_BETA an
  EMPIRICAL_EVENT_EVIDENCE determination with `price_basis` UNKNOWN. The collector-adapter series of COMI/INFI are
  EVENT_CONSISTENT at their tested events (`docs/READINESS.md:196`). The candidate series
  (`EGX_PUBLIC_BETA_VIA_PRICE_CANDIDATE`) has "no determination" (`real_run.json`;
  `staging/price_candidate.py:284` sets UNKNOWN; loader README: "no basis determination for the candidate series").
- **Gate.** Research needs `basis_status` EVENT_CONSISTENT on the series' own data (`matrix.py:134-136`).
  Recommendation additionally needs `price_basis` RAW (`core.py:414`), which needs an official basis statement, and
  none exists (config note).
- **Missing.**
  - **Code (a reviewed milestone, not started):** the candidate integration never runs the event-consistency test that
    `collection.basis_from_tests` (`collection.py:236-245`) runs for collector series.
  - **Evidence:** dated corporate actions (splits, bonus shares, rights) of COMI and INFI over the history window, from
    sources the owner accepts. The test can only be EVENT_CONSISTENT at events that exist in the data.
- **Decisions missing (owner).** Which event sources count as evidence; whether to run that milestone. RAW basis for
  recommendation stays blocked without an official EGX statement.

## 3. Calendar (admission gate; also feeds item 1 and the gap masks)
- **State.** `config/egx_calendar.csv` has coverage UNVERIFIED, every 2026 holiday UNVERIFIED, and 6 and 8 Oct 2026 as
  CONFLICT (aggregators vs a government announcement).
- **Clears by.** `egxlab staging calendar-confirm` with archived primary evidence from live captures
  (`staging/admission_evidence.py:50-107`). The named primary source (the EGX calendar page) was unreachable.
- **Missing evidence.** EGX's own 2026 holiday notices, at least for 6 and 8 Oct. **Owner decision:** whether to
  authorise one manual capture of those notices. That would be new live access, and only the owner can ask for it.

## 4. Source permission (admission gate only)
- **State.** `config/source_permissions.csv`: EGX_PUBLIC_BETA and EGX_PUBLIC_BETA_QUOTE are UNDECIDED. The candidate
  source has no row. Only PERMITTED, with "recommendation" among its uses plus `decided_by` and `decided_at`, counts
  (`admission_evidence.py:38-46`).
- **Missing.** The owner's decision after reading the provider's terms of use (the terms text is not in the repo), and
  a row for the candidate source. Research use is not gated by permission today (`matrix.py:12-13`).

## 5. Identity evidence (admission gate)
- **State.** `_identity_gap` (`staging/core.py:345-365`) admits a series only when dated REAL security versions, each
  carrying source evidence (`observation_id`), cover every session from its first to its last. The REAL identity
  snapshot starts on 4 Oct 2026, so it cannot cover histories that begin years earlier (`docs/READINESS.md:192`). Today
  0 of 222 ISINs are admitted.
- **Missing evidence.** Dated records that COMI's and INFI's ISIN, ticker and listing were continuous (or the dates of
  any rename, ticker change or relisting) over each history window.
- **Possible sources.** EGX listing and disclosure notices; company annual reports or prospectuses naming ISIN and
  ticker; the collector's own dated snapshots (these cover 4 Oct onward only). Which sources count is the owner's
  decision.
- **Next action (owner).** Choose the accepted sources. A reviewed entry path then records dated REAL versions with
  their observation evidence through the existing identity master (`identity/master.py`), into a new home.

## Missing evidence, possible source and next action per blocker

| Blocker | Gate type | Missing evidence or decision | Where it could come from | Next concrete action (who) |
|---|---|---|---|---|
| DATE_CONFLICT (7 Oct quote) | research (ISIN-wide BLOCKING) | the failing condition (`why`, write time, trades); whether 8 Oct 2026 was a session; the next session's history close | read-only query of the v11 home; EGX holiday notice; the owner's existing collector captures | owner allows the read-only query; then a fresh-home re-import once explained |
| Price basis (candidate series) | research | an event-consistency determination on the candidate series; accepted corporate-action dates | the existing `basis_from_tests` logic applied to the candidate (code); EGX disclosures and company notices of splits or bonus shares | owner chooses event sources and approves a reviewed code milestone |
| Calendar | admission (and feeds DATE_CONFLICT and gap masks) | primary EGX 2026 holiday notices, 6 and 8 Oct first | EGX's own notices or calendar page, archived from a live capture | owner decides whether to authorise one manual capture; then `staging calendar-confirm` |
| Identity | admission | dated REAL versions with observation evidence covering each history window | EGX listing and disclosure notices, company reports, collector snapshots (from 4 Oct) | owner chooses accepted sources; then a reviewed entry into a new home |
| Source permission | admission | owner decision from the provider's terms; a row for the candidate source | the provider's published terms of use | owner records PERMITTED or not, with `decided_by` and `decided_at` |

## Other gates (admission; for completeness)
- **Staleness** (`core.py:426-434`): a re-import reaching the expected session.
- **Survivorship** (`matrix.py:167`): a stated condition that no code clears.
- **Publication timestamps** (`core.py:247`): a 60-minute lag is assumed; sourced publication times would clear it.

## Order of work (each step keeps every gate)
1. **Owner:** allow a read-only query of the v11 home's DATE_CONFLICT evidence (`why`, write time, trades) to name the
   failing condition. No write.
2. **Owner:** decide whether to capture EGX's own 2026 holiday notices (6 and 8 Oct first). Then run `calendar-confirm`
   with the archived evidence; this closes item 3's 8 Oct question and possibly item 1.
3. **Owner:** decide permission for EGX_PUBLIC_BETA (and the candidate source) from the provider's terms.
4. **Reviewed milestone (needs the owner's go-ahead):** the event-consistency basis test for the candidate series, with
   owner-accepted corporate-action sources.
5. **Owner:** if 1-2 explain the 7 Oct quote, a fresh home (v12) import. Run the matrix there; research becomes
   possible only if the matrix itself returns SUITABLE_LIMITED. No old home is edited.
6. **Optional, owner and DR:** an append-only, evidence-bound issue resolution record, with independent review.

None of these steps changes `config/` rows, real records or gates without the owner's explicit decision, and none
implies investment validation.

*Update 2026-10-18:* the DATE_CONFLICT is resolved for research in a new home. Research home v12, imported under
the owner-approved corrected calendar (`40e9fb8`), has 0 DATE_CONFLICT issues, and COMI and INFI are
SUITABLE_LIMITED for close-only research (`docs/evidence/research_home_v12_2026-10-18/README.md`).
- Unchanged: the calendar is UNVERIFIED, and identity, permission and RAW basis remain open; admission is unchanged.
- Corporate-action evidence intake: `docs/research/corporate_action_evidence_intake_2026-10-18.md`.
