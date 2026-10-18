# DR-013A stage T1 spec: transcripts for image-only captures (lead, 2026-10-18)

**Owner approval (verbatim).** "I approve DR-013A revision 2 as proposed (T1-T3 as recommended); for T4 I will supply
a further linkage artifact. Implement stage T1 first with an independent review."

**Scope: stage T1 only** (DR-013A sections 1, 4, 6 "Stage T1"). Read DR-013A in full first:
`docs/decisions/DR-013A-notice-transcripts-ratio-forms-fractional.md`.
- **Not in scope:** T2 (ratio templates, lexicon, parallel versions), T3 (fractional handling), v2.
- **Do not change:** `event_drop_tests`, `collection.py`, `matrix.py`, the tolerances, tiers, hosts, the calendar,
  masks, admission, any home or the collector.
- **Data:** synthetic tmp fixtures only. Do not record real notices or touch `data/`.

## Reuse
- **`ops/ca_notice.py`:** `_read`, `_append`, `_id` and `_now`; the content-hash append-only JSONL pattern;
  `CaNoticeRefused`, `_verbatim`, `register_issuer`, `record_notice`, `load_registry`, `report` and `main`.
- **`ops/owner_capture.load_owner_capture`:** it re-hashes the capture on every load.
- **`rules_evidence.norm_text` and `dates_in`.**
- **PyMuPDF:** `import pymupdf` (version 1.28.2; `pymupdf.VersionBind`). Render with
  `page.get_pixmap(dpi=DPI, alpha=False)`, then `pix.tobytes("png")`. Keep DPI=150 as a module constant.
  - Renders are byte-identical within one version. Store the version, DPI and settings, and never claim
    identity across versions.

## New `src/egxlab/ops/ca_transcript.py`
**Storage.** Everything goes under `<root>/transcripts/`, where `root` is the ca-notice root (`--root`):
- `transcripts.jsonl` and `verifications.jsonl`, append-only, with a content-hash id per line and tamper refusal on
  load (reuse `_read` and `_append`);
- `text/<text_sha256>.txt`, the UTF-8 bytes exactly as given;
- `render/<render_sha256>.png`.

**`transcribe(...)`** takes root, `source_sha256` (the capture evidence), capture_root, page, language, text_path,
method, method_detail, omitted_regions, completeness_confirmed (bool), produced_by, and an optional supersedes.
- **Capture type:** the capture must load through `load_owner_capture(capture_root, "ca-notice", sha)` and be
  `application/pdf`. Anything else gives `CaNoticeRefused("transcripts are only for captures without usable text
  (PDF)")`.
- **Page:** `1 <= page <= page_count`.
- **`method` must be one of:**
  - `PDF_TEXT_LAYER`: `method_detail` must name the library and version;
  - `OCR`: `method_detail` must give the engine, version, language and settings;
  - `OWNER_TYPED`;
  - `ASSISTANT_VISUAL_READING`: `method_detail` must give the model id.

  The optional `machine_transcript` path is stored as its own text file, and its sha256 is recorded.
- **Text checks:**
  - valid UTF-8, non-empty;
  - `unicodedata.is_normalized("NFC", text)`;
  - no character in U+FB50-U+FDFF or U+FE70-U+FEFF (Arabic presentation forms);
  - it must NOT contain the capture's sidecar URL, after `norm_text` on both sides. This is the print footer, which
    is always omitted.
- **`omitted_regions`** is a subset of `{PRINT_HEADER_FOOTER, SITE_NAVIGATION, CHAT_WIDGET, COOKIE_BANNER,
  IMAGE_WITHOUT_TEXT}` and must include `PRINT_HEADER_FOOTER`.
- **`completeness_confirmed`** must be True. Store the statement text: "the text contains every character of the
  notice region of this page; only the listed categories are omitted".
- **Render:** render the page, store the PNG, and record `render_sha256`, `render_tool` ("PyMuPDF <version>"), dpi
  and `alpha=False`.
