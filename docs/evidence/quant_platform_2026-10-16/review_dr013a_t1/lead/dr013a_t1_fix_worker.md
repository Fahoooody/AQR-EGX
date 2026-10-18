# DR-013A T1 review fixes: worker note (egx-implementer)

## Files changed
- `src/egxlab/ops/ca_transcript.py`
- `src/egxlab/ops/ca_notice.py` (`record_notice` only)
- `tests/unit/test_ca_transcript.py`
Nothing else touched (test_ca_notice.py unchanged).

## What was done
- F1: `_text_ok(text, url, host)` also refuses `"://"+host` or `host+"/"` in `norm_text(text)`; message "...contains the capture URL or a fragment of it...". Bare host still allowed.
- F2: `_console_stdin()` (stdin exists, `isatty()`, on win32 also `GetConsoleMode` on the msvcrt handle; any exception = False); `_interactive` uses it. New `_typed()` turns EOFError/KeyboardInterrupt into `CaNoticeRefused(... nothing recorded)`. `revoke_verification` gained `_input`, prints verification id, transcript id and reason, needs `I REVOKE <first 12 of verification id>`; gate and phrase run before the append. `main()` already maps CaNoticeRefused to "REFUSED: ..." and exit 2 (confirmed by the subprocess tests).
- F3: `record_notice` refuses `REGISTRY_SUPERSEDED: ...` when the ISSUER_REGISTERED entry is not in `transcript_state(root)["registry"]` (lazy import; other tiers untouched).
- F4: exact-retry lookup now precedes the supersedes checks in `transcribe`.
- F5: module docstring and `verify_transcript` docstring state the `_isatty`/`_input`/`_append` hooks allow in-process VERIFY/REVOKE and the barrier is the worker rule.
- F6: leading U+FEFF refused with its own message before the presentation-forms check.
- Existing in-process revoke calls now go through a `revoke()` helper (phrase via `_input`).

## New tests (tests/unit/test_ca_transcript.py)
f1 (4 refusals + bare host accepted), f2 helper false cases, f2 Windows NUL stdin (skipped off win32), f2 CLI subprocess for verify and revoke (DEVNULL and exact-phrase pipe: non-zero, refusal message, no Traceback, verifications.jsonl unchanged), f2 revoke phrase + EOF/Ctrl-C, f3, f4, f6, m05 (3 params), m15, m15b, m18.
Tests failed before the code change (13 failures incl. 4 existing revoke-signature-dependent ones) and pass after. The M05/M15/M18 tests pass on the correct code by design (mutation-gap tests); I did not run the mutants themselves.

## Test commands and counts
- `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest -q -o addopts="" -p no:cacheprovider tests/unit/test_ca_transcript.py tests/unit/test_ca_notice.py tests/unit/test_owner_capture.py tests/unit/test_event_source_selection.py tests/unit/test_collection_adapter.py tests/unit/test_staged_panel_pinning.py` : 242 passed.
- test_ca_transcript.py alone: 36 passed. test_ca_notice.py alone: 62 passed (unchanged).
- Full suite not run.

## Deviations / notes
- BOM check uses `text[:1] == chr(0xFEFF)` (an escape in a string literal got mangled by the editing tool; behaviour is identical).
- The revoke prompt also prints the reason.
- The subprocess tests run `verify-transcript`/`revoke-verification` only on tmp roots, where they must refuse; no real record was touched.
- Open question: none.

## Round 2 (Opus re-review findings 1-3)
Files changed: `src/egxlab/ops/ca_transcript.py`, `src/egxlab/ops/ca_notice.py`, `tests/unit/test_ca_transcript.py` (only these).
- L1: `_text_ok` also runs the `://host` / `host/` checks on a squeezed copy (whitespace and U+2026 removed from the raw text, then `norm_text`). Deviation: squeezing alone cannot catch an ellipsis INSIDE the host (the ellipsis stands for dropped characters, so "acme-ir...example" squeezes to "acme-irexample"). I added one more check: any `://` followed by 3+ non-space, non-ellipsis characters that are a prefix of the capture host is refused. Test `test_l1_...` covers a wrapped footer ("https://www.\nacme-ir.example/n.pdf"), an ellipsis inside the host, and a space before "/"; the bare host in the body is still accepted. U+2026 is written as `chr(0x2026)`.
- L3: in the ISSUER_REGISTERED branch of `record_notice`, after the `transcript_state` check, `load_transcript_for_use(root, tid, capture_root)` runs for each `registry["transcript_ids"]`; a refusal is re-raised as `REGISTRY_SUPERSEDED: the registry transcript is no longer usable: <original>`. Tests: a second current transcript of the registry page (TRANSCRIPT_AMBIGUOUS) and a tampered text blob; both refused with nothing written.
- L2 (docstring only): module docstring and `_console_stdin` docstring now say the gate refuses a stdin that is not a console (NUL, file, pipe), and that a hidden console (`< CONIN$` from an agent shell) passes and blocks on the phrase without writing. The "accidental or scripted CLI run" wording is gone. No code change.
Counts: the spec's focused run (6 files, run with `-W error::SyntaxWarning`): 245 passed. test_ca_transcript.py alone: 39 passed. test_ca_notice.py alone: 62 passed (unchanged).
