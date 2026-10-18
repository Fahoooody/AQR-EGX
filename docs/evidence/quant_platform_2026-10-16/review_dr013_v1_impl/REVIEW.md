# Independent review: DR-013 v1 implementation (uncommitted, HEAD 4c99f22)

Reviewer: egx-reviewer (Opus 5.5), read-only. Date: 2026-10-18.

**Scope.** The review covered these files:
- `src/egxlab/ops/ca_notice.py`
- `src/egxlab/staging/notice_events.py`
- `config/ca_notice_sources.json`
- `tests/unit/test_ca_notice.py`
- the 4-line dispatch in `src/egxlab/cli.py:845-848`

**Authority.** DR-013 revision 2, sections 3, 4, 7, 8 and 11, the lead spec `dr013_v1_spec.md` and the worker note `dr013_v1_worker.md`.

**Method.**
- All probes and mutants ran against a copy of the tree in `review_dr013_v1/tree/`. Nothing in the repo, `data/`, the calendar, a home or the collector was touched.
- Probe file: `tree/tests/unit/test_probe_review.py`. Mutant runner: `mutants.py`.
- Labels: **CONFIRMED** means I ran code; **PLAUSIBLE** means I only read the code.

## Checks run
| Run | Where | Result |
|---|---|---|
| `test_ca_notice` + `test_event_source_selection` + `test_collection_adapter` + `test_staged_panel_pinning` + `test_owner_capture` | repo root, `-o addopts="" -p no:cacheprovider` | **193 passed** (320 s) |
| `test_ca_notice` | scratch copy | 49 passed |
| 12 probes | scratch copy | results below |
| 10 one-line mutants | scratch copy | **9 survived**, 1 killed |

The worker's figure of 202 includes `test_cli_explore` and `test_cli_import`. I did not run those two files.

## Findings

### F1 HIGH (CONFIRMED): overlap covers only "live" supporting BONUS/SPLIT actions, not all current records
**Where.** `src/egxlab/staging/notice_events.py:82` builds `effs` from `live` only. `live` is filled at :73-78, after the early exits at :58-72:
- AMBIGUOUS
- WITHDRAWN
- REPUBLISHER
- unsupported types (REVERSE_SPLIT, RIGHTS, OTHER)

**What DR-013 requires.** Section 3 says overlap "covers all current records of the ISIN, same date included" and that a wrong-ratio duplicate must not pass. The lead spec narrowed this to "two testable actions (BONUS or SPLIT, supporting tier, with an effective session)", and the worker followed the spec. So the gap comes from the spec, not the worker.

**Failure (probe `test_p1n_noisy_series`).** The series is synthetic with a daily sigma of about 0.9% and a real 6% move on EX.

| Records on EX | Result for the 103/100 record |
|---|---|
| 103/100 alone | DROP_SEEN (the known false positive) |
| 103/100 + 106/100, both supporting | INCONCLUSIVE for both (correct) |
| 103/100 supporting + 106/100 recorded `--republisher` | **DROP_SEEN** "only the as-traded hypothesis fits" |
| 103/100 + a 106/100 action_key with two current versions (AMBIGUOUS) | **DROP_SEEN** |
| 103/100 + a REVERSE_SPLIT 1-for-5 on the same day | **DROP_SEEN** |

So the regression DR item 9 was written to prevent still occurs whenever the duplicate is republisher-only, ambiguous or an unsupported type. A neighbouring action that cannot be tested can still move the price: a reverse split, or a real action that is only documented by a republisher.

**Impact.** In v1 this affects only the read-only report. Report outputs become evidence, though, so fix it before the first real (COMI) report and before any v2 work uses these results.

**Smallest fix.**
- Before the exclusion branches, collect an overlap session for every current, non-WITHDRAWAL version of a share-changing type (BONUS, SPLIT, REVERSE_SPLIT; optionally RIGHTS and OTHER). Include every tier and every current version of an AMBIGUOUS key. Use `ex_date_stated`, or the derived session from the cutoff.
- Test each live action against that set, excluding only its own action_key.
- Excluded actions keep their own NOT_TESTED reason but still make their neighbours INCONCLUSIVE.
- Add regressions for the three cases in rows 3-5 of the table.

### F2 MEDIUM (CONFIRMED): ISSUER_AND_CLASS_IN_NOTICE accepts a linkage quote that names neither the issuer nor the class
**Where.** `src/egxlab/ops/ca_notice.py:241-245`. Only ISIN_IN_NOTICE checks the quote's content. On a registered host, ISSUER_AND_CLASS needs only a verbatim quote of at least 8 characters.

