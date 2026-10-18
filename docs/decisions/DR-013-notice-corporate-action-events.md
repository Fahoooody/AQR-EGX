# DR-013 Corporate-action events from issuer and EGX notices (research eligibility; `event-source/2`)

Status: **PROPOSED, draft for the owner's review (2026-10-18). Not implemented, not approved.** No code, record, home,
calendar, mask or gate has changed because of this draft.

Owner's request (verbatim): "Propose a separately reviewed corporate-action event source from issuer or EGX notices
(decision record first), so stocks can regain research eligibility without Yahoo."

Background:
- `docs/evidence/event_source_selection_2026-10-18/README.md`: under `event-source/1`, all 21 previously eligible ISINs
  are NO_ACCEPTABLE_SOURCE, because their only event source is a QUARANTINED Yahoo capture.
- `docs/research/corporate_action_evidence_intake_2026-10-18.md`: hazards, open questions and backlog.
- DR-012: owner-captured pages (`OWNER_CAPTURE`).

## 1. Context
- **The gate.** Close-only research eligibility (`staging/matrix.py:134`) needs `basis_status = EVENT_CONSISTENT`. That
  status needs at least one provider event whose drop the series' own prices show (DROP_SEEN), and no NO_DROP.
- **The rule now.** Under the owner's decision of 2026-10-18, only an *acceptable* event source may supply those events.
  Quarantined captures may not, and missing evidence is unresolved, never "no actions".
- **The gap.** Today the only candidate source is Yahoo, and every relevant Yahoo capture is quarantined
  (`instrument_type_mismatch`: Yahoo labels these stocks MUTUALFUND).
- **What already exists.** The primary evidence for corporate actions exists outside Yahoo: issuer releases and EGX
  disclosure notices. One example is CIB's own release of the 1-for-10 bonus distributed on 17 Dec 2025
  (`docs/research/comi_infi_evidence_2026-10-17.md`).
- **What the lab can capture.** The lab cannot fetch EGX pages live (refused), but it can archive owner-saved pages
  under DR-012.

## 2. Decision (proposed)
Add a second kind of event-source candidate, **notice events**. Each is an owner-recorded corporate action backed by a
saved primary notice. Notice events may establish research eligibility under exactly the same drop test as an
acceptable provider source.
- **Research only.** The record status is `VERIFIED_OWNER_CAPTURE`, following DR-012.
- **Never more than that.** A notice event never satisfies admission, never sets or applies a price adjustment, and
  never books a ledger or holdings action.
- **Same outcome as today.** It can make a series EVENT_CONSISTENT through the existing, unchanged drop test, and
  nothing more.

## 3. The notice event record (append-only, versioned)
- **Capture.** The page is captured with the DR-012 route (`egxlab rules owner-capture`, `transport: OWNER_CAPTURE`,
  never LIVE) under a corporate-action rule id, e.g. `ca-notice`. Captures stay under the git-ignored
  `data/verification/owner_captures`.
- **Command.** A new command records one event per action, for example `egxlab staging ca-notice-record --isin ...
  --evidence <sha256> --action-type ...`. Fields:
  - `isin`.
  - `action_type`, from a closed set:
    - `BONUS`, `SPLIT`, `REVERSE_SPLIT`: used for the drop test;
    - `CASH_DIVIDEND`, `RIGHTS`, `OTHER`: recorded only, never tested, never converted into a factor.
  - `ratio_new` / `ratio_old`, as exact positive integers, with a **verbatim quote** stating the ratio.
  - The **dates exactly as the notice labels them**, each with a verbatim quote, for example:
    - "distribution date";
    - "entitlement: holders at the end of the session of 16 Dec 2025";
    - "ex-date".

    No date is inferred, relabelled or converted into a legal ex-date.
  - `published_at`, the notice's own date, with a quote.
  - From the capture: `captured_at`, `captured_by`, `evidence` (the capture sha256) and `host`.
- **Refusals.**
  - Each quote must occur verbatim in the re-hashed saved page, and the ratio and dates must appear in their quotes.
    This reuses `ops/rules_evidence.py` (`value_in_quote`, `quote_numbers`), the same checks as `rules confirm` and
    `calendar-confirm`.
  - A zero, missing or non-integer ratio is refused, as is an unknown action type or a host not on the list.
  - There is no uniform factor field across action types.
- **Storage.** Records are append-only. A correction is a new version that supersedes the old one and keeps it.
- **Duplicates.** Records are never merged or deduplicated automatically, for example instalments or several
  announcements of one action. They stay separate, and a conflict between them makes the ISIN AMBIGUOUS.

## 4. The rule `event-source/2` (extends `event-source/1`)
- **Candidates.** The acceptable Yahoo captures, unchanged from `event-source/1`, plus the ISIN's current notice event
  records.
