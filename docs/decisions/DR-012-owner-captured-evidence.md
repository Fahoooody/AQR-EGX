# DR-012 Owner-captured EGX notices as calendar evidence (OWNER_CAPTURE, research only)

Status: **APPROVED by the owner as drafted (2026-10-17); IMPLEMENTED and independently reviewed (2026-10-17).** The code is `src/egxlab/ops/owner_capture.py` (`egxlab rules owner-capture`) and `staging/admission_evidence.py::confirm_calendar_row_owner_capture` (`egxlab staging calendar-confirm --owner-capture`). Tests: `tests/unit/test_owner_capture.py` (50 cases). Review record: `docs/evidence/quant_platform_2026-10-16/review_dr012/REVIEW.md` (2 MEDIUM and 4 LOW repaired). The full suite passes: 1937 passed, 4 skipped. **No calendar row has been confirmed by owner capture yet.** Drafted the same day as a
proposal. The owner approved: research-only `VERIFIED_OWNER_CAPTURE`; both `session` and `holiday` confirmations
allowed; captures kept under git-ignored `data/`. No calendar row, record, home or gate changes until the implementation
is reviewed and the owner confirms a row. Background:
- `docs/research/comi_infi_evidence_2026-10-17.md`;
- `docs/research/egx_calendar_owner_capture_and_refresh_2026-10-17.md` (section 1);
- the refused live fetch (`3763792`).

## 1. Context
- **Gate.** `egxlab staging calendar-confirm` (`staging/admission_evidence.py:80-131`) marks a calendar row VERIFIED
  only from archived evidence whose sidecar says `transport: LIVE`. Only the lab's own fetch
  (`rules verify-public --live`) writes that.
- **Refusal.** EGX's server drops automated requests: on 6 Oct and 17 Oct 2026 the robots.txt request was cut
  (`robots_unavailable`), so no EGX page can be fetched live.
- **What depends on it.** The disputed 6 and 8 Oct 2026 rows decide the 49 DATE_CONFLICT issues in
  `research_home_v11_candidate_20261016`, and those issues block close-only research on COMI, INFI and 47 other ISINs.
- **The calendar has two separate roles in the code today:**
  - **Day kind** (`holiday`, `uncertain`, normal or `session_confirmed`) drives research mechanics whatever its
    verification status:
    - `EgxCalendar.next_session` (used by the quote-label rule `collection.label_finding`);
    - gap sessions and masks;
    - session counts.

    Unverified aggregator rows already shape research this way.
  - **Verification** drives two things: the PROVISIONAL label (`EgxCalendar.provisional_reasons`) and admission.
    `calendar_status` (`admission_evidence.py:50-65`) is VERIFIED only when the coverage row and every holiday or
    confirmed-session row are VERIFIED with archived primary evidence (`sha256:`) and no `uncertain` row remains.
    Admission requires that.

## 2. Decision (proposed)
Add a second, clearly separate evidence route for **owner-captured EGX pages**, labelled `OWNER_CAPTURE`. A row it
confirms gets `verification: VERIFIED_OWNER_CAPTURE`, which **counts for research only**:
- **Research.** The confirmed row's **kind** is used, as every row's kind already is. In particular, an `uncertain`
  date becomes `holiday` or `session_confirmed`. The `uncertain` row disappears, so the calendar-CONFLICT reason for
  that date disappears from PROVISIONAL counts.
- **Admission: unchanged.** `calendar_status` keeps treating anything other than `VERIFIED` (LIVE) as not verified.
  The overall calendar therefore stays UNVERIFIED while any row is `VERIFIED_OWNER_CAPTURE`, and every admission or
  recommendation check that needs a VERIFIED calendar still fails. ABSTAIN is unchanged.
- **No disguise.** An OWNER_CAPTURE item can never be labelled, stored or treated as LIVE, by any path.

## 3. The evidence record
- **What the owner saves.** EGX's own page (English or Arabic `egx.com.eg` or `beta.egx.com.eg`): a closure notice,
  a news item announcing a suspension, or the trading calendar. It is saved in a normal browser, without logins and
  without circumventing anything, as a complete web page or "Save as PDF" with the print header showing URL and date.
  Each file is saved once, unedited.
- **Command (later implementation).**
  `egxlab rules owner-capture --rule-id <check id> --file <path> --url <url> --captured-at <ISO-8601 with offset>
  --captured-by <name> --browser <name and version>`.
  - The file is copied, not moved, to `data/verification/owner_captures/<rule_id>/<sha256>.<ext>`, which is
    git-ignored like the rest of `data/` (third-party pages are not committed).
  - Beside it, a sidecar `<sha256>.json` holds:
    - `transport: "OWNER_CAPTURE"`, `rule_id`, `url`, `host`;
    - `captured_at`, `captured_by`, `browser`;
    - `sha256`, `size`, `content_type`;
    - `recorded_at` (the lab's clock), `http_status: null`;
    - `attestation`: "page saved by the owner from the URL above; the lab did not fetch it and cannot prove its
      origin".
- **Append-only.** An existing sha256 is never overwritten; a second capture of the same notice is a second item.
  Nothing under `data/verification/rule_evidence/` (the LIVE archive) is read or written by this route.

## 4. Confirmation rules (`calendar-confirm --owner-capture`, later implementation)
- **Accept** one row only when all of these hold:
  1. the file re-hashes to its sha256, and the sidecar is consistent (name, `rule_id`, `transport: OWNER_CAPTURE`);
  2. `host` is `egx.com.eg` or `beta.egx.com.eg` (with or without `www.`);
  3. the operator's verbatim quote occurs in the page text and names the date (the existing `norm_text`,
     `page_text` and `dates_in` checks);
  4. `kind` is `holiday` (row becomes `holiday`) or `session` (an `uncertain` row becomes `session_confirmed`).

  The row records `verification: VERIFIED_OWNER_CAPTURE` and `primary_source: owner_capture sha256:<sha> <url>
  captured_by=<name> captured_at=<ISO>`, plus the quote.
