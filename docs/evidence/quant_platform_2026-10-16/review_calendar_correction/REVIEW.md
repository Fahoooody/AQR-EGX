# Independent review: 2026 calendar correction (uncommitted, HEAD 6f6ef10)

Reviewer: egx-reviewer role (Opus), read-only. Scope: `config/egx_calendar.csv` diff, 4 edited tests, the new
`tests/unit/test_calendar_correction_2026.py`, and the evidence in `data/verification/calendar_research_20261017/`.
Owner WIP was ignored. Repo, git, config and data were not written. All code ran on a scratch copy in `tree/` here.

## Verdict
The content correction is supported row by row. The gates hold: every touched row is UNVERIFIED with an empty
primary_source, `calendar_status` is UNVERIFIED, and admission stays blocked with `CALENDAR_UNVERIFIED:UNVERIFIED`.
Nothing under src/ changed. **No HIGH or MEDIUM findings.** The five LOW and three INFO findings below concern wording,
citation and test pinning. None weakens a gate.

## Findings

| # | Sev | Status | Location | Scenario | Smallest fix |
|---|---|---|---|---|---|
| F1 | LOW | CONFIRMED (text extracted) | `config/egx_calendar.csv` rows 2026-05-07, 07-02, 08-27, 10-08 (`source`: "Cairo Governorate ..., PRIMARY gov") | Each cited cairo.gov.eg page is a news item on the governorate portal that credits another outlet: 7 May "Source: Egypt Today"; 2 Jul and 8 Oct "National Media Authority online portal"; 27 Aug "Akhbar El Yom News Portal". None is decree text. The capture index labels `cairo_2021_policy.html` (same portal, a reprint of Ahram) SECONDARY, so the PRIMARY labels are inconsistent. A later reader could take "PRIMARY gov" as a primary decree. No gate reads it. | Write "Cairo Governorate portal, relaying <outlet> (government announcement, not decree text)" or "PRIMARY-relay". At minimum, name the credited outlet. |
| F2 | LOW | CONFIRMED (mutants M12, M13, M14 survive) | `tests/unit/test_calendar_correction_2026.py:24-40` | The test pins only the touched rows. Dropping the untouched 23 Jul or 26 May holiday, or adding 25 Aug (which traded 69/69, per the 27 Aug note), passes the new test and the 4 edited tests. No test in `tests/` pins the full holiday set. | Assert the full set: `{d for d in cal.holidays} == EXPECTED_2026` (19 dates). Or add 2026-08-25 to `RESTORED` and assert `len(cal.holidays) == 19`. |
| F3 | LOW | CONFIRMED (read and S2 mutant) | `tests/unit/test_staging_pilot.py:240-241` | The old assertion checked range scoping at report level: uncertain 6/8 Oct outside the Oct 4..5 window were not listed. The new `"uncertain session status" not in md` is vacuous on a calendar with no uncertain rows. Mutant S2 (provisional_reasons lists every uncertain date) passes this test. It is still killed by `test_staging_core.py::test_uncertain_holiday_makes_counts_provisional`, so coverage moved to the unit level and was not lost. The lead's claim that each edited test "keeps its original behaviour on a calendar with uncertain rows" is not true for this one. | Accept, and state it in the commit message. Or monkeypatch `EgxCalendar.load` to a CONFLICT calendar with 6/8 Oct uncertain, as `test_snapshot_session_evidence.py` does, and keep the old negative assertion. |
| F4 | LOW | CONFIRMED (grep) | `config/market_rules_checks.json:70` | The note still says "evidence for config/egx_calendar.csv rows 2026-10-06 and 2026-10-08 (CONFLICT)". After this change those rows no longer exist (6 Oct is a session, 8 Oct is a holiday), so a reader running `calendar-confirm --kind session` for 6 Oct is refused ("no uncertain row"). This is the only other config reference to the calendar. | Update the note in the same commit. This adds a second config/ file to the diff, so it needs owner approval. Otherwise, record it as a follow-up. |
| F5 | LOW | CONFIRMED (rehash script) | `config/egx_calendar.csv` notes, all six rows | The capture paths are inconsistent. Five rows cite bare stems (`cairo_20260422_labour`) for files under `holidays_2026/`. The 8 Oct row cites `holidays_2026/cairo_20260930_armedforces` but top-level `zawya_egx_halt_oct8`, which is a duplicate of `holidays_2026/zawya_egx_oct8.html` (same sha 5c6e6832f727). The hashes resolve uniquely, so nothing is wrong, but a path-following reader misses the files. | Cite the folder-relative paths consistently (`holidays_2026/<file>.html`). |
| F6 | INFO | CONFIRMED (grep "1986" on the cited page: none) | row 2026-07-02 `source` | "PM Decree 1986/2026 of 2026-06-23" comes from `holidays_2026/dspace_decree1986.html` (sha 155a96b24726), which the note does not cite. The cited Cairo page gives no decree number. | Add `holidays_2026/dspace_decree1986 155a96b24726` to the note. |
| F7 | INFO | PLAUSIBLE (read) | row `coverage` note; `quant/panel.py:294`; `staging/price_candidate.py:439` | The coverage note still says "Aggregator list". Panel grids and `gap_sessions` now treat 7 May, 31 May, 18 Jun, 2 Jul, 27 Aug and 8 Oct as closures. Returns across them become one-session returns instead of NaN gaps. This is intended (doc 5, "Gap masks") and correct if the closures are real (0/69 bars, independently re-counted). `staged_panel` and `research_returns` are not exercised with the shipped calendar over a corrected date: the new gap test re-implements the formula (`sessions_between`) rather than calling `research_returns`. | Optional: one sentence in the coverage note ("corrected 2026-10-17 from government and press evidence, see rows"). Optional: call `research_returns` in the gap test. |
| F8 | INFO | PLAUSIBLE (read) | `staging/collection.py:538, 667` | The calendar fingerprint is part of every series and quote derivation identity. Re-importing into an existing home creates new current derivatives and supersedes the old ones (append-only, by design; pinned by `test_calendar_revision_changes_the_derivative_identity`). "Existing homes: none" holds only if no re-import into an old home happens. CLAUDE.md requires a new home anyway. | None, or state it in the commit message. |

