# T2 independent review: disposition (Opus lead)

The reviewer was Opus (`general-purpose`, model opus), read only, two rounds. Its reports are `r1/REVIEW.md` and
`r2/REVIEW.md`, with their probes and mutants alongside.

## Round 1 (verdict: not commit-ready)
| Finding | Disposition |
|---|---|
| H1: compound guard bypassed by separators or connectors | **Fixed.** The nearest preceding word is found after skipping any non-alphanumeric run. The guard set gains `and point zero dot minus`. A failed check now **refuses** the quote instead of skipping the match, so a second ratio cannot hide behind a guard. |
| H2: decoy checks look only inside a trimmed quote | **Fixed.** The template matching moved to `_ratio_matches`. It runs on the text basis around every occurrence of the quote, so boundaries, compounds and units are judged in context. |
| M1: unit check limited to one whitespace token | **Fixed** in round 1, then completed by r2-A. |
| M2: a parallel is tied to the record only by host | **Fixed, fail-closed.** Each parallel needs its own `linkage_quote` satisfying the record's linkage basis. The consequence for CIB is carried to the owner in `NEXT_ACTION.md`. |
| M3: test gaps (survivor mutants) | **Fixed** by the round-1 test worker's tests and the lead's tests; see the mutants below. |
| L1: Unicode digits | **Fixed:** decimal slots and terms take ASCII `[0-9]` only, after the existing `norm_text` digit map. |
| L2: a contradicting ratio in another T2 form | **Fixed:** every T2 convention of the version's language is scanned. |
| L3: missing `--versions-file` traceback | **Fixed:** OSError is caught, giving REFUSED and exit 2. |
| L4: report with a missing config fails | **Not a defect:** the reviewer withdrew it in r2, and a test pins the behaviour. |

## Round 2 (verdict: commit-ready once MEDIUM A is fixed)
| Finding | Disposition |
|---|---|
| A (MEDIUM): units across `/ - – . =`, Arabic diacritics, missing "dollars", a number before the decimal | **Fixed.** `_unit_token` skips separators. `_bare` drops punctuation and combining marks. The token is refused if it is a listed unit, contains a digit or `%`, or holds a currency symbol. The list gains dollar(s) and euro(s). All 11 reproductions are tests. |
| LOW 1: a digit before a word number (`20/one`, `20−one`) | **Fixed** (slash and U+2212 added). `21, one`, with a comma, remains accepted. Accepted residual risk: a comma separates clauses in ordinary prose, and refusing it would refuse "On 3 December 2025, one bonus share …". |
| LOW 2: a contradicting v1-form ratio (digits, %) inside a T2 quote | **Fixed by a quote-shape rule.** A words quote may contain no digit or `%`. A decimal quote must state exactly one number and no `%`. |
| LOW 3: a template that straddles the quote's end | **Fixed:** treated as a decoy and refused. |
| LOW 4: only the first transcript holding the quote is checked | **Fixed:** every source holding the quote is checked, in both orders (tested). |
| LOW 5: malformed versions-file values crash | **Fixed:** shape checks give REFUSED. |
| LOW 6: a parallel is linked to the security, not to this action | **Open, owner or spec question.** An older notice for the same ISIN with the same ratio and no dates would show AGREE. Disclosed in `EVIDENCE_LIMITS.md` and `NEXT_ACTION.md`; not silently decided. |
| INFO | False refusals (fail-closed) are accepted. The ISIN substring check is the same as v1's primary. A note that Arabic ISSUER_AND_CLASS may be unusable is carried to T4. |

**There was no round 3.** The r2 fixes are small and each is pinned by a test that kills its mutant (`lead/lead_mutants.py`).
If the owner wants a third independent read before integration, that is a cheap step.

## Lead mutants on the final code (`tests/unit/test_ca_ratio_forms.py`, 102 tests)
| Mutant | Result |
|---|---|
| control | 102 passed |
| unit token reduced to a plain whitespace split | 3 failed |
| straddle not a decoy | 1 failed |
| digit allowed in the unit token | 2 failed |
| words digit/% rule removed | 2 failed |
| parallel shape checks removed | 5 failed |
| first source only | 1 failed |

The round-1 test worker also reported its own mutants (`worker_notes/dr013a_t2_fix_worker.md`).
