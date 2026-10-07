# Repairs after the independent review of `a7d3bab` (7 October 2026)

Review: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\claude_gui_review_a7d3bab_20261007` (left unchanged). Its
`reproduce.py` was run from a scratch copy, so its own folder was not written.

* `before_a7d3bab.json`: the reviewer's reproduction at `a7d3bab` (synthetic homes, in-process API, no network): a changed
  settlement date/note reported as an identical retry (F1), a correction retry refused (F2), an oversell and a
  book-breaking correction accepted (F3), and a different home with the same folder name reused by the launcher (F4).
* `after_repairs.json`: the same scenarios after the repairs: the changed retry is refused and the stored values are
  unchanged; the identical correction retry returns the earlier success; the oversell and the book-breaking correction are
  refused with nothing written (the book still rebuilds); the launcher refuses the different home and leaves the running
  one alone.

The reviewer's original script now stops at its first assertion (it asserted the old defect). Regression tests:
`tests/unit/test_owner_entries.py` (11), the new cases in `tests/unit/test_api_app.py`, and the form lifecycle test
`web/src/entryForms.test.tsx` (4).