## Row-by-row evidence check (R1)
- Re-hash: all 36 files in MANIFEST.json match sha256 and size, and there are no extra or missing files. All 14
  12-hex prefixes in the notes match exactly one manifest file and appear in `holidays_2026/captures_index.md`
  (`rehash.py`).
- Primary and secondary pages (text extracted with `text.py`):
  - **7 May:** the Cairo page (23 Apr 2026) says "PM decree ... Thursday, May 7 ... public and private sectors ...
    replace May 1 (Friday)". Egypt Telegraph (5 May) says "أعلنت البورصة تعطيل العمل يوم الخميس 7 مايو 2026". Matches.
  - **31 May:** the Cairo page (19 May) says "Tuesday, May 26 until Sunday, May 31 ... paid official holiday" (public
    sector). Cairo (1 Jun, source Al-Ahram) says "both the Central Bank of Egypt and the Egyptian Exchange temporarily
    suspended operations". Matches.
  - **18 Jun:**
    - Ahram Online (8 Jun) reports a decree for Thursday 18 June, public and private sectors.
    - Arab Finance (9 Jun) reports the same.
    - Hapi Journal reports "أعلنت إدارة البورصة المصرية أن يوم الخميس الموافق 18 يونيو إجازة رسمية" (sidebar dated 11 Jun
      2026).
    - Arab Finance futures (9 Jun) says the launch moved from 18 Jun because of the holiday.

    Matches, and the row correctly says SECONDARY with no decree text.
  - **2 Jul:** the Cairo page (24 Jun) says "Thursday, July 2, 2026 ... in lieu of Tuesday, June 30". Banker News
    (1 Jul) reports the EGX halt and resumption on Sun 5 Jul. Matches (see F6).
  - **27 Aug:** the Cairo page (18 Aug) says "Thursday, August 27 ... instead of Tuesday, August 25, 2026, 12th of
    Rabi' al-Awwal 1448". Arab Finance (24 Aug) says "EGX will suspend trading on Thursday, August 27", resuming Sun
    30 Aug. Matches.
  - **8 Oct:** the Cairo page (30 Sep) says "Thursday, October 8, 2026 ... in lieu of Tuesday, October 6" (public
    sector). Zawya / Arab Finance says EGX suspends Thursday 8 Oct and resumes Sunday 11 Oct. Matches.