- **`supersedes`** must name a current transcript of the same `source_sha256` and page; otherwise it is refused.
- **Sidecar fields:** `schema: ca-transcript/1`, `transcript_id`, `source_sha256`, `rule_id`, page, language,
  `text_sha256`, method, method_detail, `machine_transcript_sha256`, `render_sha256`, render_tool, dpi,
  omitted_regions, completeness, supersedes, `produced_at` (set by the lab) and produced_by.

**`verify_transcript(...)`** takes root, transcript_id, verified_by, `_input` (for tests) and `_isatty` (for tests).
- **Interactive only.** Refused unless `sys.stdin.isatty()` (or the injected `_isatty()`) is True: "verification is
  interactive and owner-only; agents must not run it".
- **The confirmation phrase.** Print the transcript id, the text sha, the render sha and the render path. Then require
  the owner to type exactly `I VERIFY <first 12 chars of transcript_id>`.
- **The record** is appended to `verifications.jsonl`: `schema: ca-verification/1`, `verification_id`, `kind: VERIFY`,
  transcript_id, `text_sha256`, `render_sha256`, `source_sha256`, and the statement ("I compared the whole text with
  render <render_sha256>; it matches the notice region character for character, including numbers, dates and
  clauses"). It also stores `attestation: OWNER_ASSERTED`, `verified_by`, and `verified_at` set by the lab.
- **`revoke_verification`** follows the same interactive rule and appends `kind: REVOKE` with `revokes` and a reason.

**`load_transcript_for_use(root, transcript_id, capture_root)`** is used by every quote check. It refuses, with
precise reasons, when:
- the transcript is unknown;
- the sidecar is tampered (`_read` fails);
- the text file or the render is missing, or its sha doesn't match;
- the capture fails `load_owner_capture`;
- a later transcript supersedes it (`TEXT_BASIS_SUPERSEDED`);
- another current transcript exists for the same source and page (`TRANSCRIPT_AMBIGUOUS`);
- there is no VERIFY without a later REVOKE (`TRANSCRIPT_UNVERIFIED`).

It returns `(meta, verification, normalised_text)`.

## Edits in `ops/ca_notice.py`
**Text basis.**
- `record_notice`, `register_issuer` and their CLIs get a repeatable `--transcript <id>` (the parameter
  `transcripts: list[str] | None`).
- **Without transcripts,** behaviour is exactly as now (`CAPTURE_BYTES`).
- **With transcripts:**
  - each one must load via `load_transcript_for_use`, and its `source_sha256` must equal the record's evidence sha;
  - the capture's `page_text` is NOT used;
  - every quote (linkage, terms, each date, relation, registry) must occur verbatim in at least one listed
    transcript;
  - for each quote, store which transcript matched in `quote_basis`: `{quote_field: {"kind": "TRANSCRIPT",
    "transcript_id", "verification_id", "page"}}`, or `{"kind": "CAPTURE_BYTES"}` when there are no transcripts.
  - The ISIN-in-quote and registry host-in-quote checks run on the same quote text.
- **New fields** in records and registry entries: `quote_basis`, `transcript_ids` and `verification_ids` (frozen), and
  `text_known_at` = max(the lab's `recorded_at`, `verified_at` of every verification used).
- **Schema.** New records get `schema: ca-notice/2`; v1 lines must still load. Registry entries get
  `quote_basis`, `transcript_ids` and `verification_ids` (absent in old entries means CAPTURE_BYTES).

## Edits in `staging/notice_events.py` and `report()`
**`evaluate`** gains an optional `transcript_state` argument (default None, so v1 behaviour is unchanged). It is a
callable or dict that tells, for each transcript_id and verification_id, whether it is still current (not superseded,
not revoked), and the same for registry entries.
- **New results,** checked before the other exclusions:
  - `NOT_TESTED: TEXT_BASIS_SUPERSEDED`, when a record's transcript or verification is no longer current;
  - `NOT_TESTED: REGISTRY_SUPERSEDED`, when the registry entry the record froze is no longer the latest REGISTER for
    its ISIN and host, or its own transcript basis is no longer current.
- Neither may change overlap membership for neighbours. Overlap stays as implemented: any current non-withdrawn
  BONUS, SPLIT or REVERSE_SPLIT.

**`report()`** loads the transcript and verification state from `<root>/transcripts/`. `report.json` lineage adds:
- for each transcript used: its id, text sha, render sha and method;
- each verification id;
- the sha256 of `transcripts.jsonl` and `verifications.jsonl` (null when absent).

## CLI (`egxlab staging ca-notice ...`)
- `transcribe --root --evidence-root --evidence <sha> --page --language --text-file --method --method-detail
  [--machine-transcript-file] --omitted-region (repeatable) --completeness-confirmed --produced-by [--supersedes]`
- `verify-transcript --root --transcript <id> --verified-by`, interactive only.
- `revoke-verification --root --verification <id> --reason --verified-by`, interactive only.
- `record`, `correct`, `withdraw` and `register-issuer` gain a repeatable `--transcript`.

## Docs (the owner approved the `.claude/agents` rule edit as part of DR-013A)
- `docs/WORKER_RULES.md`: append one rule: "Agents never run `egxlab staging ca-notice verify-transcript` or
  `revoke-verification`: transcript verification is the owner's interactive attestation (DR-013A)."
- `.claude/agents/egx-implementer.md`, `egx-reviewer.md`, `egx-code-reviewer.md` and `egx-scout.md`: append the same
  one-line rule. Change nothing else in those files.

## Tests: new `tests/unit/test_ca_transcript.py`, synthetic only
**Fixtures:**
- Make a tiny PDF with `pymupdf`: an image-only page, made by inserting a rendered pixmap of text, so there is no text
  layer.
- Capture it through `owner_capture.capture` into tmp.
- Transcripts go into a tmp root.

**Cover:**
- **Refusals:** non-PDF capture; bad page; empty text; non-NFC; presentation forms; text containing the capture URL;
  missing `PRINT_HEADER_FOOTER`; unknown region; completeness not confirmed; unknown method; missing method_detail.
- **Integrity:** the render is stored, and its sha is recorded and re-verified; tampering with the text file, render,
  sidecar line or verification line is refused.
- **Interactive gate:** non-interactive verify refused; wrong phrase refused; correct phrase writes a VERIFY.
- **Lifecycle:** an unverified transcript refused for record and register; REVOKE makes it unverified again; two
  current transcripts of one page give `TRANSCRIPT_AMBIGUOUS`; supersession works.
- **Quote basis:** a record with a verified transcript succeeds and stores per-quote `quote_basis`; a quote absent from
  the transcript is refused even if present in the capture bytes; a transcript of another capture is refused; a
  registry host quote from the footer (URL) is impossible, because the transcript cannot contain the URL.
- **Evaluation:** `TEXT_BASIS_SUPERSEDED` after supersession or revocation, and `REGISTRY_SUPERSEDED`, through
  `evaluate`; the report lineage contains the transcript hashes.
- **Compatibility:** v1 records and CAPTURE_BYTES paths still behave exactly as before. All 62 existing
  `test_ca_notice.py` tests pass unchanged.

## Checks
`C:\Users\mofah\AppData\Local\egx-py312\Scripts\python.exe -m pytest -q -o addopts="" -p no:cacheprovider` on:
- `tests/unit/test_ca_transcript.py` and `test_ca_notice.py`;
- `test_owner_capture.py`, `test_event_source_selection.py`, `test_collection_adapter.py` and
  `test_staged_panel_pinning.py`.

No full suite (the lead runs it). No commit.

## Do not touch
`collection.py`, `matrix.py`, `quant/*`, `config/egx_calendar.csv`, `data/`, homes, the collector, `CLAUDE.md`,
`docs/APP.md`, `web/src/*`, and `.claude/` other than the four agent files above (`.claude/hooks`, `settings.json`
and `skills` are the owner's WIP).

**Return:** the files changed, the test counts and any deviations. Write a worker note to `dr013a_t1_worker.md` in
this folder.
