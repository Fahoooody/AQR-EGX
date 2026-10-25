# DR-013A T2 (ratio forms): independent review r1 (egx-reviewer, read-only)

Scope: `src_copy` vs `base` (c01f06b). Changed: `ca_notice.py`, `notice_events.py`, new `tests/unit/test_ca_ratio_forms.py`
(+ lead-owned config files). `test_ca_notice.py` / `test_ca_transcript.py` unchanged (diff -rq confirmed).
Import check: `egxlab.__file__` resolved inside `src_copy\src` (and `base\src` for the baseline probe).

Probe files (all synthetic tmp roots): `probe_t2.py/.out` (decoys), `probe_t2b.py/.out` (guard / parallel / correction),
`probe_v1keys.py/.out` (baseline vs copy key sets), `mutants.py/.out` (22 mutants + control against the new test file),
`focused_run.out`.

Focused run (acceptance list minus `test_collection_adapter.py`, which the worker ran and which has the known baseline failure):
**232 passed**.

## Verdict: NOT commit-ready (two HIGH fail-closed gaps in the words/decimal matchers; small fixes)

The FRACTIONAL_HANDLING_NOT_RECORDED gate is airtight today, so nothing below makes a T2 record TESTED. But records are
append-only, and a wrong b/n written now would become testable as soon as T3 lands. The DR's refusal guarantees (compounds,
fractions in words, currency next to the decimal) do not hold.

## HIGH

**H1. The compound guard is bypassed by any separator other than one ASCII hyphen; this confirms the lead's observation.**
The guard regex `([a-z]+)-?\s*$` only sees a guard word directly before the match, or one followed by `-`. Everything below
is RECORDED with b=1, n=10, share 11/10 (`probe_t2.out`):
- `twenty - one bonus shares for every ten shares` (spaced hyphen)
- `twenty–one` / `twenty—one` / `twenty‐one` (en dash, em dash, U+2010)
- `twenty, one`, `twenty/one`
- `twenty and one`, `one hundred and one bonus shares for every ten shares`
- `zero point one bonus shares for every one shares`: recorded as **1 for 1 (share 2/1)**. The DR refuses "fractions in
  words".

Fix: skip any run of non-letters (and the connectors `and`, `point`, `zero`) before the match, then test the guard word.
Simpler and fail-closed: refuse when any guard word, or `point`, `and` or `zero`, appears among the last 2 tokens before the
match after stripping punctuation and dashes. Add each case above as a decoy.

**H2. The decoy checks look only inside the owner-chosen quote, so trimming the quote defeats them.**
`vq` only requires the normalised quote to be a plain substring of the text basis. The guard and the forbidden-preceding check
inspect `q[:m.start()]`, which is empty when the quote starts at the slot. Reproductions (page text → quote), all RECORDED:
- `twenty-one bonus shares for every ten shares` → `one bonus shares for every ten shares`: b/n 1/10
- `twenty one bonus shares ...` → same: 1/10
- `EGP 0.1 share per share` → `0.1 share per share`: 0.1 (the currency decoy passes)
- `10.1 share per share` → `0.1 share per share`: 0.1 (the quote starts inside a number)
- `-0.1 share per share` → `0.1 share per share`: 0.1

Fix (either):
- (a) require every T2 terms quote occurrence in the text basis to start and end on a token boundary, and run the
  guard and forbidden checks against the text basis preceding each occurrence, not against the quote;
- (b) refuse when the quote's first match starts at offset 0 and the text basis character or token before the occurrence
  is a digit, `.`, `,`, `-`, a guard word or a forbidden token.

The same applies per parallel version.

## MEDIUM

**M1. Forbidden-preceding compares only a whole whitespace-delimited token.** `egp: 0.1 share per share` and
`(egp) 0.1 share per share` are RECORDED. `pounds 0.1 ...` is also RECORDED, but that is a gap in the lead's list.
Fix: strip trailing punctuation `:()[]` from the preceding token before comparing. Consider "pound(s)" and "جنيهات"
for the list.

**M2. A parallel version has no linkage to the notice.** Only host equality is checked. A capture of another company's
notice (a different ISIN) on the same exchange host is accepted as the AR parallel, and the record says `terms_status AGREE`
(`probe_t2b.out` G3). The AGREE and all-versions statements then rest on an unrelated document. This is a spec gap.
Suggest requiring a `linkage_quote` per parallel, with the ISIN or registered issuer verbatim in that version's text basis.

