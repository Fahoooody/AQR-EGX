# DR-013A T1: checks actually run (lead, 2026-10-18)

The interpreter is `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe` (Python 3.12.14). `egxlab.__file__` resolves
to `C:\Users\mofah\Desktop\AQR-EGX\src\egxlab\__init__.py`. All runs were from the repo root.

## Reproduction (pre-fix tree)
- Round-1 probes `round1/test_probes.py` (P1-P6): **6 passed**, which confirmed F1-F4 and F6.
- On the fixed tree the same probes give **6 failed**, as expected: they assert the old behaviour.

## Mutants
- **Lead's extended harness** (`mutants_extended.py`, 31 mutants, run on test_ca_transcript and test_ca_notice with `-x`): 29
  killed. M20 survived (equivalent). M14 survived (whole-URL check removed; equivalent for hosts `check_host` accepts).
  This run predates fix round 2.
- **Reviewer harnesses** (`fixes/mutants2_out.txt`, `mutants3_out.txt`, `mutants3_round3_out.txt`): see `fixes/REVIEW.md`.
- **Round-3 S1** (the squeezed `"://"+h` check removed): it survived the reviewer's run, so the lead added the case
  `"see https:// www.acme-ir.example 1/1"` to `test_l1`. The reviewer's suggested `https:// www.cibeg.com/x` would not kill
  S1, because the plain `host/` check already refuses it. Lead check: S1 applied to a tmp copy of src/, with egxlab
  imported from that copy, makes `test_l1` fail. The unmutated code passes it.

## Reviewer probes on the final code
These are copies of `fixes/test_probes2.py` and `test_probes3.py`: **5 failed, 18 passed** in the lead's run after the
R2-1 fix. All 5 failures are expected, because each probe asserted a defect:
- Q1, the wrapped footer;
- Q8, the write-time basis;
- three R2-1 false refusals, which are now accepted.

## Focused suites
Command: `python -m pytest -q -o addopts="" -p no:cacheprovider tests/unit/test_ca_transcript.py tests/unit/test_ca_notice.py
tests/unit/test_owner_capture.py tests/unit/test_event_source_selection.py tests/unit/test_collection_adapter.py
tests/unit/test_staged_panel_pinning.py`
- **246 passed** after the R2-1 fix (the worker reported 242 after round 1 and 245 after round 2).
- `test_ca_notice.py` has no diff and gives 62 passed. `test_ca_transcript.py` has 40 tests.

## Full suite (one run on the final code)
Command: `python -m pytest -q -o addopts="" -rs -p no:cacheprovider`
- **2086 passed, 4 skipped, 1 warning, in 1466.77 s (24:26).**
- That is 2046 earlier plus 40 T1 tests; the pre-fix run was 2067 with 21.
- Skips: 3 for the POSIX liveness API (`test_writer_lock_ownership.py:379`) and 1 for symlink privilege
  (`test_throwaway_home.py:72`). All 4 pre-date T1.
- The warning is a Starlette httpx deprecation, also pre-existing.
- The sha256 of `ca_transcript.py`, `ca_notice.py`, `notice_events.py` and `test_ca_transcript.py` was taken before the
  run and verified unchanged after it.
- An earlier full run on the same source passed `-q` on top of the configured `addopts -q`. It exited 0 with no failures,
  but its summary line was suppressed. Only the test-file S1 case changed between that run and this one.

## Not run or not verified
- The `GetConsoleWindow` hardening (L2) is not implemented and was not tested in the owner's Windows Terminal.
- No real notice, verification or registry entry was created. No data/ access. `verify-transcript` and
  `revoke-verification` ran only in automated refusal tests on synthetic tmp roots.
- The frontend (`web/`) was not run; it is unchanged by T1.
