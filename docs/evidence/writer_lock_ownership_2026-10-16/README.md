# Writer-lock ownership and crash recovery (2026-10-16)

Start: `87086c6` on `claude/egx-quant-lab-build-xrej1s`, Windows 11, Python 3.12 (`egx-py312`), imports resolved to
this checkout's `src/egxlab`. Synthetic homes only (pytest `tmp_path` and the session scratch folder); no real home,
collector, scheduler or provider was touched.

## Reproduced failure (old protocol: O_EXCL PID file, dead-PID unlink, unconditional unlink on close)

- `review_probe_before_fix.json`: the independent review's probe (`verify_review.py`, adapted copy
  `review_probe_adapted.py`: same worker and dead-PID barrier; writes only to scratch; imports this checkout). Both
  processes opened the store; their ownership intervals intersected by **0.674 s**. `Store.close()` deleted a
  replacement owner's lock (`replacement_lock_survived_close: false`).
- `new_tests_before_fix_junit.xml`: the new `tests/invariants/test_writer_lock_ownership.py` run against the unchanged
  `store.py`: 31 tests, **19 failed**, 9 passed, 3 skipped (POSIX-only). Concurrent recovery overlapped by 0.2785 s
  (legacy dead PID) and 0.2645 s (holder killed); empty or malformed lock text blocked every writer forever; close
  deleted the lock file; a failed migrate or connect leaked the lock; `_pid_alive` called access-denied and unknown
  `OpenProcess` failures dead.

## Windows semantics the new protocol relies on (`windows_oslock_probe.json`)

`msvcrt.locking` one byte at offset 2^20 (past EOF) works; a second handle in the same process is refused; another handle
reads the holder text at offset 0; truncate/write while locked works; the open file cannot be unlinked; after
`Popen.kill()` + `wait()` the lock was re-acquired after 0.3-0.4 ms.

## After the change

- `review_probe_after_fix.json`: the same probe now yields one OPENED and one `WriterLocked`; intersection 0.0. Its
  dead-PID barrier is reached only by the lock holder, so it breaks after its timeout (recorded
  `BrokenBarrierError`); the probe's premise (two processes in the PID check at once) cannot occur any more. The same
  safety property (no intersecting ownership) is demonstrated with 4 contenders and retries by the new test file.
  Under the new protocol the lock file persists by design, so `replacement_lock_survived_close: true` is expected; the
  ownership property is tested by `test_closing_again_does_not_release_a_later_owner`.
- `focused_after_fix_junit.xml` (lead run): new file + `test_store_marketdata.py` + `test_selfcheck_verdicts.py`:
  53 tests, 0 failures, 0 errors, 3 skipped (POSIX liveness API).
- `cli_kill_and_recover.json`: `selfcheck.check_kill_and_recover` on a synthetic demo home with the real CLI: the killed
  `daily` run held the writer lock at the kill; recovery COMPLETE under the same run id, 1 run, 1 report; lock free
  afterwards; the lock file remains (by design).
- `final_check_junit.xml`: the final check on the finished diff (see `docs/IMPLEMENTATION_LOG.md`).
