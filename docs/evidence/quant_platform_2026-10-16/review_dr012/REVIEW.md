# Independent review: DR-012 implementation (uncommitted) and the calendar-correction proposal (2026-10-17)

Reviewer: egx-reviewer (Opus 5.5), read only. Repo `C:\Users\mofah\Desktop\AQR-EGX`, branch
`claude/egx-quant-lab-build-xrej1s`, HEAD 307d646. All code was run on a scratch copy at `review_dr012\tree`
(src, tests, third_party, config, fixtures, pyproject.toml, untracked files included). `egxlab.config.ROOT` resolves
to the scratch tree. Nothing in the repo, git, config/, data/ or the collector was written; the real
`data/verification/rule_evidence` was listed only, and it is clean.

Evidence files in this folder: `probe.py` / `probe_out.txt` (behaviour probes), `mutate.py`, `mutate2.py` /
`mutate_out.txt` (mutants), `captures_check.py` / `captures_check_out.txt` / `hapi.py` (capture hashes and passages),
`vol.py` (snapshot volume check), `egx_calendar.corrected.csv`, `cal_base.txt` / `cal_corr.txt` (shipped-calendar tests
run before and after the proposed correction).

Baseline: `test_owner_capture.py` + `test_admission_evidence.py` = 41 passed on the scratch tree.

## Findings

### A. DR-012 implementation

**A-1 MEDIUM, CONFIRMED: an owner capture can contradict a LIVE-VERIFIED date.**
- Where: `src/egxlab/staging/admission_evidence.py:117-123`.
- Why: the "already VERIFIED" guard only looks at rows of the target kinds. For `holiday` those are `holiday` and
  `uncertain`.
- Scenario (probe P4):
  1. The LIVE route confirms 6 Oct as `session`, giving a `session_confirmed,VERIFIED` row.
  2. `confirm_calendar_row_owner_capture(day=6 Oct, kind="holiday", …)` is **accepted**. It appends
     `holiday,VERIFIED_OWNER_CAPTURE`.
  3. `EgxCalendar.load().is_session(2026-10-06)` is now `False`.
- Effect: research session counts flip against LIVE evidence. This falsifies "never replaces a LIVE row" in substance.
  It fails safe for admission, because the status drops to UNVERIFIED.
- Fix: in the owner route, refuse when **any** row with `date == day` (any kind) has `verification == "VERIFIED"`.
  Better still, refuse any owner confirmation whose kind contradicts an existing row for that date. Add the P4 test.

**A-2 MEDIUM, CONFIRMED: a later LIVE confirmation cannot supersede an owner-confirmed session (question A5).**
- Where: `admission_evidence.py:117`, where `"session": ("uncertain",)`.
- Scenario (probe P3):
  1. The owner confirms 6 Oct as a session, so the row becomes `session_confirmed,VERIFIED_OWNER_CAPTURE`.
  2. LIVE `confirm_calendar_row(6 Oct, "session")` raises `no uncertain row for 2026-10-06`.
- Variant (P3b): owner `session` on 8 Oct, then LIVE `holiday` on 8 Oct. This leaves two rows, `session_confirmed/VOC`
  and `holiday/VERIFIED`, and `calendar_status` keeps reporting the VOC row.
- Consequence: once the owner does DR-012 §7 step 5 (confirm 6 Oct as a session), no tool path can ever make the
  calendar VERIFIED; only a hand edit of config could. That blocks the spec's "a later LIVE confirm may still upgrade"
  and the proposal's closing line. The only upgrade test covers `holiday`.
- It blocks the intent but weakens no gate (fails closed).
- Fix (LIVE path only, when `verification == "VERIFIED"`):
  - `session` targets `("uncertain", "session_confirmed")`, restricted to rows whose verification is not `VERIFIED`;
  - a LIVE `holiday` replaces (or refuses on) a non-VERIFIED `session_confirmed` row for the same date.

  Add tests for both.

**A-3 LOW, CONFIRMED: the LIVE-archive refusal can be bypassed through a parent root, and a second LIVE root is not
covered.**
- Where: `src/egxlab/ops/owner_capture.py:39`.
- How: only `root` is checked, not the final directory `root / rule_id`.
- Scenario (probe P2): `capture(root=ROOT/data/verification, rule_id="rule_evidence", …)` wrote
  `data/verification/rule_evidence/<sha>.json` and `.html` into the LIVE archive. This was in the scratch tree.
