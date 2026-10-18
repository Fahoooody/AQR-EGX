# Independent review: DR-013A (PROPOSED, uncommitted) at HEAD 4b98b7e

Reviewer: egx-reviewer (Opus), read-only. 2026-10-18.
Scope: docs/decisions/DR-013A-notice-transcripts-ratio-forms-fractional.md, checked against DR-013 rev 2,
src/egxlab/ops/ca_notice.py, src/egxlab/staging/notice_events.py, src/egxlab/ops/rules_evidence.py, the pilot evidence
and the rendered owner pages.
Probes ran on copies only: the scratch folder holds pdf/en.pdf and pdf/ar.pdf, whose sha256 matches the pilot
captures, and scripts/render.py.
Labels: CONFIRMED means I ran code; PLAUSIBLE means I only read code or the design.

Verdict: the direction is sound and the defaults fail closed. Two rules are not mechanically enforceable as written and
must be tightened before approval:
- the decimal-ratio check (H1);
- the guarantee against concealment by a whole transcript (H2, H3).

Three further issues have concrete wrong-pass or concealment paths: H4, M1 and M2.

## Findings

### H1 HIGH: the decimal convention can borrow another number (CONFIRMED). DR line 82
`value_in_quote(str(d))` compares Decimal values after unit division, so 0.1 matches several other strings. Probe
results:
- "increase of 10%": True
- "100 per mille": True
- "1,000 bps": True
- "0.10": True

**Failure scenario.** The quote is "a cash dividend of EGP 0.1 per share and one bonus share for every five shares".
The record claims d = 0.1, so b/n = 1/10. The check passes, but the true ratio is 1/5.

Another case: a quote naming a "10% capital increase" validates d = 0.1 without any per-share entitlement being
stated. This is exactly the "use unrelated numbers to validate the ratio" that the owner prohibited.

v1's bonus-percent/1 has an adjacency regex (`ca_notice.py:201`) to prevent this. The decimal convention has no
equivalent.

**Smallest fix.**
- Do not use `value_in_quote` for this convention.
- Require a closed per-language template, matched on the normalised quote, that binds d to its unit:
  - EN: `(?<![\d.])<d>\s+(new |bonus )?shares? (per|for each|for every) (one )?(existing )?share`
  - AR: `(?<![\d.])<d>\s*سهم\s+(مجاني\s+)?لكل\s+سهم`
- d must match textually as written; no Decimal-equivalence and no unit suffix.
- Add a test with "10%" and "EGP 0.1" decoys.

### H2 HIGH: `verified_spans` defeats the whole-notice rule (PLAUSIBLE). DR lines 45-46 vs 57-59 and 119-121
If the owner verifies only spans, the text outside those spans is unverified.

**Failure scenario.** A transcript omits the fractional clause, or misstates it. That omission sits in the unverified
remainder. The owner verifies only the ratio and date spans. Every quote falls inside the verified spans, so the record
passes.

Section 3 says the omission "is detectable" because the transcript is whole. It is not: wholeness is verified only for
the spans.

**Smallest fix.** Delete `verified_spans`. Verification must attest the whole notice region of the page, plus the list
of omitted regions.

### H3 HIGH: no mechanism detects a partial transcript or a dropped fractional clause (PLAUSIBLE). DR lines 57-59 and 119-121
Neither of these is mechanical:
- "a partial transcript that omits a clause is refused";
- "the omission is detectable".

Code cannot compare text with an image. Both rest only on the owner's statement. The same gap exists for CAPTURE_BYTES
records: nothing stops `fractional_handling = NONE_STATED` on a page that contains a fractional clause.

Section 3 also contradicts itself:
- `fractional_handling` has its own verbatim quote (line 103);
- yet the terms quote must also include the clause (line 119).

For COMI EN, that forces one quote to span the ratio, the dates and the fractional sentences, which brings date
numbers into the terms quote.

**Smallest fix.**
- Make the verification statement explicitly attest completeness: "every word of the notice body on this page is
  transcribed; the omitted regions are only those listed".
- Make the omitted regions a closed category list:
  - BROWSER_PRINT_HEADER_FOOTER;
  - SITE_NAVIGATION;
  - CHAT_WIDGET;
  - COOKIE_BANNER;
  - SUBSCRIBE_FORM;
  - IMAGE.
- Add a mechanical fail-closed scan of the full text basis (transcript or `page_text`) with a closed, versioned
  fractional keyword list (EN fraction/fractional/rounded; AR كسور/كسر/جبر). Any hit with `NONE_STATED` is refused.
- Keep `fractional_quote` separate. Drop the requirement that the terms quote includes the clause.