- **Refuse:**
  - a non-EGX host (secondary news, aggregators, government public-sector decisions);
  - a quote that is missing or does not name the date;
  - a modified file;
  - a sidecar whose transport is anything but OWNER_CAPTURE;
  - an attempt to write `VERIFIED`;
  - `kind: coverage` (an owner capture never verifies the whole-year list);
  - any date supported only by the absence of price bars.

## 5. Effects
- **Shared calendar.** Confirmation rewrites `config/egx_calendar.csv`, which every home reads, as LIVE confirmation
  already does. Each confirmation is one row, with the evidence cited in the row, and the git history of
  `config/egx_calendar.csv` records it.
- **Existing homes: unchanged.** Issues are insert-only and nothing resolves them in place. The calendar fingerprint
  (`EgxCalendar.fingerprint`: the holiday and uncertain sets, coverage and overall status) is part of each series'
  derivation identity. A confirmation changes those sets, so only a **new** home imported afterwards is evaluated under
  the new rows. Old homes stay as historical records.
- **DATE_CONFLICT.** With 8 Oct confirmed closed (and 6 Oct a session) by owner capture, a new import explains the 49
  7-Oct quotes through the adapter's unchanged rule:
  - 12 are already shown to MATCH the 11 Oct close on the read-only snapshot;
  - 37 depend on that bar in the new import.

  They remain PROVISIONAL ("calendar UNVERIFIED"). That label is not read by any research gate, and admission stays
  blocked.
- **What it does not change:**
  - the price-basis gate (RAW needs an official EGX statement);
  - identity (dated REAL versions);
  - source permission (UNDECIDED);
  - staleness, survivorship and publication timestamps;
  - the matrix rules;
  - the eight other calendar discrepancies, which need the separately reviewed calendar refresh.

## 5a. Precedence between routes (added after the independent review of the implementation)
- One row per date.
- An owner capture never changes or contradicts a date that already has a LIVE-VERIFIED row.
- A LIVE confirmation supersedes any non-VERIFIED row for its date (`uncertain`, `holiday` or `session_confirmed`).
- A second owner capture may replace an earlier owner-captured row.
- If the separately proposed calendar correction removes the 6 Oct `uncertain` row first, a later owner `session`
  confirmation for 6 Oct is refused ("no uncertain row"). That is harmless: 6 Oct is then a normal session.

## 6. Risks and limits (stated, not solved)
- The lab cannot prove that a saved page came from the stated URL or was unaltered before saving. The owner's
  attestation is the evidence, which is why the route is limited to research and never satisfies admission.
- A saved page can be outdated or later corrected by EGX. A later capture is a new item, and the row cites the one
  used.
- Arabic and English pages may differ. The quote must come from the saved page itself.

## 7. Implementation plan (only after approval; not started)
1. `rules owner-capture` and `calendar-confirm --owner-capture`, reusing `norm_text`, `page_text`, `dates_in` and the
   CSV rewrite of `confirm_calendar_row`, with a separate evidence root and a separate sidecar validator. The LIVE path
   is not changed.
2. `calendar_status` unchanged in behaviour. A test pins that a `VERIFIED_OWNER_CAPTURE` row keeps the calendar
   UNVERIFIED.
3. Tests (refusal first):
   - each refusal in section 4;
   - an OWNER_CAPTURE sidecar never accepted by the LIVE path, and vice versa;
   - no code path writes `VERIFIED` from an owner capture;
   - an `uncertain` 8 Oct row becomes `holiday` and the label rule then explains a 7-Oct quote, on synthetic data;
   - the admission report stays blocked.
4. Implementation by `egx-implementer` (Sonnet), independent review by `egx-reviewer` (Opus), focused checks, then the
   broad suite once.
5. Only then: the owner saves EGX's 8 Oct notice, confirms 8 Oct (holiday) and 6 Oct (session), and a new home is
   imported, with the owner's go-ahead for that import.

## 8. For the owner to decide
1. Approve, amend or reject this DR (research-only `VERIFIED_OWNER_CAPTURE`).
2. Whether a `session` confirmation (an `uncertain` row becoming `session_confirmed`) may come from an owner capture,
   as proposed, or only `holiday`.
3. Whether captured third-party files may be kept indefinitely under git-ignored `data/` (proposed) or deleted after
   confirmation (not proposed: the row's evidence would then be unverifiable).
