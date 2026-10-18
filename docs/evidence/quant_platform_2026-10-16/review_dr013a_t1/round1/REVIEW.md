# DR-013A T1 review (egx-reviewer, Opus 5.5, 2026-10-18), uncommitted tree on HEAD 9584990

Probes: `test_probes.py` (P1-P6, each asserts current behaviour, all 6 pass = confirmed). Mutants: `mutants.py` (22 mutants on
scratch copies of src/, 18 killed, 4 survived). Focused: test_ca_transcript + test_ca_notice = 83 passed (21 + 62).

## Findings
1. MEDIUM, CONFIRMED (P1). `src/egxlab/ops/ca_transcript.py:74`: the footer exclusion matches only the whole normalised URL.
   A browser footer that elides a long URL (`https://mcdr.example.eg/n… 1/1`), drops the scheme, or shows a percent-decoded
   path passes `transcribe`; after VERIFY, `register_issuer(host=EXCH, quote="https://mcdr.example.eg/n", transcripts=[t])`
   succeeds with a TRANSCRIPT basis. DR-013A s.1 says the footer URL "can never satisfy a quote"; the COMI case (s.5,
   `www.cibeg.com` only in the footer) is exactly this. Fix: also refuse when `norm_text(text)` contains `"://" + host` or
   `host + "/"` of the capture URL (keep the full-URL check); add the truncated-footer test.
2. MEDIUM, CONFIRMED (P3, P4). `ca_transcript.py:152`: `sys.stdin.isatty()` is True when stdin is NUL on Windows
   (Python 3.12). `egxlab staging ca-notice revoke-verification ... < /dev/null` from the agent Bash tool wrote a REVOKE
   (no phrase is asked). `verify-transcript < /dev/null` passes the gate, then dies with an uncaught EOFError traceback
   (nothing written). Fix: on Windows use a console check (`GetConsoleMode` on `msvcrt.get_osfhandle(0)` must succeed);
   require a typed phrase for revoke too (`I REVOKE <first 12>`); catch EOFError as CaNoticeRefused.
3. LOW, CONFIRMED (P6). `ca_notice.py` record_notice (around 280, `registered_entry`): a record is accepted as
   ISSUER_REGISTERED against a registry entry whose transcript verification is already revoked or superseded. The evaluator
   then flags REGISTRY_SUPERSEDED (fail-closed), but DR-013A says nothing may be written on an unverified basis. Fix: when the
   entry has `transcript_ids`, require each in `transcript_state(root)` (or `load_transcript_for_use`) and its
   `verification_ids` current, else refuse.
4. LOW, CONFIRMED (P2). `ca_transcript.py:125-130`: an exact retry of a superseding `transcribe` is refused ("already
   superseded") instead of a no-op; the retry check at 137-141 runs after it. Fix: do the exact-retry lookup before the
   supersedes checks.
5. LOW, PLAUSIBLE. API: `verify_transcript(..., _isatty=lambda: True, _input=lambda _: phrase)` and `_append` write a VERIFY
   from any in-process caller. Inherent to OWNER_ASSERTED; the only barrier is the worker rule. Fix (optional): document it in
   the DR/docstring; do not claim "no non-interactive path".
6. INFO, CONFIRMED (P5). A UTF-8 BOM (PowerShell 5 `-Encoding UTF8`) is refused as "Arabic presentation forms". Fail-closed;
   message misleading. Fix: a dedicated BOM message.
7. INFO. `text_known_at` always equals `recorded_at` (a VERIFY must precede the record; mutant M20 is equivalent). Report now
   flags v1 records whose frozen registry entry is no longer latest (REGISTRY_SUPERSEDED), as spec'd; `evaluate(..., None)`
   is unchanged. TEXT_BASIS/REGISTRY checks precede WITHDRAWN (still NOT_TESTED). Overlap set `ov` is built before the new
   checks: membership unchanged (test asserts it).

## Surviving mutants (test gaps)
- M05 VERIFY shas not bound to the transcript (`ca_transcript.py:230`): no test with a VERIFY whose shas differ.
- M15 registry "latest" replaced by "first": the later-REVOKE assertion in
  `test_a_superseded_or_changed_registry_entry_flags_dependent_notices` is vacuous (the record is already flagged by the
  revoked verification it froze). Add a CAPTURE_BYTES registry entry followed by REVOKE / re-REGISTER.
- M18 supersedes across pages accepted: no test.
- M20 text_known_at = recorded_at: equivalent (see 7).

## Claims
| Claim | Status |
|---|---|
| 1 quote only from a verified, current, untampered transcript of the same capture | PARTLY: unverified, revoked, superseded, ambiguous, other capture, tamper (text, render, sidecar, verification line), NFC, presentation forms, PDF-only all hold; footer exclusion is bypassable (F1) |
| 2 verification interactive and owner-only | NOT CONFIRMED: NUL stdin passes isatty (F2); API hooks (F5); phrase check holds |
| 3 quote_basis, frozen ids, text_known_at, registry basis, REGISTRY/TEXT_BASIS_SUPERSEDED, overlap unchanged, v1 unchanged | PARTLY: all present and working; write-time registry basis not checked (F3); 62 v1 tests pass unchanged |
| 4 no change to event_drop_tests, tolerances, tiers, eligibility, masks; report read-only with hash check | CONFIRMED (diff limited to the listed files; hash check intact) |
| 5 tests adequate | PARTLY: 83 pass; 3 non-equivalent survivors (M05, M15, M18) |
| Docs: one appended rule line in WORKER_RULES and 4 agent files | CONFIRMED |