- Second gap: the sibling LIVE archive `data/verification/rule_evidence_live_20261017` (it exists in the real repo) is
  not refused at all.
- Case and `..` variants are refused correctly: Windows path equality is case-insensitive, and `resolve()` normalises.
- Fix: check `d = (root / rule_id).resolve()` against every LIVE root. Simplest: refuse if any path component of `d`
  starts with `rule_evidence`, or require `d` to be under `OWNER_CAPTURE_ROOT` unless a test root is given.

**A-4 LOW, CONFIRMED: a backslash URL defeats the host allow-list.**
- Where: `owner_capture.py:31-32` and `admission_evidence.py:159`.
- How: `urlsplit("https://zawya.com\@www.egx.com.eg/x").hostname` returns `www.egx.com.eg`, while a WHATWG browser
  reads the host as `zawya.com`.
- Probe P1: the capture was recorded, and a holiday confirmation was **accepted**.
- Handled correctly:
  - userinfo (`egx.com.eg@zawya.com` gives `zawya.com`, refused);
  - suffix tricks;
  - ports and upper case (normalised, allowed);
  - IDN and punycode look-alikes (refused);
  - a trailing dot (refused).
- Fix: in `capture`, refuse URLs containing `\`, `@` in the netloc, or whitespace/control characters.

**A-5 LOW, CONFIRMED: the coverage refusal is untested.**
- Mutant M2 survived: removing the coverage guard. Mutant M2b survived too: removing it **and** adding `coverage` to
  the allowed kinds.
- Why: `test_confirmation_refuses_bad_requests[kind=coverage]` and the CLI case use day 8 Oct / 6 Oct. The calendar
  then refuses with "no coverage row for …", which still matches `"coverage"`.
- Scenario: a regression that allows coverage would let an owner capture write `coverage,VERIFIED_OWNER_CAPTURE` for
  2026-01-01 with no failing test. It would still not be VERIFIED.
- Fix: use `day=date(2026,1,1)` and `match="never verifies the coverage"`.

**A-6 LOW, CONFIRMED (question A6): one test points at the real LIVE archive.**
- Where: `tests/unit/test_owner_capture.py:107-111` passes `ae.EVIDENCE_ROOT` (the real
  `data/verification/rule_evidence`) as the capture root.
- With mutant M7 (refusal removed), the test **wrote** `…/rule_evidence/egx-cal/` in the scratch tree. In the real
  repo the same regression would write third-party bytes into the real LIVE archive.
- The other defaults are safe in tests: every CLI test passes `--evidence-root` and `--calendar`, and the
  `calendar-confirm` tests in `test_admission_evidence.py` use tmp calendars.
- Fix: `monkeypatch.setattr(oc, "EVIDENCE_ROOT", tmp_path/"live")`, then assert the refusal and that nothing was
  created.

**A-7 LOW, CONFIRMED, inherited from the LIVE route: the quote is not checked against the kind.**
- Probe P3b: `kind="session"` on 8 Oct with the quote "closed on Thursday 8 October 2026" was accepted. `dates_in` only
  requires that the date appears.
- The LIVE route has the same gap. The owner route makes the operator's choice of kind the only safeguard.
- Fix (smallest): for `session`, refuse quotes that contain closure words (closed, suspend, holiday, and Arabic
  equivalents such as إجازة and تعطيل). Otherwise, document the gap.

**A-8 INFO.**
- (a) A re-confirmation replaces `primary_source`, so the first capture's sha is kept only in git history (probe P5;
  inherited).
- (b) `capture` reads the bytes, then copies the file again with `copyfile`. If the file changes in between, the
  archive and the sha differ. The loader's re-hash catches this; writing `body` directly removes the race.
- (c) PDF and quoted-printable MHTML text will rarely match `page_text`. This fails closed.
- (d) The CLI `--evidence-root` now also applies to the LIVE route. The `transport == LIVE` and `http_status` checks
  still apply, so this widens the surface without weakening anything.
- (e) `calendar-confirm --status` ignores `--calendar`.
- (f) Same-sha re-capture with different metadata is refused. That is stricter than DR text §3 ("second item"); the
  worker noted it.
- (g) No new test runs `admission_report` with an owner-captured calendar (DR §7.3 "admission stays blocked"). It holds
  by code (`core.py:428`), and mutant M11 covers `calendar_status`.

### B. Calendar-correction proposal (docs, sections 4-5)

**B-1 MEDIUM, CONFIRMED: the regression list is incomplete, and one effect is unstated (CONFLICT becomes UNVERIFIED).**
- Removing both `uncertain` rows changes `calendar_status` from CONFLICT to UNVERIFIED.
- I applied the proposed rows to the scratch `config/egx_calendar.csv` and ran the four shipped-calendar test files.
  Failures went from 16 (environmental: `scripts/` not copied; identical in both runs) to 18. The two new failures:
  - `tests/unit/test_staging_core.py::test_uncertain_holiday_makes_counts_provisional`, which pins 6 and 8 Oct as
    uncertain in the shipped calendar;
  - `tests/unit/test_staging_pilot.py::test_real_daily_report_over_pilot_abstains_with_research_only_reasons`, which
    pins `"(PROVISIONAL count: calendar CONFLICT)"` and `"blocked: CALENDAR_UNVERIFIED:CONFLICT"` at line 241.
- The list cites 3 files, but 9 test files load the shipped calendar (28 call sites):
  - `test_forward_evidence_contract.py`;
  - `test_price_candidate_adapter.py`;
  - `test_price_candidate_integration.py`;
  - `test_snapshot_session_evidence.py`;
  - `test_staging_core.py`;
  - `test_staging_pilot.py`;
  - the 3 already cited.
- Admission stays blocked: the reason string changes from `CALENDAR_UNVERIFIED:CONFLICT` to
  `CALENDAR_UNVERIFIED:UNVERIFIED`.
- Fix: add the CONFLICT-to-UNVERIFIED change to "Expected effects". List all 9 files and update the two tests as part
  of the commit; the replacement for the uncertain-row test should build its own tmp calendar.

**B-2 LOW, PLAUSIBLE: two calendar consumers are missing from "Expected effects".**
- `staging/collection.py:205`: `sessions_spanned` in the split/bonus drop check scales `sigma*sqrt(span)` and gates
  `EVENT_MAX_GAP_SESSIONS`, so its DROP_SEEN / INCONCLUSIVE outcomes can change for events near the corrected dates.
- `staging/price_candidate.py:439`: the `gap_sessions` diagnostic.
- Fix: list them, plus a test for a synthetic split across 7 May.

**B-3 LOW, CONFIRMED: the per-date table's citations need tightening.**
- The 8 Oct row cites "Al Wafd, 8 Oct", which is not in `captures_index.md` (only Zawya / Arab Finance is captured).
- "volume > 0" is not computed by `q7.py`, which counts bars only. I confirmed the claim independently on the snapshot
  (`vol.py`): 17 Jun 69/69, 30 Jun 69/69, 25 Aug 69/69, 26 Aug 69/69, 6 Oct 51/51 with volume > 0; 8 Oct 0/12.
- Fix: cite the volume query, and either drop Al Wafd or add its capture.

**B-4 LOW, PLAUSIBLE: the capture sha256 values would point outside the repository.**
- The note column would carry sha256s of files kept only in the side-session notes folder, which is outside the repo
  and outside `data/`. The provenance would dangle.
- Fix: before applying the correction, copy the captures into a new, append-only research evidence home and cite that
  path.

**B-5 INFO, CONFIRMED: all 26 capture hashes match the index, and the spot-checks agree with the table.**
Primary pages (Cairo Governorate):
- 7 May: Thu 7 May, public **and private** sectors, 23 Apr.
- 31 May: Tue 26 to Sun 31 May, 19 May.
- 2 Jul: Thu 2 Jul in lieu of Tue 30 Jun, 24 Jun.
- 27 Aug: Thu 27 Aug instead of Tue 25 Aug (12 Rabi al-Awwal), 18 Aug.
- 8 Oct: Thu 8 Oct, government and public sector, 30 Sep.
- 1 Jun page: it does say CBE and EGX suspended over Eid.

Secondary EGX reports:
- Banker News, 1 Jul: EGX halts all sessions Thu 2 Jul and resumes Sun 5 Jul.
- Egypt Telegraph, 5 May: EGX suspends 7 May.
- Arab Finance futures item: launch moved from 18 Jun because of the holiday.
- Hapi Journal, 18 Jun: only a related-article teaser (no year) on a CBE page. "Medium-high" is an honest rating;
  calling it an EGX announcement is generous.

The "row now" column matches `config/egx_calendar.csv`, and the bar counts match `q7_out.txt`.

**B-6 INFO, PLAUSIBLE: the "no schema change" conclusion holds today, with one caveat.**
- Confirmed:
  - `pipeline.py:196` (cited as :197) takes sessions from the bars;
  - `prospective.py:208` requires a VERIFIED calendar.
- Caveat: admission freshness (`core.py:405-415`, `last_expected_completed_session(now)`) is a decision-time use of the
  calendar. Re-running `admission_report` at a past `now` would use holidays announced later. That is harmless while
  the calendar is UNVERIFIED (admission blocked).
- Fix: record this caveat next to the `announced_on` note.

Honesty and gates (B), CONFIRMED by code:
- Keeping corrected rows UNVERIFIED weakens nothing:
  - admission needs `verification == "VERIFIED"` (`core.py:428`);
  - prospective needs VERIFIED;
  - the matrix reads the calendar only through `admission_report`, and research suitability does not use it;
  - PROVISIONAL stays, through "calendar UNVERIFIED".
- Gap-mask claim: correct per `quant/panel.py:294` and `:111`. A calendar session without bars gives NaN returns on
  both sides; after removal the return spans the holiday. Bars on 17 Jun already keep their own row, so the panel
  effect for 17 Jun comes via 18 Jun.
- DATE_CONFLICT claim: consistent with the label rule, which the new test reproduces on synthetic data.
- Interaction with A: the proposal deletes the 6 Oct `uncertain` row. DR-012 §7 step 5 ("confirm 6 Oct as a session")
  would then be refused ("no uncertain row"). That is harmless, because a plain weekday is a session, but the DR should
  say so.

## Claims

| Claim | Verdict |
|---|---|
| A1 no path writes VERIFIED or LIVE from an owner capture | CONFIRMED (M3 and M12 killed; probes P1-P5 wrote only VERIFIED_OWNER_CAPTURE). But see A-1: an owner row can still contradict a LIVE-VERIFIED date |
| A1 LIVE loader refuses OWNER_CAPTURE sidecars | CONFIRMED (test plus code: `rules_evidence.py:315`) |
| A1 owner loader refuses LIVE/FIXTURE sidecars | CONFIRMED (M6 killed) |
| A2 LIVE behaviour unchanged by the refactor | CONFIRMED (diff vs HEAD: same row selection, write and output; the new guard is skipped when verification == VERIFIED; `test_admission_evidence.py` 7 passed) |
| A3 calendar_status never VERIFIED with a VOC row; admission unaffected | CONFIRMED (M11 killed; `core.py:428`). No admission_report test (A-8g) |
| A4 host allow-list robust | PARTLY (backslash bypass, A-4) |
| A4 quote/date checks | CONFIRMED (M8, M13 and M16 killed); semantic gap A-7 |
| A4 append-only capture | CONFIRMED (M10 killed) |
| A4 LIVE-root refusal (normalisation, case) | PARTLY (case and `..` handled; parent-root and sibling-root bypass, A-3; symlinks resolved by `resolve()`, not exercised) |
| A5 LIVE can supersede owner rows | NOT CONFIRMED for `session` (A-2); CONFIRMED for `holiday` |
| A6 defaults cannot write into config/ or data/ during tests | PARTLY (A-6: one test targets the real LIVE root, guarded only by the code under test) |
| A7 tests test what they claim | PARTLY (15 of 16 non-equivalent mutants killed; coverage refusal untested, A-5) |
| B per-date table matches captures | CONFIRMED for the spot-checked rows; Al Wafd uncited and volume source uncited (B-3) |
| B keeping rows UNVERIFIED is honest and weakens no gate | CONFIRMED |
| B claimed effects | PARTLY (CONFLICT to UNVERIFIED and two consumers missing: B-1, B-2) |
| B no schema change | CONFIRMED for today, with a caveat (B-6) |
| B regression-test list complete | NOT CONFIRMED (B-1: 2 existing tests fail; 6 shipped-calendar files unlisted) |

## Mutation table (`test_owner_capture.py`, scratch tree, baseline 34 passed)

| Mutant | Result | Killing test |
|---|---|---|
| M1 drop host allow-list | KILLED | bad_evidence[zawya] |
| M2 drop coverage guard | SURVIVED (`unknown kind` refuses too) | none |
| M2b drop guard and allow coverage kind | SURVIVED | none (A-5) |
| M3 owner route writes VERIFIED | KILLED | resolves_uncertain_dates |
| M4 skip re-hash | KILLED | bad_evidence[modified] |
| M5 drop already-VERIFIED refusal | KILLED | never_overwrites_a_live_verified_row |
| M6 drop OWNER_CAPTURE transport check | KILLED | bad_evidence[live] |
| M7 drop LIVE-root refusal | KILLED (it wrote into the scratch LIVE root, A-6) | refuses_the_live_archive_root |
| M8 drop date-in-quote | KILLED | bad_requests[no date] |
| M9 drop rule_id check | KILLED | bad_evidence[wrong_rule] |
| M10 capture overwrites sidecar | KILLED | is_append_only |
| M11 calendar_status accepts VOC | KILLED | keep_calendar_status_unverified |
| M12 capture writes transport LIVE | KILLED | copies_file_and_writes_sidecar |
| M13 drop verbatim check | KILLED | bad_requests[verbatim] |
| M14 drop host/url consistency | KILLED | bad_evidence[host_edit] |
| M15 drop ISO offset check | KILLED | capture_refusals |
| M16 drop quote-length (owner) | KILLED | bad_requests[too short] |

Tool calls: about 37.

## Lead disposition (2026-10-17, the session that ran the review; not part of the independent report)

Implementation `egx-implementer` (requested model sonnet); review `egx-reviewer` (requested model opus). Every repair was
reproduced first: the repaired test file run against the reviewed (pre-repair) `owner_capture.py` and
`admission_evidence.py` from the reviewer's copy gives 16 failed, 34 passed. The current code gives 50 passed.

| ID | Disposition |
|---|---|
| A-1 MEDIUM | FIXED: every non-coverage row of the date is considered; an owner capture is refused when any row for the date is LIVE-VERIFIED. |
| A-2 MEDIUM | FIXED: one row per date; LIVE supersedes any non-VERIFIED row (`uncertain`, `holiday` or `session_confirmed`); a second owner capture may replace an owner row; a LIVE value contradicting a LIVE-VERIFIED row is refused. DR-012 section 5a records the precedence. |
| A-3 LOW | FIXED: capture refuses any target whose resolved path or parents is named `rule_evidence*` (covers the parent-root trick and `rule_evidence_live_20261017`). |
| A-4 LOW | FIXED: capture URLs with a backslash, whitespace, control characters or `@` in the host part are refused. |
| A-5 LOW | FIXED: the coverage refusal has its own test (1 Jan, matching "never verifies the coverage"). |
| A-6 LOW | FIXED: tests monkeypatch the LIVE and owner roots to tmp; no test can write into the real `data/`. |
| A-7 LOW | REPORTED, unchanged: neither route checks whether the quote means "closed" or "open" for the requested kind; that judgement is the operator's by design (`ops/rules_evidence.py` module docstring) on both routes. |
| A-8 INFO | Noted. |
| B-1 MEDIUM | CORRECTED in the proposal (section 5a): CONFLICT -> UNVERIFIED reason text, the two tests to update, the full list of eight test files. |
| B-2 LOW | ADDED to the proposal: `sessions_spanned` (collection.py:205) and `gap_sessions` (price_candidate.py:439) effects. |
| B-3 LOW | CORRECTED: the Al Wafd citation is from the owner's research; the volume > 0 check is recorded. |
| B-4 LOW | ADDED: captures must be copied into a lab evidence folder before any sha256 is cited in config. |
| B-5 INFO | Noted (all 26 capture hashes match). |

Checks: focused 106 passed (`test_owner_capture.py`, `test_admission_evidence.py`, `test_rules_evidence.py`,
`test_cli_import.py`, `test_staging_core.py`); full suite: see the commit message and handoff. No `config/`, `data/`,
home or record changed; `data/verification/` has no `owner_captures` folder.
