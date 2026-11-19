# T-095 — Reverse API Engineer trial for public EGX disclosures

Status: **DONE (locally, not pushed)** — bounded trial, deterministic replay, adapter, verification and independent review
are complete. RAE runtime adoption is declined; the discovered deterministic feed adapter is adopted on this branch only.
No cloud change, scheduler change, production collector edit, push or paid model usage was made.
Writer: WorkBuddy AI / Tencent Hunyuan Hy, 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-095`   Branch: `task/T-095`   Base: `6ea1b60` (`claude/egx-quant-lab-build-xrej1s`)
Resources: isolated install outside the shared interpreter, a fresh browser profile, public read-only EGX pages,
saved captures in the task output folder, and read-only copies or bridge snapshots of the owner's collector output.
No credentials, signed-in browser sessions, cloud resources or private documents are in scope.

## Why

The owner's collector already calls the EGX Market Watch JSON endpoint directly. This trial asks what an API-discovery
tool adds for **issuer disclosures, announcements and original financial-statement PDFs**: whether it finds a reusable
feed or client contract that is missing from the current acquisition path, and whether the generated client survives a
replay without the interactive discovery session's browser state.

T-094 is a separate cloud deployment task. Historical handoff facts only: its clean task branch is `8eee7d5`, its
approved deployment/upload commit is `0c80d1adb87f90f5e697519350a77dd724a0ba8b`, and deployment awaits a concrete
project, bucket and authentication. Nothing in T-095 touches that work.

## Scope and authority

- Authorized: a small, public, read-only capture of EGX disclosure pages and directly linked original documents, with
  browser and direct requests counted together; reuse of saved responses; isolated installation and a fresh browser
  profile; a deterministic client generated and inspected before any execution; scoped changes on this branch.
- Prohibited: paid model usage, cloud deployment, pushing, changes to production collector files or the scheduler,
  credentials or unrelated browser sessions, access-refusal bypass, CAPTCHA solving, and writing to the owner's
  `outputs/egx_collection_v1`, `data/` or research homes.
- Stop rule: authentication requirement, CAPTCHA or explicit access refusal ends capture for that source. Record
  status and reason; do not rotate identities, headers or networks to continue.
- If a genuine dependency blocks live capture, finish the saved-capture comparison and record the specific evidence
  that remains missing.

## Acceptance

1. Exact upstream revision, licence, release/dependency state and controlled execution mode are recorded.
2. A concrete acquisition gap and same-source comparison are defined against saved AQR evidence.
3. Source responses, original PDFs, hashes, request parameters, statuses and capture clocks are retained with sensitive
   headers redacted; browser and direct requests are counted together.
4. Field agreement and differences are measured: issuer identifiers, bilingual titles, publication timestamp and
   timezone, document identifiers, pagination, PDF URLs, capture clock, duplicates and corrections. Financial figures
   require exact value/sign/currency/unit/period agreement against the original filing; unresolved discrepancies carry
   forward.
5. A generated client, if useful, is inspected before execution and replayed independently of browser/session state.
6. An adoption decision with measured or explicitly unavailable requests, elapsed time, browser dependence, model
   tokens and observed cost is recorded, with a precise next action.
7. Required verification runs through `scripts\verify.ps1` for changed paths; independent review is arranged when
   project rules require it.
8. Bookkeeping records the completed and pending work accurately; only T-095 paths are committed, with identity and
   trailer rules from `AGENTS.md`.

## What was measured

Upstream is pinned at `e3aae749746f076f78f9642d83eeb3c7af9bac44` (`v0.16.0`, 2026-11-15), MIT, Python ≥3.11. Full
upstream, dependency and behaviour notes are in
`outputs/tasks/T-095/TRIAL_NOTES.md` and `outputs/tasks/T-095/upstream/repo`.

The acquisition gap was proven from the saved 2026-11-18 EGX page
(`a36d3ae62bc65b9d484775d80a871bb9104d1f3ffb32697cfa339bd9def5cb2d`, 425,076 bytes): AQR's collector kept **7**
headline titles with no document ID, publication clock or PDF link, while the same bytes embedded **20**
`disclosureNews` records with code, naive `dateStamp`, bilingual headings/content, ISIN, `secId` and bulletin PDF URLs.
All **7/7** saved collector titles matched embedded headings exactly.

A fresh-profile headless browser capture found a reusable public feed:
`POST https://beta.egx.com.eg/api/bff/egx/news-search`, using captured parameters (`secIds=[3,4,5,6,7,8,16]`,
`pageNumber=1`, `pageSize=20`, `dateFrom=2026-10-19`, `dateTo=2026-11-19`, `interval=50`, `count=50`) and the public
`x-egx-bff-request: 1` header. It returned 20 rows, `totalCount=1601`, `totalPages=81`; an independent page-2 replay
returned 20 different rows with first/last codes `298265`/`298243`, proving pagination.

A deterministic client was written and read before both executions. It used no cookie, token or browser state. Page 1
and page 2 returned 200 in **893.9 ms** and **794.6 ms**. Captured feed and replay shared **19/20** codes; for those
19, every measured field (`dateStamp`, both headings, both contents, `isin`, `secId`, `section`, `sectorId`,
`companyName`, `companyNameArabic`, `attachments`) agreed exactly (**0 mismatches**). One old item was replaced by a
new one between the two calls; the feed total moved 1601 → 1602. Byte hashes are therefore not equal and no equality is
claimed.