### H4 HIGH: browser print chrome inside a transcript can satisfy the registry host check (PLAUSIBLE; confirmed visually on 3_page_1..4.png). DR lines 57-59 and 127-130
`register_issuer` requires only that the verbatim quote contains the host (`ca_notice.py:149`). It checks neither the
issuer name nor the ISIN against the page.

On print.pdf, "www.cibeg.com" appears only in the footer that Microsoft Print To PDF adds: "https://www.cibeg.com/en/
about-us/share-and-bank-information 1/6". It does not appear in the page body that I viewed (pages 1-4).

A whole-page transcript that includes the footer lets the quote "https://www.cibeg.com/en/about-us/share-and-bank-
information" register any ISIN to that host. The footer is the same owner-asserted URL metadata already in the
sidecar, so this check is circular.

This is new with transcripts: `page_text` of HTML strips tags, so it has no such chrome. Section 4 item 3 ("the host
registry entry is backed by that page's transcript") would be met this way for COMI.

**Smallest fix.**
- Transcripts store page chrome (the browser header/footer: date, title, URL, page n/N) only as a listed omitted
  region, never in `text`.
- A quote that matches only chrome is refused.
- State in DR-013A that a registry quote must come from page content.

### M1 MEDIUM: the number-word rule passes the wrong ratio (PLAUSIBLE; design text). DR lines 76-79
"Each integer's lexicon word must occur in the quote, in the order b then n" has four problems:
- **Tokenisation.** It does not specify token boundaries. "ten" occurs in often, attention, written and content; "one"
  in none, money and phone.
- **Role.** It does not bind words to their role.
  - "one bonus share for every five existing shares within ten days" passes b=1, n=10. The true n is 5.
  - In the COMI AR text, the par-value phrase "عشرة جنيهات مصرية للسهم الواحد" supplies both عشرة and واحد.
- **Compounds.** The DR refuses compound numbers but gives no detection rule.
  - "for every twenty one shares" passes n=20.
  - Arabic 11-19 are two-word compounds (خمسة عشر = 15). A claim of n=5 passes on خمسة.
  - The proposed Arabic 1-20 lexicon therefore contains compounds while the DR says compounds are refused.
- **Arabic morphology.** It is unaddressed:
  - clitics: ال / ب / ل / و;
  - ة/ه and ى/ي variants (the COMI AR text writes علي and حتي);
  - the dual (سهمين has no number word);
  - an implicit "one" (سهم مجاني لكل عشرة أسهم).

  `norm_text` normalises none of these (probe: عشرة != عشره; en-dash != hyphen).

**Smallest fix.**
- `ratio_words` must be a verbatim substring of the terms quote.
- It must fully match a closed per-language template with exactly two number slots, e.g. EN
  `^<W> (new |bonus )?shares? for (every|each) <W> (existing |held )?shares?$`.
- Each slot is one whole-token lexicon entry.
- Any other lexicon word or digit inside `ratio_words` is refused.
- Arabic variants are explicit lexicon entries; do not change `norm_text`, because that would change validation.
- Arabic 11-19 should be either excluded or listed as exact multi-token entries.
- Test each failure listed above.

### M2 MEDIUM: optional parallel versions allow concealment by omission, and refusal discards the evidence of disagreement (PLAUSIBLE). DR lines 84-92
`parallel_versions` is optional, and term disagreement refuses the record.

**Failure scenario.** The owner records the EN version alone. The record passes, and the cross-version share-count
discrepancy (EN 307,851,000 vs AR 307,085,100) is never disclosed. If the terms disagreed, dropping the disagreeing
version would likewise avoid the refusal.

v1's own philosophy (DR-013 lines 222-223) records disagreement as AMBIGUOUS and withholds. It does not refuse it.

**Smallest fix.**
- Record term disagreement as NOT_TESTED: TERMS_CONFLICT (append-only evidence), not as a refusal.
- The record carries an owner attestation that all captured language versions of the notice are included. It is
  OWNER_ASSERTED, as with the existing attestation.
- Label discrepancies "as transcribed": a transcription error and an issuer error look the same.

### M3 MEDIUM: verification is neither bound to the text hash nor tamper-evident, and `verified_by` is a free string (PLAUSIBLE). DR lines 30-46
- The statement names `render_sha256` but not `text_sha256`.
- `transcript_id` is "a content hash". If the verification fields live in the same sidecar, verifying changes the id;
  if they live elsewhere, nothing binds them.
- Nothing requires re-hashing on every use of:
  - the text file;
  - the render PNG;
  - the source capture.
- The render must be stored. A hash alone is not enough: PyMuPDF 1.28.2 renders deterministically within one version
  (CONFIRMED, two renders identical for en.pdf and ar.pdf; 0 fonts, 0 text characters per page). Determinism across
  versions or DPI settings is not established.

**Smallest fix.**
- Verification is a separate append-only JSONL record, `{transcript_id, text_sha256, render_sha256, source_sha256,
  page, statement, verified_by, verified_at(lab)}`, with its own id checked as in `ca_notice._read`.
- On every load, the text, the render and the capture are re-hashed.
- The render PNG is stored, and a re-render mismatch is reported but is not by itself fatal.
- Store the render arguments: dpi, colorspace and alpha.

### M4 MEDIUM: ASSISTANT_VISUAL_READING plus an agent-runnable `verify-transcript` gives a self-verification loop (PLAUSIBLE). DR lines 38, 43-46, 65-67 and 148-149
Agents in this repo run CLIs, and the pilot already used an assistant visual reading as a quote (`recorded_by`). An
agent could transcribe and then run `verify-transcript --verified-by owner`. The lab cannot authenticate the owner.

**Smallest fix.**
- The DR states that verification is OWNER_ASSERTED, mirroring `ATTESTATION`.
- WORKER_RULES and the agent definitions forbid any agent from running `verify-transcript`.
- The command refuses a non-interactive stdin and requires the owner to type the first 12 hex characters of both
  `text_sha256` and `render_sha256`. This is weak, but it creates friction against automation.
- Reports show method = ASSISTANT_VISUAL_READING prominently. This is already proposed.

### M5 MEDIUM: an unverified transcript "can only corroborate", but nothing defines it (PLAUSIBLE). DR line 55
- The DR does not say what state a record has when its text basis is an unverified transcript.
- No NOT_TESTED reason exists for that state. DR-013 section 4's vocabulary is closed, and DR-013A adds only
  TEXT_BASIS_SUPERSEDED.
- If verification can arrive after recording, the record's test status flips without a new version.

**Smallest fix.** Refuse to record, or register, against an unverified transcript. That fails closed and needs no new
reason. Alternatively, add NOT_TESTED: TEXT_BASIS_UNVERIFIED explicitly.

### M6 MEDIUM: text basis is underspecified per quote and per artifact (PLAUSIBLE). DR lines 48-52
- A record has linkage, terms, dates, relation and parallel-version quotes. They can sit on different pages, and in
  principle on different bases.
- The DR stores one `transcript_id` and one page.
- Nothing forbids a transcript for a capture whose bytes are text: html, json, xml or txt. A typed "transcript" could
  then supply text the lab can check directly and that is not in the bytes.

**Smallest fix.**
- Allow transcripts only for captures whose `page_text` has no usable text: pdf or image types, and a whole-file
  `page_text` probe below a threshold, or simply ext in (pdf, png, jpg).
- Store `text_basis`, `transcript_id` and page per quote.
- Use one basis per artifact.
- Refuse two current verified transcripts of the same (source_sha256, page) without `supersedes` (TRANSCRIPT_AMBIGUOUS).

### M7 MEDIUM: Arabic slash dates cannot be stated, so "identical stated dates" is undefined for COMI AR (CONFIRMED). DR line 87
- `dates_in` gives set() for "16/12/2025" and "17/12/2025".
- `quote_numbers` deliberately strips slash dates.
- Only "3 ديسمبر 2025" (notice_published) parses.

So the AR version cannot state a cut-off or a distribution date. "Every version must resolve to ... the identical
stated dates" is therefore either vacuous for unstated kinds or blocks COMI.

**Smallest fix.**
- State the rule: date kinds stated in both versions must be equal. A kind stated in only one version is disclosed as
  NOT_STATED_IN_<lang>.
- Do not add slash-date parsing in this DR: DD/MM vs MM/DD is a separate validation change.

### M8 MEDIUM: section 4 omits linkage, which blocks COMI on its own (PLAUSIBLE; read from the rendered pages). DR lines 127-137
Section 4 lists conditions for a COMI result but leaves out linkage.

**EN notice body.** It says "CIB" and "Bank shareholders". It contains:
- no ISIN;
- no legal name "Commercial International Bank – Egypt";
- no share class.

**`ISSUER_AND_CLASS_IN_NOTICE`.** It requires the registered `issuer_name` inside the linkage quote
(`ca_notice.py:252`). Two problems follow:
- With the legal name, the linkage check is refused.
- Registering `issuer_name` "CIB" would reduce linkage to a name match, which DR-013 line 171 refuses in spirit.

**Share-information page.** It shows ticker COMI, not the ISIN EGS60121C018. The ISIN-to-host link stays
owner-asserted.

**Dash.** The page uses an en-dash ("Bank – Egypt"). The pilot quote used "-", and `norm_text` does not equate them
(CONFIRMED).

**Smallest fix.**
- Add linkage to section 4 as an unresolved COMI blocker.
- Do not imply that T1-T3 suffice.

### L1 LOW: the fractional rationale needs its limits stated; T3 reverses owner decision D7 (PLAUSIBLE). DR lines 110-116 and 123-124
**The pooled case.** The AR clause reads "جبر الكسور لصالح صغار المساهمين إلي الأكبر حتي نفاذ الكمية" ("…from smallest to
largest until the quantity is exhausted"). It describes a fixed pool reallocated among holders. That supports the
nominal per-share rationale better than the DR's text does. The EN clause does not say this.

**The per-holder round-up case.** Here the total issued exceeds the nominal number. Extra shares are at most one per
holder with a remainder.

**Where it is material.**
- n is large: a decimal d = 0.01 gives n = 100, and an integer convention has no cap.
- Holders are many and small.

Example: 10M shares, 1-for-100, 50k holders below 100 shares each. That gives up to 50k extra shares against 100k
nominal, i.e. +50% bonus shares. The market adjustment then need not equal the nominal one.

**T3 versus D7.** T3 also reverses owner decision D7 (DR-013 lines 199-200 and 395: "Owner: unsupported in v1"). Line
9's "DR-013's text is unchanged" should say so.

**Smallest fix.**
- Restrict NOMINAL to n ≤ 20, the lexicon range, or to a pooled/fixed-quantity clause.
- Otherwise NOT_TESTED.
- State the bound in the rationale.
- Name D7 explicitly as the decision T3 would supersede.

The default if T3 is declined (NOT_TESTED) is safe.

### L2 LOW: lineage and freezing are incomplete (PLAUSIBLE). DR lines 74 and 141-152
Each record should freeze:
- the `number_words.json` sha256;
- the fractional keyword list sha256;
- the transcript ids.

This mirrors `host_list_sha256`. `report()` should add to its document:
- `transcripts_store_sha256`;
- the verification store sha256;
- the lexicon sha256.

A registry entry backed by a transcript needs `text_basis` and `transcript_id`. Superseding that transcript should flag
the dependent notices transitively; the DR only covers a record's own transcript.

### L3 LOW: schema and legacy records (PLAUSIBLE)
- New fields need `schema` ca-notice/2.
- The evaluator must define how a ca-notice/1 record without `fractional_handling` is treated: legacy, as recorded
  under the v1 rule.
- No production records exist (pilot result: the production `ca_notices` folder does not exist), so only fixtures are
  affected.

### I1 INFO: Arabic presentation forms
A `PDF_TEXT_LAYER` extraction of Arabic often yields U+FExx presentation forms, or reversed visual order.

Require transcripts in logical-order NFC without presentation forms. Refuse anything else; do not normalise silently.

### I2 INFO: separable approvals
Section 5 is one scope. Stage the implementation per approved decision (T1 / T2 / T3), so that declining T3 needs no
rework.

## Section 5 scope gaps (callers and tests missing)
**Callers and changes not listed:**
- `register_issuer` (transcript basis, registry schema);
- `report()` lineage;
- the CLI `record` arguments: transcript per quote, parallel versions, fractional handling and quote;
- the `evaluate` signature and inputs (it needs the transcript and verification stores to compute
  TEXT_BASIS_SUPERSEDED);
- the evaluator branch that gates `fractional_handling`;
- the NOT_TESTED reason vocabulary in DR-013 section 4;
- WORKER_RULES and the agent definitions (`verify-transcript` is owner-only);
- READINESS and the handoff.

**Tests to add:**
- the decimal "10%" and "EGP 0.1" decoys (H1);
- word boundaries (often/none), role decoys, "twenty one" and خمسة عشر (M1);
- a quote matching only print chrome (H4);
- a fractional keyword hit with NONE_STATED (H3);
- a tampered text, render or capture file;
- verification bound to `text_sha256`;
- two current transcripts per page;
- a transcript of an html capture refused;
- a republisher parallel version;
- an omitted parallel version (attestation);
- AR slash dates disclosed as not stated;
- a legacy ca-notice/1 record;
- NOMINAL refused for n > 20 or for per-holder round-up (if L1 is adopted).

## Claims
| Claim | Status |
|---|---|
| `page_text` decodes bytes and sees none of the PDF text | CONFIRMED (PyMuPDF: 0 text chars, 0 fonts on all pages of en/ar) |
| PyMuPDF installed, usable for render evidence | CONFIRMED (1.28.2; deterministic within version); cross-version reproducibility NOT CONFIRMED |
| Transcripts cannot manufacture or conceal quotes (whole-notice and partial rules) | NOT CONFIRMED (H2, H3, H4, M6) |
| Owner verification recorded tamper-evidently | NOT CONFIRMED (M3, M4) |
| Word lexicon avoids borrowing and digit substitution | PARTLY (no substitution in stored quotes; role, compound and token borrowing possible, M1) |
| Decimal convention unambiguous, no borrowing | NOT CONFIRMED (H1, confirmed by probe) |
| Parallel versions do not trigger v1 AMBIGUOUS | CONFIRMED by reading (one record per action_key; `current_versions` unaffected); concealment by omission open (M2) |
| Identical stated dates across versions workable for COMI | NOT CONFIRMED (M7, slash dates unparsed) |
| Nominal-multiplier rationale correct, with its limits | PARTLY (holds for pooled allocation; limits not stated, L1) |
| T3 is an explicit owner decision; default if declined is safe | CONFIRMED; it reverses D7 without saying so (L1) |
| No eligibility, coverage, tolerance, tier or republisher change | CONFIRMED by reading (v2 untouched, `research_only` kept, `event_drop_tests` unchanged) |
| Section 4 COMI preconditions complete | NOT CONFIRMED (linkage omitted, M8; H4 path) |
| Section 5 scope bounded and sufficient | PARTLY (bounded; callers and tests missing, listed above) |
| Owner PDF/OCR constraint fields (source hash, transcript hash, method/version, page, verification) present | CONFIRMED (binding and enforcement gaps: M3) |

## Unresolved material design questions for the owner or lead
1. Is owner verification (OWNER_ASSERTED, unauthenticated) enough to support a test at all? Or should
   ASSISTANT_VISUAL_READING be excluded from T1, since the owner then verifies the assistant's own reading?
2. Should a parallel-version term conflict be recorded and withheld (recommended) rather than refused?
3. May a registry entry rest on a transcript when the host appears only in print chrome? Recommended: no. COMI then
   needs another host-linking artifact.
4. How should COMI linkage be met when the notice names only "CIB" and no ISIN or class?
5. Should the NOMINAL rule cover only pooled or fixed-quantity rounding, or n ≤ 20?

Tool calls by this reviewer: 19 (including this write).

## Lead disposition (2026-10-18; not part of the independent report)
All points are addressed in the DR-013A revision 2 text. Nothing was implemented.
- **H1:** decimal and word conventions match closed per-language templates, with d matched literally;
  `value_in_quote` is not used for them. Decoy tests are listed.
- **H2:** `verified_spans` removed. Verification is whole-text only.
- **H3:**
  - a completeness statement and a closed list of omitted-region categories;
  - a fail-closed fractional keyword scan (`NONE_STATED` with a hit is refused);
  - a separate `fractional_quote`.
- **H4:** print headers and footers are always omitted from transcript text; a footer-only host quote is refused.
  COMI linkage and the host are listed as an open blocker (T4).
- **M1:** template slots on token boundaries with exact single-token lexicon entries. Compounds and Arabic word ratios
  are refused or out of scope.
- **M2:** the owner states `all_captured_versions_included`; a terms conflict gives NOT_TESTED: TERMS_CONFLICT
  (withheld) rather than refusal.
- **M3:** a separate append-only verification record that binds the text, render and source hashes; re-hashing on
  every load; the render PNG stored with the tool version, DPI and settings.
- **M4:** verification is owner-only, interactive-only and labelled OWNER_ASSERTED; agents are forbidden in
  WORKER_RULES and the agent definitions (needs owner approval for `.claude/`).
- **M5:** recording or registering against an unverified transcript is refused.
- **M6:** transcripts only for captures without usable text; text basis per quote; `TRANSCRIPT_AMBIGUOUS`.
- **M7:** only dates parseable in both versions are compared; others are DATE_NOT_COMPARABLE (disclosed); no date
  parsing is added.
- **M8:** linkage and the en-dash issue are added to section 5 as an open COMI blocker.
- **L1:** the nominal rule is restricted to pooled rounding with n ≤ 20. Per-holder rounding stays unsupported. The
  D7 reversal is stated.
- **L2:** the template, lexicon, keyword, transcript and verification hashes are frozen per record; the registry has
  its own text basis and REGISTRY_SUPERSEDED.
- **L3:** schema `ca-notice/2`; v1 records read as NOT_RECORDED.
- **I1:** NFC, logical order, no presentation forms.
- **I2:** implementation is staged per approved decision.
- **Open questions** are carried into section 7 as owner decisions T1-T4.
