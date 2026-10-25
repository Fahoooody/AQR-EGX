# Current stage of the corporate-action notice work (verified 2026-10-25)

## Baseline (verified this session)
- **Repository:** `C:\Users\mofah\Desktop\AQR-EGX`, branch `claude/egx-quant-lab-build-xrej1s`, HEAD
  `c01f06b87b146c646a89ebab99e5ba8db70c7a0a`. The same HEAD that P0 recorded.
- **Uncommitted work in the active checkout:** `CLAUDE.md` modified; `.claude/hooks/`, `.claude/settings.json`,
  `.claude/skills/caveman/` and `.claude/skills/session-checkpoint/` untracked. Nothing under `src/`, `config/`, `tests/` or `docs/`.
  The status was recorded before work (`integrity/active_checkout_status_before.txt`) and re-checked after it
  (`integrity/active_checkout_status_after.txt`).
- **Worktrees:** the main checkout and `AQR-EGX-barsasof` (`claude/bars-asof-instants`). This session added none.
- **Since T1 (`7e94cc4`):** no commit touches `src/egxlab/ops`, `src/egxlab/staging`, `config/`, `docs/decisions` or the COMI
  pilot evidence (`git log 7e94cc4..HEAD -- …` is empty). Every later commit is UI, deployment or handoff work.

## Stage status (from the stage contracts, not from their names)
DR-013A revision 2 is owner-approved for T1 to T3 "as recommended". The handoff (section 0a, line 177) quotes the owner's words
verbatim. The DR file's header still reads "PROPOSED". That is a stale label, carried as a documentation item, not a blocker.

| Stage | Contract (DR-013A §6) | Status |
|---|---|---|
| v1 (DR-013) | notice records, registry, tiers, local test | committed `d4d5dd5` |
| T1 transcripts | `ca_transcript.py`, per-quote basis, supersession | **DONE**: committed `7e94cc4` with review fixes F1–F6 (the two MEDIUMs are fixed). The note in the brief that "T1 is built but not committed and has two open MEDIUMs" is out of date. Open owner item L2 (LOW, optional console test). |
| **T2 ratio forms** | `config/ratio_templates.json`, `config/number_words.json`, `bonus-words/1`, `bonus-decimal-per-share/1`, `parallel_versions`, TERMS_CONFLICT, DATE_NOT_COMPARABLE, discrepancy disclosure | **Next incomplete stage. Implemented in this assignment, isolated, not integrated** (see `implementation/`). Independent Opus review, two rounds: r1 not ready (2 HIGH), r2 commit-ready once its one MEDIUM was fixed. That MEDIUM and LOWs 1–5 are fixed and tested. LOW 6 is an open owner/spec item (`review/DISPOSITION.md`). Focused run: 347 passed, plus 1 baseline failure. |
| T3 fractional | `fractional_keywords.json`, `fractional_handling`, scan, NOMINAL label, evaluator gating | approved, not started |
| T4 COMI linkage | an artifact for the issuer-host linkage and for `ISSUER_AND_CLASS_IN_NOTICE` | **owner-only**: the owner said "for T4 I will supply a further linkage artifact" |
| COMI pilot | `docs/evidence/dr013_comi_pilot_2026-10-18/` | BLOCKED at layer A since 18 Oct. No transcript, registry entry or record exists. Not run here. |
| v2 eligibility | DR-013 §6 | unapproved |

## T2: inputs, permissions, existing code and owner decisions
- **Inputs:** code and synthetic fixtures only. No real notice, capture, PDF, OCR, network or database access.
- **Permission:** the owner approved T2's scope as proposed: English words one to twenty, decimal templates in EN and AR, and
  TERMS_CONFLICT withheld rather than refused. This assignment authorises bounded isolated implementation, without commit or
  integration.
- **Existing code:** `ops/ca_notice.py` (`_terms`, `record_notice` and the CLI), `staging/notice_events.py` (`evaluate`) and the
  `ops/rules_evidence.py` helpers (`norm_text`, `dates_in`). The schema is already `ca-notice/2` (from T1).
- **Genuine owner-only items:** none block T2's code. The **real CIB representation** is blocked on owner-only steps (see
  `NEXT_ACTION.md` and `EVIDENCE_LIMITS.md`):
  - the owner transcribes and interactively verifies the page-1 transcripts (T1 procedure);
  - the owner supplies the T4 linkage artifact;
  - T3 must be implemented.
- **Lead adjudication made here (Opus):** while T3 is absent, any record that uses a T2 convention is written but evaluated
  `NOT_TESTED: FRACTIONAL_HANDLING_NOT_RECORDED`. Without that guard, T2 would make a word or decimal ratio testable while the
  fractional clause was ignored, which DR-013 D7 forbids. v1 and T1 records behave exactly as before.

## What T2 can establish
Only that the pipeline can **represent** one notice's ratio as written (words or a decimal), its parallel language versions,
their agreement or conflict, and their figure discrepancies, all verbatim and frozen against hashed config. It establishes
nothing about any real event until owner-verified transcripts exist. Even then, it establishes nothing about other events,
coverage, issuer identity, price basis or eligibility (`EVIDENCE_LIMITS.md`).
