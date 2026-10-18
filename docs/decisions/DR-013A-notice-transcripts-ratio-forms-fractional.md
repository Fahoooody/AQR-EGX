# DR-013A Amendment to DR-013 v1: transcripts of image-only captures, ratios in words or decimals, fractional rounding

**Status: PROPOSED, revision 2 (2026-10-18), independently reviewed. Not approved, not implemented.** No code,
record, registry, home, calendar, mask, gate or eligibility has changed.
- **Review.** Revision 1 was reviewed by `egx-reviewer` (Opus): 4 HIGH, 8 MEDIUM, 3 LOW and 2 INFO points, all
  addressed in this text. Report and disposition:
  `docs/evidence/quant_platform_2026-10-16/review_dr013a/REVIEW.md`.

**Owner request (verbatim).** "Draft a separately reviewed DR-013 amendment (decision record first, no code) covering
PDF/OCR transcription provenance, ratios written in words or as decimals, and fractional rounding."

**Owner constraints carried over (verbatim).**
- "Do not shorten quotations to conceal unsupported terms, substitute digits for words, use unrelated numbers to
  validate the ratio, or change validation, tolerances or policy."
- A transcription extension must carry "source-PDF hash, derived transcript hash, extraction method/version, page
  references and explicit transcription verification."

**Amends** DR-013 revision 2, v1 scope (sections 3, 4 and 11). DR-013's text is unchanged.
- v2 (coverage and eligibility) stays **unapproved**.
- These rules are unchanged:
  - source tiers, exact hosts, and republishers as corroboration only;
  - the local test (`event_drop_tests`, with its unvalidated 4-sigma heuristic);
  - session context and overlap;
  - append-only history and frozen tiers;
  - research-only use;
  - quarantine.

**Trigger:** the COMI pilot (`docs/evidence/dr013_comi_pilot_2026-10-18/PILOT_RESULT_PDF_INTAKE.md`). Its
blockers:
1. The Print-To-PDF saves have no text layer (0 characters, 0 fonts).
2. The ratio is in words (EN) or a decimal entitlement (AR).
3. A fractional rounding clause.
4. Linkage: section 5 below, found by the review.

## 1. Transcripts (blocker 1)
**Scope.** Only for captures with **no usable text**: a PDF or image whose `page_text` and PDF text layer contain none
of the notice. A transcript of an HTML, JSON or text capture is refused.

**The transcript artifact** is append-only, in `<root>/transcripts/`. It holds:
- `transcript_id` (content hash of the sidecar without its id) and `schema: ca-transcript/1`;
- `source_sha256`, `rule_id: ca-notice`, `page` (1-based) and `language`;
- the `text` file, in UTF-8 NFC, in logical order, with no presentation forms, plus its `text_sha256`;
- `method`, from a closed set: `PDF_TEXT_LAYER` (library and version), `OCR` (engine, version, language and
  settings), `OWNER_TYPED`, or `ASSISTANT_VISUAL_READING` (model id);
- `machine_transcript_sha256`, if a human corrected machine output; the original is kept;
- the **render**: the page as a PNG stored next to the transcript, with `render_sha256`, the tool (PyMuPDF, with its
  exact version), DPI and settings. Renders are byte-identical within one PyMuPDF version (checked: 1.28.2). Across
  versions this is not claimed;
- `omitted_regions`: a closed list of categories. These are `PRINT_HEADER_FOOTER` (the browser's print
  date, title, URL and page number), `SITE_NAVIGATION`, `CHAT_WIDGET`, `COOKIE_BANNER` and `IMAGE_WITHOUT_TEXT`.
  **Print headers and footers are always omitted from `text`**, so the owner-asserted footer URL can never satisfy a
  quote.
- `completeness`: the statement "the text contains every character of the notice region of this page; only the listed
  categories are omitted";
- `produced_at` and `produced_by`, set by the lab.

**Verification** is a separate append-only record whose id is checked.
- **It binds** `transcript_id`, `text_sha256`, `render_sha256` and `source_sha256`. The statement: "I compared the
  whole text with render <render_sha256>; it matches the notice region character for character, including numbers,
  dates and clauses."
- It records `verified_by`, and `verified_at` set by the lab.
- **Labelled OWNER_ASSERTED.** It is the owner's attestation, not an authenticated check.
- **No partial verification.** There are no verified spans: the whole notice region is verified, or nothing is.
- **Interactive only.** `verify-transcript` needs an interactive terminal and the owner typing the confirmation
  phrase. It refuses non-interactive use. `docs/WORKER_RULES.md` and the agent definitions forbid agents from running
  it, so an assistant's reading is never verified by the assistant.
- **Re-hashing.** Every load re-hashes the capture, the text file and the render; any mismatch is refused as
  "modified".

**Rules.**
- **Unverified transcripts.** No record or registry entry can be written against an unverified transcript; that is
  refused, not "corroborating".
- **One current transcript per page.** Two current transcripts of the same capture page give `TRANSCRIPT_AMBIGUOUS`
  (refused) until one is superseded explicitly.