- **Event date for the drop test.** The test needs one session where the price changes, the *effective session*.
  - If the notice states an ex-date, the effective session is that date.
  - If it states only an entitlement cutoff ("holders at the end of session X"), the effective session is the first
    EGX session after X, under the corrected calendar. This derivation rule is versioned and recorded with each
    result, and it is **owner decision 2**.
  - With neither stated, the event is UNRESOLVED and is not tested.
  - The derived session is never stored or shown as a legal ex-date.
- **Outcomes.**
  - With at least one usable split or bonus notice event and no conflict, the outcome is SELECTED
    (`source_kind: NOTICE`).
  - A conflict between notice events, or between notice events and an acceptable Yahoo source, gives AMBIGUOUS. A
    conflict means a different ratio, or an effective session differing by more than one session.
  - Otherwise the outcomes are unchanged from `event-source/1`.
- **Completeness.** Notice events are a list of documented actions, not a complete register.
  - As today, eligibility requires a DROP_SEEN and no NO_DROP among the tested events. It never rests on the absence
    of events, so an ISIN with no notice records stays unresolved.
  - The result states this limit.
- **Recording.** `event_selection` records the policy, the notice record ids and versions, the capture sha, host,
  `published_at` and the effective-session rule used. The record is hashed into the series derivation, which bumps
  the adapter version.
- **Masks.** Unchanged. They stay conservative and are fed by every source's event dates, including diagnostics.

## 5. Acceptable hosts (owner decision 1)
- **Proposed default:**
  - EGX hosts (`egx.com.eg`, `beta.egx.com.eg`);
  - Misr for Central Clearing, Depository and Registry (MCDR);
  - each issuer's own investor-relations domain, registered per ISIN by the owner in a small config file with its
    evidence.
- **Republishers** (for example Investegate's copy of CIB's RNS): only if the owner names a republisher of the
  issuer's own text.
- **Never accepted:** news outlets and price aggregators.

## 6. Point-in-time
- Staged research histories are historical downloads, not point-in-time (`quant/panel.py:41`), and eligibility is an
  after-the-fact property of a series. So `published_at` does not gate eligibility.
- `published_at` is recorded so that any later decision-time use can require `published_at <= as_of`. A current link
  must never be backdated (the ARAB 223317 / 4154382 hazard in the intake document).

## 7. Effects
- **Existing homes:** unchanged.
- **A new home imported after notices are recorded:** a stock regains close-only research eligibility only if a
  notice event yields a DROP_SEEN with no NO_DROP and no conflict, and every other existing gate passes.
- **Example.** COMI's 17 Dec 2025 bonus: the saved CIB release states 1-for-10, distribution on 17 Dec 2025 and
  entitlement at the end of the 16 Dec session. The effective session would be 17 Dec 2025, where EGX's series already
  shows DROP_SEEN.
  - This illustrates the rule; no eligibility is claimed until the rule is implemented and reviewed.
  - The existing Investegate capture of that release would count only if the owner accepts that republisher, or if the
    release is re-saved from CIB's own site.
- **Admission, ABSTAIN, recommendations, price bases and adjustments:** unchanged. The calendar stays UNVERIFIED.

## 8. Implementation plan (only after approval; not started)
1. Implement the notice record, its store and CLI, reusing `ops/owner_capture.py` (`capture`, `load_owner_capture`)
   and the quote helpers in `ops/rules_evidence.py`. Add a per-ISIN issuer-host registry in `config/`.
2. Implement `event-source/2` in `staging/collection.py`: `select_event_source` gains notice candidates, and the adapter
   version is bumped.
3. Tests:
   - each refusal: host, missing quote, ratio, zero ratio, inferred date, unknown action type;
   - append-only versioning;
   - conflicts: notice against notice, and notice against Yahoo;
   - the entitlement-to-effective-session rule on the corrected calendar;
   - a synthetic series with a notice event: DROP_SEEN gives SUITABLE_LIMITED, NO_DROP gives NOT_SUITABLE;
   - quarantined Yahoo is still ignored;
   - masks are unchanged;
   - admission is still NOT_ADMITTED.
4. Implementation by `egx-implementer` (Sonnet), then an independent review by `egx-reviewer` (Opus), then the focused
   and full suites.
5. Only then: the owner saves the notices and records the events, and approves a new comparison home against v14.

## 9. For the owner to decide
1. Acceptable hosts (section 5): EGX, MCDR and registered issuer domains? Any named republishers?
2. The effective-session rule when only an entitlement cutoff is stated (section 4).
3. Whether `VERIFIED_OWNER_CAPTURE` notice events may establish research eligibility, as proposed (research only).
4. Which stocks to document first. Suggested: COMI (CIB release already captured), then INFI and ARAB.