**Related gap.** `register_issuer` (:146-148) requires the registry quote to contain only the host. It does not check the ISIN or the issuer name.

**Failure (probe P4).** After `register()`, a record with `linkage_basis=ISSUER_AND_CLASS_IN_NOTICE` and `linkage_quote="A reverse split of 1 for 5 was approved"` is accepted at tier ISSUER_REGISTERED.

**Why it matters.** DR section 3 says the linkage quote is "verbatim text naming … the issuer and the share class". The DR calls an unstated linkage "the same class of error as the Yahoo instrument-type mismatch". The issuer's own site can carry notices for other instruments, such as CIB's GDR, and the registry link is per host, not per instrument.

**Smallest fix.**
- In `record_notice`, when the basis is ISSUER_AND_CLASS, require `norm_text(registry["issuer_name"]) in lq`. The owner registers the name as it appears in the notices.
- Freeze `issuer_name` into the version.
- Record that the share class is owner-asserted and not mechanically checked.
- Optionally, require the registry quote to contain the ISIN or the issuer name as well as the host.

### F3 LOW (CONFIRMED): a non-ASCII URL host can be case-folded into an ASCII host
**Where.** `ca_notice.py:86-88`. `_host()` lowercases `urlsplit(url).hostname`, and `check_host` sees only the folded value.

**Failure (probe P2).** The capture URL `https://Kib.example.eg/n.html` uses KELVIN SIGN, not the letter K. It is recorded with host `kib.example.eg`, tier EXCHANGE_OR_DEPOSITORY (that host was on the list in the probe). The stored `url` still holds the non-ASCII host. DR section 3 allows no IDN or lookalike hosts.

**Smallest fix.** In `_capture`, refuse when `not str(meta["url"]).isascii()`, or at least when `urlsplit(url).netloc` is not ASCII.

### F4 LOW (CONFIRMED): `bonus-percent/1` accepts a quote with no % sign
**Where.** `ca_notice.py:194-195`. `value_in_quote("0.1", q)` matches the plain decimal `0.1`.

**Failure (probe P3).** The terms quote "A bonus of 0.1 share per share held" with `bonus_percent=10` is recorded as 11/10. DR section 3 says the quote must contain "p%" or the Arabic equivalent.

**Smallest fix.** For this convention, also require `re.search(rf"(?<![\d.,]){p}\s*%", q)`. `norm_text` already maps `٪` to `%`.

### F5 LOW (CONFIRMED): the derived session used for overlap is the first bar after X, not the first session
**Where.** `notice_events.py:78` sets `eff` to the first bar after X, and :82 uses that value for overlap.

**Failure (probe P8).**
- B is stated on 2025-03-30.
- A has its cutoff on 2025-04-02, and the bars from 2025-04-03 are missing through 2025-04-20.
- So `eff_A` = 2025-04-21, 22 days after B, and B is tested (DROP_SEEN).
- A's first Sun-Thu session after X is 3 days after B, so the overlap rule should have applied.

**Smallest fix.** For the overlap set only, use the first Sun-Thu day after X that has no holiday row. Alternatively, treat both X and the bar-derived session as dates of A.

### F6 LOW (CONFIRMED): surviving mutants (test gaps; the code itself is right in each case)
| Mutant | Survives because |
|---|---|
| M2: overlap `<=` changed to `<` | no test at exactly 10 days |
| M4: the `bar_before` / `first_bar_on_or_after` cross-check removed | no test reaches a mismatch. Probe P9 shows a zero close gives SESSION_UNCERTAIN, but no test asserts it |
| M16: `--out` check made case-sensitive | tests use lowercase names only |
| M17: `--out` not resolved | no relative or `..` test (probe P7 shows the real code refuses both) |
| M18: report opens the store with `Store.open` (writable) | the hash test cannot tell the difference. Fix: monkeypatch `Store.open` to raise in the report test |
| M23: REVERSE_SPLIT `a<c` check removed | no reverse split with a>c is tested |
| M24: registry REVOKE ignored | `test_tier_is_frozen…` adds the host to the exchange list in the same step, which masks the revoke |
| M27: derived session no longer requires a bar on X | untested |
| M38: ISIN_IN_NOTICE checked against the whole page instead of the quote | `linkage_unstated` fails on the verbatim check, not the ISIN check |

M37 (STALE flag ignored) was killed.