- No row claims EGX-hosted evidence. Every EGX closure is labelled SECONDARY. The only overclaim is "PRIMARY gov" (F1).
- Bar counts were re-derived independently (`bars.py`). The method differs from q7.py: the latest selection per ISIN
  from `staged_series_selection`, with coverage = first < d < last. The snapshot was opened with `mode=ro&immutable=1`.
  - 0/69: 7 May, 31 May, 18 Jun, 2 Jul, 27 Aug; also 26 May and 23 Jul.
  - 69/69 with volume > 0: 17 Jun, 30 Jun, 25 Aug, 26 Aug.
  - 51/51 on 6 Oct.
  - 8 Oct: 0/12, and the 12 ISINs with both 7 and 11 Oct bars have none on 8 Oct.

  Every count in the notes is CONFIRMED.

## Claims
| Claim | Status |
|---|---|
| R1 notes and sources match the captures; the hashes match the manifest; the prefixes match | CONFIRMED (F1 wording overclaims PRIMARY; F5 paths; F6 uncited decree record) |
| R1 primary pages re-read for each date | CONFIRMED |
| R1 no row claims more than its evidence | PARTLY (F1) |
| R1 bar counts | CONFIRMED |
| R2 touched rows UNVERIFIED with an empty primary_source; `calendar_status` = UNVERIFIED | CONFIRMED (test plus mutants M3, M3b, M3c killed) |
| R2 admission and ABSTAIN stay blocked | CONFIRMED (new admission test; pilot test asserts `CALENDAR_UNVERIFIED:UNVERIFIED` and abstains; `core.py:428` and `prospective.py:208` require VERIFIED) |
| R2 matrix research rules unchanged; only diff in config/ is the calendar; no src/ change | CONFIRMED (`git status -- src config`). F4: a stale related note remains in `config/market_rules_checks.json` |
| R3 test edits do not weaken what each test checked | PARTLY (F3: the pilot test lost its report-level range-scoping check; covered at unit level) |
| R3 each edited test keeps its uncertain-row behaviour and adds shipped-calendar assertions | PARTLY (true for collection_adapter x2, snapshot_session_evidence and staging_core; not for staging_pilot) |
| R3 new tests test what they claim | CONFIRMED, with F2 (only touched rows pinned) and F7 (gap test re-implements the formula) |
| R4 no other src reader changes behaviour without a test | PARTLY (F7 panel grid and research_returns over corrected dates untested; F8 identity change is by design) |
| R5 misleading wording | F1, F4, F5, F7 coverage note. The "Correction of 2026-10-17 (UNVERIFIED)" wording and the nominal-versus-observed dates are clear and accurate. |

## Mutation table
Baseline before any mutant: the 8 regression files plus the new file gave **205 passed** (293 s). The targeted set
(new file plus the 4 edited tests) gave **10 passed**. The calendar and core.py were restored after the runs (compared
equal).

