# Executed test results

Python `C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe` (3.12). PYTHONPATH was set with Windows paths to the
isolated copy. `egxlab.__file__` resolved inside the copy, and each log prints it on line 1.

The Git-Bash `/c/...` PYTHONPATH form can silently import the editable install in `Desktop\AQR-EGX`. Review r2 found this. The
final runs use Windows paths to avoid it.

| Run | Code | Result | Log |
|---|---|---|---|
| Focused acceptance list (6 files), baseline | unchanged `c01f06b` | 245 passed, **1 failed** | `baseline_focused_c01f06b.log` |
| Acceptance list + `test_ca_ratio_forms.py`, after r2 code fixes, before the last two tests | T2 copy | 345 passed, 1 failed | `acceptance_run_pre_r2tests.log` |
| **Final** acceptance list (7 files) | T2 copy, final | **347 passed, 1 failed** | `acceptance_run_final.log` |
| `test_ca_ratio_forms.py` alone | final | 102 passed | lead mutant control |

**The single failure is the same in every run, the baseline included.** It is
`test_collection_adapter.py::test_real_collector_state_imports_idempotently_and_reconciles`:
- The test reads the owner's live collector state, read only, and is skipped on machines without it.
- It fails with 258 row mismatches on capture `20261023T173017779980Z_314`, which is newer than the last full-suite run of
  18 Oct.
- It is unrelated to the notice code and was not investigated further (out of scope; listed as a follow-up).

**Unchanged and passing:** `test_ca_notice.py` and `test_ca_transcript.py` are byte-identical to the baseline (`cmp`).

**The full suite was not run.** The DR's own practice is one full suite at integration, before the commit.