**M3. Test gaps (mutation results, `mutants.out`).** The control passes, and 16 of 22 mutants are killed. Survivors:
- `fractional_guard_primary_only`: dropping the parallel half of the FRACTIONAL guard survives. The code is correct
  (probe: v1 primary + AR decimal parallel → NOT_TESTED FRACTIONAL_HANDLING_NOT_RECORDED), but no test covers a
  v1-convention primary with a T2 parallel. This is the most important missing test.
- `no_parallel_dates_validation`: replacing the parallel `_dates` validation with blind copying survives. No test covers
  a parallel date not in its quote, not ISO, or not real.
- `no_decimal_ambiguity`: there is no test for two distinct decimals in one quote (probe: the code refuses correctly).
- `no_dnc_in_dates_check`: there is no test for the same kind in both dates and dates_not_comparable (probe: the code
  refuses correctly).
- `no_lookbehind` and `no_hyphen_endswith`: each survives alone. They are redundant for the `twenty-one` decoy, and
  `before.endswith("-")` is effectively dead code given the regex lookbehind. The lookbehind does matter for decimals
  (`1.0.1 share per share`, `-0.1 ...`), so add a decimal decoy with a `.` or `-` directly before the number.
- `no_bom_versions_file`: survives because `json.loads` already fails on a BOM-prefixed string. The result is still
  REFUSED; the test cannot see which check fired. Assert on the message.

## LOW

- **L1.** `\d` in `_SLOT_RE` and in the `entitlement_decimal` fullmatch accepts any Unicode digit. Full-width `０.１` and
  Devanagari `०.१` are RECORDED (Decimal parses them), and `decimal_literal` is stored non-ASCII. The DR says digits are
  normalised only through the `norm_text` map. Use `[0-9]`.
- **L2.** A words quote that also states a contradicting decimal (`one bonus share for every ten shares, i.e. 0.2 share
  per share`) is RECORDED as 1/10. Ambiguity is only checked within one convention's templates. Consider running both T2
  template families over the quote and refusing on disagreement.
- **L3.** A `--versions-file` path that does not exist raises an uncaught `FileNotFoundError` (a traceback, not
  `REFUSED`, exit 2), because `main` catches only `CaNoticeRefused` and `ValueError`.
- **L4.** `report()` always hashes both config files. A v1-only report now fails if either file is missing.

## INFO (confirmed correct / notes)

- **v1/T1 preservation:**
  - The v1 record key set is identical to the baseline: 36 keys, `probe_v1keys.out`.
  - `record_id`/idempotency are unaffected, and the config is not loaded on the v1 path.
  - The v1 evaluation result is unchanged (DROP_SEEN). It gains None-valued `terms_status`, `version_comparison`,
    `cross_version_discrepancies`, `ratio` and `parallel_versions`, and lineage gains `parallel_evidence_sha256` and
    `config_sha256`, as the spec requires.
  - The CLI v1 path is unchanged.
- **FRACTIONAL guard:**
  - It covers the primary and every parallel convention.
  - The ordering matches the spec.
  - No other path reaches `live` or the session test.
  - A v1-convention CORRECTION of a T2 record correctly leaves the gate (it is evaluated as a v1 record).
- **TERMS_CONFLICT:**
  - It covers both a terms mismatch and a parseable date mismatch.
  - DATE_NOT_COMPARABLE is not counted as a conflict.
  - The conflict is recorded, not refused.
  - Overlap blocking still uses the primary's dates (the test covers this).
- **Hash freezing:** `config_sha256` is part of the record_id. An edited template file gives a different frozen hash.
  `report.frozen` and `report.current` work.
- **Wording to reconcile:** the DR names the stored field `ratio_words`; the spec and code use `ratio.matched_text`.
- **Asymmetry:** only a parallel can declare `dates_not_comparable`. A primary-side unparseable date shows as
  NOT_STATED_IN_PRIMARY.
- **Discrepancies:** `primary` and the primary's language label both resolve to the primary. Two quotes from the same
  version under the two labels are correctly refused, because distinctness is by sha.