| Mutant | Result | Killing tests |
|---|---|---|
| M0 HEAD calendar | KILLED | all 10 |
| M1 8 Oct uncertain row added back | KILLED | 6 (new x3, staging_core, collection_adapter status, pilot) |
| M1b 8 Oct uncertain instead of holiday | KILLED | 6 |
| M2 drop 18 Jun | KILLED | new: rows, gap |
| M3 7 May VERIFIED (empty primary) | KILLED | new: rows |
| M3b 8 Oct VERIFIED_OWNER_CAPTURE | KILLED | new: rows |
| M3c 7 May primary_source filled | KILLED | new: rows |
| M4 26 Aug holiday again | KILLED | new: rows |
| M5 drop 7 May | KILLED | new: rows |
| M6 drop 31 May | KILLED | new: rows |
| M7 drop 2 Jul | KILLED | new: rows, gap, event split |
| M8 drop 27 Aug | KILLED | new: rows, gap |
| M9 17 Jun holiday again | KILLED | new: rows, gap |
| M10 30 Jun holiday again | KILLED | new: rows, gap |
| M11 6 Oct uncertain back | KILLED | 8 |
| M12 drop untouched 23 Jul | **SURVIVED** | none (F2) |
| M13 add 25 Aug holiday | **SURVIVED** | none (F2) |
| M14 drop untouched 26 May | **SURVIVED** | none (F2) |
| S1 src: loader puts uncertain rows in holidays | KILLED | staging_core |
| S2 src: provisional_reasons ignores the range | KILLED | staging_core only (pilot no longer catches it; F3) |

M12 to M14 were run on the targeted set only. A grep of `tests/` found no test that pins 23 Jul, 25 Aug, 26 May or the
full holiday set.

## Scratch artefacts
`rehash.py`, `text.py`, `schema.py`, `bars.py`, `mutants.py`, `mutants_all.json`, `head_calendar.csv`,
`shipped_calendar.csv`, `core.py.orig`, `tree/` (scratch copy).

Tool calls: 35 (including this write and the handback).

## Lead disposition (2026-10-17, the session that applied the owner-approved correction; not part of the independent report)

Tests by `egx-implementer` (requested model sonnet); review by `egx-reviewer` (requested model opus). Captures were
copied unchanged into `data/verification/calendar_research_20261017/` (36 files, `MANIFEST.json`, git-ignored) before
any hash was cited in the calendar.

| ID | Disposition |
|---|---|
| F1 LOW | FIXED: the five rows now cite "Cairo Governorate portal ... relaying <outlet>" (Egypt Today, the National Media Authority, Akhbar El Yom) as a government announcement, not "PRIMARY gov" decree text. |
| F2 LOW | FIXED: `test_calendar_correction_2026.py` pins the complete set of 18 holiday dates, and 25 Aug is a required session, so dropping 23 Jul or 26 May, or adding 25 Aug, now fails. |
| F3 LOW | ACCEPTED and recorded: the pilot test's uncertain-window check became vacuous with no uncertain rows. The same behaviour stays tested at unit level (`test_staging_core::test_uncertain_holiday_makes_counts_provisional`, which kills the reviewer's mutant). |
| F4 LOW | FOLLOW-UP, owner approval needed: `config/market_rules_checks.json:70` still names 6/8 Oct as CONFLICT rows. Changing it would add a second config file to this owner-approved diff. |
| F5 LOW | FIXED: every capture path in the notes is folder-relative (`holidays_2026/<file>.html <sha12>`); 8 Oct cites `holidays_2026/zawya_egx_oct8.html` (the same hash). |
| F6 INFO | FIXED: the 2 Jul row also cites `holidays_2026/dspace_decree1986.html 155a96b24726` for the decree number. |
| F7 INFO | Noted: panel grids and `gap_sessions` change as intended (one-session returns across the new closures). The coverage row's note ("Aggregator list") is outside the approved diff and left as is (follow-up). |
| F8 INFO | Noted: re-importing into an old home supersedes series by design (the fingerprint is in their identity). |

Checks: the eight shipped-calendar test files plus `test_calendar_correction_2026.py` and `test_owner_capture.py`:
255 passed before the F2 change; the pinning file 5 passed after it; full suite: see the commit message.
