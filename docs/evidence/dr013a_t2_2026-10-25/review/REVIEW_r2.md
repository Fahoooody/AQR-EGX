# DR-013A T2: independent review r2 (egx-reviewer, read-only)

Scope: `src_copy` after the lead's r1 fixes (`ca_notice.py`, `ratio_templates.json`) and the worker's test update.
`test_ca_notice.py` and `test_ca_transcript.py` are byte-identical to base (`diff -rq`). Imports were confirmed from
`src_copy\src`. A Git-Bash `/c/...` PYTHONPATH silently imports the editable `Desktop\AQR-EGX` install instead, so `py.sh`
uses Windows paths. Nothing was written there.

Files here:
- `probe_t2.py/.out`: the r1 decoys, rerun.
- `probe_t2b.py/.out`: adapted for `linkage_quote`.
- `probe_v1keys.py/.out`
- `probe_r2.py/.out`: new hunts.
- `probe_digit.py/.out`
- `mutants_r2.py/.out`: 23 mutants plus a control, in `mut\`.
- `focused_run.out`

Focused run (acceptance list minus `test_collection_adapter.py`): **269 passed**. `test_ca_ratio_forms.py` alone: 75 passed.

## Verdict: commit-ready after one small fix (MEDIUM A)

- All HIGH and MEDIUM findings from r1 are fixed, and the r1 LOW findings L1–L3 are fixed.
- I concede L4: the r1 code already had `if p.exists() else None`.
- The FRACTIONAL_HANDLING_NOT_RECORDED gate still withholds every T2 record. That includes a v1 primary with a T2 parallel,
  which is now tested and killed by the mutant `fractional_guard_primary_only`.
- MEDIUM A is the same class as r1 M1, but only partly closed. The remaining items are LOW or INFO and can be follow-ups.

## r1 findings: status

| r1 | Status | Evidence |
|---|---|---|
| H1 | FIXED | All 12 compound and connector decoys refused (`probe_t2.out`), plus `20 one` and `20 - one` (`probe_digit.out`). |
| H2 | FIXED | Trimmed quotes are checked against the text basis around them. The mutant `text_basis_is_quote` is killed. `finditer(text, pos)` lookbehind does see before `pos` (probe A). |
| M1 | PARTLY | `egp:`, `(egp)`, `pounds` and `£` are refused. Other punctuation is not (see MEDIUM A). |
| M2 | FIXED as specified | An other-ISIN capture on the same host is refused ("does not satisfy"). A missing linkage_quote is refused. The linkage is to the security, not the action (see LOW 6). |
| M3 | MOSTLY | The parallel-guard, dates, dnc, BOM-message and decimal-ambiguity gaps now have tests. New survivors are listed below. |
| L1 | FIXED | Full-width and Devanagari digits are refused (term regex and slot regex). |
| L2 | FIXED for T2 forms | Words plus decimal is refused as ambiguous. Not fixed for v1 forms (see LOW 2). |
| L3 | FIXED | A missing `--versions-file` exits 2 with REFUSED. Malformed contents still give a traceback (see LOW 5). |
| L4 | WITHDRAWN | False claim. |

The 5 cases the lead kept as RECORDED are legitimate; I confirm all five:
- the `shares thousand` suffix, which is not a number phrase (`for every ten thousand shares` is refused);
- `بقيمة 0.1 سهم لكل سهم`;
- Persian `۰٫۱` through the documented `norm_text` map;
- plain `0.1 share per share`;
- `0.50` given `0.50`, which is 3/2.

`vq.where` question: a quote cannot be validated in one transcript and context-checked in another. `vq` and `where` walk the
same `sources` list in the same order with the same `n in text` test. `qb['terms']` names that same source. The residual is
LOW 4.

v1/T1 behaviour is unchanged:
- The record key set is identical to base (36 keys).
- The evaluation result is DROP_SEEN, with the same additive None keys as r1.
- Both v1 test files are unchanged and pass.

## MEDIUM

**A. The decimal currency/unit check sees one whitespace token stripped of a fixed punctuation set, so other punctuation or a
two-token form gets through.** All of these are RECORDED as 1/10 (`probe_r2.out` B):
- `egp/0.1 share per share`
- `egp - 0.1 …`
- `egp – 0.1 …` (the en dash is its own token)
- `egp. 0.1 …`
- `egp = 0.1 …`
- `dollars 0.1 …`
- `egp 1 0.1 …`
- `1 0.1 …` (a digit token directly before)
- `ج.م. 0.1 سهم لكل سهم`
- `جنيهًا 0.1 …` (with tanween)
- `جنيه/0.1 …`

The gate still withholds these, but the DR promises "decimals next to a currency, percent or unit are refused".

Fix (small):
- Take the nearest preceding token after skipping any run of characters that are not letters, digits, Sc or `%`. This is the
  same idea as the words rule.
- Strip all non-letters and non-digits before comparing it with the list. Arabic diacritics can be stripped with
  `unicodedata` category Mn.
- Refuse when that token is a number (digits only).
- Consider adding `dollar(s)`, `euro(s)` and `egp.` to the list.
- Add each case as a decoy.

## LOW

1. **Digit then word-number with a non-dash separator.** The digit check allows only whitespace and U+2010–2015 dashes.
   `21, one bonus shares for every ten shares`, `20/one …` and `20−one …` (U+2212 minus sign) are RECORDED as 1/10
   (probe C). Use `[0-9][^a-z0-9]*$`, as the word rule does. (`2 (two) bonus shares` is already refused by the template, so
   nothing legitimate is lost.)
2. **v1-form contradictions inside a T2 quote are not scanned.** The cross-convention scan covers T2 conventions only.
   RECORDED as 1/10 (probe D):
   - `one bonus share for every ten shares (1 bonus share for every 5 shares)`
   - `one bonus share for every ten shares, a 20% bonus`
   - `0.1 share per share (20%)`

   Suggest: a words quote must contain no ASCII digit or `%`, and a decimal quote exactly one number.
3. **A template match that straddles the quote end is skipped silently, not flagged.** On the page `one bonus share for every
   ten shares or 0.2 share per share`, the quote `… or 0.2 share per` is RECORDED as 1/10 (probe E). The quote contains half
   of a contradicting ratio. Treat `m.end() > o+len(q)` as a decoy. Legitimate quotes still match, because the lookahead
   already rejects `share` followed by `s`. Note that an owner who simply ends the quote before the contradiction is
   quote-local by design (INFO).
4. **Occurrences in other listed transcripts are not checked, and the outcome depends on listing order.** Probe G uses a
   synthetic 2-page image PDF:
   - page 1 says `one bonus shares for every ten shares`;
   - page 2 says `twenty-one bonus shares for every ten shares`;
   - with transcripts `[p1, p2]` the record is RECORDED as 1/10 (basis page 1);
   - with `[p2, p1]` it is refused.

   On a single text basis, a second compound occurrence is refused (probe F, strict mode), so the two paths are
   inconsistent. Suggest running `_ratio_matches` over every source that contains `q`, in strict mode per source.
5. **Malformed versions-file values crash and print a traceback instead of REFUSED.** Nothing is written, so this fails
   closed. The values are:
   - `parallel_versions: 5`
   - `terms: [1]`
   - `dates: "x"`
   - `dates.ex_date_stated: "x"`
   - `transcripts: 5`
   - `dates_not_comparable: [1]`

   They raise TypeError or AttributeError, and `cli.main` lets them through uncaught (probe H). Add type checks in
   `_read_versions_file` and `_parallel`.
6. **The M2 linkage ties a parallel to the security, not to this action.** An older AR notice of the same ISIN with the
   same ratio and no dates is accepted, with `terms_status AGREE` and dates NOT_STATED_IN_PARALLEL (probe I). It is fail-safe
   when the ratio or dates differ (TERMS_CONFLICT). Consider requiring `notice_published_stated` or another dated anchor on
   each parallel.

## INFO

- **Test gaps (mutants, `mutants_r2.out`).** The control passes, and 18 of 23 mutants are killed. Survivors:
  - `first_occurrence_only` and `not_strict`: no test has the quote occurring twice in one text basis. The code is correct
    (probe F).
  - `no_digit_before`: no test covers `20 one …`. The code is correct (`probe_digit.out`).
  - `no_parallel_issuer_linkage`: the ISSUER_AND_CLASS_IN_NOTICE parallel branch is untested.
  - `unicode_term_digits`: redundant behind the ASCII slot and the literal-equality check.
- **False refusals (fail-closed, by design):**
  - `resolution one: one bonus share …`
  - `the accounts and one bonus share …`
  - a guard word that ends the previous sentence (`article twenty. One bonus share …`), because the preceding-word check
    crosses sentence punctuation.
- **ISIN linkage is a plain substring** (`x<ISIN>9` is accepted). This is the same semantics as the v1 primary check.
- **ISSUER_AND_CLASS_IN_NOTICE on an AR parallel** needs the registered (likely English) issuer name verbatim in the Arabic
  text. This fails closed, but may make that basis unusable for AR parallels.
- **A changed r1 probe result.** r1 G8 (an AR-text parallel declared `en`) is now refused, because no en decimal template
  matches the Arabic text. That is a fail-closed improvement.
- **A leftover folder.** The worker's scratch copy `...\scratchpad\mut` is still there. It is inert.