- **Text basis per quote.** Every quote in a record or registry entry stores its own basis: `CAPTURE_BYTES`, or
  `TRANSCRIPT` with `transcript_id`, `verification_id` and page. Each artifact has exactly one basis.
- **Supersession.** Superseding a transcript or verification flags dependent records `TEXT_BASIS_SUPERSEDED`. They are
  NOT_TESTED until a CORRECTION re-points them.
- **Point-in-time.** A quote is known from the latest of its record's and its verification's `verified_at`.

**Owner decision T1:** which methods may back a verified transcript. Proposed: all four, always shown in reports.
`ASSISTANT_VISUAL_READING` is a convenience only; the control is the owner's whole-text verification, which an agent
cannot perform.

## 2. Ratio forms (blocker 2)
**Templates, not number search.** New conventions are matched against a **closed, versioned template file**
(`config/ratio_templates.json`).
- Each template is one per-language phrase pattern with exactly the slots it needs, matched against a verbatim
  substring of the quote on token boundaries.
- `value_in_quote` is **not** used for these conventions, because it equates "0.1" with "10%", "100 per mille",
  "1,000 bps" and "0.10" (checked by the review).
- Each record freezes the template file's hash.

**`bonus-words/1`.**
- **English templates:** "<b> bonus share(s) for every <n> (existing )?share(s)" and close fixed variants, listed in
  the file. Each slot must be **one** token from the lexicon (`config/number_words.json`: English cardinals one to
  twenty, exact tokens).
- **Refused:** compounds ("twenty one"), substrings ("often"), ordinals and fractions in words. Arabic word ratios are
  not supported in this amendment.
- **What is stored:** `ratio_words` (the verbatim matched substring), b, n, and the lexicon and template hashes. The
  quote is never rewritten with digits.

**`bonus-decimal-per-share/1`.**
- **Templates:** EN "<d> share(s) (per|for each) share" and AR "<d> سهم لكل سهم", plus listed fixed variants.
- **Matching:** d is matched **literally as written**; Arabic-Indic digits are normalised only through the existing
  `norm_text` digit map.
- **Value:** b/n = d as an exact reduced fraction, with d terminating and 0 < d < 1.
- **Refused:** a d next to a currency, percent or other unit, or not inside a template.

**Language versions of one notice.**
- **One record per action,** with a primary artifact and `parallel_versions`.
- **All versions included:** the owner must state `all_captured_versions_included` and list every captured language
  version of the notice. Leaving one out to avoid a conflict is a false statement on the record.
- **Terms conflict:** if versions resolve to different b/n, the record is written but `NOT_TESTED: TERMS_CONFLICT`
  (withheld, disclosed), rather than refused, so the conflict stays visible.
- **Dates:** only dates stated, and parseable by the existing `dates_in`, in **both** versions are compared; a
  mismatch gives TERMS_CONFLICT. Dates one version states in a form `dates_in` cannot parse (e.g. Arabic
  "16/12/2025") are disclosed as `DATE_NOT_COMPARABLE`. No date parsing is added.
- **Figures outside the terms** (e.g. bonus share counts: EN 307,851,000 vs AR 307,085,100) are stored as
  `cross_version_discrepancies`, with both quotes. They are disclosed in every report and never resolved or used.

**Still prohibited:** validating a ratio with other numbers (capital, counts, dates, dividends); fitting; digit
substitution.

**Owner decision T2:**
- the template and lexicon scope (proposed: English words 1-20; decimal templates in EN and AR);
- TERMS_CONFLICT withheld rather than refused (proposed: withheld).

## 3. Fractional entitlements (blocker 3)
**Field and quote.**
- **Schema** `ca-notice/2` adds `fractional_handling`, from a closed set: `NONE_STATED`,
  `ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED`, `ROUNDED_PER_HOLDER`, `CASH_IN_LIEU`, `SOLD_PROCEEDS_DISTRIBUTED` and
  `OTHER_STATED`.
- **Separate quote.** Any value other than NONE_STATED needs its own verbatim `fractional_quote`. The terms quote need
  not contain it.

**Fail-closed scan.** The whole text basis of the primary artifact and every parallel version is scanned against a
versioned keyword list (`config/fractional_keywords.json`: fraction, fractional, rounded, rounding, in lieu, كسور,
كسر, جبر, ...). A hit with `NONE_STATED` is refused. A clause cannot be dropped by quoting around it, and a transcript
cannot drop it either, because the transcript must be complete and owner-verified (section 1).

**Legacy records.** v1 records without the field read as `NOT_RECORDED`, which is NOT_TESTED until corrected. No real
v1 records exist; only test fixtures do.

**Proposed rule (owner decision T3; reverses DR-013 decision D7 for this one case).**
- **Testable:** `ROUNDED_IN_FAVOUR_OF_SMALL_HOLDERS_POOLED`, when the clause allocates a residual pool to small
  holders until it is exhausted (as the AR notice states: "حتي نفاذ الكمية") **and** n ≤ 20. It is tested at the
  **nominal** multiplier (n+b)/n, labelled `multiplier_basis: NOMINAL (pooled residual allocation not modelled)`.
  - **Rationale:** the total of new shares stays the nominal amount, and only who receives the residual changes. A
    stated assumption, not a verified market rule.
