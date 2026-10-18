# DR-013A T1 review fixes: spec for egx-implementer (lead, 2026-10-18)

Context: T1 (owner-verified transcripts) is implemented and uncommitted on HEAD 9584990. Read first:
`dr013a_t1_spec.md` (same folder, original spec), `review_dr013a_t1/REVIEW.md` (findings F1-F7, mutants), and
`docs/decisions/DR-013A-notice-transcripts-ratio-forms-fractional.md` sections 1 and 4. The lead reproduced F1-F4 and F6
by running the reviewer probes (`review_dr013a_t1/test_probes.py`: 6/6 pass on the current tree, which means the defects
are present). The review folder is read only.

**Files you may edit:** `src/egxlab/ops/ca_transcript.py`, `src/egxlab/ops/ca_notice.py`, `tests/unit/test_ca_transcript.py`.
Nothing else (in particular not `tests/unit/test_ca_notice.py`, `notice_events.py`, docs, `CLAUDE.md`, `web/`, `.claude/`, `data/`).
Synthetic tmp fixtures only. No commit, no git state change. Write the failing test first for each item.

## Fixes
**F1 MEDIUM, footer URL bypass (`ca_transcript._text_ok`).** Keep the whole-URL check. Also refuse when `norm_text(text)`
contains `"://" + host` or `host + "/"`, where host is the capture's host, lower-cased (use `meta["host"]`; pass it into
`_text_ok`). Message: the text contains the capture URL or a fragment of it (print header/footer must be omitted).
A bare host with no scheme and no following "/" stays allowed (a registry host quote in the notice body needs it).
Tests: (a) the reviewer's case, `f"https://{EXCH}/n… 1/1"` appended to the text, refused at transcribe; (b) scheme-less
`f"{EXCH}/n.pdf"` refused; (c) percent-decoded or differently cased path, e.g. `f"HTTPS://{EXCH.upper()}/N%20x"`, refused;
(d) a body mentioning the bare host (as in the existing registry test) still accepted.

**F2 MEDIUM, interactive gate (`ca_transcript._interactive`, `verify_transcript`, `revoke_verification`).**
- Real-console check when `_isatty` is not injected: `sys.stdin` must exist and `sys.stdin.isatty()` be True, and on
  `sys.platform == "win32"` also `ctypes.windll.kernel32.GetConsoleMode(msvcrt.get_osfhandle(sys.stdin.fileno()),
  ctypes.byref(ctypes.c_ulong()))` must return non-zero. Any exception in the check means not interactive. Put this in one
  small helper (for example `_console_stdin() -> bool`).
- Revoke also needs a typed phrase: `I REVOKE <first 12 chars of the verification_id being revoked>`; add `_input` to
  `revoke_verification` like `verify_transcript`. Print the verification id and its transcript id before asking.
- In both, `EOFError` (and `KeyboardInterrupt`) while reading the phrase becomes `CaNoticeRefused(... nothing recorded)`.
- The gate and the phrase both run before anything is appended (already true for verify; keep it for revoke).
- Update existing in-process tests that call `revoke_verification(..., _isatty=lambda: True)` to pass the phrase via
  `_input` (add a `revoke()` helper beside `verify()`).
- Regression tests via `subprocess.run([sys.executable, "-m", "egxlab.cli", "staging", "ca-notice", ...])` on a tmp root:
  for both `verify-transcript` and `revoke-verification`, with `stdin=subprocess.DEVNULL` and with a pipe that supplies the
  exact correct phrase (`input="I VERIFY <12>\n"` / `"I REVOKE <12>\n"`): non-zero exit, the refusal message in output,
  no `Traceback`, and `verifications.jsonl` unchanged (no new VERIFY / REVOKE). Also a unit test that the helper returns
  False for a non-console stdin (e.g. monkeypatch `sys.stdin` with an object whose `isatty()` is True but `fileno()` is a
  NUL / regular file handle on Windows; skip the Windows-specific part on other platforms).
- Check that `main()` turns `CaNoticeRefused` into a clean non-zero exit (it should already).

**F3 LOW, write-time registry basis (`ca_notice.record_notice`).** When the tier would be ISSUER_REGISTERED, refuse unless
the registry entry is current under `ca_transcript.transcript_state(root)["registry"]` (that set already contains latest
REGISTER entries whose transcripts and verifications are current; entries without transcripts are always in it). Message
starts `REGISTRY_SUPERSEDED:` and says to re-register on a currently verified basis. Lazy import as elsewhere. Do not
change the EXCHANGE_OR_DEPOSITORY or REPUBLISHER paths. Test: the reviewer's P6 scenario is refused and writes nothing;
re-verifying (new VERIFY) and re-registering then allows the record.

**F4 LOW, exact retry before supersedes checks (`transcribe`).** Build `rec` and do the exact-retry lookup before the
`supersedes` validation, so an exact retry of a superseding transcribe returns `(existing, False)`. The supersedes checks
must still refuse a genuinely new transcript that supersedes an already-superseded one. Test both.

**F5 LOW, document.** In the `ca_transcript` module docstring and the `verify_transcript` docstring: the `_isatty` and
`_input` hooks (and `_append`) let in-process Python write a VERIFY/REVOKE; the barrier against agents is the worker rule,
not the code. Do not claim there is no non-interactive path. (The lead updates the DR / handoff text.)

**F6 INFO, BOM.** In `_text_ok`, before the presentation-forms check, refuse a leading U+FEFF with its own message
("the transcript text starts with a UTF-8 byte-order mark: save it without BOM"). Test it.

## Mutation-gap tests (each must fail against the named mutant)
- **M05:** a VERIFY whose `text_sha256` / `render_sha256` / `source_sha256` differ from the transcript is not live.
  Construct it by appending a correctly-id'd VERIFY line (via `_id`/`_append`) with one sha changed, for a transcript
  with no other verification; `load_transcript_for_use` must refuse `TRANSCRIPT_UNVERIFIED`. One case per sha field.
- **M15:** `transcript_state(...)["registry"]` must use the LATEST entry per (isin, host): register a CAPTURE_BYTES entry
  (no transcripts), then append a REVOKE for the same (isin, host): the first entry is no longer in the set and
  `evaluate` flags a record that froze it `REGISTRY_SUPERSEDED`. Also: a second REGISTER replaces the first. Make sure the
  record under test froze the CAPTURE_BYTES entry (so the flag comes only from "latest", not from a revoked verification).
- **M18:** `transcribe(..., supersedes=<transcript of page 1>)` for page 2 of a two-page PDF is refused ("same capture and
  page"); also a supersedes of a transcript of another capture is refused.

## Acceptance
Focused run (all must pass):
`C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest -q -o addopts="" -p no:cacheprovider tests/unit/test_ca_transcript.py tests/unit/test_ca_notice.py tests/unit/test_owner_capture.py tests/unit/test_event_source_selection.py tests/unit/test_collection_adapter.py tests/unit/test_staged_panel_pinning.py`
`test_ca_notice.py` must pass unchanged (62). Do not run the full suite. Never run verify-transcript / revoke-verification
yourself outside these automated tests on tmp roots (the subprocess tests deliberately exercise the refusal).

Return: files changed, exact test counts, deviations, and write a worker note to `dr013a_t1_fix_worker.md` in this folder.