**Acceptance coverage (DR section 11).**
- Items 1-8 are each exercised by at least one test.
- Of the item 9 regressions, the overlap regression covers only supporting-tier duplicates (see F1). The "gap" part of item 6 cannot be reached in production; the worker documented this, and the evaluator's stricter context check gives SESSION_UNCERTAIN instead.

**Fix.** Add one assertion per surviving mutant.

### F7 LOW (read code): the NO_DROP interpretation text lacks the heuristic qualifier
**Where.** `notice_events.py:125`, `interpretation: "contradicts the stated session"`.

The top-level `heuristic_note` qualifies all results. The per-action string, however, states a contradiction as fact. The owner's reporting rule says NO_DROP is an outcome of the existing heuristic, not proof.

**Smallest fix.** "heuristic NO_DROP: inconsistent with the stated session under the existing heuristic (not proof)". Treat the RESEARCH_ASSUMPTION text the same way.

### F8 INFO (CONFIRMED): deleting a whole line is not detected
**Where.** `_read` at `ca_notice.py:102-114` checks each line's own hash only.

**Failure (probe P6).** Deleting a CORRECTION line silently makes the superseded RECORD current again. This matches the spec, which uses a content hash per line and no chain.

**Smallest mitigation.** Put the sha256 of `<ISIN>.jsonl` and of `issuer_registry.jsonl` into `report.json`, so a later change is visible. A hash-chained `prev` field would need a `ca-notice/2` schema.

### F9 INFO (CONFIRMED): `--out` under `data/` is accepted
Probe P7 shows a report was written under `…/data/verification/ca_notices/r8`. This is allowed by the spec, and the path must be new, so nothing can be overwritten. Refusing anything under `ROOT/"data"` would be the conservative choice.

### F10 INFO (read code): record, correct and withdraw accept any `--rule-id`
**Where.** `ca_notice.py:370`. A notice can be recorded from an owner capture filed under another check, for example a calendar capture. DR section 4 says notices are captured under `ca-notice`.

**Fix.** Remove `--rule-id` from these three subcommands, keeping it for `register-issuer` as the spec says.

### F11 INFO: worker deviations reviewed
- **CORRECTION and WITHDRAWAL carry the full capture, linkage, terms and published date.** This is safe: the evaluator checks `kind == WITHDRAWAL` first (:65). It does have a cost:
  - a withdrawal for "wrong security" must reuse the original capture to satisfy the ISIN linkage;
  - a host revoked since then needs `--republisher`;
  - the type, terms and dates on a withdrawal mean nothing and should be documented as provenance only.
- **AMBIGUOUS cannot be reached through the CLI.** Correct: forks are refused, and only a hand-built line or concurrent writers can produce one.
- **The gap rule cannot be reached.** Correct.
- **Subcommand names.** The CLI uses `staging ca-notice record|correct|withdraw|register-issuer|report`, not DR section 11's `ca-notice-record` and so on. The docs should use the implemented names.

## Verified with no finding
- **Boundaries.**
  - Only `cli.py` is modified among tracked source files. `collection.py`, `matrix.py`, `panel.py`, `ADAPTER_VERSION`, masks, admission and the calendar are untouched (git status).
  - The report uses `Store.open_readonly` (`mode=ro` + `query_only`) and hashes the store before and after, failing with a RuntimeError if it changed. A test covers this.
- **`--out` refusals hold** for (probe P7 and the junction probe):
  - relative paths and `..`;
  - upper or mixed case;
  - a trailing dot or space;
  - a directory junction into `research_home_x`.

  8.3 short names were not checked: this volume has none.
- **No test wrote to the repo's `data/`.** `data/verification/ca_notices` does not exist after the runs.
- **Provenance.**
  - `record_id` and `entry_id` are content hashes, and a tampered or unparseable line is refused (test).
  - `recorded_at` and `registered_at` come from `_now()` and cannot be passed in (test).
  - tier, `registry_entry_id` and `host_list_sha256` are frozen. The evaluator reads the frozen `v["tier"]` and never looks at the registry or host list again.
  - Supersession is explicit only, within the same action_key, and refused when the target is already superseded.
  - An identical id is a no-op on append.
- **Validation.**
  - Hosts: exact equality; uppercase, `xn--`, IDN, trailing dot and subdomain are refused (except F3).
  - Ratio conventions: 1-for-10 gives 11/10 and 10/11; 10% gives 11/10; a 6-for-1 split gives 6/1 and 1/6.
  - Terms that are zero, negative, non-integer, bool (P5) or missing are refused.
  - Dates must appear in their quote (`dates_in`), and `notice_published_stated` is required.
