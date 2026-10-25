# DR-013A stage T2 (ratio forms): bounded implementation, isolated, NOT integrated

- **Baseline:** AQR-EGX `c01f06b87b146c646a89ebab99e5ba8db70c7a0a`, extracted with `git archive`.
- **Working copy:** `C:\Users\mofah\Documents\ChatGPT\AQR\work\dr013a_t2_20261025\src_copy`; pristine baseline in `...\base`.
- **Not touched:** the active checkout. Nothing was committed, pushed or merged, and no worktree was added.
- **Patch:** `t2.diff`. Apply with `git apply -p2 t2.diff` at the repository root. That was checked against a fresh baseline copy:
  the result is byte-identical to the working copy. The changed files are also in `files/`.

## What changed
- **`config/ratio_templates.json` (new):**
  - closed templates, frozen by sha256 in every T2 record;
  - EN `bonus-words/1`: "<b> bonus share(s) for every <n> (existing )share(s)", 8 variants;
  - EN `bonus-decimal-per-share/1`: "<d> share(s) per share / for each share", 4 variants;
  - AR "<d> سهم لكل سهم";
  - a list of units and currencies that must not precede a decimal.
- **`config/number_words.json` (new):** English one to twenty, plus guard words for compounds.
- **`src/egxlab/ops/ca_notice.py`:**
  - `load_ratio_config`, which refuses on a BOM, a wrong schema, a template that is not NFC or not lower-case, or a wrong slot
    set;
  - the two T2 conventions under BONUS;
  - `_ratio_matches`, which matches in the text basis around every occurrence of the quote. A template that matches but fails
    a check refuses the whole quote. Quote-shape rules apply: no digits in a words quote, exactly one number in a decimal quote;
  - `record_notice` arguments `primary_language`, `all_captured_versions_included`, `parallel_versions` and
    `cross_version_discrepancies`. Each parallel has its own capture, text basis, linkage quote, terms and dates, and may list
    `dates_not_comparable`;
  - `version_comparison`, giving TERMS_CONFLICT (recorded, never refused) and DATE_NOT_COMPARABLE;
  - verbatim discrepancy quotes per version;
  - union transcript and verification ids;
  - the report's `ratio_config_sha256`;
  - CLI `--entitlement-decimal`, `--primary-language`, `--all-captured-versions-included` and `--versions-file`;
  - every quote checker now has a `.where`.
- **`src/egxlab/staging/notice_events.py`:**
  - NOT_TESTED `TERMS_CONFLICT`;
  - **`FRACTIONAL_HANDLING_NOT_RECORDED` for any record with a T2 convention in any version.** This is the lead's
    adjudication: T3 is absent, and DR-013 D7 forbids testing while a fractional clause is unhandled;
  - lineage and base disclosure fields.
- **v1 and T1 unchanged:**
  - a v1 record has the same 36 keys and the same id behaviour, the config is not loaded on the v1 path, and evaluation
    gives the same result, with additive None-valued disclosure keys;
  - `test_ca_notice.py` and `test_ca_transcript.py` are byte-identical to the baseline and pass.
- **Not in T2:**
  - `fractional_handling`, the keyword scan and the NOMINAL label (all T3);
  - Arabic number words;
  - docs (the DR status label, READINESS, the handoff). These are integration items.

## Worker assignments (actual)
| Role | Agent | Model | Work |
|---|---|---|---|
| Lead / adjudication | this session | Opus 5.5, medium effort | state verification, spec, config files, D7 guard ruling, all review-fix code, r2 tests, mutants, docs |
| Implementer | `general-purpose` | **haiku** | initial T2 code and 38 tests (`worker_notes/dr013a_t2_worker.md`); the lead stopped its stray background task after it reported |
| Test worker | `general-purpose` | **haiku** | r1 test updates and additions, 75 tests (`worker_notes/dr013a_t2_fix_worker.md`) |
| Independent reviewer | `general-purpose` | **opus** | rounds 1 and 2, read only (`review/r1`, `review/r2`) |

The project agents (`egx-implementer`, `egx-reviewer`) were not used by name. Every brief carried their rules: isolation,
no verify/revoke, no real PDFs. No model, effort or billing setting was changed.