- **Not testable:** `ROUNDED_PER_HOLDER`, `CASH_IN_LIEU`, `SOLD_PROCEEDS_DISTRIBUTED` and `OTHER_STATED` stay
  `NOT_TESTED: UNSUPPORTED_TERMS`. Per-holder rounding up can materially change the total: for example, 1-for-100 with
  many holders below 100 shares.
- **If T3 is declined,** every fractional clause stays NOT_TESTED, and so does COMI.

## 4. Freezing and lineage
- **Each record and registry entry freezes:**
  - the hashes of the template file, the lexicon and the keyword list;
  - the transcript and verification ids;
  - its tier.
- **Registry entries** carry their own per-quote text basis. Superseding a registry entry or its transcript flags
  dependent notices `REGISTRY_SUPERSEDED`, which makes them NOT_TESTED.
- **`report()` lineage** includes every transcript, verification, render and config hash used.

## 5. COMI: blockers this amendment does not solve
**Linkage is still open.**
- **The notice.** The EN notice names only "CIB": no ISIN, legal name or share class.
- **The share-information page.** It shows ticker COMI and the legal name "Commercial International Bank – Egypt
  (CIB)" with an en-dash, which `norm_text` does not equate with a hyphen. Its only occurrence of `www.cibeg.com` is
  the print footer, which section 1 always omits.
- **So, under v1 and this amendment,** the host cannot be registered from that page. COMI needs **another artifact**:
  a page whose content names the bank and its website (preferably EGX or MCDR), plus a linkage quote that satisfies
  `ISSUER_AND_CLASS_IN_NOTICE` (owner decision T4).
- **If everything passes:** the effective session is derived (17 Dec 2025, `RESEARCH_ASSUMPTION`), the result is a
  heuristic outcome, not proof, the share-count discrepancy is disclosed, coverage is NOT_EVALUATED, and eligibility
  is unchanged.

## 6. Bounded implementation scope (only after approval; staged per approved decision)
Each stage gets its own `egx-implementer` (Sonnet) build, an `egx-reviewer` (Opus) review, the focused suites, and the
full suite once at the end.

**Stage T1: transcripts.**
- New `ops/ca_transcript.py`:
  - the store, the render with PyMuPDF, verification records, and re-hashing on every load;
  - the CLI `staging ca-notice transcribe` and the interactive-only `verify-transcript`.
- Edits to `ops/ca_notice.py`: `_capture`, `_verbatim`, `register_issuer` and `record_notice`, for per-quote text
  basis, refusal of unverified transcripts, `TRANSCRIPT_AMBIGUOUS`, and supersession flags.
- `notice_events.evaluate` and `report()`: lineage and the new NOT_TESTED reasons.
- `docs/WORKER_RULES.md` and `.claude/agents/*`: a rule forbidding agents from running `verify-transcript`. These
  agent-definition edits need owner approval because they touch `.claude/`.

**Stage T2: ratio forms.** `config/ratio_templates.json`, `config/number_words.json`, the two conventions,
`parallel_versions`, TERMS_CONFLICT, `DATE_NOT_COMPARABLE`, and discrepancy disclosure.

**Stage T3: fractional handling.** `config/fractional_keywords.json`, `fractional_handling`, the scan, the NOMINAL
label, and the gating in the evaluator.

**Each stage also covers:** schema `ca-notice/2` and reading v1 records; CLI arguments; the reason vocabulary in DR-013
section 4; `docs/READINESS.md`; the handoff.

**Tests**, synthetic only:
- every refusal above;
- decimal decoys ("10%", "EGP 0.1 per share", "0.10") and word decoys ("often", "twenty one", "ten days");
- a footer-only host quote refused;
- `NONE_STATED` with a fractional keyword refused;
- tampering with the text, render or verification;
- non-interactive verification refused;
- `TRANSCRIPT_AMBIGUOUS`;
- an omitted parallel version, TERMS_CONFLICT and `DATE_NOT_COMPARABLE`;
- legacy v1 records read as NOT_RECORDED;
- point-in-time availability.

## 7. For the owner to decide
- **T1:** the transcript methods; verification by the owner only, interactive, labelled OWNER_ASSERTED.
- **T2:** the template and lexicon scope; TERMS_CONFLICT withheld rather than refused.
- **T3:** the nominal multiplier, only for pooled rounding in favour of small holders with n ≤ 20. This reverses D7
  for that case.
- **T4:** which artifact will satisfy COMI's issuer-host linkage and the `ISSUER_AND_CLASS_IN_NOTICE` linkage.
- **Approval:** of the staged scope, and of the `.claude/agents` rule edit.

**Declining any of T1-T3 is safe:** COMI stays NOT_TESTED, and nothing broadens.