- **Evaluator.**
  - STATED and RESEARCH_ASSUMPTION are labelled.
  - Both bars must exist, with volume > 0 and no STALE or QUARANTIN flag.
  - Intervening days come from the CSV rows: Fri/Sat, or a VERIFIED or VERIFIED_OWNER_CAPTURE holiday row.
  - The evaluator applies its own window check.
  - `event_drop_tests` is called unchanged, once per event, and its bars are cross-checked; a zero close gives SESSION_UNCERTAIN (P9).
  - Lineage carries record ids, superseded ids, evidence sha, host, tier, url, the calendar sha and coverage, the intervening days and the full test record.
- **Reporting.**
  - The report and every evaluation carry `coverage: NOT_EVALUATED`, `series_suitability: unchanged…`, `heuristic_note` and the attestation.
  - The CLI prints "coverage: NOT EVALUATED; series suitability: unchanged" and the heuristic note.

## Claims
| # | Claim | Status |
|---|---|---|
| 1 | Boundaries: nothing changes eligibility or the store; read-only open with hash check; `--out` refusals cannot be bypassed; no writes to `data/` | **CONFIRMED** (`data/` is allowed as an `--out` target, F9 INFO) |
| 2 | Append-only, provenance, frozen tier, supersession, AMBIGUOUS, WITHDRAWAL | **CONFIRMED**, with F8 INFO (line deletion) and F11 |
| 3 | Validation (hosts, linkage, quotes, ratios, terms, dates) | **PARTLY**: F2 MEDIUM, F3 LOW, F4 LOW |
| 4 | Evaluator matches DR section 4, including overlap across all current records | **PARTLY**: F1 HIGH, F5 LOW |
| 5 | The 49 tests cover DR section 11 and every item-9 regression; focused suites pass | **PARTLY**: 193 passed; 9 of 10 mutants survive (F6); the overlap regression covers supporting tiers only |
| 6 | Reporting language (heuristic note, NOT_EVALUATED, suitability unchanged) | **CONFIRMED**, with F7 LOW wording |
| W | Worker: "test_ca_notice 49 passed" | **CONFIRMED** |
| W | Worker: 202 passed including `test_cli_explore` and `test_cli_import` | **NOT CHECKED** (those two files were not run) |

Tool calls by this reviewer: 28.

## Lead disposition (2026-10-18; not part of the independent report)
The same `egx-implementer` (Sonnet) applied the fixes. The lead read the overlap code and ran the checks.
- **F1 HIGH: FIXED.** The overlap set is every current, non-withdrawn BONUS/SPLIT/REVERSE_SPLIT version of any tier,
  including each version of an AMBIGUOUS key. Excluded actions keep their reason but make a testable neighbour
  INCONCLUSIVE. Regressions cover republisher, AMBIGUOUS and same-day reverse-split duplicates, in both input orders.
- **F2 MEDIUM: FIXED.** ISSUER_AND_CLASS_IN_NOTICE requires the registered issuer name in the linkage quote. The
  version freezes `issuer_name` and `share_class_basis: OWNER_ASSERTED`.
- **F3: FIXED.** A non-ASCII url or host is refused before the host is derived.
- **F4: FIXED.** `bonus-percent/1` requires "p%" in the quote.
- **F5: FIXED.** For overlap, a derived session is the first Sun-Thu non-holiday day after the cutoff.
- **F6: FIXED.** One assertion per surviving mutant (M2, M4, M16, M17, M18, M23, M24, M27, M38).
- **F7: FIXED.** NO_DROP interpretations are qualified as heuristic, "not proof".
- **F8: FIXED.** `report.json` records the sha256 of the notice file and of the issuer registry.
- **F9: ACCEPTED** as specified (`--out` must be new; data/ is allowed).
- **F10: FIXED.** The rule id is always `ca-notice`; `--rule-id` was removed.
- **F11: FIXED.** The docstring says a WITHDRAWAL's type, terms and dates are provenance only. DR-013 now records the
  implemented CLI names.
- **Checks:** the focused suites (5 files) passed 206 after the fixes; the full suite result is in the commit message.
- **Probe and mutant files** (`test_probe_review.py`, `mutants.py`) were run by the reviewer against a scratch copy
  before the fixes. They are kept as evidence and are not part of the suite.