**Request and time accounting.** Browser: **67** HAR entries (65 EGX, 2 Google Analytics), statuses 61×200/2×204/
2×304, HAR span **14.821 s**, summed browser time **199,618 ms** (overlapping). Direct: 3 bulletin PDF attempts, all
**404**; 2 feed replays, both **200**. Browser + direct source requests = **72**. The saved 18 Nov response was reused
with **0** live requests. The aborted RAE live run made **0** EGX requests in 4m14s. Model tokens are **UNAVAILABLE**
(no RAE result); observed paid cost is **$0.00** because only the free OpenCode model was selected. RAE did make an
out-of-scope global npm install of `agent-browser@0.43.0` despite an isolated copy on PATH.

**Unresolved source observations.** `dateStamp` is naive; the rendered 3:05 PM for saved `15:05:21` is consistent with
Africa/Cairo but the source does not label the zone, so no source-certified `available_at` is claimed. Live page 1 had
repeated ISINs (`EGS691G1C010` ×2, `EGS3G231C011` ×2, `EGS65061C011` ×3); page 2 had four repeated ISINs; the saved
page had duplicate issuers `EGS01071C017`/`EGS07661C019`, code gaps 298202/298212, one uppercase `.PDF`, one Arabic
amendment phrase and a 19/20 Arabic/English `companyName` field swap that the API response does not reproduce. None is
classified as a corrected filing. All 3 linked original bulletin PDF paths returned 404 on the approved host, so no
original PDF was obtained and **financial-figure agreement is UNAVAILABLE** (no value, sign, currency, unit or period
was admitted or compared).

## Adoption decision

**Decline the RAE runtime for recurring AQR collection.** Its live agent produced no client here, its Claude and
OpenCode sessions auto-approve tools, its system prompt tells the model to hard-code captured credentials, and its
live start performed a global npm install. This does not meet the evidence-boundary rules. The reusable skill can be
followed from the pinned clone and the already installed `agent-browser` skill reduces setup, but neither justifies a
runtime dependency.

**Adopt the discovery result** as the smallest deterministic adapter,
`src/egxlab/staging/egx_disclosures.py`, with focused tests in `tests/unit/test_egx_disclosures.py`. It preserves
exact source strings and SHA-256, records request clocks/parameters/status, enforces a 2-second provider floor, refuses
401/403/429/challenge without retry, flags truncation, retains invalid rows and duplicate codes, and sends no
credentials or browser state. No production collector file was touched.

## Checks

| Check | Result | Stamp / reference |
| --- | --- | --- |
| New adapter tests only | PASS (6) | `20261119T130657751Z_398874_6ea1b607` after FAIL `20261119T130621889Z_eadcbb_6ea1b607` |
| Adapter + collector bridge | PASS (39 passed, 2 deselected) | `20261119T130723988Z_77cfdd_6ea1b607` |
| Review fixes + collector bridge | PASS (39 passed, 2 deselected) | `20261119T131431196Z_6aec89_199a42ee` |
| Reviewed code at `938dbc0` | PASS (39 passed, 2 deselected; 1 in-flight task-doc path dirty, code blobs unchanged) | `20261119T131630850Z_215fad_938dbc01` |
| Bookkeeping correction at `bc2347e` | PASS (39 passed, 2 deselected; 1 in-flight task-doc path dirty, code blobs unchanged) | `20261119T132214321Z_ef594b_bc2347e2` |
| Independent review | **APPROVE** after CHANGES_REQUIRED on `199a42e` | reviewer of `199a42e`, then `938dbc0` |

## Evidence paths

- Trial notes and upstream pin: `outputs/tasks/T-095/TRIAL_NOTES.md`, `outputs/tasks/T-095/upstream/repo`
- Isolated installs: `outputs/tasks/T-095/envs/rae`, `outputs/tasks/T-095/envs/agent-browser`
- Fresh-profile HAR, redacted HAR, ledger and response bodies: `outputs/tasks/T-095/capture/manual/`
- Saved-capture parser and result: `outputs/tasks/T-095/capture/analyze_saved.py`, `capture/saved_homepage_disclosures.json`
- Deterministic client and replay metadata: `outputs/tasks/T-095/client/`
- Aborted RAE result: `outputs/tasks/T-095/capture/rae-agent.ndjson`, `rae-agent.stderr.txt`

## Remaining limitations and precise next action

The RAE-generated client and its token/cost report do not exist because the live run was stopped; that remains an
unavailable measurement, not a pass. Original PDFs, financial-figure agreement, source timezone certification and
correction classification also remain unavailable. The adapter is not wired into a scheduler or the owner's collector.

**Next action:** with explicit owner authorization, resolve the approved-host 404 for `/downloads/Bulletins/*.pdf` and
then add one real filing PDF to the adapter's evidence test; no cloud, push, paid model or production collector change
is implied. Until then this branch is locally review-ready, not pushed and not integrated.

