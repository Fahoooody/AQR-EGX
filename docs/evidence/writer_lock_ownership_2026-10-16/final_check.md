# Final check on the finished diff (2026-10-16)

`final_check_junit.xml`: pytest on `tests/invariants` plus the caller unit files listed in `docs/IMPLEMENTATION_LOG.md`
(store, selfcheck verdicts, collector bridge and adapter, API, CLI, UI helpers, rules evidence, shortcut installer):
928 tests, 0 failures, 0 errors, 3 skipped (the POSIX liveness cases), 723 s, Windows 11, Python 3.12. The full backend
suite and the frontend were not run.
