# T-023 — Saved question: one optional, append-only conclusion record on the Research destination

Status: **DONE (2026-10-31).** Final code-changing commit `e02d70c` (fourth independent pass: ACCEPT WITH FINDINGS,
0 Blocking / 0 High); full suite PASS at `c185123` (application bytes = `e02d70c`'s). **Locally integrated**
(owner-authorised 2026-10-31) into `claude/egx-quant-lab-build-xrej1s` as the merge commit `3841c26` (parents `6e31b2f`
= T-019 DONE record, `b05c20b` = this branch's REVIEW tip); no path overlap with T-017/T-018/T-019, so no conflict and
no resolution. Post-integration T-023 acceptance, caller and frontend checks PASS on `3841c26` through
`verify.ps1 -ExpectBranch DETACHED` in `AQR-EGX-wt\T-023-check`, imports resolving there. **Not pushed.** Amendment A-1
stands; app-wide read-only sessions and a terminal *Saved questions* panel are deferred to the owner, not acceptance
blockers; the disclosed limitations under *Observations* and *Next action* are kept. Earlier status, kept for the record:
**REVIEW** — implemented, tested (the full suite `PASS`es at the final code state) and reviewed four times by a
reviewer who authored nothing in it; not integrated and not pushed at that point, because the owner integrates (D5). Authorised
for implementation by the owner on 2026-10-31 (chat, verbatim under *Owner
decisions*). The design packet that proposed it stopped at "ready for owner approval before substantial application
coding"; that approval has now been given, and this file is the live record from here on. Its provenance is
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\aqr_product_redesign_20261029\07_implementation\`, which holds the
proposal, the focused review of it and the prototype screen; the packet is read-only to this task.
**References marked "(packet)" or "(outside this repo)" are deliberately not links**: this file now lives under
`docs\tasks\`, where those paths do not resolve, and a link that 404s is exactly the defect the plan review called H4.
The packet root above is where each of them is found.

**This file replaces `T-022-saved-question-slice.md`, which was mis-numbered.** Task id **T-023 checked unused at the
current HEAD** — `docs\tasks\` at `fcef4ed` holds T-001…T-008, T-011, T-016, T-021 and T-022 (no T-009/T-010 file
survives at HEAD, though both were added on some ref); the union of every task file ever *added* on any ref
(`git log --all --diff-filter=A -- docs/tasks/`) is **T-001…T-022**, so T-023 is above the whole register, not merely
above the files present at HEAD; no `task/T-023` branch (the branch list ends at `task/T-022`), no `T-023` in any commit
message (`git log --all --grep=T-023` empty) and no `T-023` string in any tracked file (`git grep -l T-023 HEAD` empty);
`scripts\verify.ps1:38` accepts `^T-\d{3,}$`. The real **T-022 is a different, DONE task** (price-candidate test
portability, `docs\tasks\T-022-price-candidate-test-portability.md`) and is not touched by this proposal, its base or
its worktree.

**Current task ownership, as at 2026-10-31.** The queue's newest item is **T-016** — DONE and integrated locally, which
supersedes T-016's own line 21 ("this repair is the first unfinished, unowned item"). At the base, `docs\tasks\` holds
README plus **T-001…T-008, T-011, T-016, T-021, T-022** (`git ls-tree --name-only HEAD docs/tasks/`) — no T-009/T-010
file survives at HEAD. The four PROPOSED-but-unapproved siblings **T-015, T-017, T-018, T-019** are not in that tree:
each was added as "a file only" on its own verification branch (`task/T-012`, `task/T-017`, `task/T-013`, `task/T-014`
respectively, per `git log --all --diff-filter=A`), which is why they are siblings rather than the queue's next frontier.
T-023 is a new sibling beside them, and unlike them it is a product-design task, not an engine repair. No worktree holds
T-023: `git worktree list` at the base returns 32 entries, one per task id from T-001 through T-022 plus `-check`,
`-base-check`, `-full-check` and `BASE-a699c53-check` variants, and none is T-023. No `task/T-023` branch exists either —
the branch list ends at `task/T-022`.

Writer: **Qoder Desktop / requested model unspecified (session default), since 2026-10-31 12:46 Cairo** — one active
writer, sole code author in this worktree; a reviewer writes only under Review (AGENTS.md, `docs\tasks\README.md`).
Through REVIEW (last state committed at `b05c20b`, clean tree); **integration and the DONE record by Claude Code /
claude-opus-5-5, owner-named integrator, 2026-10-31 19:10 Cairo** — no application code written by it. One active writer.
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-023`   Branch: `task/T-023`
Base: **`fcef4edb97265d82e4369ea360e41510b15a80ca`** — **re-measured at adoption, 2026-10-31 12:45 Cairo**, not
inherited from the proposal. The main checkout is on `claude/egx-quant-lab-build-xrej1s` at that sha with
`git status --porcelain` empty, so the tip had **not** moved again since the proposal's own 11:10 measurement; the
worktree was created from the sha (`git worktree add … -b task/T-023 fcef4ed…`, `git rev-parse HEAD` in it returns the
full sha). Re-checks run at adoption, all clean: `git log --all --grep=T-023` empty, `git grep -l T-023 HEAD` empty, no
`task/T-023` branch before this one, and `git worktree list` = **31** entries, none for T-023 (the proposal said 32;
the count is re-stated from the measurement taken here, and the difference is in a number the proposal never needed to
get right — no T-023 worktree existed under either count). Every task file at HEAD is DONE / ACCEPTED / COMPLETE, so no
other task has an active writer.
The proposal's citation-integrity proof still holds and is what lets the line numbers below be trusted:
`git diff --name-only c286a18 3e00526 -- src web` = **one path**, `src\egxlab\quant\covariance.py` — a file this
proposal neither edits nor cites — while `web/**` is unchanged; and
`git diff --name-only 3e00526 fcef4ed` = **one path**, `docs\tasks\T-016-covariance-labelling-repair.md`, with
`git diff --name-only 3e00526 fcef4ed -- src web` **empty**. **Therefore every application line number cited below,
opened at `fcef4ed`, is the same number verified at `c286a18`** — the two commits between `3e00526` and `fcef4ed` are
bookkeeping only (`git log --oneline 3e00526..fcef4ed` = the two T-016 records). The reuse table and the acceptance
checks were re-opened at the new tip on 2026-10-31 and no citation moved; the identity, API and frontend lines the
independent review verified at `c286a18` are the same bytes here.
Resources: **test-home** (`verify.ps1 -Resources test-home`, `:41`; never `Desktop\AQR-EGX\data`, never
`outputs\egx_collection_v1` — the latter is in `verify.ps1`'s `-ProtectedExternal` default, `:48`). Port **8801** or
another free port, never 8799, never the owner's running app.
Frontend checks: **needed** — `npm ci` inside this worktree's `web\`, then typecheck and the page test, before merging.
**Done at adoption**: `npm ci` in `C:\Users\mofah\Desktop\AQR-EGX-wt\T-023\web` exited 0 and produced this worktree's
own `web\node_modules` (a real directory, not a link — `verify.ps1:268` refuses a linked one for `npm` commands).

## Goal

Ship the one thing D-25(b) added: a **saved question** — an optional, addressable record that holds the question text,
the lens it was asked under, pointers at artefacts that already exist, and a written conclusion with a workflow
disposition and a reason. End-to-end through one representative slice: record class → store → API → address → Research
page → save form. Everything else already approved (the joined dossier, per-artefact as-of, the reference panel as a
navigation object) stays as built or as proposed.

## What is reused, and what is genuinely new

The owner's challenge was: "reuse existing persistence and verified-identity facilities where their contracts fit.
Justify any new resolver, migration, mandatory confirmation field or reference-kind enumeration." Every line below was
opened at `fcef4ed` (and again at `c286a18`, the tip the independent review measured).

| need | reused facility (verified) | new code | why anything new exists at all |
|---|---|---|---|
| append-only typed storage | `docs(kind,id,security_id,as_of,origin,payload,payload_hash,recorded_at)`, `PRIMARY KEY (kind,id)` — `db\schema_001.sql:65-77`; `docs_no_update`/`docs_no_delete` — `:134-137`; `Store.put()` returns `False` for an identical retry and raises `IdempotencyConflict` for the same id with different content — `db\store.py:167-186` | **no storage code** | none. `Store.put` is the single writer and already does retry-safety and conflict detection. |
| `as_of` and `security_id` columns | `put()` reads them out of the payload itself: `payload.get("security_id")` (`store.py:174`) and `as_of_session` as the `as_of` fallback (`store.py:176`) | none | Naming the fields exactly that is free; a `created_at` payload field is **dropped** — `docs.recorded_at` is already `utcnow()` (`store.py:184`). |
| a versioned id | `_default_id()` builds `f"{profile_id}@{version}"` (`store.py:269-276`); campaign records pass `id_field="campaign_id"` explicitly (`research\campaign.py:272`) | `id_field="record_key"` only | `f"{thread_id}@r{revision}"` follows the `@`-suffix precedent instead of inventing a scheme. |
| latest revision per question | `research\memory.py:217-234` — `versions()` (`:217-219`, a `store.query` filtered by `json_extract(payload,'$.entry_key')`), `head()` (`:222-224`) and `heads()` (`:226-234`, read all matching rows, then a Python dict reduce to the highest `version` per `entry_key`) do exactly "latest per key", unindexed | the same two steps, keyed on `$.thread_id` and `revision` | Same pattern, different key name. No new store method, no index. |
| identity resolution | `identity\master.py:253` `resolve(store, text, on_date, …)` → ISIN → ticker → normalised alias → rapidfuzz; `Candidate.match ∈ "isin"\|"ticker"\|"alias"\|"fuzzy"` (`:75`); `ResolutionStatus` (`:64`); `Resolution(security_id,status,candidates,query,on_date,reason)` (`:79-90`) | **~10-line filter inside `research\question.py`** — *not* a new module | `resolve()` already distinguishes *how* it matched. R-35 needs a *policy about which match counts*, which is a filter, not a resolver. The superseded draft's `identity\verified.py` is deleted from this plan. |
| reference shape | `memory.py:264-266` `_refs()` produces `{"kind": …, "id": …, "digest": r.digest()}`; `ResearchMemoryEntry.evidence_refs: list[dict[str,str]]` (class at `:86`, field at `:127`) | the same three fields, one `Literal` for `kind` | A digest-bearing pointer is existing house style. See the enumeration justification below. |
| provenance | `C.Origin` (`contracts.py:31`), the write path's Origin allowlist (`api\app.py:137`), `svc.meta(context, report, notes)` (`api\service.py:86-88`), `Context` already contains `"RESEARCH"` (`api\contracts.py:24`) | none | The record inherits mode/origin/notes plumbing that exists. |
| a persisted question record | **absent.** `LibraryAnswer` is built per response and never written (`api\app.py:229-254`; no `store.put` of it anywhere in `src\egxlab`), and `ResearchMemoryEntry` cannot hold a free-standing question: it requires `proposal_id` plus a machine-derived `observation` that its own module docstring forbids writing by hand ("derived only from the referenced ``ExperimentResult`` or ``ProposalRecord``. It cannot be written by hand, and ``verify`` re-derives it" — `memory.py:10-11`), and pins `scope: Literal["DEVELOPMENT_VALIDATION"]` with the note "final-period content is never memory" (`:100`) — a conclusion drawn on today's lens is excluded by the class itself. (`result_id` *is* optional, `:124` — the superseded draft's "requires a proposal + result" was wrong.) | `SavedQuestion(Record)` in `contracts.py` | This is the one new class, and it is new because nothing persisted exists to extend. |

**Enumeration, justified.** `ref_kind` is a **5-value** `Literal` —
`"report" | "security" | "library" | "memory" | "quant"` — down from the draft's 9, and one *above* the first pass of
this correction, because the evidence for deleting `library_document` turned out to be half true (correction 6). Each
value names one address space that already has ids and an existing accessor, so a pointer
can be checked rather than admired: `report` → `DailyReport` (`pipeline.py:59`) is a `docs` kind read by
`store.query(DailyReport)` (`ui\helpers.py:82-87`) and looked up by `report_id` in `Service._report`
(`api\service.py:115-120`, which raises `NotFound`); `security` → `identity\master.versions_for(store, security_id)`
(`:102`, reads the `security_versions` table); `memory` → a record of the main research store, checked with the existing
one-liner `Store.get(cls, ref_id)` (`store.py:188-190`, `WHERE kind=? AND id=?`) over a fixed name→class map in
`research\question.py` — `ResearchCampaign` (`campaign.py:75`), `EvidencePacket` (`evidence.py:305`),
`ResearchMemoryEntry` (`memory.py:86`) and the four classes `_ID_FIELD` already enumerates (`memory.py:260-261`:
`ProposalRecord`, `ExperimentResult`, `CritiqueRecord`, `TrialRecord`); `library` → the same `Store.get` check against
`LibraryVersion` (`library.py:83`, `version_id` at `:84`); `quant` → `QuantHome`
(`quant\experiments.py:75`, `DB_NAME="quant.sqlite"` `:29`), a **different database**. The set is closed because an
unchecked kind stored forever is a permanently dangling pointer, and the API is the only writer (`api\app.py:135-167`)
so the boundary is real. Dropped from the draft and why: `experiment`/`preset`/`study` collapse into `quant` (they share
one home and one check); `campaign`/`packet` collapse into `memory` (they are classes in that map); `report` already
covers what the draft called `finding` in prose — **there is no `Finding` record class in `src\egxlab`** (the only
symbol is the exception `MeasuredFindingMismatch`, `memory.py:132`), so "finding" stays a printed word for a memory
entry, never a stored kind. The draft's `library_document` survives as **`library`**, re-pointed at what is actually
stored: a `LibraryVersion` — `store.put(version, id_field="version_id")` (`library.py:513`), read back by
`library.versions(store, doc_key)` (`:374-375`) — so the id is a `version_id`, not a `doc_key` and not an *answer*:
`LibraryAnswer` is built per response (`api\contracts.py:844-856`, its `answer` field commented "never composed in this
version") and no `store.put` of it exists anywhere in `src\egxlab`. A pointer at an answer would be a pointer at nothing
(dep. 6). The stored `kind` stays machine-stable
while the UI prints its own words for it (as `_refs()` already keeps class names out of prose). The name `memory` is the
subsystem's name, not the pointer's meaning; it is kept because the accessors, ids and the `docs` kind column all live
there, and the page prints "research record" for it.

**What is load-bearing, stated per safeguard (the independent review asked which are decoration).** The `disposition`
`Literal` is load-bearing for R-36 — it is the only place an eligibility word can be refused before it reaches storage.
The closed kind set is load-bearing for *checkability*: an open kind is a pointer no code can ever verify. The
`match == "isin"` filter is the load-bearing R-35 guard. The 12-character shape pre-gate in front of it is
**defense-in-depth, not the guard itself** — `resolve()` applies its own gate (`master.py:276`), and the two differ only
where `.upper()` changes length (e.g. `ß`), where the pre-gate over-refuses, which is safe but must not be described as
the identity rule. `ref_digest` on each pointer is **provenance hygiene** consistent with `_refs()`
(`memory.py:264-266`) — it records which bytes the pointer was checked against — and is *not* an R-35 requirement; nobody
should defend it later as identity work. The index is the one remaining optional piece and is gated on a measurement
(step 0), not on a guess.

**Confirmation field, rejected — with the evidence that refuted my own first argument.** The draft's mandatory
`confirm: Literal["CONCLUSION_IS_NOT_VALIDATION"]` is **gone**, but not for the reason the corrected draft first gave:
it claimed "`confirm` appears once in the whole API, on `approve`". That is **false** — a grep of `api\contracts.py` finds
five confirmation fields, four of them literals: `QuantRunIn.confirm: Literal["RESEARCH_ONLY"]` (`:456`),
`QuantPresetIn` (`:506`), `QuantStudyIn` (`:523`) and `CandidateActionIn` for `import|verify-raw|reconcile` (`:757`),
plus `ApprovalIn.confirm: bool` (`:357`) consumed at `app.py:351-352`. So the app has **two different shapes** and each
has to be declined on its own terms:
- *The literal token is a scope limiter on execution, not a user acknowledgement.* Every one of the four sits on a model
  whose docstring is about running an engine or changing the data home (`QuantRunIn`: "The engine, panel and parameters
  are validated against the engine's own spec on the server; `confirm` must be the literal RESEARCH_ONLY"), and the
  value it pins is a limit on **what the produced numbers may be used for**. Saving a question executes nothing, computes
  nothing and touches no market data, so there is no result for the token to bound: it would be a checkbox with no
  referent.
- *The `approve` boolean is acknowledgement before granting.* Approving **grants** something — a strategy enters the
  daily report — which is why it is the one place a human tick is load-bearing. A saved conclusion grants nothing (the
  owner's own words: "Saving a conclusion does not validate a strategy or authorise trading"), so a tick would buy
  friction and a false impression of a gate.
What enforces R-36 instead is structural, and stated in the order the reviewer asked for: the `disposition` `Literal`
has no eligibility value, so `"RESEARCH_ONLY"`/`"VERIFIED"` in that field are refused **by the type**; the app already
keeps eligibility *derived and re-checked at the moment of use* rather than stored on a record (`eligibility()` inside
`approve` reads `pk.approvable`/`approvable_reason` from the live status projection, `app.py:354-358`; the ledger checks
eligibility only "for a genuinely new entry", `ops\entry.py:316`), so a stored eligibility word would be a second, stale
copy of a thing the app computes — the conflation R-36 forbids; and the success line carries the effect sentence in the
owner's words, the existing `EntryEffect` pattern (`CANDIDATE_EFFECT`/`ML_EFFECT`/`ENTRY_EFFECT`, `app.py:57-65`, printed
by `_result` `:256-258`). A tick would not stop a reader from over-reading the record; an absent field plus a printed
effect line does the work.

**Migration, rejected by default.** No `schema_005_saved_question.sql` unless step 0 measures a scan cost; see
*Migration implications*.

## Scope

**Editable** —
- `src\egxlab\contracts.py` — add `SavedQuestion` (and its `Ref`) beside the other `Record` subclasses (base at
  `:172-177` — `frozen=True, extra="forbid"`, `schema_version`, `.digest()` at `:176-177`).
- `src\egxlab\research\question.py` — **new, the only new module**: `save()`, `latest()`, `list_latest()`,
  `check_ref()` (with the fixed name→class map behind the `memory` and `library` kinds described above), and the
  ~10-line `verified_join()` filter. This is the only place that opens a writer.
- `src\egxlab\api\contracts.py` — `SavedQuestionIn`, `SavedQuestionRow`, `SavedQuestionList`, `SavedQuestionDetail`
  (all `Model`, `extra="forbid"` — `:30-31`).
- `src\egxlab\api\app.py` — one `SAVE_QUESTION_EFFECT` constant beside `:57-65`, one handler, one `WRITE_ACTIONS`
  entry (`:54-56`), three `ROUTES` entries (`:552+`; read pattern `:595`, write `:608-611`).
- `src\egxlab\api\service.py` — read projection for the three routes (no figure is recomputed).
- `tests\unit\test_saved_question_contract.py`, `test_saved_question_identity.py`, `test_saved_question_store.py`,
  `test_api_saved_question.py` — **new**; existing suites are extended, not replaced
  (`test_api_app.py`, `test_identity_master.py`, `test_store_marketdata.py`, `test_library.py`).
- `web\src\schemas.ts`, `web\src\api.ts` (registry `:80-145`, `api.action` `:123`), `web\src\lib.ts`,
  `web\src\pages\Research.tsx`, `web\src\savedQuestion.test.tsx` (**new**). The `lib.ts` change is **four lines in
  three functions**, and the third is the one a reader would otherwise miss: `q?: string` in `UrlState` (`:83-101`), a
  read in `parseUrl` (`:106-132`) guarded by `ID.test` (`:103`) that falls back to **`invalid`** — which means widening
  its union at `:100` from four names to five, `("report" | "stock" | "series" | "market" | "q")[]`, exactly as `series`
  and `market` were added — and the key in `toSearch`'s one-by-one whitelist (`:134-146`). Without the union change a
  bad `q` is silently dropped, which is the failure R-35 refuses in a different place.
- Evidence for this task under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-023\`.
- `src\egxlab\db\schema_005_saved_question.sql` — **only if** step 0 measures a scan worth an index; otherwise the file
  is not created and `MIGRATIONS` (`store.py:28-29`) stays untouched.

**Read only:** `src\egxlab\identity\master.py` (import from it — the ingest auto-resolve at `:303` is another owner's
contract, and `ingest\csv_import.py:370,421,493` are its callers), `research\memory.py`, `ledger\`, `ops\entry.py`,
`research\campaign.py`, `quant\`, `library.py`, every engine and pipeline module, `fixtures\**` (byte-exact),
`docs\evidence\`, `data\`, `var\`, `backups\`, `secrets\`, `.env`, `outputs\egx_collection_v1`, and this packet's
`03_prototype\**` and `06_validation\**`.
**Out of scope:** the dossier's joined view (R-20 stands; this slice ships the record, not the joined page), the Inbox
as front door, Reference nesting, density per destination, retiring either shell, changing `Campaign` or any persisted
field, changing `resolve()`'s signature or thresholds, quant/ml engines, order routing, collector settings,
CLI/Streamlit parity for the new action, `pages\Library.tsx` routing, and any framework, build, dependency or
state-library change — the slice stays inside react-query + zod + the existing URL helpers.

## Data contract

`SavedQuestion(Record)` — frozen, `extra="forbid"`, money-free, tz-aware datetimes. Twelve payload fields.

| field | type | rule | source |
|---|---|---|---|
| `record_key` | `str` | `f"{thread_id}@r{revision}"`; passed as `put(..., id_field="record_key")` | `store.py:167`, `:269-276` |
| `thread_id` | `str` | `"t_" + content_hash([question, as_of_session.isoformat(), origin.value])[:16]` — the same construction `campaign_id` uses (`"cmp_" + content_hash([title, origin.value, end, now])[:16]`, `research\campaign.py:266`), **less its clock term**, so the hash is stable. Stable across revisions, and derived rather than issued, which is what makes a retry safe (see the note below) | `research\campaign.py:266` |
| `revision` | `int` | ≥ 1; `1` when `amends` is null, else the amended record's `revision + 1`, read inside the same transaction. **Editing writes N+1; it never rewrites N** | `schema_001.sql:134-137`; `memory.py:250-253` (`_append` reads the newest seq and builds N+1 inside `store.tx()`, `:245-255`) |
| `amends` | `str \| None` | the previous `record_key` | `memory.py` `supersedes` |
| `question` | `str` | 1–200 chars, verbatim user text; never auto-filled from a ticker | — |
| `as_of_session` | `date` | the lens the question was asked under; lands in `docs.as_of` with no extra code | `store.py:176` |
| `security_id` | `str \| None` | set **only** when `verified_join` returned a join; lands in `docs.security_id` | `store.py:174` |
| `refs` | `tuple[Ref, …]` | 0–20; each `{ref_kind, ref_id, ref_digest}`, `ref_digest` = `Record.digest()` when checkable, `""` when not | `memory.py:264-266` |
| `conclusion` | `str` | 1–2000 chars, the user's own words | — |
| `disposition` | `Literal["OPEN","ANSWERED","ABANDONED","NOT_ACTIONABLE"]` | **workflow only** (R-36): not `RESEARCH_ONLY`, not `SIGNAL_STUDY_ONLY`, not an approval, not a gate | — |
| `disposition_reason` | `str` | required and ≥ 3 chars for `ABANDONED`/`NOT_ACTIONABLE`; optional otherwise | — |
| `origin` | `C.Origin` | from the session's mode; a demo-home record is a demo record (`REAL` is for identified sources only, `contracts.py:32`) | `app.py:137` |

**Why a derived `thread_id` instead of a client `submission_id`.** The draft carried `submission_id` (the ledger's rule,
`ui\actions.py:50-60`) and issued the question id from client entropy at the same time — which cannot be retry-safe,
because a double-click would draw *new* entropy and write a second identical question. Deriving the id from the
question text, the lens and the origin makes the two collapse: the same content hits the same `(kind,id)`, and
`put()`'s payload-hash comparison (`store.py:177-181` — identical hash ⇒ `return False`, different content ⇒
`IdempotencyConflict`) answers "already recorded". The house precedent for "a restart must not write twice" is
`_append()` (`memory.py:245-255`), and it settles idempotence a **different** way — `store.get()` then early return
(`:247-249`), inside `store.tx()` — so the two mechanisms are not the same thing and are named separately here: this
slice uses `put()`'s hash comparison because its id is derived from content, and the `get`-then-return pattern is
available as the belt-and-braces version of the same guarantee. A ledger fill needs a client
submission id because a *second identical fill is a different fact*; a second identical question is the same fact, so
the content is the key. What is borrowed from `campaign.py:266` is the **shape** of the id, not its inputs: that hash
includes `now.isoformat()`, so re-submitting a campaign title a second later legitimately makes a second campaign, and
nothing clock-like may enter this one. The consequence is stated rather than hidden: **two questions with the same wording, the same
lens and the same origin are one record by design** — an intentionally repeated question must differ in wording or in
the as-of lens, and the UI says "already recorded, showing the existing thread" instead of writing a duplicate.
This is the one place where the review changed the contract rather than the prose.

Dropped from the superseded draft: `report_id` (it is a `report` ref), `created_at` (`docs.recorded_at` is already
`utcnow()` at insert, `store.py:184`), `created_by` (the existing precedent is a parameter that defaults to the literal
string `"owner"` — `research\campaign.py:89` declares it, `:237` supplies the default — so it carries no information in
this single-owner app, and a real author field would need an identity the application does not have), `submission_id`
(replaced by the derived `thread_id` above), and the `as_of` duplicate.

**R-35 in code — the filter.** `verified_join(store, text, on_date) -> tuple[str | None, str]` in
`research\question.py`, returning status `JOINED | AMBIGUOUS | NOT_A_KEY`:

```python
q = (text or "").strip()
if len(q) != 12 or not q.isalnum():
    return None, "NOT_A_KEY"        # a name or ticker is not a key; resolve() is never called
res = master.resolve(store, q, on_date)
if res.status is master.ResolutionStatus.RESOLVED and res.candidates \
        and all(c.match == "isin" for c in res.candidates):
    return res.security_id, "JOINED"
if res.status is master.ResolutionStatus.AMBIGUOUS:
    return None, "AMBIGUOUS"
return None, "NOT_A_KEY"            # incl. a RESOLVED that came from alias/ticker/fuzzy
```

The shape test mirrors `resolve()`'s own ISIN gate (`master.py:276`) so a name or ticker never reaches the resolver,
and the `match == "isin"` filter means even an ISIN-shaped string that misses and then fuzzy-auto-resolves (`:303`,
≥ 99 with ≥ 5 margin) is refused. Two details the review caught and the code keeps: `res.candidates and` is written
out because `all()` over an empty tuple is vacuously true (today `RESOLVED` always carries ≥ 1 candidate — `verdict()`
builds it from the same list, `master.py:267-272` — so the guard is belt-and-braces, not a live defect), and the
pre-gate tests `isalnum()` on the *stripped* text while `resolve()` tests it on `q.upper()` (`:275-276`), which differs only for a
length-changing `upper()` (e.g. `ß` → `SS`); the direction of that difference over-refuses, so it cannot join
something R-35 would forbid. **What changed from the draft:** the draft claimed "a guard test proves the two
never meet" — that claim is false once `resolve()` is reused, because a *shape-passing but unknown* ISIN does fall
through into the fuzzy branch. Acceptance 1 therefore tests the **filter**, not the call graph, and keeps a monkeypatch
test only where it is true (a ticker/name input never calls rapidfuzz).

**Pointer status, stated as behaviour.** A ref is checked at read time where its home is reachable: `report`/`library`/
`security`/`memory` against the main store, `quant` against `QuantHome` **only if one is configured** (`quant\experiments.py:3`,
`:29` — a second database). Unreachable ⇒ `NOT_CHECKED`, printed as "this pointer was not checked because no quant home
is configured". Saving never fails because a second database is absent; showing never implies a check that did not
happen. An `id` that is present but not found ⇒ `NOT_FOUND`, printed. A comparison is referenced as its 2–6 `quant`
experiment refs — `/api/v1/quant/compare` derives on request (`api\quant_view.py:124-128`), so there is no comparison
record and no comparison id to invent.

## API contract

| route | method | model | notes |
|---|---|---|---|
| `/api/v1/questions` | GET | `Envelope[SavedQuestionList]` | latest revision per `thread_id`, newest first (the `heads()` pattern, `memory.py:226-234`); `svc.meta("RESEARCH", report, notes)` |
| `/api/v1/questions/{thread_id}` | GET | `Envelope[SavedQuestionDetail]` | open `thread_id` (+ its revision history); `thread_id` matched against an explicit pattern before any SQL, as `ml_run_detail` does (`app.py:387`) |
| `/api/v1/actions/save-question` | POST | `SavedQuestionIn` → `Envelope[ActionResult]` | `write(A.SavedQuestionIn, …)` (`app.py:135-167`): Origin allowlist `:137`, `x-egx-session` `:139-141`, JSON-only `:142`, `MAX_BODY = 128_000` `:51`, 422 with a plain message `:153-156`. **Not** a claim about hiding anything: `WRITE_ACTIONS` is one constant list (`app.py:55`) returned verbatim (`:186`) and no page reads `write_actions`, so this route advertises `save-question` and refuses only a foreign Origin or a wrong token — see *Amendment A-1* |

Success message: **"Saved as your conclusion. It does not validate a strategy, change any gate, or authorise
trading."** Nothing is computed for these routes — no price, weight or metric is re-derived (R-19 stays unused here).
That sentence is the **service's**, and since the review it is also served rather than echoed: `SavedQuestionRow`
carries `effect_note`, filled from `question_view.SAVED_SENTENCE` in `_row()`, and the page prints it. The alternative —
the page keeping its own copy, as it did at `581f662` — means the words that tell the owner what the record does **not**
do can drift apart in two languages with no check able to see it, which is what Acceptance 3 exists to prevent.
The lock message the app already prints (`uictions.py:24-25`) is reused **in shape, not word for word**: its final
clause — "the same submission id makes the retry safe" — thanks a client token this record does not carry, so for
`save-question` that clause states the derived `thread_id` rule instead. Copying the sentence verbatim would advertise
a field the contract refuses (`extra="forbid"`), which is exactly the kind of drift Acceptance 3 exists to catch.

**Address rule, corrected twice.** Two claims in the draft were checked against `web\src\lib.ts` and one was wrong.
`parseUrl` (`:106-132`) reads **exactly** the keys declared in `UrlState` (`:83-101`: `view`, `report`, `stock`, `h`,
`ws`, `panel`, `series`, `market`, `ui`) — there is no `q` there today, so an unrecognised `?q=…` is **silently
ignored**, not collected as invalid. (`invalid` is a closed union of four names, `:100`:
`("report" | "stock" | "series" | "market")[]`.) Adding `q` is therefore a three-part change, stated as such: a
`q?: string` field, a read in `parseUrl` guarded by `ID.test` **plus a fifth `invalid` member `"q"`** — the precedent
is `series` and `market`, which do exactly this, and `market` is itself an ISIN-bearing key (`:96`) — and a write in
`toSearch` (`:134-146`), which whitelists keys one by one. Scope lists the union line because a `q` that cannot be
reported invalid would repeat the very silence R-35 refuses. The `record_key` cannot go in the address anyway: `ID` is
`/^[A-Za-z0-9._:-]{1,80}$/` (`:103`) and `record_key` contains `@`, so the address carries **`thread_id`** (`t_` + 16
hex, which passes) and the detail view lists revisions; deep-linking a specific revision is out of scope. Finally the
link must use `go(patch, push=true)` (`web\src\App.tsx:109-116` is the only push/replace branch) or it is not
backable — the draft did not say so.

## Migration implications

1. **Schema: none by default.** The record rides `docs`; `MIGRATIONS` (`store.py:28-29`) and `migrate()` (`:112-120`,
   which records each applied name in `schema_migrations`) stay unchanged, so `Store.migrate()` is a no-op and every
   existing home opens without a step. This is the
   answer to "one additive record", and it is why the design uses `docs` rather than a table.
2. **If step 0 shows a scan cost that matters**, `schema_005_saved_question.sql` adds one expression index and nothing
   else — `CREATE INDEX IF NOT EXISTS ix_docs_question ON docs(json_extract(payload,'$.thread_id'))` — no table, no
   ALTER, no data copy, one line appended to `MIGRATIONS`. Existing `docs` indexes
   (`ix_docs_kind_asof`, `ix_docs_kind_sec`, `schema_001.sql:75-77`) serve `as_of` and `security_id` listing today;
   the `heads()` precedent runs unindexed (`memory.py:226-234` — a full `store.query` plus a Python reduce).
3. **No persisted field changes meaning.** `ResearchCampaign`, `SecurityVersion`, `MarketSecurityCard`,
   `StagingSeriesRow` untouched (R-35, and the brief's boundary). **No backfill:** empty for every existing home on
   first open, which is the point of additive.
4. **Deleting is not available and is not faked.** `docs_no_delete` (`schema_001.sql:136-137`) means the interface
   cannot remove a saved question; `ABANDONED` is the workflow answer. Erasure (adjacent to D-21) needs a new owner
   decision and a new design — recorded so it is not discovered as a surprise.
5. **The quarantine table is not used, deliberately.** `identity\master.resolve_or_quarantine()` (`:310`) files
   *ingest observations* into `quarantine` (`schema_001.sql:79-87`). A user's unresolved pointer is not an ingest
   observation; it stays printed on the record. Routing it there would mislabel a design state as an ingest defect.
6. **Reversibility:** one worktree, no data migration, so revert = remove the code; the rows stay as a `docs` kind the
   reverted app never asks for by class name (`Store.query` selects `kind = cls.__name__`, `store.py:192-196`), so they
   are inert. Say this in the final commit message.
7. **Two stores, one record.** `quant` refs are cross-database (`quant\experiments.py:3`); if the quant folder moves,
   old pointers become `NOT_CHECKED`, never wrong.

## Acceptance

- [x] **0. Measure the data before any UI claim.** In a test-home seeded from the existing demo fixtures, count:
  `security_versions` rows with non-null `isin`; how many `security_id`s in the newest stored `DailyReport` resolve
  through it; how many collide. **Measured 2026-10-31 11:09:54 UTC**, which replaces the **UNKNOWN** this packet
  originally recorded: 12 `security_versions`, all 12 with a non-null `isin`, 8 distinct `security_id` (each with one),
  8 distinct `isin`, **0 `isin` shared by more than one `security_id`**; the newest report
  `rep_a3de0843b0f05e37bd68` (`as_of_session` 2025-08-18, origin `DEMO`) carries 8 distinct `security_id`, all 8 valid on
  its own lens, and all 8 come back `JOINED` through `verified_join` (`AMBIGUOUS` 0, `NOT_A_KEY` 0). So a demo-coverage
  claim is now made, and it is made only about the demo home. — proved by: stamped artifact
  `outputs\tasks\T-023\IDENTITY_COVERAGE.md` from `runs\20261031T110954403Z_ecb6dc_baeb33f6` (`PASS`, exit 0, a script
  in the task folder run against a temp store it deleted).
- [x] **1. The filter refuses what the resolver would accept.** Six cases, each asserted on real `resolve()` output:
  (a) a ticker and a name input both return `NOT_A_KEY`, and a monkeypatched `rapidfuzz.process.extract` that raises
  proves the resolver is never entered for them; (b) a fixture whose alias scores ≥ 99 with a ≥ 5 margin — where
  `resolve()` returns `RESOLVED` — still returns `NOT_A_KEY` from `verified_join`; (c) **two distinct `security_id`s
  sharing one `isin`** return `AMBIGUOUS` and join nothing (`resolve()`'s `verdict()` de-duplicates by `security_id`,
  `master.py:268`, so this is the only way an ISIN can be ambiguous); (d) **two date-versions of the *same*
  `security_id` sharing one `isin` return `JOINED`, not `AMBIGUOUS`** — a versioned history is not a collision, and a
  filter that treated it as one would refuse every legitimate join; (e) a 12-character input of **Arabic-Indic digits**
  — `str.isalnum()` accepts it, so the shape pre-gate lets it through to the ladder, and the `match == "isin"` filter
  must still return `NOT_A_KEY` (this repo already has a documented Arabic-Indic digit trap, so this is a live case, not
  a hypothetical); (f) a single exact-ISIN security returns `JOINED` with that `security_id`. — proved by:
  `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\verify.ps1 -Task T-023
  -CommandLine "python -m pytest tests/unit/test_saved_question_identity.py -rfEsxX -p no:randomly"`
- [x] **2. Append-only revisions, idempotent retry, no rewrite.** Saving the same content twice writes one row and the
  second answer says it is already recorded; amending writes `@r2` and leaves `@r1` readable; a direct `UPDATE` and a
  `DELETE` on the row are refused by the trigger; `list_latest` returns `@r2` and not `@r1`. — proved by: `-Task T-023
  -CommandLine "python -m pytest tests/unit/test_saved_question_store.py -rfEsxX -p no:randomly"`
- [x] **3. The contract rejects what R-36 forbids.** `extra="forbid"` on every new model; `disposition` refuses
  `"RESEARCH_ONLY"` and `"VERIFIED"` with a message naming the register mix; `ABANDONED` without a reason is refused;
  more than 20 refs refused; a 201-char question refused; an unknown `ref_kind` refused with the accepted five
  printed; `security_id` refused when it is not the value `verified_join` would return. — proved by: `-Task T-023
  -CommandLine "python -m pytest tests/unit/test_saved_question_contract.py -rfEsxX -p no:randomly"`
- [x] **4. The routes behave like the app's other routes.** 403 on a foreign Origin and on a wrong session token; 415
  non-JSON; 413 above `MAX_BODY`; 422 with a plain message on an unknown field; `save-question` present in
  `Session.write_actions` (`api\contracts.py:961` at HEAD; `:881` at the base this clause was written against, and the +80
  lines are this slice's own additions) ~~and absent-button for a read-only session~~; the success message
  contains the "does not validate a strategy … authorise trading" sentence; a malformed `thread_id` 404s before SQL;
  a `quant` ref with no quant home reads back `NOT_CHECKED`, not `NOT_FOUND`. — proved by: `-Task T-023
  -CommandLine "python -m pytest tests/unit/test_api_saved_question.py -rfEsxX -p no:randomly"`
  **This box is ticked for every clause except one, and that one is not silently dropped**: the struck clause above is
  quoted verbatim from the acceptance as written, and it describes behavior that was never implemented and is not
  tested. It is carried as **Amendment A-1** below; the independent reviewer assessed that amendment on 2026-10-31 and
  accepted it with two wording changes, so **finding H-A is closed on that ruling once the full-suite re-run at the final
  commit is stamped PASS** — it stays open until then, and this box does not close the finding by itself. Nothing in this
  box or in A-1 rests on the two 403s: those are Origin and session-token
  checks, and they are not read-only permissions.
- [x] **5. The frontend compiles and the page shows the states.** A `Saved questions` section: the list, one open
  record (question · as-of · the security join printed with **its** vocabulary — `JOINED`/`AMBIGUOUS`/`NOT_A_KEY`, from
  `verified_join` — and each pointer printed with **its** vocabulary — `RESOLVED`/`NOT_FOUND`/`NOT_CHECKED`, from
  `check_ref`; the two are never merged into one badge · conclusion · disposition + reason · the effect sentence ·
  revision history), and an empty state that names the condition and links to at least two other destinations.
  `?view=research&q=<thread_id>` deep-links, survives reload
  and Back, and a `record_key` with `@` in `q` is reported invalid rather than silently dropped. — proved by:
  `-Task T-023 -CommandLine "npm --prefix web run typecheck"` then `-Task T-023 -CommandLine "npm --prefix web test --
  src/savedQuestion.test.tsx"` (after `npm ci` in `web\`, in this worktree)
  **Both named proofs are stamped PASS** (13:11:28 and 13:11:51 UTC, `e2e9b6e6` + dirty; 18 tests, and the whole frontend
  suite 352 passed at 13:12:22), re-stamped after the repair below (13:57:19 and 13:56:58, 19 tests).
  **The live-browser half is now run, and it is what closes this box**: 52/52 interaction checks over 11 steps on the
  served page at `http://127.0.0.1:8801` — a spare port, the owner's 8799 never touched — against a throwaway test home
  seeded by the stamped `demo --replay 3` run at 13:58:26, which held zero saved questions when the session began. Every
  clause the jsdom run could only assert at the URL layer was done as an interaction: a mouse click on *Save this
  question* opened the thread the service named in its message; a click on the list row put `q=<thread_id>` in the
  address; the browser's Back returned to a URL without one; a cold reload of `?ui=simple&view=research&q=<thread_id>`
  re-printed both status lines and the revision history; `q=<thread_id>%40r2` printed the invalid-address announcement,
  loaded no record, and sent **no** detail request (counted on the network, not inferred). The empty state, the local
  refusal before any request left the page, the identical retry answering `Already recorded as t_…@r1` with one revision
  row, the ambiguous join, the `Not found` / `Not checked` pointers, and 390 px with nothing clipped are each in the
  ledger with expected beside actual, and nine screenshots show the same page. Reading those screenshots found one defect
  no static check could see — see *Observations*, "· pinned nothing pinned" — which was fixed test-first and re-rendered.
- [x] **6. Nothing existing got worse.** `test_api_app.py`, `test_identity_master.py`, `test_store_marketdata.py`,
  `test_library.py`, the research and market suites pass unchanged; the default suite runs once at the end and is
  compared by junit node-id against a base run of the same commit, reporting counts rather than prose. No frozen
  artifact is touched and no live home is written (T-022's guard `test_default_suite_isolation.py` stays green). —
  proved by: `-Task T-023 -CommandLine "python -m pytest tests -rfEsxX -p no:randomly"` plus artifact
  `outputs\tasks\T-023\FULL_SUITE_COMPARISON.md`
  — **done at 16:41:57 UTC**, stamp `runs\20261031T161109085Z_804265_c185123b`: `PASS` (exit 0), 3057 identities,
  3048 passed, **0 failed, 0 errors**, 4 skipped, 5 xfailed, 29 deselected, 1 warning, 1842.00 s, clean tree, and
  against the base `baeb33f6` run **+109 identities / 0 removed / 0 outcome changes**, all 109 added passing, with the
  four named skips and five named xfails unchanged and `ignored_protected` empty. The guard named in this clause,
  `test_default_suite_isolation.py`, is among the unchanged shared identities.
- [x] **7. Separate review of the tested commit** by a reviewer who authored nothing in it, Blocking/High resolved
  before DONE. A worker may not mark this consequential task DONE alone (`docs\tasks\README.md:19`).
  — **four passes**, in *Review*: the plan review (4 High, all dispositioned), the implementation review of `87f1ab7`
  (**H-A opened**), the scope re-review (**A-1 accepted with changes**), and the confirmation on `e02d70c`
  (**ACCEPT WITH FINDINGS**, 0 Blocking / 0 High). Every reviewer read the code, the stamps and the render artifacts and
  **none of them executed a check** — each says so in its own row — so their verdicts are independent readings of the
  evidence, not reproductions of it; reproduction is what the stamps are for. No Blocking or High finding remains open,
  and this box is ticked against that record rather than against a DONE the worker cannot grant itself.

## Amendment A-1, proposed and assessed (the read-only-session clause of Acceptance 4)

**Status: assessed, and its one condition is now met. The independent reviewer ruled on 2026-10-31: accept A-1 *with
changes*, and finding H-A closes only once the two wording changes below are in place **and** the scheduled full-suite
re-run passes at the final commit — the assessment by itself was not the closure, and saying "closes on this assessment"
as an earlier draft of this paragraph did read as closure where none existed. That stamp now exists:
`runs\20261031T161109085Z_804265_c185123b\stamp.json`, `PASS` (exit 0), 3057 identities, 0 failed, 0 errors, clean tree,
whose application bytes are `e02d70c`'s. The fourth review confirmed in writing that this stamp was H-A's only unmet
condition and that no second one was added, so H-A is recorded **closed** on the reviewer's own stated rule plus that
stamped result — not on this worker's judgement of either. What the worker still may not do is mark the task DONE
(`docs\tasks\README.md:19`), and the owner integrates, so the Status is **REVIEW**.**

The third review (`4f28886`, *Review* table) then checked this contingency specifically and found **no second unmet
condition**: both wording changes are in place as written below, and no surviving sentence in this file implies that the
Origin and token checks establish a read-only permission. What it did add is the rule that binds the remaining condition
to the right commit: any code change arising from review rebinds which commit the full-suite stamp must describe. That
is why the suite run started at `1569a17` was stopped when F-01 turned out to change application code — see the
"NO RESULT" row in *Checks* — and why the run recorded below is the one H-A's closure depends on.

The acceptance clause, quoted as written: *"…`save-question` present in `Session.write_actions`
(`api\contracts.py:881`) and absent-button for a read-only session…"* — the line number is the base's, where it was
`881`; this slice's own +80 additions to that file move it to `961` at HEAD, and the tick above cites the current line.
The second half was ticked at `87f1ab7` although
neither the page nor any test implements it, and the test that comes closest said so in its own docstring while the
acceptance box did not. That is a verification claim pointing at a proof that does not exist, and the independent review
named it correctly as **H-A**.

Why the clause is inapplicable to the application as it stands, measured at `87f1ab7`:

- there is no read-only session to detect. `WRITE_ACTIONS` is one constant list (`api\app.py:55`) returned verbatim in
  every session (`api\app.py:186`); no code path produces a shorter one, and no mode flag narrows it;
- there is no consumer to feed. `write_actions` is declared in the browser schema (`web\src\schemas.ts:43`) and appears
  nowhere in `web\src` outside test fixtures, so no page in the application hides or shows a control from it today;
- the refusals that do exist are `403` on a foreign Origin and on a wrong session token (`api\app.py:139-142`). Those
  checks are not read-only permissions and are not offered here as evidence of any.

So implementing the clause would mean inventing a permission model — a state the server can never answer for, and one
page reading a field no other page reads. **The authority that rules that out is this round's owner scope decision**,
quoted as given: *"do not introduce read-only sessions or a new permission system in this task. Treat the read-only-session
acceptance clause as a proposed acceptance amendment, not an implemented capability."* The reviewer's own search for an
existing facility found none that fits: `Session.mode` marks demo versus real provenance, not a write gate;
`Store.open_readonly` is an internal read handle; `permission_basis`/`_by`/`_at` (`contracts.py:874-876`) belong to the
collector-bridge model rather than to sessions. The repository's rule against machinery for scenarios that cannot happen
points the same way. *(This paragraph originally rested the ruling on the owner's instruction to reuse existing
facilities, which the reviewer correctly identified as an identity-mapping instruction generalised out of its context;
the attribution is the owner's scope decision now, and the reuse argument is left as a secondary observation.)*

**What is proposed instead**, as an amendment and not a quiet deletion:

1. Acceptance 4 keeps the clause struck above, with this section attached, so the original wording stays readable and
   its disposition is auditable;
2. the capability the clause assumed, app-wide read-only sessions, is named here as **outside this slice** and is
   **deferred to the owner** rather than retired: nothing existing is removed, because nothing existing was ever built.
   **And the narrow option is closed, not merely declined**: if the app ever grows read-only sessions, the gate must be
   the generic one — the list is a data-driven answer over all thirteen write actions (`api\app.py:55`), so a
   saved-question-only carve-out would leave a session advertised as read-only still offering *approve-strategy*,
   *record-fill*, *ml-run* and the rest. That would be actively misleading, and a follow-up must not implement it as a
   shortcut;
3. what the slice does prove about permissions is stated plainly: a foreign Origin and a wrong session token are refused
   before the record is written, and `save-question` is advertised by the session.

**The reviewer's answer, recorded** (2026-10-31, the scope re-review): A-1 is **sound, not merely convenient** — the
factual base was re-derived on source independently, the `[x]` plus strikethrough plus verbatim clause was judged "the
carve-out in the right form", and the two changes it asked for are the attribution and the narrow-gate constraint above.
It also ruled the page-specific gate **wrong** rather than optional, which is why that sentence now says so.

## Backend dependencies, named

| # | dependency | status at `fcef4ed` | consequence |
|---|---|---|---|
| 1 | verified-only identity resolution | `resolve()` is text-first with fuzzy auto-resolve (`master.py:253,:303`); no `verified_only` parameter exists | ~10-line filter in `research\question.py`; `master.py` stays read-only |
| 2 | `isin` on the served report security | absent from the report payload — `_brief()` builds `CardBrief(security_id,ticker,name_en,name_ar,…)` (`api\service.py:133-148`, `web\src\schemas.ts:59`) with no `isin`; the market side requires it and has no `security_id` (`schemas.ts:806`, `:823`) | the join is resolved at read time from `security_versions` (`ix_secv_isin`, `schema_001.sql:35`); if step 0 finds no coverage, every security pointer comes back `NOT_A_KEY` and the slice still ships — the page prints that, it does not upgrade it to a join. **Step 0 found coverage on the demo home** (8 of 8 keys `JOINED`, 0 collisions), so the branch is discharged there; it says nothing about a real home, which remains unmeasured |
| 3 | a persisted comparison artefact | absent — `/quant/compare` derives (`api\quant_view.py:124-128`) | a comparison = 2–6 `quant` refs + the method note; a persisted comparison id is a separate later decision |
| 4 | cross-store id checking | present but separate (`quant\experiments.py:3,:29,:75`) | `NOT_CHECKED` is required in the contract and on the page |
| 5 | erasure of a saved record | impossible by design (`schema_001.sql:134-137`) | `ABANDONED` answers it; erasure needs an owner decision |
| 6 | a persisted library **answer** | absent — `library_ask` says so itself, "Cited passages only… no model is called and nothing is stored" (`api\app.py:229-230`), and `LibraryAnswer` (`api\contracts.py:844-856`; `answer` is "never composed in this version") has no `store.put` anywhere, while a library **document version** *is* persisted (`library.py:513`, `id_field="version_id"`, read at `:374-375`) | the kind is `library` and points at a `version_id`; citing an answer is not deferred, it is outside the contract — there is nothing to cite |
| 7 | CLI/Streamlit parity for the new action | `_with_writer` exists (`ui\actions.py:50-60,63-70`) | **deferred**; the API is the only writer, and the gap is recorded rather than papered over |
| 8 | security / listing / series distinction preservation | staging already models it — `StagingSeriesRow(series_id,symbol,isin,listing_status,identity_flag)` (`api\contracts.py:681,:690,:693`), `instrument_type_basis` defaults `"UNRESOLVED"` (`schemas.ts:808`) | no new field; the record points at `security` ids and never merges a report security with a staged series — the frontend already refuses this (`terminal\context.tsx:13-20`) |

## Screen drift (prototype ↔ contract)

The focused review found the screen and the contract disagreeing (finding H3), and named the reason it matters:
**this proposal protects `03_prototype\**` from the implementer while citing the screen as behaviour spec.** The
prototype is this packet's own artefact, so the drift was *repaired in the screen* — inside the brief, which authorises
"a small prototype extension … where needed to clarify behaviour" — and the list is kept anyway, because the render
evidence is stale until re-published and because two contract states remain unexhibited.

| # | What the screen showed | What the contract says | Disposition |
|---|---|---|---|
| 1 | a mandatory **Confirmation** checkbox, `value="CONCLUSION_IS_NOT_VALIDATION"` | no `confirm` field: all five app `confirm` fields guard a call that executes or grants (`api\contracts.py:357,:456,:506,:523,:757`) and this one does neither | **Repaired.** The checkbox is gone; the effect is a line on the commit bar — `0 gates touched` plus "nothing on this form computes a number, opens an approval or authorises a trade" — and the reason is printed under the form. |
| 2 | nine kinds offered to the user (`experiment · preset · study · campaign · finding · packet · library_document · report · security`) | five kinds, each pinned to an existing address space | **Repaired.** The help now lists `report · security · library · memory · quant` as stored values, with "an unknown kind is refused (422), not defaulted". |
| 3 | a record addressed `q_…@r2` in the URL | `ID` (`web\src\lib.ts:103`) excludes `@`, so the address carries **`thread_id`** and the detail view lists revisions | **Repaired.** The page address line and the error-state copy now speak of the thread; `record_key` (`t_…@r2`) appears only as the record's own key. |
| 4 | "Saved by · fahd" | no author field: `created_by` was dropped (campaign's own default at `research\campaign.py:237` is `"owner"`, the field at `:89` has none), and the write path attributes a session, not a name | **Repaired.** Replaced by **Recorded when** and a new **Revisions** line; no name is printed as the record's author. |
| 5 | `cmp-e77-e71` presented as an identifier of a stored reference | no comparison is persisted (`api\quant_view.py:124-128` derives 2–6 ids) | **Repaired.** The row reads "the pair e-77 + e-71 — **no stored id**", status `derived · nothing checked`, and `?artefact=cmp-e77-e71` is labelled *Compare's proposed address*, explicitly "an address, not a field of this record". |
| 6 | one five-value status list (`joined / derived / not joined / not checkable / refused`) that mapped to **none** of the contract's values | two vocabularies: join `JOINED\|AMBIGUOUS\|NOT_A_KEY`, pointer check `RESOLVED\|NOT_FOUND\|NOT_CHECKED` | **Repaired.** Each status cell is prefixed with the vocabulary it belongs to (`join`, `check`, `derived`, `not stored`), the legend now lists both vocabularies with the contract's own values and says which this fixture shows, and the sparse note distinguishes `not checked` from `not found` from `refused`. |
| 7 | four reference rows, none of them a report | `report` is one of the five kinds and the most-used pointer in the app | **Repaired.** A `report 9c41` row was added to the table **and** the mobile list mirror (six rows on both sides — the parity gate compares the row count and the set of link targets, not the sentences, since a table row and a card are different shapes by design: `RENDER.md` §9), which also gives the refused announcement a printed alternative. |
| 8 | links to `07_implementation/T-022-saved-question-slice.md`, a file this correction removed | — | **Repaired in the screen; `RENDER.md`'s three forward links re-pointed.** Its earlier "86 links · 0 missing" is superseded by the run recorded under **Verification re-run** below: **31 files · 106 relative links · 0 missing**. |
| 9 | `AMBIGUOUS` and a checked-`NOT_FOUND` pointer **never appear** | both are producible and required by the contract | **Recorded, not faked.** The fixture has no two securities sharing an ISIN and no dangling id, so showing either would make the record's own contents untrue. Both are named in the legend as values the grammar allows; exhibiting them is Acceptance 5's job on the real page. |
| 10 | `library` and `memory` kinds have **no row** | both are valid kinds | **Recorded.** The fixture's question points at a report, a security and two quant runs; the two unused kinds appear in the legend and the form's help only. |

**Render consequence, and the re-render.** `question.html` changed after its earlier 61 published runs, so those runs
described markup that no longer exists. The screen was re-rendered — 48 grid + 8 state/control + 5 as-of runs against
the same `aqr.css` anchor (`work/sq_final6`, `work/sq_state5`, `work/sq_asof4`: **61 runs, 0 flagged, 0 console
logs**), and six PNGs were read rather than measured. The ten-screen matrix is untouched, because nothing in it changed.

**A defect the repairs introduced, caught only by rendering.** Rewriting the references field made its second line wrap
at 390 px, so the read-only `<textarea>` clipped vertically again — the same defect class `RENDER.md` §5 item 7 records
as previously fixed (`q-refs scrollHeight 117 > clientHeight 95` in three runs of `work/sq_state3`). The content was
re-broken into three short lines; `clipped=[]` at 1440, 1024 and 390 in the published runs. The aggregator's own
expectations were wrong twice on the way (a stale 5-row count, and a parity check that compared a visibility-filtered
table count against an unfiltered list count and so fired at every narrow run); both are corrected in
`work/sq_agg.cjs` and disclosed in `RENDER.md` §9 rather than quietly fixed.

**Verification re-run (31 October), after the last edit to the screen.**

```
node work/tools/static_check.cjs                                        → 10 files · 0 FAIL · 2 warn
node work/tools/static_check.cjs --file …/saved-question/question.html   → 1 files · 0 FAIL · 0 warn
node work/tools/arith_check.cjs                                         → arithmetic checks: 33 ok, 0 FAIL
node work/links_check.cjs                                               → 31 files · 106 relative links · 0 missing
```

Evidence currency measured from the filesystem: `question.html` 2026-10-31 11:37:18 +0200; newest published run file
11:38:48 (`sq_final6`), 11:39:00 (`sq_state5`), 11:39:08 (`sq_asof4`); `aqr.css` unchanged since 2026-10-29 23:03:29
+0200. **No check in this section was run against the application repository** — the acceptance checks below are what
the implementer runs there, through `scripts\verify.ps1`.

## Capability preservation

Nothing is retired by this slice. Kept as built: the terminal and its panels (`terminal\registry.tsx:25-52`), the typed
selection model, campaigns, findings, ML and quant workbenches on `pages\Research.tsx`, the library and its ask route,
market and staging views, ledger entries, saved layouts (`api\layouts.py`). Touch-points with existing behaviour are two
**additive registrations** (`WRITE_ACTIONS`, `ROUTES`) and three **field additions** (`UrlState.q`, the zod mirrors, the
api methods), all inert until used. Rejected alternative, recorded so it is not re-litigated: a layouts-style mutable
JSON file (`api\layouts.py:17-19,:45-67`, `svc.meta("PREFERENCES")` at `app.py:365-369`) — a conclusion is evidence
about reasoning, not an interface preference, and a mutable file would let an amendment overwrite history. Explicit
deferrals, each a visible decision: persisted comparison ids (dep. 3), record erasure (dep. 5), CLI parity (dep. 7), the
joined dossier view (R-20, until dep. 2 resolves), and per-revision deep links.

## Owner decisions

- 2026-10-31 (owner, chat) — **authorisation to implement this slice**, verbatim in the operative clauses: "Authorise
  implementation of the corrected T-023 saved-question slice … Read REVIEW_T-023.md and its dispositions first.
  Recheck the actual repository HEAD, task-ID availability and active ownership before creating the task branch/worktree.
  Do not assume fcef4ed is still current. Implement only this bounded slice: Reuse existing persistence and
  identity facilities. Keep workflow status, research eligibility and investment validation separate. Preserve
  security/listing/series identity distinctions. Never silently join records through ticker/name similarity. Do not add
  the previously rejected migration, resolver or confirmation protocol without demonstrated necessity. … Use the task's
  acceptance criteria, meaningful regression tests and verify.ps1. Planned outputs are expectations—not evidence that
  checks ran. Inspect the rendered frontend with isolated synthetic resources. Verify saving, reopening, addressing and
  displaying the record, including missing, ambiguous and refused references. Test actual interactions rather than
  relying solely on static checks or screenshots. Follow the existing frontend dependency and worktree rules. Have a
  separate reviewer inspect the final code-changing commit and confirm closure of the plan review's major findings.
  Record actual reviewer participation, remaining limitations and all verification stamps. Resolve substantive findings
  with focused rechecks. Do not redesign the rest of the app, change quantitative methods, touch production stores or
  collector settings, integrate or push. Checkpoint after meaningful progress. Stop at REVIEW with the tested commit,
  independent verdict, representative screenshots and integration recommendation."
  Two clauses change the packet's framing: the file is now a live task (not a proposal), and the acceptance checks are
  now **run**, not merely stated. "Do not integrate or push" stands, so this task ends at `Status: REVIEW`.
- 2026-10-30 (owner, chat) — the authority for this task, verbatim and in full at
  `DECISIONS.md` (packet) §2.0: "I choose D-25 option (b): retain the object-first navigation and add a
  lightweight, optional saved-question record linking evidence, experiments, comparisons and a written conclusion. For
  D-20, use an explicit identity mapping, reusing the existing identity system where suitable… Use verified
  identifiers; never silently join records through fuzzy names or tickers. Ambiguous mappings remain unresolved.
  Separate the question's workflow status and conclusion from research-eligibility labels. Saving a conclusion does not
  validate a strategy or authorise trading… Prepare one bounded implementation task for a representative end-to-end
  slice… Do not turn this into a framework rewrite or a full-product implementation task."
- 2026-10-31 (owner, chat) — the correction this file answers: "T-022 already exists and is DONE for test portability.
  Find an unused task ID; rename and update the proposal without altering the existing T-022. Recheck the actual
  integration HEAD and current task ownership. dd84728 is an outdated baseline… Challenge the implementation scope for
  simplicity: reuse existing persistence and verified-identity facilities where their contracts fit. Justify any new
  resolver, migration, mandatory confirmation field or reference-kind enumeration. Keep legitimate provenance and
  identity safeguards… Produce one corrected, narrowly scoped implementation task with a current baseline, review
  dispositions and concrete acceptance checks. Stop before application changes. No integration or push."
- Expanded into rulings in `DECISIONS.md` (packet): **R-35** (verified identifiers only; security /
  listing / series stay distinct; ambiguity rendered, never resolved) and **R-36** (disposition is workflow; eligibility
  is a separate register; saving validates nothing).
- Standing: no push without a decision for that push (D5); no integration without a separate decision.
- 2026-10-31 (owner, chat) — **integration decision**: "Integrate task/T-023 locally. Do not push. … Integrate without
  discarding either task. … After passing checks, record the integration through the task worktree, mark T-023 DONE and
  update the vault milestone. Preserve all disclosed limitations and Amendment A-1. App-wide read-only sessions and a
  terminal Saved Questions panel remain deferred, not acceptance blockers. Do not install T-024's launcher, alter
  production data, push or remove worktrees."

## Bookkeeping-only paths

This file. Every other change needs a stamp.

## Checks (stamps only, newest first; under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-023\runs\`)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-10-31 17:16:18 | **PASS** (exit 0) — import resolution, post-integration | HEAD `3841c26` (integrated), detached, 0 changed paths | `python -c "import egxlab.research.question,egxlab.api.question_view,egxlab.api.app,egxlab.quant.regression,egxlab.quant.kalman,egxlab.quant.factors;…"` from `T-023-check` — printed `T-023-check\src\egxlab\research\question.py` and `T-023-check\src\egxlab\quant\regression.py` | `runs\20261031T171618236Z_61bbad_3841c26b\stamp.json` |
| 2026-10-31 17:15:19 | **PASS** (exit 0) — whole frontend suite, post-integration | HEAD `3841c26`, detached, 0 changed paths; `npm ci` run in `T-023-check\web` first (own `node_modules`) | `npm --prefix web test` — **355 passed** in 28 files | `runs\20261031T171519491Z_7e3987_3841c26b\stamp.json` |
| 2026-10-31 17:15:04 | **PASS** (exit 0) — Acceptance 5 page test, post-integration | HEAD `3841c26`, detached, 0 changed paths | `npm --prefix web test -- src/savedQuestion.test.tsx` — **21 passed** | `runs\20261031T171504701Z_698845_3841c26b\stamp.json` |
| 2026-10-31 17:14:44 | **PASS** (exit 0) — Acceptance 5 typecheck, post-integration | HEAD `3841c26`, detached, 0 changed paths | `npm --prefix web run typecheck` (`tsc --noEmit` clean) | `runs\20261031T171444425Z_1fd7f8_3841c26b\stamp.json` |
| 2026-10-31 17:13:36 | **PASS** (exit 0) — T-019's acceptance selection on the merged tree (presence of the other task, not a T-023 claim) | HEAD `3841c26`, detached, 0 changed paths | `python -m pytest tests/unit/test_quant_regression_independent.py tests/unit/test_quant_regression.py tests/unit/test_quant_regression_disclosure.py -rxX -p no:randomly` — **66 passed** | `runs\20261031T171336162Z_a68241_3841c26b\stamp.json` |
| 2026-10-31 17:13:10 | **PASS** (exit 0) — Acceptance 6 callers, post-integration | HEAD `3841c26`, detached, 0 changed paths | `python -m pytest tests/unit/test_api_app.py tests/unit/test_identity_master.py tests/unit/test_store_marketdata.py tests/unit/test_library.py -rfEsxX -p no:randomly` — **52 passed, 1 warning** (Starlette `httpx` deprecation at `test_api_app.py:20`, pre-existing) | `runs\20261031T171310877Z_d08a48_3841c26b\stamp.json` |
| 2026-10-31 17:12:48 | **PASS** (exit 0) — Acceptance 1–4 suites, post-integration | HEAD `3841c26`, detached, 0 changed paths | `python -m pytest tests/unit/test_saved_question_identity.py tests/unit/test_saved_question_store.py tests/unit/test_saved_question_contract.py tests/unit/test_api_saved_question.py -rfEsxX -p no:randomly` — **109 passed, 1 warning** (the same `test_api_saved_question.py:26` warning as at `e02d70c`) | `runs\20261031T171248006Z_09f2d9_3841c26b\stamp.json` |
| 2026-10-31 16:41:57 | **PASS** (exit 0) — the full suite at the final code state | `c185123b` + dirty-digest `e3b0c442…` (**0 changed paths**) — a clean-tree stamp, and `state_differences` is empty, so nothing moved under the 30-minute run. The application under test is `e02d70c`'s: `git diff --name-only e02d70c c185123` = this file alone. | `python -m pytest tests -rfEsxX -p no:randomly` — **3057 identities: 3048 passed, 0 failed, 0 errors, 4 skipped, 5 xfailed, 29 deselected, 1 warning** in 1842.00 s (0:30:42). Against the untouched base's 2948 that is **+109 identities, 0 removed, 0 outcome changes**, all 109 passing; against the previous HEAD run (`b95137` at `87f1ab7`) it is **1 removed and 2 added** — the rename and the new sentence lock — with 0 outcome changes, and warnings back to 1 because `eea1b3a` repaired this slice's own `httpx` deprecation. Counts are from `junit.xml` and the run.log summary line. | `runs\20261031T161109085Z_804265_c185123b\stamp.json` |
| 2026-10-31 16:45 | derived artifact, not a run | the two runs named above, plus `b95137` | `FULL_SUITE_COMPARISON.md` rewritten test-identity by test-identity, with the machine-readable listings beside it. It states in its own words that the base comparison's "0 removed" **cannot** see the rename, because both names live in a file this slice created, and reports the rename as 1 removed + 2 added in the intermediate diff instead of smoothing it. The `87f1ab7`-vs-base numbers it supersedes are kept in a *Superseded comparison* section rather than deleted. | `outputs\tasks\T-023\FULL_SUITE_COMPARISON.md` · `runs\comparison-c185123-vs-baeb33f6.txt` · `runs\comparison-c185123-vs-87f1ab7.txt` |
| 2026-10-31 16:01:28 | **PASS** (exit 0) | `e02d70c0` + dirty-digest `e3b0c442…` (0 changed paths) | `node …\render\probe3.mjs` — re-run on purpose, because the reviewer of `4f28886` marked the original probe's output **UNKNOWN**: it had been read off stdout and never persisted. Its run.log now holds the answer on disk — `before` and `after Tab` are the same node (`idx 4`, `type date`, `ring "none 3px"`, `fv false`), and the next press lands on `idx 5` (`textarea`, `ring "solid 2px"`, `fv true`). Same node index across the press, ring collapsed while `document.activeElement` still names the host: that is the browser's date internals, not a lost app rule. Closes finding F-06. | `runs\20261031T160122103Z_de4166_e02d70c0\stamp.json` |
| 2026-10-31 15:59:15 | **61/61 interaction checks over 12 steps** (harness ledger) | the bundle built at 15:56:29 from `e02d70c0` + clean tree (0 changed paths), served on port 8801 over the test home stamped 15:58:16 | `node drive.mjs <out>` — the full journey re-run at the commit that carries the symmetric sentence lock, so the live evidence binds the final code state rather than the one before it. Served `effect_note` == printed, once, among 2 `[role="note"]` nodes; keyboard walk unchanged (10 stops, 9 in-section, 8 app controls, the one doubled stop still the browser's date field); `console entries: 0`, `network responses: 137`, `failed: []`, 10 screenshots. **This run is the live evidence for Acceptance 5 at HEAD**, and it is a repeat rather than a repair — the page's behavior did not change between `4f28886` and `e02d70c`, only what its schema refuses. | `outputs\tasks\T-023\render\run-20261031T155857Z\results.json` + 10 PNGs |
| 2026-10-31 15:58:16 | **PASS** (exit 0) | `e02d70c0` + clean tree (0 changed paths) | `python -m egxlab.cli --mode demo demo --replay 3` — the home the 15:59:15 session wrote into. Before the driver was pointed at it, `GET /api/v1/questions` was read and returned `questions: []`, and `GET /api/v1/session` named the home it served (`home_name home`, `home_id c91cb8f0df4e606ae027114a98cb05f0`): the check exists because the run below measured the wrong server and nothing in the driver could tell. | `runs\20261031T155809420Z_ad7824_e02d70c0\stamp.json` |
| 2026-10-31 15:57:02 | **58/61 checks — and the three failures are the environment's, so this run proves nothing about the page** (harness ledger, kept because deleting the record of a bad run is how a bad run becomes invisible) | an **older server** still listening on port 8801 from the 15:26 session, over that session's already-written home; the intended serve refused to start and said so: *"Port 8801 already serves a different EGX Quant Lab home (demo, home). It was left running."* | `node drive.mjs run-20261031T155702Z`. The three failures name the cause exactly: *the empty state names the condition* → "no empty state in this section", *the empty state links to at least two other destinations* → −1, and *the list holds the thread* → **2 rows**, because that home already held the two records the 15:27 run saved. The app never got a request against the fresh home. Fixed by stopping the stale process (identified first: PID 47616, started 17:26:55 +0200, my own `egxlab.cli … app --port 8801`, not the owner's app on 8799) and by adding the preflight above. The superseding run is the one stamped 15:59:15. | `outputs\tasks\T-023\render\run-20261031T155702Z\driver.log` |
| 2026-10-31 15:56:39 | **PASS** (exit 0) | `e02d70c0` + clean tree (0 changed paths) | `python -m egxlab.cli --mode demo demo --replay 3` — a fresh home seeded for the first attempt above; that attempt never reached it, and its 2 saved questions are what the stale server served instead. | `runs\20261031T155634341Z_ae5000_e02d70c0\stamp.json` |
| 2026-10-31 15:56:32 | **PASS** (exit 0) | `e02d70c0` + clean tree (0 changed paths) | `node …\render\bundle_check.mjs web/dist/assets "Saved as your conclusion."` — re-run against the rebuilt bundle at the final code commit: **5 JS files, 1350 kB, `occurrences: 0`**. The tightening in `schemas.ts` added a length constraint, not a copy of the sentence, and the shipped artifact confirms it. | `runs\20261031T155631400Z_f776ec_e02d70c0\stamp.json` |
| 2026-10-31 15:56:29 | **PASS** (exit 0) | `e02d70c0` + clean tree (0 changed paths) | `npm --prefix web run build` — the bundle the two runs above measured. Same two pre-existing vite advisories (chunk > 900 kB; `INEFFECTIVE_DYNAMIC_IMPORT` on `src/pages/System.tsx`), disclosed, no gate failed. | `runs\20261031T155614222Z_b35572_e02d70c0\stamp.json` |
| 2026-10-31 15:55:44 | **PASS** (exit 0) | `1569a178` + dirty-digest `3ad9cb8f…` (3 changed paths — the exact bytes `e02d70c0` then committed) | the four saved-question suites together — **109 passed, 1 warning** in 7.41 s (108 before this round, plus the sentence-refusal test). The warning is the `StarletteDeprecationWarning` at `tests/unit/test_api_saved_question.py:26`, this slice's own import, as the 14:50:15 row states. | `runs\20261031T155534326Z_b8e120_1569a178\stamp.json` |
| 2026-10-31 15:55:32 | **PASS** (exit 0) | `1569a178` + dirty-digest `3ad9cb8f…` (3 changed paths) | `npm --prefix web test` — whole frontend suite, **355 passed** in 28 files, 25.3 s. Unchanged in count from 15:16:43: this round strengthened an existing test's assertions rather than adding a fifth test. | `runs\20261031T155505494Z_a94618_1569a178\stamp.json` |
| 2026-10-31 15:55:03 | **PASS** (exit 0) | `1569a178` + dirty-digest `3ad9cb8f…` (3 changed paths) | `npm --prefix web run typecheck` — `tsc --noEmit` clean over `z.string().min(1)` and the extended test. | `runs\20261031T155447012Z_90ee6c_1569a178\stamp.json` |
| 2026-10-31 15:54:34 | **PASS** (exit 0) | `1569a178` + dirty-digest `3ad9cb8f…` (3 changed paths) | `python -m pytest tests/unit/test_api_saved_question.py -rfEsxX -p no:randomly` — **36 passed, 1 warning** in 5.93 s, with the backend lock now naming the offending field. | `runs\20261031T155424718Z_89415c_1569a178\stamp.json` |
| 2026-10-31 15:54:23 | **PASS** (exit 0) | `1569a178` + dirty-digest `3ad9cb8f…` (3 changed paths) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **21 passed**, the same test that was red one stamp above, green now that the page schema carries `min(1)`. | `runs\20261031T155413289Z_e64d53_1569a178\stamp.json` |
| 2026-10-31 15:53:53 | **FAIL** (exit 1) — the mutation that proves the new field-path assertion bites | `1569a178` + dirty-digest `39a1d2b0…` (3 changed paths — one line differs from the `3ad9cb8f…` group: a deliberately broken payload) | `python -m pytest tests/unit/test_api_saved_question.py -k served_sentence` — **1 failed, 35 deselected**: `AssertionError: assert {('effect_note',), ('record_key',)} == {('effect_note',)}` at line 481. The payload was blanked *and* given a `record_key` the model cannot accept, so a bare `pytest.raises` would have passed while proving nothing about the sentence; the named-field assertion is what fails. Then the second defect was removed and the same line went green. | `runs\20261031T155344026Z_16d652_1569a178\stamp.json` |
| 2026-10-31 15:52:58 | **FAIL** (exit 1) — the required red that says the claim outran the code | `1569a178` + dirty-digest `083c63dd…` (**1** changed path: `web\src\savedQuestion.test.tsx` alone; `schemas.ts` deliberately left at the version `4f28886` committed) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **1 failed \| 20 passed**: `AssertionError: expected [Function] to throw an error` at line **224**, the new `effect_note: ""` case — not line 223, the omission case, which already passed. So the page schema accepted a blank sentence, and the record's phrase "refused on both sides" was true only for *omission*. The fix is the contract, not the prose. | `runs\20261031T155244338Z_2e952b_1569a178\stamp.json` |
| 2026-10-31 15:40:54 | **NO RESULT — the run was stopped before it finished and left no stamp. Nothing about the test suite is claimed from it.** | `1569a178` + clean tree at start | `python -m pytest tests -rfEsxX -p no:randomly` launched as the "final" full-suite run, then stopped deliberately: the third reviewer's finding F-01 turned out to be a real contract gap, not only a wording gap, and fixing it changes application code — which would leave this run describing a commit that was no longer final. The run dir holds `basetemp`, `distributions.txt`, `home`, `probe.py` and **no `stamp.json`**, which is exactly the fact that makes "it did not complete" checkable rather than a statement. | `runs\20261031T154054813Z_9ec510_1569a178\` (no stamp) |
| 2026-10-31 15:27:31 | **61/61 interaction checks over 12 steps** (harness ledger, not a verify.ps1 stamp — see the note under this table) | the bundle built at 15:18:57 from `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths), served on port 8801 over the test home stamped 15:26:09 | `node drive.mjs <out>` — headless Edge over CDP on `?ui=simple&view=research`, the 11 steps of the 13:59:25 run plus a new step `9k`, and step 7 extended. Two claims this run is the evidence for: **(a) sentence provenance across both layers** — the harness `fetch`es the detail route for the saved thread, takes `data.question.effect_note`, and then compares it for equality against every `[role="note"]` node **inside the section**: served `Saved as your conclusion. It does not validate a strategy, change any gate, or authorise trading.` == printed, once, with the vocabulary-legend note visible alongside it in `notes_on_screen`. This is a two-layer check because it reads the route's payload and the rendered DOM in the same run; neither the pytest nor the vitest file alone does that. **(b) live keyboard order, which no earlier row of this table could claim** — 10 real `Input.dispatchKeyEvent` Tab presses (then Shift+Tab) recorded 10 stops, 9 inside the section, 8 distinct app controls; document order matched, the walk left the section after its last control, Shift+Tab returned to `button Add a pointer`, and a focus ring (`:focus-visible` + a `solid` outline) was measured on every stop a Tab actually arrived at — 7, the 8th control being the one focus was placed on programmatically before the first press, so its ring is not claimed. What is *not* an app defect and is disclosed as such: the `input[type=date]` "Lens" field is passed twice by the browser, because Chrome/Edge add a native stop inside the date control; the harness identifies stops by node identity, not label, so `doubled_stops` names that one input and `a control is never passed twice except the browser's own date internals` passes on `[]`. `results.json` persists `consoleEntries: []`, `failed: []`, `steps: 12`, `counts.network_responses: 137`, `counts.console_entries: 0`, `counts.failed: 0`, the 10 screenshots, and the whole `keyboard` block above. | `outputs\tasks\T-023\render\run-20261031T152713Z\results.json` + 10 PNGs |
| 2026-10-31 15:26:09 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `python -m egxlab.cli --mode demo demo --replay 3` — the throwaway home the 15:27:31 session wrote into; empty of saved questions at the start, which is what step 1's empty state needs. Its 5 changed paths are `api\contracts.py`, `tests\unit\test_api_saved_question.py`, `web\src\pages\SavedQuestions.tsx`, `web\src\savedQuestion.test.tsx`, `web\src\schemas.ts`, and all five are byte-identical to what commit `4f28886d` now holds (each path's sha256 in `state_before.changed` compared against the working file after the commit), so every stamp in the `01eba3c6…` group measured exactly the committed state. | `runs\20261031T152601477Z_06a8e2_eea1b3a0\stamp.json` |
| 2026-10-31 15:21:23 | **57/60 checks over 12 steps** — 3 FAIL, all three traced to the harness and none to the page (harness ledger) | the same bundle and home state as the row stamped 15:19:32 below, served on port 8801 | the first run of the extended driver. (a) *the page prints the sentence the route sent* expected the served sentence and got the vocabulary-legend note — `querySelector('[role="note"]')` returns the first match and the legend precedes the record on screen; fixed by comparing the served string against **all** `[role="note"]` nodes and persisting the array. (b) *Tab visits the section's controls in document order* compared the raw Tab stops to the DOM order and the raw stops contain the browser's internal date step; fixed by deduping on node identity and asserting the doubling as its own named check. (c) *every control a real Tab reached shows a focus ring* failed on `input Lens … [none 3px]` — the host element stops matching `:focus-visible` once focus moves into the native date internals, so its computed outline is the initial `none` at `medium` (3px); a probe confirmed the active element is still the same node before and after the press, so the assertion was re-scoped to app controls rather than weakened. No check was deleted and no expected value was loosened to fit the app; the 3 fixes are all in `drive.mjs`, outside this repo. Superseded as evidence by the 15:27:31 run above. | `outputs\tasks\T-023\render\run-20261031T152104Z\results.json` + `driver.log` |
| 2026-10-31 15:19:32 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `python -m egxlab.cli --mode demo demo --replay 3` — the home the 15:21:23 session above wrote into, discarded when its three harness failures were fixed. | `runs\20261031T151925352Z_ee7a24_eea1b3a0\stamp.json` |
| 2026-10-31 15:19:13 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `node …\render\bundle_check.mjs web/dist/assets "Saved as your conclusion."` — the check that answers the reviewer's drift question with the shipped artifact rather than with source: **5 JS files, 1350 kB, `occurrences: 0`**. The sentence the route serves exists in exactly one layer of the built bundle, because the only literal **inside that bundle** is the Python service's — the same words also appear at `web\src\savedQuestion.test.tsx:27` and in the harness, and neither is shipped, so the claim is about the artifact a browser downloads and not about the repository. | `runs\20261031T151911501Z_5fe53e_eea1b3a0\stamp.json` |
| 2026-10-31 15:18:57 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `npm --prefix web run build` — the bundle the two render runs and the bundle check above measured. The same two pre-existing vite advisories printed and are disclosed, not hidden: a chunk larger than 900 kB, and `INEFFECTIVE_DYNAMIC_IMPORT` on `src/pages/System.tsx`; neither failed a gate. | `runs\20261031T151839900Z_ac2003_eea1b3a0\stamp.json` |
| 2026-10-31 15:16:43 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `npm --prefix web test` — whole frontend suite, **355 passed** in 28 files, 25.34 s (354 before this repair, plus the refusal test). | `runs\20261031T151616252Z_889846_eea1b3a0\stamp.json` |
| 2026-10-31 15:16:07 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `npm --prefix web run typecheck` — `tsc --noEmit` clean over the field losing its default on both sides of the boundary (`contracts.py`, `schemas.ts`), the page that renders it unconditionally, and both test files. | `runs\20261031T151555940Z_a7832f_eea1b3a0\stamp.json` |
| 2026-10-31 15:15:44 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `python -m pytest tests/unit/test_api_saved_question.py` — **36 passed, 1 warning** in 5.09 s. The warning is the same `StarletteDeprecationWarning` printed at `tests/unit/test_api_saved_question.py:26`, i.e. this slice's own import line, exactly as the 14:50:15 row states. | `runs\20261031T151536890Z_211a33_eea1b3a0\stamp.json` |
| 2026-10-31 15:15:27 | **PASS** (exit 0) | `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **21 passed**, green once `effect_note` stopped defaulting in `schemas.ts`. | `runs\20261031T151518544Z_c4da02_eea1b3a0\stamp.json` |
| 2026-10-31 15:14:56 | **FAIL** (exit 1) — the required red for the frontend lock | `eea1b3a0` + dirty-digest `21aade40…` (4 changed paths — the same five minus `web\src\schemas.ts`, which is the field under test) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **1 failed \| 20 passed**: `refuses a row whose sentence is missing rather than printing an empty note`, `AssertionError: expected [Function] to throw an error`. The page schema was still `z.string().default("")`, so a payload with no sentence at all was accepted and rendered as nothing. That is the silent path this repair exists to remove, and the red proves the new test bites it. | `runs\20261031T151445655Z_c65a56_eea1b3a0\stamp.json` |
| 2026-10-31 15:14:16 | **FAIL** (exit 1) — the required red for the backend lock | `eea1b3a0` + dirty-digest `043bcc79…` (4 changed paths: the test, `SavedQuestions.tsx`, `savedQuestion.test.tsx`, `schemas.ts` — **not** `api\contracts.py`, which was deliberately left at `effect_note: str = ""` for this run alone) | `python -m pytest tests/unit/test_api_saved_question.py -k served_sentence` — **1 failed, 35 deselected**: `test_the_served_sentence_cannot_be_omitted_or_left_empty` raised `DID NOT RAISE <class 'pydantic_core.ValidationError'>` at line 477. The row built by a defaulted field is therefore falsified by the test, not merely disagreed with. | `runs\20261031T151405856Z_24c985_eea1b3a0\stamp.json` |
| 2026-10-31 14:50:15 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `3c289852…` (6 changed paths) | `python -m pytest tests/unit/test_api_saved_question.py tests/unit/test_saved_question_contract.py tests/unit/test_saved_question_identity.py tests/unit/test_saved_question_store.py -rfEsxX -p no:randomly` — **108 passed, 1 warning** in 10.49 s after the review repairs. The one remaining warning is the repository's `StarletteDeprecationWarning` for `httpx` behind `TestClient` — a class that predates this slice — but the run.log prints its location as `tests/unit/test_api_saved_question.py:26`, **this slice's own import line**, so the honest statement is that the class is the repository's and the trigger in this run is this file; an earlier version of this row said "not this slice's", which the log contradicts. What the slice did cure is its own `httpx` `DeprecationWarning`, by changing `data=` to `content=`, the form the repo already uses at `tests/unit/test_api_app.py:94`. | `runs\20261031T145014299Z_d91605_87f1ab7d\stamp.json` |
| 2026-10-31 14:50:04 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `3c289852…` (6 changed paths) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **20 passed**: green again once the page prints the served `effect_note` instead of its own copy. | `runs\20261031T145003105Z_64716d_87f1ab7d\stamp.json` |
| 2026-10-31 14:49:18 | **FAIL** (exit 1) — the required red that proves the new assertion bites | `87f1ab7d` + dirty-digest `7b0ff2bd…` (6 changed paths; only `SavedQuestions.tsx` differs from the row above) | same command line. The page's own literal was put back for this run alone, and the run failed on exactly one test: `the Saved questions section > prints the sentence the service sent and keeps no copy of its own`. A page holding its own copy is therefore falsified by the test, not merely disagreed with. | `runs\20261031T144916822Z_196b35_87f1ab7d\stamp.json` |
| 2026-10-31 14:48:05 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `3c289852…` (6 changed paths) | `npm --prefix web test` — whole frontend suite, **354 passed** in 28 files (353 before, plus the served-sentence test). | `runs\20261031T144803810Z_8b8274_87f1ab7d\stamp.json` |
| 2026-10-31 14:47:40 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `3c289852…` (6 changed paths) | `npm --prefix web run typecheck` — `tsc --noEmit` clean over the new `effect_note` field in `api\contracts.py`, `question_view.py`, `schemas.ts`, `SavedQuestions.tsx` and both test files. | `runs\20261031T144737648Z_c17b79_87f1ab7d\stamp.json` |
| 2026-10-31 14:09:52 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `e3b0c442…` (**0** changed paths) | `python -m pytest tests -rfEsxX -p no:randomly` — the Acceptance 6 run, **Acceptance 6**: 3047 passed, 4 skipped, 29 deselected, 5 xfailed, 2 warnings, 1834.77 s (0:30:34). Diffed test by test against the retained base run `20261031T111353625Z_693c52_baeb33f6` (2948 identities): **108 added, 0 removed, 0 outcome changes on the shared 2948, 0 failures, 0 errors**; the skips and xfails are the same nine names in both runs. Counts, the per-module attribution of the 108 and the identity key used are in `FULL_SUITE_COMPARISON.md` (outside this repo, `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-023\`) with the raw listing at `runs\comparison-87f1ab7-vs-baeb33f6.txt`. The 2 warnings against the base run's 1 are disclosed there, and the slice's own one was repaired at 14:50:15 above. | `runs\20261031T140950562Z_b95137_87f1ab7d\stamp.json` |
| 2026-10-31 14:09:00 | **PASS** (exit 0) | `87f1ab7d` + dirty-digest `e3b0c442…` (0 changed paths) | `npm --prefix web test` — the whole frontend suite re-run at HEAD after `bafb3d9` changed a page file: **353 passed**, 28 files, 33.78 s. This is the re-run the earlier 352-test stamp at `e2e9b6e6` could not stand in for. | `runs\20261031T140858789Z_c8a28c_87f1ab7d\stamp.json` |
| 2026-10-31 13:59:25 | **52/52 interaction checks over 11 steps** (harness ledger, not a verify.ps1 stamp — see the note under this table) | the bundle built at 13:57:52 from `581f662d` + dirty-digest `ad7f818b…` (2 changed paths), served on port 8801 over the test home stamped 13:58:26 | `node drive.mjs <out>` — headless Edge over CDP on `?ui=simple&view=research`: empty state, local refusal, a real save, the identical retry, a row click, the browser's Back, a cold reload of the deep link, a `record_key` in `q`, a five-pointer record whose join is ambiguous, the same page at 390 px, then the console and network for the whole session. What the artifact persists is `consoleEntries: []`, `failed: []`, `steps: 11` and `shots: 9` — the two arrays are stored empty, so "0 console entries" is what the empty array means rather than a number the artifact holds; a total response count was printed to the console during the run and **is not in `results.json`**, so no response total is claimed from this artifact. | `outputs\tasks\T-023\render\run-20261031T135907Z\results.json` + 9 PNGs |
| 2026-10-31 13:58:26 | **PASS** (exit 0) | `581f662d` + dirty-digest `ad7f818b…` (2 changed paths: `web\src\pages\SavedQuestions.tsx` and `web\src\savedQuestion.test.tsx`, the copy fix awaiting its commit) | `python -m egxlab.cli --mode demo demo --replay 3` — the throwaway home the live session above wrote into. It held **zero** saved questions when the session started, which is the precondition step 1's empty state needs; nothing outside this run dir was written. *(This row previously read "clean tree (0 changed paths)", which the stamp contradicts; corrected against `stamp.json`, not against memory of the run.)* | `runs\20261031T135826796Z_df6a48_581f662d\stamp.json` |
| 2026-10-31 13:57:52 | **PASS** (exit 0) | `581f662d` + dirty-digest `ad7f818b…` (2 changed paths) | `npm --prefix web run build` — the served bundle rebuilt with the copy fix, so the render run measured the fixed page. Two vite advisories printed and are disclosed rather than hidden: a chunk larger than 900 kB, and `INEFFECTIVE_DYNAMIC_IMPORT` on `src/pages/System.tsx` (statically imported by `terminal/panels/data.tsx` as well as dynamically by `App.tsx`). Both are pre-existing bundle-size notices, not build errors, and no gate failed. | `runs\20261031T135752033Z_bfda7b_581f662d\stamp.json` |
| 2026-10-31 13:57:19 | **PASS** (exit 0) | `581f662d` + dirty-digest `ad7f818b…` | `npm --prefix web run typecheck` — `tsc --noEmit` clean over the fix and the new assertion. | `runs\20261031T135719303Z_927575_581f662d\stamp.json` |
| 2026-10-31 13:56:58 | **PASS** (exit 0) | `581f662d` + dirty-digest `ad7f818b…` | `npm --prefix web test -- src/savedQuestion.test.tsx` — **19 passed** (the 18 already stamped green, plus the copy assertion the render run made necessary). | `runs\20261031T135658264Z_66994a_581f662d\stamp.json` |
| 2026-10-31 13:56:16 | **FAIL** (exit 1) — the required red, and the one that names the defect | `581f662d` + dirty-digest `2712ed37…` (**1** changed path: the test only — the production line was deliberately reverted for this run) | same command line: `AssertionError: expected 'checksecurity FXA Not checked…' not to match /nothing pinned/`, received `· pinned nothing pinned`. The two reds below failed on the *test's* matcher, not on the app, so the fix was backed out and re-run to prove the assertion bites the copy itself before it was re-applied. | `runs\20261031T135616188Z_c9845f_581f662d\stamp.json` |
| 2026-10-31 13:55:08 | **FAIL** (exit 1) | `581f662d` + dirty-digest `8b645a30…` (2 changed paths) | same command line: `TestingLibraryElementError: Unable to find an element with the text: /pinned nothing/` — "· pinned " and the digest are separate DOM nodes, so `getByText` cannot see the sentence. A test-side artifact, fixed by reading the line's `textContent`; no assertion was weakened and no production line changed by that repair. | `runs\20261031T135508419Z_1d433f_581f662d\stamp.json` |
| 2026-10-31 13:54:23 | **FAIL** (exit 1) — the first write of the new assertion, before any fix existed | `581f662d` + dirty-digest `b92e2d42…` (1 changed path: the test) | same command line, the same matcher error. | `runs\20261031T135423056Z_79368f_581f662d\stamp.json` |
| 2026-10-31 13:51:45 | **52/52 interaction checks**, and **the run that found the copy defect** (harness ledger) | the bundle built at 13:23 UTC from `581f662d` (clean tree), over the home stamped 13:50:39 | same driver, with the screenshots scrolled to their subject. Reading the PNGs (not the DOM asserts) is what surfaced `· pinned nothing pinned` on the three lines whose pointer pinned nothing — see *Observations*. Superseded as evidence of the fixed page by the 13:59:25 run above. | `outputs\tasks\T-023\render\run-20261031T135128Z\` |
| 2026-10-31 13:50:39 | **PASS** (exit 0) | `581f662d` + clean tree | `python -m egxlab.cli --mode demo demo --replay 3` — the home the 13:51:45 session wrote into. | `runs\20261031T135039107Z_c66ff4_581f662d\stamp.json` |
| 2026-10-31 13:48:42 | **50/50 interaction checks** (harness ledger) — the first green pass of the driver | the bundle built at 13:23 UTC from `581f662d`, over the home stamped 13:47:42 | same driver, before the two screenshot-scrolling checks existed. | `outputs\tasks\T-023\render\run-20261031T134828Z\results.json` |
| 2026-10-31 13:47:42 | **PASS** (exit 0) | `581f662d` + clean tree | `python -m egxlab.cli --mode demo demo --replay 3` | `runs\20261031T134742859Z_2cd587_581f662d\stamp.json` |
| 2026-10-31 13:37:07 | **36/39 interaction checks** — 3 failures, all three traced to the harness and none to the page (harness ledger) | the bundle built at 13:23 UTC from `581f662d`, over the home stamped 13:24:54 | same driver, first working pass. The three: (a) *Back still shows `q=`* — the identical-retry save had itself pushed a thread into history immediately before the entry Back returned to, so the previous entry legitimately carried one; fixed by ordering the run as fresh list → real row click → Back. (b) *record view missing after the click* — the read fired before React re-rendered; fixed by waiting on the join group instead of a timer. (c) *"exactly one pointer reported missing" counted 0* — every badge wraps an `<svg>`, so no badge is a DOM leaf and the leaf-count was always 0; replaced by comparing each printed line against the `pointer_status` the service served for it. | `outputs\tasks\T-023\render\results.json` |
| 2026-10-31 13:12:22 | **PASS** (exit 0) | `e2e9b6e6` + dirty (6 changed paths, dirty-digest `7ac39519…`) | `npm --prefix web test` — the **whole frontend suite after the slice: 28 files, 352 passed, 0 failed.** No existing frontend test was edited. One React stderr line (`<div> cannot be a descendant of <p>`) fires in `modeChip.test.tsx`; its stack ends at `App.tsx:227`'s `Empty title="No daily report yet"`, a path this task does not touch — pre-existing, recorded rather than fixed here. | `runs\20261031T131222265Z_bd9d9d_e2e9b6e6\stamp.json` |
| 2026-10-31 13:11:51 | **PASS** (exit 0) | `e2e9b6e6` + dirty (same digest) | `npm --prefix web test -- src/savedQuestion.test.tsx` — **18 passed.** The D6 rule is enforced by `verify.ps1` itself, not trusted: an npm command line is refused unless `web\node_modules` exists in *this* worktree and is not a reparse point (`verify.ps1:265-269`), so the PASS also proves the install is this worktree's own `npm ci`. | `runs\20261031T131151784Z_bb532b_e2e9b6e6\stamp.json` |
| 2026-10-31 13:11:28 | **PASS** (exit 0) | `e2e9b6e6` + dirty (same digest) | `npm --prefix web run typecheck` — `tsc --noEmit` clean over `src/**`, which includes the test file (`tsconfig.json` `include: ["src", …]`). | `runs\20261031T131128249Z_92ab54_e2e9b6e6\stamp.json` |
| 2026-10-31 13:06:40 | **FAIL** (exit 2) | `e2e9b6e6` + dirty (6 paths, digest `37cf0646…`) | same command line: 3 errors, all in the test — `Property 'select' does not exist on type 'UserEvent'`. user-event 14.6 has no `u.select`; the API is `u.selectOptions(element, value)`. Fixed in the test, no production line changed, and no assertion weakened (the option *values* — `ANSWERED`, `security`, `ABANDONED` — are the contract's own tokens, so the calls name exactly what the service stores). | `runs\20261031T130640862Z_feabda_e2e9b6e6\stamp.json` |
| 2026-10-31 12:56:41 | **FAIL** (exit 1) — the required red step | `e2e9b6e6` + dirty (1 changed path — the test alone, which is the point) | `npm --prefix web test -- src/savedQuestion.test.tsx`: `Failed to resolve import ./pages/SavedQuestions from "src/savedQuestion.test.tsx"` | `runs\20261031T125641030Z_43c7dc_e2e9b6e6\stamp.json` |
| 2026-10-31 12:40:37 | **PASS** (exit 0) | `214a0a9e` + dirty (`api\app.py`, `api\contracts.py`, `api\question_view.py`, `research\question.py`, the new test) | the eight suites together — **160 passed** = the base's 52 + 73 from steps 1–3 + 35 new. The four named regression suites (`test_api_app`, `test_identity_master`, `test_store_marketdata`, `test_library`) pass unchanged after `app.py`, `api\contracts.py` and `Q.revisions` were touched. | `runs\20261031T124037818Z_b90d1b_214a0a9e\stamp.json` |
| 2026-10-31 12:40:09 | **PASS** (exit 0) | `214a0a9e` + dirty | `python -m pytest tests/unit/test_api_saved_question.py -rfEsxX -p no:randomly` — **Acceptance 4: 35 passed** | `runs\20261031T124009984Z_d636da_214a0a9e\stamp.json` |
| 2026-10-31 12:35:25 | **FAIL** (exit 1) | `214a0a9e` + dirty | same command line: 6 failed, 29 passed. Two were my own test bugs (a reason-bearing `ABANDONED` write in an earlier guard test made the "first save" a `@r2`; a question string compared without its trailing period), one was `C.DailyReport` — the record lives in `pipeline.py:59`, not `contracts.py`. The other three were decisions, recorded below: two keys naming two *different* securities (the row stays unresolved), the `NOT_CHECKED` note for a quant pointer that *was* checked and missed, and `_members()` comparing a `Literal` against a tuple plus `{None}`. | `runs\20261031T123525935Z_a81a26_214a0a9e\stamp.json` |
| 2026-10-31 12:30:15 | **FAIL** (exit 2) — the required red step | `214a0a9e` + dirty | same command line: collection error, `ImportError: cannot import name 'question_view' from 'egxlab.api'` | `runs\20261031T123015708Z_b6654d_214a0a9e\stamp.json` |
| 2026-10-31 12:15:04 | **PASS** (exit 0) | `e492f5ae` + dirty (`question.py`, its store test) | `python -m pytest tests/unit/test_saved_question_contract.py tests/unit/test_saved_question_identity.py tests/unit/test_saved_question_store.py tests/unit/test_api_app.py tests/unit/test_identity_master.py tests/unit/test_store_marketdata.py tests/unit/test_library.py -rfEsxX -p no:randomly` — **125 passed** = the base's 52 unchanged + 73 new (37 + 19 + 17) | `runs\20261031T121503618Z_3e5dd0_e492f5ae\stamp.json` |
| 2026-10-31 12:14:47 | **PASS** (exit 0) | `e492f5ae` + dirty | `python -m pytest tests/unit/test_saved_question_store.py -rfEsxX -p no:randomly` — **Acceptance 2: 17 passed** | `runs\20261031T121446528Z_06cc5d_e492f5ae\stamp.json` |
| 2026-10-31 12:12:20 | **FAIL** (exit 1) — the required red step | `e492f5ae` + dirty | same command line: 17 failed, `AttributeError` on `Q.save` / `Q.latest` / `Q.revisions` / `Q.list_latest` | `runs\20261031T121219476Z_0c1edf_e492f5ae\stamp.json` |
| 2026-10-31 12:08:17 | **PASS** (exit 0) | `184dc9f5` + dirty (`question.py`, its test) | `python -m pytest tests/unit/test_saved_question_identity.py -rfEsxX -p no:randomly` — **Acceptance 1: 19 passed** | `runs\20261031T120816603Z_336304_184dc9f5\stamp.json` |
| 2026-10-31 12:07:43 | **FAIL** (exit 1) | `184dc9f5` + dirty | same command line: 2 failed — both my own fixtures, 13-character ISINs refused by the 12-character shape gate instead of reaching the filter they were meant to exercise. Fixed by shortening the keys and asserting the length in the test so the gate cannot silently swallow the case again. | `runs\20261031T120743132Z_f9ab34_184dc9f5\stamp.json` |
| 2026-10-31 12:06:54 | **FAIL** (exit 2) — the required red step | `184dc9f5` + dirty | same command line: collection error, `ImportError: cannot import name 'question' from 'egxlab.research'` | `runs\20261031T120653635Z_b587a1_184dc9f5\stamp.json` |
| 2026-10-31 11:57:56 | **PASS** (exit 0) | `baeb33f6` + dirty (3 changed paths, dirty-digest `a3627e46…`: this file, `src\egxlab\contracts.py`, the new test) | four-suite regression after the contract landed — **52 passed**, exactly the base count above | `runs\20261031T115756197Z_4e6977_baeb33f6\stamp.json` |
| 2026-10-31 11:55:32 | **PASS** (exit 0) | `baeb33f6` + dirty (same 3 paths) | `python -m pytest tests/unit/test_saved_question_contract.py -rfEsxX -p no:randomly` — **Acceptance 3: 37 passed** | `runs\20261031T115532501Z_c0813d_baeb33f6\stamp.json` |
| 2026-10-31 11:52:29 → 11:54:59 | **FAIL** (exit 1) — the required red step, then two intermediate reds from my own test helper | `baeb33f6` + dirty | same command line: first **37 failed** (`SavedQuestion`/`Ref` did not exist yet — the point), then 2 and 1 failed while the helper `thread_id()` learned to mirror the model's own coercion of an ISO date string and a bare origin value. Both were helper bugs; no assertion was weakened to reach green. | `runs\20261031T115229433Z_20f8b4_baeb33f6\`, `…\5fcfe8…\`, `…\e1aff2…\stamp.json` |
| 2026-10-31 11:13:55→11:46:40 | **PASS** (exit 0) | `baeb33f6` + clean tree (0 changed paths, before and after identical) | `python -m pytest tests -rfEsxX -p no:randomly` — **full-suite baseline at the untouched base**: 2939 passed, 4 skipped, 29 deselected, 5 xfailed, 0 failures, 0 errors, 1961.50 s. `junit.xml` (2948 testcases) is retained here for the Acceptance 6 node-id diff. | `runs\20261031T111353625Z_693c52_baeb33f6\stamp.json` |
| 2026-10-31 11:13:38→11:13:52 | **PASS** (exit 0) | `baeb33f6` + clean tree | `python -m pytest tests/unit/test_api_app.py tests/unit/test_identity_master.py tests/unit/test_store_marketdata.py tests/unit/test_library.py -rfEsxX -p no:randomly` — **four-suite baseline at the untouched base**: 52 passed, 0 failures. These are the suites the slice touches (API envelope/write lock, `master.resolve`, `Store.put/query`, `LibraryVersion`). | `runs\20261031T111336298Z_d42738_baeb33f6\stamp.json` |
| 2026-10-31 11:09:56→11:09:59 | **PASS** (exit 0) | `baeb33f6` + clean tree | `python C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-023\measure_identity_coverage.py` — Acceptance step 0, the ISIN-coverage measurement in a test home rebuilt from the demo fixtures. Counts and consequences: `outputs\tasks\T-023\IDENTITY_COVERAGE.md` (outside this repo). | `runs\20261031T110954403Z_ecb6dc_baeb33f6\stamp.json` |

**Which rows are stamps and which are not.** Every row whose *Stamp* column points at `runs\<id>\stamp.json` was produced
by `scripts\verify.ps1` and carries the identity that script computed (HEAD + dirty-digest + changed-path count). The six
rows whose Stamp column points at `render\…` are the browser harness's own ledger: `drive.mjs` is a scratch driver
that
lives outside the repository, so it has no verify.ps1 stamp, and what it proves is recorded as expected-against-actual per
check plus the PNGs. The commands the harness *depends* on — seeding the home it wrote into, building the bundle it served,
and the test and typecheck runs against the page it measured — are all stamped rows. The harness wrote only into its own
throwaway test home; the owner's app on port 8799, `data\`, `var\`, `backups\`, `secrets\` and every frozen artifact were
never opened for writing.

## Observations

| When | What was observed | By | Artifact |
| --- | --- | --- | --- |
| 2026-10-31 18:47 +0200 | **Both locks refuse an empty sentence; neither refuses a blank one.** `Field(min_length=1)` and `z.string().min(1)` are length constraints, so a payload carrying `effect_note: " "` satisfies both and renders a Note line that says nothing. This is *reachable nowhere in the served app* — `SavedQuestionRow` has exactly one construction site (`question_view.py:93-104`, `effect_note=SAVED_SENTENCE`) and no route accepts the field — so the gap is at the boundary contract, not at the user-facing path, and a `.strip().min(1)`-equivalent on either side would close it. Recorded rather than fixed because widening the contract to police whitespace is a second decision this slice was not authorised to make, and because an unstated gap is the one that gets inherited. | Qoder Desktop (writer) | `src\egxlab\api\contracts.py:639` · `web\src\schemas.ts:366` · the two red→green pairs behind those locks: `runs\20261031T155244338Z_2e952b_1569a178` (frontend red) → `runs\20261031T155413289Z_e64d53_1569a178` (frontend green), and `runs\20261031T155344026Z_16d652_1569a178` (backend mutation red) → `runs\20261031T155424718Z_89415c_1569a178` (backend green) |
| 2026-10-31 18:47 +0200 | **The same session that was corrected for an unsupported claim produced a new one, and the new reviewer caught it.** *Next action* asserted that the round "closed F-01 through F-08" while the file named five of those eight labels; the other three (F-04, F-07, F-08) were the reviewer's clean checks and had never been transcribed. The number of findings a reviewer issued is not evidence about them — quoting a range is quoting a count, and a count with no artifact behind it is the defect class this task has now been caught in twice. Fixed by naming each of the three and what it confirmed, so the range is checkable on disk. **The general rule taken forward: state the label and its proof, or state a smaller range.** | AQR Auditor (fourth pass, F-01 Low) + Qoder Desktop (writer) | this file's *Review* row for `4f28886` · `outputs\tasks\T-023\FULL_SUITE_COMPARISON.md` *Superseded comparison* |
| 2026-10-31 18:47 +0200 | **Two things the on-disk evidence does not settle, kept as UNKNOWNs rather than argued away.** (a) The focus-ring check reports "7 reached"; the raw per-stop outline values behind that count are in `results.json` only in aggregate, so a reader cannot re-derive the seven from the artifact without the driver's own dedupe rule. (b) The 15:59:15 drive that produced 61/61 is bound to the `e02d70c0` bundle by *temporal adjacency* to the 15:56:29 build stamp and the 15:58:16 seed stamp — the harness never hashed the bytes it was served, so "this run measured that commit's bundle" is an inference from the sequence, not a measurement. Both would need one more live run to close, and the second is the kind of claim a reviewer is right not to accept on adjacency. | AQR Auditor (fourth pass, its own UNKNOWN list) | `render\run-20261031T155857Z\results.json` · `runs\20261031T155629…`…`155915…` rows in *Checks* |
| 2026-10-31 18:01 +0200 | **A claim about a contract must be read against the schema, not against the test's title — my own wording outran the code and a reviewer caught it.** The record said a row that "omits **or blanks**" the sentence was refused "on both sides of the boundary". The omission half was true (`z.string()` with no default rejects a missing key); the blank half was not — zod's `z.string()` accepts `""`, and the frontend test only ever deleted the key, so nothing had ever tried it. The writer's error was treating "no default" as "no empty value", because that is exactly what `Field(min_length=1)` means on the pydantic side; the two schema languages are not synonyms. The repair went into the **contract** (`z.string().min(1)`) rather than into the prose, because a blank note is precisely the silent path this record is not allowed to have, and the page is the boundary the reader actually sees: an empty-string payload would render an empty `role="note"` and every existing test would have stayed green. Written test-first and seen red at 15:52:58 on line 224 (the omission case on 223 still passed, which is what locates the gap). The same reviewer's second nit — `pytest.raises` alone does not say *which* field refused — was fixed the same way: the backend lock now asserts the offending location is exactly `("effect_note",)`, proven to bite by a mutation run (15:53:53) that added a second broken field and watched the assertion fail with `{('effect_note',), ('record_key',)}`. **Rule for this repository: after a claim of the form "the contract refuses X", re-open both schema files and name the constraint each one actually carries.** | Qoder Desktop (writer) + AQR Auditor | `runs\20261031T155244338Z_2e952b_1569a178` (red, line 224) · `runs\20261031T155344026Z_16d652_1569a178` (mutation red) · `runs\20261031T155413289Z_e64d53…` + `…T155424718Z_89415c…` (green) · `web\src\schemas.ts:366` · `src\egxlab\api\contracts.py:639` |
| 2026-10-31 18:01 +0200 | **A live render run can be nearly-green and still measure nothing, because the port was already taken by my own earlier server.** The 15:57 drive reported 58/61 with three failures that all pointed at state that should have been empty ("no empty state in this section", a list holding 2 rows). The app was never the subject: the intended `egxlab.cli app --port 8801` had refused to start (*"Port 8801 already serves a different EGX Quant Lab home … It was left running."*) and the driver had walked into the server from the 15:26 session, over that session's already-written home. The stale process was identified before being stopped (PID 47616, created 17:26:55 +0200, my own test command — **not** the owner's app, which runs on 8799 and was never touched). The durable fix is the preflight now used before every live run: read `GET /api/v1/session` for the home identity and `GET /api/v1/questions` for `questions: []`, and only then start the driver. **Rule: a browser harness that cannot name the backend it is talking to is not evidence, whatever its checks say.** | Qoder Desktop (writer) | `runs\20261031T155634341Z_ae5000…` · `render\run-20261031T155702Z\driver.log` (the 3 failures) · `render\run-20261031T155857Z\` (the run that replaced it) |
| 2026-10-31 17:30 +0200 | **The keyboard gap named three rows below is now measured, and measuring it found a browser behavior the app does not own.** Step `9k` presses real `Tab` keys over CDP and records, per stop, the focused node's identity, its computed outline and whether it matches `:focus-visible`. 10 presses, 10 stops, 9 inside the section, 8 distinct app controls, document order matched, Shift+Tab returned to the section's last control, and every stop a Tab *arrived at* (7 — the 8th was where focus was placed programmatically before the first press, so its ring is not claimed) showed a visible ring. The one surprise belongs to the browser: `input[type=date]` is passed **twice**, because Chrome/Edge move focus into the control's native internals, and while they are there `document.activeElement` still reports the host, the host stops matching `:focus-visible`, and its computed outline reads `none 3px` — the initial value at `medium`, not a rule the stylesheet lost. A probe of node identity before and after the press is what separated that from a missing focus ring; had the assertion keyed on labels it would have been filed as an app defect. **The rule that came out of this: a focus assertion must identify the node, not the label.** | Qoder Desktop (writer) | `render\run-20261031T152713Z\results.json` `keyboard` · `render\probe3.mjs` · `render\run-20261031T152104Z\driver.log` (the three harness-side failures) · `10-keyboard-record-1440.png` |
| 2026-10-31 17:30 +0200 | **The duplicated sentence is closed at four levels, and one drift risk is left standing — named, not quietly removed.** The claim three rows below ("no single test spans both layers") is now superseded *for the live page*: the render run fetches `GET /api/v1/questions/<thread>`, takes `data.question.effect_note`, and compares it for equality against every `[role="note"]` node it can see, in one process. What pins the sentence, in order of how it could be broken: the service authors it (pytest), the page prints what it was *sent* and a page holding its own literal fails (vitest, proven red at 14:49:18), a row that omits it is refused at both layers, and a row that *blanks* it is refused at the service (`Field(min_length=1)` in `api\contracts.py`) — as of `e02d70c` also at the page (`z.string().min(1)`), which is **not** what this row claimed when it was written: the third reviewer read the schema and found the page still accepted `""`, see the row below. Each lock was seen red against the field it replaces (15:14:16, 15:14:56, 15:52:58), the built bundle contains **0** copies of the literal (`bundle_check.mjs` over 5 JS files / 1350 kB), and the running page prints the route's exact string (harness step 7). What is *not* fixed and remains a live drift risk: `SavedQuestions.tsx:289` prints a page-owned footer — "0 gates touched · nothing on this form computes a number, opens an approval or authorises a trade" — which restates the same promise in different words. `savedQuestion.test.tsx:365` pins that string so it cannot change silently, but nothing ties it to the route, because no existing contract field carries form-level copy and inventing one is outside this slice. The owner should decide whether that sentence gets a served field in a later task; until then it is a second author of a related promise, and this row says so. The footer was *not* retired, because Acceptance 4's `GATES=0` line is a page requirement, not a service one. | Qoder Desktop (writer) + AQR Auditor | `runs\20261031T151911501Z_5fe53e_eea1b3a0` · `runs\20261031T151405856Z_24c985_eea1b3a0` · `runs\20261031T151445655Z_c65a56_eea1b3a0` · `web\src\pages\SavedQuestions.tsx:289` · `web\src\savedQuestion.test.tsx:365` |
| 2026-10-31 17:30 +0200 | **Three first-pass failures in the new harness checks were the harness's, and each was proven so before the app was touched.** (a) `querySelector('[role="note"]')` returns the *first* match, and the vocabulary-legend note sits above the record on screen — so "the page prints the sentence the route sent" reported the legend as the app's output while the app was correct. (b) the Tab-order check compared the raw key-stop list to the DOM list, and the raw list contains the browser's internal date step, which is not a second app control. (c) the ring check measured the date *host* while focus was inside its internals. The repairs were all in `drive.mjs` (outside this repo): compare against **all** `[role="note"]` nodes and persist the array; dedupe stops by node identity and assert the doubling as its own named check; scope the ring claim to app controls and state the excluded count in the check's name. No assertion was deleted and no expected value loosened to fit the app. **The general rule: a check that fails is evidence about the check until the app's behavior is independently reproduced, and the corrected check must still be able to fail.** | Qoder Desktop (writer) | `render\run-20261031T152104Z\driver.log` (57/60, three named FAILs) · `render\run-20261031T152713Z\driver.log` (61/61) · `render\drive.mjs:410-428` |
| 2026-10-31 17:30 +0200 | **Which stamps describe the committed code, and how that was checked rather than assumed.** Nine checks at 15:14–15:26 and both render runs carry tested-identity `eea1b3a0` + dirty-digest `01eba3c6…` (5 changed paths), i.e. they ran *before* the tightening was committed. The five paths were then hashed again after `4f28886d` landed and each sha256 equals the value the stamp recorded (`39a882d7…`, `2a03f5b3…`, `8ab7fe8f…`, `8fb6b23c…`, `6be29c25…`), so those stamps measure exactly the bytes `4f28886d` contains — nothing was edited between the check and the commit. The one exception is the docs file, which is not part of that five-path set and carries no behavior. This matters because a stamp naming an older HEAD is otherwise read as stale: the record's rule here is that the **digest of the changed paths** decides what a stamp proves, and the sha256 comparison is what makes that claim checkable instead of a statement of intent. | Qoder Desktop (writer) | `runs\20261031T151911501Z_5fe53e_eea1b3a0\stamp.json` `state_before.changed` · `git show 4f28886 --stat` |
| 2026-10-31 16:52 +0200 | **The R-36 sentence had two authors, and the fix was to give it one.** `SAVED_SENTENCE` lived in `api\question_view.py:25` *and* as a literal in `web\src\pages\SavedQuestions.tsx:19`; the test that asserted "the page and the route quote one sentence, not two copies" only compared the route's constant with the test's own copy, so the claim was never about the page. The independent review named it. Rather than re-word the claim, the row now carries the sentence: `SavedQuestionRow.effect_note`, filled from the route's constant in `_row()`, printed by the page, and the literal is gone. The frontend proof is deliberately adversarial: a record served with *different* words must show those words and must not show `Saved as your conclusion.` — so a page that kept its own copy fails, which is exactly what the red run at 14:49:18 shows. What is **not** claimed: no single test spans both layers. The API test proves the service authors the string, the frontend test proves the page prints what it was sent; read together they close the drift, and neither says what the other does. *(Still true of the two pytest/vitest files; no longer true of the live run, which reads the route payload and the rendered DOM in one process — see the cross-layer row at the top of this table. The repo still has no single automated test file that does both, and this slice does not claim one.)* | Qoder Desktop (writer) + AQR Auditor | `runs\20261031T144916822Z_196b35_87f1ab7d` (FAIL, names the test) · `…T145003105Z_64716d…` (20 passed) · `…T145014299Z_d91605…` (108 passed) · `…T144737648Z_c17b79…` (typecheck) |
| 2026-10-31 16:52 +0200 | **Keyboard order was probed, not tested, in the live run — disclosed here because the reviewer had to find the gap.** `drive.mjs` asserts clicks, addresses, served-vs-DOM parity and geometry; it contains no tab-order or focus-ring assertion, so the Acceptance 5 live evidence says nothing about keyboard travel through the section. The plan review had already conceded the same for the prototype (`REVIEW_T-023.md`: "Keyboard was probed, not audited"), and this task's earlier text carried that concession only for the prototype, which let the live run look broader than it is. It is not broader. Keyboard and focus-visible clearance in the served page remain **unmeasured**. *(This row's own statement was true when written and is now closed: step `9k` measures it live — see the keyboard row at the top of this table. It is kept because it records that the writer did not find this gap, the reviewer did.)* | Qoder Desktop (writer) | `render\drive.mjs` (no focus or tab assertions — superseded; `:410-428` now has them) · `render\run-20261031T135907Z\results.json` · `render\run-20261031T152713Z\results.json` |
| 2026-10-31 16:52 +0200 | **A test identity changed after the full-suite comparison was written, and that is stated rather than smoothed over.** `test_the_session_advertises_the_actions_whose_buttons_it_offers` is now `test_the_session_advertises_save_question`: the old name asserted a button-gating behavior the application does not have, which is the same over-claim as H-A in a function name. `FULL_SUITE_COMPARISON.md` describes `87f1ab7d`, where the old name still ran and passed; the run at the repair commit shows the new name in its place. Nothing was renamed to make a diff look cleaner, and the comparison file was not quietly re-generated to hide it. | Qoder Desktop (writer) | `tests/unit/test_api_saved_question.py:391` · `runs\comparison-87f1ab7-vs-baeb33f6.txt` |
| 2026-10-31 16:52 +0200 | **How a background run lied about finishing, and what proved it.** The full-suite command was launched as `powershell … -File scripts/verify.ps1 … > log 2>&1; echo "EXIT=$?"`, and the harness reported *completed, exit code 0* while the run was still going: the reported success was the trailing `echo`, not the check. The truth was three cheap facts — no `stamp.json` in the run dir, `verify.ps1` and its two pytest children alive since 16:09:52, and `basetemp` still being written. Waiting on the stamp file rather than on the shell is what made the second notification mean anything. **Any "completed" notice for a check whose stamp has not been written is not evidence that the check ran.** | Qoder Desktop (writer) | `runs\20261031T140950562Z_b95137_87f1ab7d\stamp.json` (written 14:40:32, `PASS`, exit 0) |
| 2026-10-31 16:05 +0200 | **The section renders only in the simple shell — disclosed, and deferred to the owner rather than silently widened.** `App.tsx:72` picks the shell from the address: anything other than `ui=simple` returns `<Terminal>` (`App.tsx:139`), whose panels come from `terminal\registry.tsx`, and `terminal\panels\research.tsx` does not mount `ResearchPage`. So *Saved questions* exists at `?ui=simple&view=research` and nowhere in the terminal view, and every address the live run used carried `ui=simple` for that reason. The slice follows the split the codebase already documents in that panel's own header ("Approving a strategy stays on the simple Research page") instead of inventing a second surface for the same record. **A terminal panel for saved questions is not built here and is not retired either**: no owner decision asks the terminal to carry this record, and adding one would duplicate the two-vocabulary display and the address rule in a second shell. If the owner wants it, it is a follow-up task, not a gap in this one. | Qoder Desktop (writer) | `web\src\App.tsx:72`,`:139`,`:250` · `web\src\terminal\panels\research.tsx` · `render\drive.mjs` `PAGE` |
| 2026-10-31 16:05 +0200 | **A copy defect only the rendered page shows: the pointer line printed "· pinned nothing pinned".** On a record whose pointer pinned nothing (free text, or a target absent from this home), the line read `… · pinned nothing pinned` — the fallback string carried the word the sentence around it already supplies. Found by *reading the screenshot* of the ambiguous-states record at 13:51:45, not by any assertion: no test covered that line's wording, and the badge assertions read the badge rather than the sentence. Fixed at `SavedQuestions.tsx:40` (the empty-digest fallback is now `nothing`), test-first — the red at 13:56:16 names the string, and the re-rendered page at 13:59:25 reads `· pinned nothing`. | Qoder Desktop (writer) | `render\run-20261031T135128Z\07-ambiguous-states-1440.png` (before) · `render\run-20261031T135907Z\07-ambiguous-states-1440.png` (after) · `savedQuestion.test.tsx` "says a pointer that pinned nothing pins nothing, without repeating the word" |
| 2026-10-31 16:05 +0200 | **The expectation for each pointer badge comes from the service, not from a guess about the fixture.** The live run fetches `GET /api/v1/questions/<thread>` and, for each served row, asserts that exactly one printed line carries that `ref_id` and that the line carries that row's status label — so the run proves the page prints what the service answered rather than what the driver hoped. That is how `FXA` and the `quant` line were shown as `Not checked` (a ticker that never joined has no identity to look up; no quant home is configured) while the absent report prints `Not found`, and how a line carrying two status words would have been caught. | Qoder Desktop (writer) | `render\drive.mjs` step 9 · `render\run-20261031T135907Z\results.json` |
| 2026-10-31 16:05 +0200 | **`innerText` drops glyphs in this headless Edge, and would have been read as an app defect.** The first passes printed "Saved que tion" and "Re earch" for headings the PNGs render correctly: with this font fallback `innerText` loses characters. Every assertion in the harness reads `textContent` instead (the DOM's own text, no layout involved), and the reason is recorded in the driver so a later reader does not "fix" it back. | Qoder Desktop (writer) | `render\drive.mjs` HELPERS comment · the two superseded ledgers at 13:37:07 and 13:48:42 |
| 2026-10-31 16:05 +0200 | **`Page.captureScreenshot` takes the viewport, and this section sits 1285–2501 px down a long page.** The first nine screenshots were all of the Research header, which proves nothing about appearance. Each shot now scrolls its own subject into view before capture and the run records the scroll offset beside the file name (`03-record-1440.png@1285px`), with two checks added: no shot failed to find its subject, and every record and form shot is below the fold. | Qoder Desktop (writer) | `render\drive.mjs::shot` · `render\run-20261031T135907Z\results.json` `shots` |
| 2026-10-31 15:12 +0200 | **A named deviation in file layout, not a silent one.** Acceptance 5 says "a `Saved questions` section in `pages\Research.tsx`". The section is implemented in its own module, `web\src\pages\SavedQuestions.tsx`, and *rendered* in `pages\Research.tsx` — one import, one nav entry (`rs-questions`), and `<SavedQuestionsSection url={curUrl} go={go} mode={mode} />` immediately before `<LibrarySection />`. That is the page's existing precedent (`LibrarySection` lives in `pages\Library.tsx` for the same reason), and Research.tsx was already the largest page file. The clause's behaviour — what the user sees on the Research page — is unchanged; only the file that holds the component differs, so a reviewer diffing the acceptance line against `Research.tsx` alone finds the section by name, not by content. | Qoder Desktop (writer) | `web\src\pages\SavedQuestions.tsx` · `web\src\pages\Research.tsx:13` (import), `:691` (nav entry), `:832` (render) |
| 2026-10-31 15:12 +0200 | **The frontend consequence of `ActionResult` having no record-key field.** After a successful write the section does two things, in this order: `invalidateQueries(["questions"])` and only then selects what the service says it wrote, by reading the thread out of the message (`/recorded as (t_[0-9a-f]{16})/i`) and pushing `{q: thread}`. A refused write (`ok: false`) does neither — no re-read, no address change — which is what the test "a refused write changes neither the list nor the address" asserts. The authoritative state still comes from `GET /api/v1/questions`, not from the response body; the message is used only as a pointer to which thread to re-open. | Qoder Desktop (writer) | `SavedQuestions.tsx::onSuccess` + `savedQuestion.test.tsx` |
| 2026-10-31 15:12 +0200 | **How the two vocabularies are kept un-mergeable in the DOM, and why the badges read the way they do.** `join_status` and `pointer_status` are separate zod enums, rendered as two separate `role="group"` lines — *Security join* and *Stored pointers* — each headed by a `join` / `check` tag naming the vocabulary it belongs to, and each badge carries the bare label ("Not a key", "Resolved"). Tests then assert the cross-product is empty: a row whose pointer carries a join word, or whose join carries a pointer word, fails to parse, and `queryByText` for the other vocabulary's word in each group returns null. The badge labels are kept bare because DOM Testing Library's text matchers see only an element's *own* direct text nodes, never a descendant's — a label that embedded its vocabulary would make `getByText("Not a key")` ambiguous and the assertions would have to be weakened. | Qoder Desktop (writer) | `SavedQuestions.tsx::JoinLine`/`PointerLines` · `savedQuestion.test.tsx` "the two vocabularies are printed in their own lines, never merged" |
| 2026-10-31 14:40 +0200 | **A security pointer that never joined is `NOT_CHECKED`, not `NOT_FOUND` — this extends the pointer paragraph, which named only the quant case.** `check_ref("security", …)` looks a `security_id` up in `security_versions`. The text stored on a security line is what the owner typed — an ISIN, not an identity — so checking it verbatim would print `NOT_FOUND` beside a row that says `JOINED`, the exact misreport R-35 exists to prevent. The read therefore re-runs `verified_join` per line: a line that joined is checked against the joined `security_id` (prints `RESOLVED`), and a line that did not is `NOT_CHECKED` with a note saying there was no identity to look up, the join line carrying that state instead. The two vocabularies still never merge. | Qoder Desktop (writer) | `api\question_view.py::_ref_row` + 4 tests in `test_api_saved_question.py` |
| 2026-10-31 14:40 +0200 | **`join_status` is a record-level projection, and `AMBIGUOUS` covers two shapes the stored row cannot tell apart.** One key held by two securities, and two keys each joining a *different* security, both leave `security_id` null at write time (`_build_refs` joins only one distinct security). At read the projection re-derives: any ambiguous line **or** more than one distinct join ⇒ `AMBIGUOUS`; otherwise any security line ⇒ `NOT_A_KEY`; no security line ⇒ the field is `null`, not a status. Disclosed because "the row's join state" is measured now rather than replayed from the write, and a reviewer comparing the row against `docs.security_id` alone would miss the second shape. | Qoder Desktop (writer) | `api\question_view.py::_join` |
| 2026-10-31 14:40 +0200 | **`ActionResult` has nowhere to put the new `record_key`, and widening it was refused.** This file froze `SavedQuestionIn → Envelope[ActionResult]`, and `ActionResult` is `{ok, message, effect}` (`api\contracts.py:360`), so the thread id reaches the page only inside the message ("Recorded as t_…@r1"). The frontend must re-read `GET /api/v1/questions` to select what it just saved — safe, because the list is one head per thread, newest recording first. Recorded now because Acceptance 5's reopen/reload/Back test depends on that route, not on the response body. | Qoder Desktop (writer) | `api\app.py::save_question` + this file's API contract |
| 2026-10-31 14:40 +0200 | Two small reuse facts from wiring the routes. `Q.revisions()` now reads through a new `Q.revisions_with_stamp()`: the detail view needs each revision's insert stamp, `docs.recorded_at` is a column and not a payload field, and two read paths for one thread would drift. Reads filter by the home's own origins exactly as `_campaigns()` and `library` already do (`pipeline.py:89` — demo shows `DEMO`+`FIXTURE`), and count what they exclude in `SavedQuestionList.excluded_other_origin` instead of hiding it. | Qoder Desktop (writer) | `research\question.py`, `api\question_view.py::list_questions` |
| 2026-10-31 14:08 +0200 | **Acceptance 1(b) as written has no reachable fixture, and the refusal is stronger than claimed.** A fuzzy auto-resolve needs score ≥ 99, i.e. two strings equal bar ≤ 1 character in ~100. `verified_join`'s gate fixes the query at exactly 12 characters, and `fuzz.ratio` caps a 12-vs-12 comparison with one difference at 91.7 and a 12-vs-13 at 96.0. So **no input that passes the shape gate can ever reach the ≥ 99 auto-resolve branch** — the filter's `match == "isin"` clause is a second lock on a door the gate already shut. Proven three ways in the new suite instead of the one the file specified: a stubbed `process.extract` that returns 100 for every alias, where `resolve()` does come back `RESOLVED` on the fuzzy branch and `verified_join` still refuses it (the filter itself, isolated); a real 100-character name with one typo, which `resolve()` auto-resolves and the gate refuses before the resolver is entered; and the closest legal near-miss (12 characters, one difference), measured at < 99 and refused. Recorded because a reviewer checking the file's wording against the tests would otherwise find a case "missing" rather than superseded. | Qoder Desktop (writer) + `master.py:303` arithmetic | `runs\20261031T120816603Z_336304_184dc9f5\` |
| 2026-10-31 13:55 +0200 | **A stated deviation, not a silent one.** Acceptance 3's last clause — "`security_id` refused when it is not the value `verified_join` would return" — cannot be proven in `test_saved_question_contract.py`: `SavedQuestion` is a pure model and `verified_join` needs a store, and the models the clause really guards (`SavedQuestionIn`) are born in step 4. It is proven in two places instead, each at the boundary that can actually be talked around: `save()` derives `security_id` **only** from `verified_join` and is tested to ignore any other value (`test_saved_question_store.py`), and the write model refuses the field outright — the caller cannot assert a join at all (`test_api_saved_question.py`). Refusing the field is the stronger form of "refused when it is not the value `verified_join` would return": there is no input, correct or otherwise, that reaches it. Recorded here because the owner's rule is that a reinterpretation is disclosed, and because a reviewer checking the clause against step 3's file alone would find it missing. | Qoder Desktop (writer) | this file + steps 2–4 |
| 2026-10-31 | The reuse table and every cited line, re-opened at `c286a18`. `git diff --name-only dd84728 c286a18 -- src web` = **0 files**, so the draft's application citations survive; `verify.ps1` re-read for `-Task` (`:38`), `-Resources` (`:41`), `-ProtectedExternal` (`:48`), `-OutRoot` (`:49`), the branch rule (`:181`) and `REFUSED_ENVIRONMENT` (`:200`); `verify.ps1` does not read `docs/tasks/` at all, so the task file is a process convention, not a gate. | Product Design Lead | this file |
| 2026-10-31 | **One focused independent review** of this contract and the saved-question screen, by the AQR Auditor agent, read-only, at base `c286a18`: **READY WITH FINDINGS**, 0 Blocking / 4 High / 4 Low / 1 Nit. Every finding dispositioned; two of the lead's own claims (the "`confirm` appears once" count and "`library_document` is unimplementable") proved false while writing the dispositions and are recorded rather than fixed quietly. | AQR Auditor + Product Design Lead | `REVIEW_T-023.md` (packet) |
| 2026-10-31 | The tip moved **again** while the review was being dispositioned: `3e00526` → `fcef4ed` (two T-016 bookkeeping commits, 10:39 and 10:40 +0200). `git diff --name-only 3e00526 fcef4ed` = `docs\tasks\T-016-covariance-labelling-repair.md` only; `-- src web` **empty**, so no cited line moved and the review's own line verifications carry over unchanged. | Product Design Lead | `git log --oneline 3e00526..fcef4ed` |
| 2026-10-31 | T-023 is unused: `docs\tasks\` at HEAD holds T-001…T-008, T-011, T-021, T-022; every task file ever added on any ref is T-001…T-022; `git log --all --grep=T-023` empty; no `task/T-023` branch. | Product Design Lead | `git log --all --diff-filter=A --name-only -- docs/tasks/` |
| 2026-10-30 (re-verified 2026-10-31) | The saved-question interaction as one rendered page (form, saved record with per-ref join status, unresolved and empty states): `../03_prototype/saved-question/question.html` (packet) — 5 datasets × 2 themes × 3 widths (48 runs) plus 8 state/control runs and a 5-run per-dataset heading recheck = **61 published runs**; see that folder's `RENDER.md` for the actual output and the defects rendering found. Re-published 31 October after the screen repairs below — `work/sq_final6` + `work/sq_state5` + `work/sq_asof4`, recorded in `RENDER.md` §9. | Product Design Lead | folder above |
| 2026-10-31 11:37–11:39 +0200 | The screen repaired against this contract (five repairs, one of them removing a confirm control this file no longer specifies), then **re-rendered: 61 runs, 0 flagged, 0 console logs**, six PNGs read. Repairing the references field introduced a vertical clip at 390 px — the same defect class `RENDER.md` §5 item 7 records as fixed on 30 October — caught only by measurement and cured by re-breaking the content. Two of the packet's own checker expectations proved stale (a 5-row register count, and a mirror-parity check comparing a visibility-filtered count against an unfiltered one); both corrected in `work/sq_agg.cjs`, and the page's caption reworded to claim only what is now checked. | Product Design Lead | `../03_prototype/saved-question/RENDER.md` (packet) §9 |

## Review

| Reviewed commit and reviewer | Findings | Disposition |
| --- | --- | --- |
| **`e02d70c`** (the last commit that changes application code), plus this file at `c185123` — the **fourth** pass, dispatched as a short confirmation that the fix the third pass asked for is the fix that landed, because a worker's own claim that a review finding is closed is not the closure. Reviewer: **AQR Auditor** (agent), read-only, on the session default model (the host's Agent tool offers no per-subagent model choice, so none was selectable — stated, not evidenced). **It executed no test, build or app check** — no pytest, npm, `verify.ps1`, server or harness — because the stamped full-suite run was in flight in this worktree; every PASS and 61-of-61 figure in its report is read off a stamped artifact, not produced by it. It did run one thing it discloses itself: `sha256` of three working-tree files, to bind a stamp's dirty digest to the bytes that were later committed. | **ACCEPT WITH FINDINGS** · 0 Blocking · **0 High** · 1 Low · 2 Nits · 1 UNKNOWN. **The two items it was sent to confirm came back CLOSED on artifacts:** the frontend clause really is `z.string().min(1)` (`web\src\schemas.ts:366`) and the test really exercises the blank payload (`web\src\savedQuestion.test.tsx:224`, with the omission assertion at `:223`), and it judged the red run `2e952b` a *genuine* red — 1 dirty path (the test file alone, `schemas.ts` still at HEAD) and `run.log:51` failing at `224:73` while `:223` passed; and the backend lock really asserts set **equality** on the offending location (`tests\unit\test_api_saved_question.py:481`), the mutation `16d652` really shows `assert {('effect_note',), ('record_key',)} == {('effect_note',)}`, and the mutation was really reverted (digest `4cd36848…` against `0e805105…` in the four green stamps that follow, the latter matching the committed file). Scope CLOSED (`e02d70c` = 3 files, +13/−6; `e02d70c → c185123` = this file alone), and **H-A's single condition was confirmed to still be the only one.** | **All three accepted.** The Low is correct and is this writer's own new overclaim: *Next action* said this round closed "F-01 through F-08" while the record named only five labels — so the third pass's F-04, F-07 and F-08 are now transcribed into its row below. Each was severity `None` or `OK`, i.e. a clean check needing nothing (the bundle scan's `.js`-only scope with the footer being a *different* string; the A-1 wording plus the no-second-condition ruling; and the in-scope diff) — which is precisely why the range claim needed a transcription rather than a renumbering. F-02: the 15:19:13 row's "the only literal is the Python service's" is narrowed to the **built bundle**, because the same words also sit in the test fixture (`savedQuestion.test.tsx:27`) and in the harness, and neither is shipped. F-03: "H-A closes on this assessment — contingent on…" at *Amendment A-1* becomes "closes **only once**…", since the first phrasing reads as closure in isolation. Two table defects in this record, found while making those fixes and corrected in the same commit: the *Review* header declared four columns while every row in it has carried three since the first pass (the commit and the reviewer share the first cell), so the header now says what the rows hold; and one 13:59:25 *Checks* row was soft-wrapped across five lines, which a markdown table cannot render. Its UNKNOWN list is carried into *Observations*, where this task keeps its limitations rather than in a section of its own: the per-stop raw outline values behind the "7 reached" ring check, and that `results.json`'s binding to the `e02d70c0` bundle rests on temporal adjacency to the build and seed stamps rather than on a hash of the served bytes. |
| **`4f28886`** (the last commit changing application behavior before `e02d70c`), plus the record around it — the **third** pass, dispatched specifically to review the tightening and the new live evidence. Reviewer: **AQR Auditor** (agent), read-only, on the session default model (this host's Agent tool offers no per-subagent model choice, so none was selectable — stated, not evidenced). **It executed no check**: no pytest, npm, build, `verify.ps1`, app or harness, because a full-suite run was in flight in this worktree at dispatch; it re-read the source at `4f28886`, both `stamp.json` files' `state_before.changed` maps, the two `run.log`s, `results.json`, `driver.mjs`, `bundle_check.mjs`, `probe3.mjs` and `git diff --stat baeb33f 4f28886`, and re-hashed the five paths against the `01eba3c6…` group. | **ACCEPT within scope** · 0 Blocking · **1 material wording overclaim (F-01)** · 1 Low (F-05, a stale line citation) · 2 nits (F-03 "on screen" for what is section-scoped; F-02's `toThrow`/`raises` not naming the field) · 1 UNKNOWN (F-06's confirming probe output was stdout-only) · and **three checks the reviewer graded `None`/`OK`, i.e. needing no repair, each now named so that a claim about "F-01 through F-08" is checkable on disk: F-02** (both red runs are valid proofs and not accidental — the backend red's dirty set omits `contracts.py`, the frontend red's omits `schemas.ts`, and red↔green differ in exactly one path each; its only fault was the nit above), **F-03** (the cross-layer claim is justified and honestly labelled as a harness ledger; its only faults were the two nits), **F-04** (the footer drift risk is stated accurately: the bundle scan covers `.js` files only, 5 files / 1350 kB / `occurrences: 0`, and the footer is a *different* string, so "one author **for that sentence** in the shipped bundle" holds while `SavedQuestions.tsx:288-290` remains a second author of the *promise*), **F-07** (the A-1 ruling, quoted in full at the end of this cell: both wording changes in place, nothing implying that Origin and token checks grant a read-only permission, and the stamp as H-A's only remaining condition), **F-08** (the slice stayed in scope) — plus the confirmation that the keyboard attribution is not an app defect explained away, and the scope count itself (16 paths across `docs`, `src`, `tests`, `web`; `fixtures`, `data`, `var`, `backups`, `secrets`, `quant`, `identity`, `*.sql` all empty diffs; no migration, no resolver module, no confirm field, no permission system). It also ruled on H-A: **both** *Amendment A-1* wording changes are in place, nothing in the file still implies Origin/token checks grant read-only permissions, and **the only condition left is the full-suite stamp at the final commit — no second unmet condition**, with the caveat that any code change arising from review rebinds which commit that stamp must describe. | **Accepted, and F-01 was a real gap, not only a wording one.** `z.string()` refuses an omitted `effect_note` but accepts `""`, so "refused on both sides" was true only for omission; the frontend test had never tried the empty string. Fixed in the contract (`z.string().min(1)`, `e02d70c`), test-first, seen red on line 224 with the omission assertion on 223 still passing. F-02's nit fixed the same way: the backend lock now asserts the offending location is exactly `("effect_note",)` and was proven to bite by a mutation run. F-05 fixed in both places, with the arithmetic (`:881` at base `baeb33f6`, `+80` lines this slice added, `:961` at HEAD). F-06 closed by re-running the probe under a stamp so its answer is on disk (`…T160122103Z_de4166…`). F-03's "on screen" is corrected to *within the section* in the Checks row. The consequence of the reviewer's own caveat is taken seriously: because `e02d70c` changes application code, **the full-suite run launched before this fix was stopped rather than left to describe a commit that was no longer final** — its run dir holds no `stamp.json` and no result is claimed from it. |
| `87f1ab7d` (HEAD; last code change `bafb3d9`) — the Acceptance 7 review of the **implementation**, not of the proposal. Reviewer: **AQR Auditor** (agent), read-only, 2026-10-31 14:16 UTC. **It ran no pytest, no npm, no `verify.ps1` and no app**, because a stamped full-suite run was in flight in this worktree and contention would have skewed it; every statement in its report is from reading files, read-only git and opening the render artifacts. *(Its effort statistics — 38 tool uses, 629 s — and the model it ran on came from the Desktop dispatching notice, which is not persisted in this repository, so they are labelled as reported rather than as evidenced; the host's Agent tool offered no per-subagent model choice, so the session default was inherited.)* | **READY WITH FINDINGS** · 0 Blocking · **1 High (H-A)** · 6 Low · and its own per-High closure table for the plan review's H1–H4 plus the five-kind enumeration, all judged **closed** in the built code, with the persistence, identity, three-vocabulary and API/URL sections judged sound and "no tautologies found except the harness's self-checks, honestly labeled" | **H-A OPEN** — see *Amendment A-1*: the acceptance clause was over-ticked, the reviewer's own reading of the source confirms nothing implements or tests it, and the disposition is a proposed amendment awaiting an independent assessment. The six Low findings are all accepted after being re-verified line by line (the dirty-state row, the un-persisted response total, the stale *UNKNOWN* at Acceptance 0, the packet-relative links, the duplicated sentence, the undisclosed keyboard gap); the sentence was repaired by making the service author it rather than by re-wording the claim, and each of the others is corrected above against its artifact. The worker's pre-check of the same conditions is recorded as *supporting* evidence only and was not treated as acceptance. |
| `eea1b3a0` + the tightening in `4f288865` — the **scope re-review** of the changed area only: the served sentence, the renamed session test, the `httpx` repair, the six reporting corrections, Acceptance 6's comparison, and a ruling on *Amendment A-1*. Reviewer: **T-023 Scope Re-reviewer** (agent), read-only, dispatched 2026-10-31 after `eea1b3a0` on the session default model (this host's Agent tool offers no per-subagent model choice). **It executed no check** — no pytest, npm, build, `verify.ps1` or app — and instead re-parsed the stamps, both `junit.xml` files, the run.logs and `results.json` themselves, and re-opened every source citation. | **READY WITH FINDINGS** · 0 Blocking · **H-A: accept A-1 *with changes*** (the two wording changes named below) · 3 Low · 1 Nit · 1 Proposal · and a per-repair table that confirms each of the five repairs on artifacts, including that the frontend sentence test is genuinely adversarial (the red and green stamps differ in exactly one path, with that path's digest the only one that moved) | **Accepted.** Both A-1 wording changes are made in that section; the three Low findings are corrected here (the unsourced review statistics above, the warning attribution in the 14:50:15 row, and `consoleEntries: 0` → `[]` in the render row); the Nit is corrected in the same row; and the **Proposal was adopted rather than deferred** — `effect_note` is now required with `min_length=1` in the API row and no default in the page schema, so a payload that cannot say the sentence is refused instead of rendering a blank note. Its closure condition, the full-suite re-run at the final commit, is the row above *Acceptance 6*, not a claim in this one. |
| *no application commit* — this reviews a **proposal**, not code. Reviewed object: this file at the `c286a18` base plus `../03_prototype/saved-question/question.html` (packet) before repair. Reviewer: **AQR Auditor** (packet reviewer agent), read-only, 2026-10-31. | **READY WITH FINDINGS** · 0 Blocking · 4 High · 4 Low · 1 Nit · plus its own answers to (a) redundancy, (b) which safeguards are load-bearing, (c) screen-vs-contract both directions | **All 9 dispositioned** — H1–H4 repaired in the artefacts or closed by the record, L1–L4 and N1 corrected, (b) adopted. Verbatim report, per-finding proof, and the two claims of the lead's that the disposition work exposed as false: `REVIEW_T-023.md` (packet). Screen consequences in *Screen drift* above. |

## Corrections to the superseded draft

1. **Task id.** `T-022` collided with the DONE price-candidate-portability task; this is **T-023**, and the existing
   T-022 file, branch, worktree and evidence are untouched.
2. **Base, three times.** The draft's `dd84728` pre-dates T-022's integration, `c286a18` pre-dated T-016's tested tip
   `3e00526`, and `3e00526` was overtaken by T-016's two bookkeeping commits before this sentence was written. The base is
   **`fcef4ed`**, with both proofs: `git diff --name-only c286a18 3e00526 -- src web` = one non-cited path
   (`src\egxlab\quant\covariance.py`), `web/**` unchanged; `git diff --name-only 3e00526 fcef4ed` = one task file, and
   `-- src web` **empty**. The tip moving three times while one task file was being corrected is why the base block orders
   the implementer to re-read it rather than inherit it.
3. **No new resolver module.** `identity\verified.py` → a ~10-line `verified_join()` filter over `master.resolve()`,
   because `Candidate.match` (`master.py:75`) already records *how* it matched.
4. **No migration by default**, and the index is now conditioned on a measured scan cost (step 0), not on a guess.
5. **No mandatory `confirm` token** — but the *argument* for it is now the true one. The corrected draft first said
   "`confirm` appears once in the API"; re-grepping found **five** fields (`api\contracts.py:357,:456,:506,:523,:757`), so
   the rejection rests on what each shape does — a scope limiter on execution, or an acknowledgement before granting —
   and neither refers to saving text. See *Confirmation field, rejected*.
6. **`ref_kind` 9 → 5** (`report`, `security`, `library`, `memory`, `quant`), each mapped to an existing address space
   and checked through an existing accessor. The first pass of this correction cut it to 4 by deleting
   `library_document` on the claim "the answer it points at is never persisted" — true of `LibraryAnswer`, **false of the
   document**: `LibraryVersion` goes through `Store.put` with `id_field="version_id"` (`library.py:513`). The kind is
   restored as `library`, pinned to `version_id` (dep. 6). `experiment`/`preset`/`study` still collapse into `quant` and
   `campaign`/`packet` into `memory`, because those are classes in the same maps, not new address spaces, and
   `finding` is not a class at all (`memory.py:132` is an exception, not a record).
7. **The "never reaches fuzzy" claim was wrong** for a reused `resolve()`; it is replaced by a filter test on a
   ≥ 99-margin fixture, and the monkeypatch assertion is narrowed to the inputs that really never reach it.
8. **The URL would have broken.** `record_key`'s `@` fails `lib.ts:103`; the address carries `thread_id`, and
   `push=true` is now stated.
9. **Five payload fields dropped** (`report_id`, `created_at`, `created_by`, `submission_id`, the duplicate `as_of`) —
   each already a `docs` column or a ref.
10. **The `quarantine` table is explicitly not used** for an unresolved user pointer (mislabelling a design state as an
    ingest observation).

## Log (newest first)

- 2026-10-31 19:18 Cairo integration (owner-authorised in chat, local only, no push; integrator Claude Code /
  claude-opus-5-5): verified first that the main checkout was clean (`git status --porcelain` empty) on
  `claude/egx-quant-lab-build-xrej1s` at `6e31b2f` (the T-019 DONE record), and the T-023 worktree clean on `task/T-023`
  at `b05c20b`; that the *Review* table holds the fourth pass on `e02d70c` (ACCEPT WITH FINDINGS, 0 Blocking / 0 High) and
  the full-suite stamp `20261031T161109085Z_804265_c185123b` is `PASS` on a clean tree at `c185123`; and that the two
  successors of `e02d70c` (`c185123`, `b05c20b`) each change only this file, the one listed bookkeeping path. Relationship
  measured, not assumed: merge base `fcef4ed`; the integration branch had moved 18 commits (T-017, T-018, T-019) touching
  `quant\factors.py`, `quant\kalman.py`, `quant\regression.py`, their tests, one test fixture and three task files; T-023's
  16 paths are disjoint from those (`comm -12` empty, `git merge-tree` clean), and neither side imports the other's
  changed modules. Integrated as `git merge --no-ff` → **`3841c26`** (T-017's `defa9c0` precedent), no conflict, so no
  resolution existed to review; `git diff b05c20b 3841c26` = only the integration side's 12 paths and
  `git diff e02d70c 3841c26` over T-023's application and test paths is empty. `task/T-023` fast-forwarded to `3841c26`
  in this worktree before this record. Post-integration through `verify.ps1 -ExpectBranch DETACHED` (test-home) in
  `C:\Users\mofah\Desktop\AQR-EGX-wt\T-023-check` after `npm ci` in its `web\`: Acceptance 1–4 suites 109 passed,
  callers 52 passed, T-019's selection 66 passed, typecheck clean, page test 21 passed, frontend suite 355 passed, import
  probe resolving inside `T-023-check\src` (stamps `09f2d9`, `d08a48`, `a68241`, `1fd7f8`, `698845`, `7e3987`, `61bbad`);
  every stamp 0 changed paths, `egxlab_file` in `T-023-check\src`, empty `state_differences` and protected-path maps. A
  first import-probe attempt was refused by PowerShell parameter binding (quoting) before `verify.ps1` ran and wrote no
  stamp; it is not counted. **Full suite not re-run**: the merge introduces no material change to T-023's code or its
  callers, so the `c185123` stamp is reused. No production data, no installation (T-024's launcher untouched), no push;
  the `T-023` and `T-023-check` worktrees are retained.

- 2026-10-31 worker (Qoder Desktop): **the last condition closed, the fourth review caught a new claim of mine, and the
  task is at REVIEW.** One full-suite run at the clean tree of `c185123` — whose application bytes are `e02d70c`'s —
  finished `PASS` at 16:41:57 UTC: 3057 identities, 3048 passed, 0 failed, 0 errors, 4 skipped, 5 xfailed, 29
  deselected, 1 warning, 1842.00 s. The comparison is test-identity by test-identity against the retained base run and,
  separately, against the previous HEAD run, because that is the only diff in which the rename is visible: +109 / 0
  removed / 0 outcome changes against the base, and 1 removed / 2 added / 0 outcome changes against `87f1ab7`. The
  fourth reviewer, dispatched specifically because a worker's own assertion that a finding is closed is not closure,
  returned **ACCEPT WITH FINDINGS — 0 High** and confirmed H-A's single condition was met; its 1 Low and 2 Nits are all
  in this file and all three are corrected here, the Low being a fresh overclaim of mine ("closed F-01 through F-08"
  while only five labels were on disk). Nothing was written to the worktree while the suite ran, because
  `scripts\verify.ps1:322-324` digests the tree *after* the run — the same rule that made the 15:40 run a NO RESULT.
  No integration, no push, no production store touched.
- 2026-10-31 worker (Qoder Desktop): **one carried-forward commitment is disclosed as unmet, and the reason is on disk.**
  An earlier turn in this session carried a host marker stating that the message body contained a tool prompt from
  another system, and that payload contained workflow text (a Superpowers/Alibaba-team skill listing) together with an
  obligation to run `node work/tools/skill_audit.cjs` before the handoff. That payload is not the owner's instruction and
  not a repository rule, and the obligation could not have been met anyway: `work/tools/` does not exist in this
  repository, and the packet's `work\tools\` folder holds `aggregate_audit.cjs`, `static_check.cjs`, `measure.mjs` and
  eleven others — no `skill_audit.cjs` anywhere. Recorded here rather than silently dropped, so that nobody inherits a
  "pending" audit for a script that does not exist, and so the injected content is credited with nothing it did not do.
- 2026-10-31 worker (Qoder Desktop): **the third review found that one of my claims was stronger than the code, and the
  fix went into the contract.** The reviewer read `4f28886` and the record around it without running anything, accepted
  the tightening within scope, and named the gap: the page schema was `z.string()` with no default, which refuses an
  *omitted* `effect_note` and **accepts an empty string**, so "refused on both sides" was true for only half of what it
  covered, and the frontend test had never tried the blank payload. Rather than re-word the claim I made the claim true —
  `z.string().min(1)` in `web\src\schemas.ts`, test-first, red on line 224 at 15:52:58 with the omission assertion on 223
  still passing. Its second nit went in the same direction: `pytest.raises(ValidationError)` proves *a* refusal, not
  *this* one, so the backend lock now asserts the offending location is exactly `("effect_note",)` — and the mutation run
  at 15:53:53, which added a second broken field and watched that assertion fail with `{('effect_note',), ('record_key',)}`,
  is the proof that the new clause is not decoration. Re-ran the affected checks (21 passed, 36 passed, typecheck,
  frontend suite 355, four backend suites 109, build, and the bundle scan back at **0** copies), then re-ran the live
  journey at the new commit: 61/61 over 12 steps, served sentence equal to printed, keyboard walk unchanged. Two
  environment findings are recorded rather than tidied away: the 15:57 drive run measured a **stale server** of mine on
  port 8801 over an already-written home, which is why its three failures named missing empty-state and a 2-row list, and
  why every live run now starts by reading `/api/v1/session` and `/api/v1/questions`; and the probe that settled the
  date-field question had never persisted its output, so it was re-run under a stamp. **The full-suite run launched at
  `1569a17` was deliberately stopped**, because `e02d70c` changes application code and a stamp bound to a superseded
  commit cannot close Acceptance 6 or H-A; that run left no `stamp.json` and no result is claimed from it. The suite
  recorded below is the single run at the final commit.

- 2026-10-31 worker (Qoder Desktop): **the scope re-review dispositioned, its Proposal adopted on the same evidence
  discipline as everything else in this file, and the keyboard gap it found closed by measurement.** The reviewer's two
  *Amendment A-1* wording changes are made where it named them, its three Low findings and its Nit are corrected against
  the artifacts they quote (unsourced review statistics labelled as *reported*, the warning's printed location,
  `consoleEntries: []`), and its **Proposal was adopted rather than deferred**: `effect_note` loses its default on both
  sides of the boundary — `Field(min_length=1)` in `api\contracts.py`, plain `z.string()` in `web\src\schemas.ts` — and
  the note renders unconditionally, because a defaulted field plus a conditional render admits exactly the payload this
  record must not have: one with no sentence at all. Each lock was **seen red against the field it replaces before it
  went green** (15:14:16 `DID NOT RAISE`, with `contracts.py` deliberately left at the old default for that run alone;
  15:14:56 `expected [Function] to throw an error`, with `schemas.ts` the only path missing), then green at 15:15:27 /
  15:15:44, then typecheck, frontend suite 355, build, and a bundle scan that found **0** copies of the sentence in the
  1350 kB of shipped JS. The live run was extended to press real `Tab` keys and read what the browser did: 61/61 over 12
  steps, and the date field's internal double stop turned out to be Chrome's, not an app defect — proven by node
  identity, then named as its own check rather than folded into an app claim. The harness's first run at this state
  failed 3 checks and all three were the harness's own bugs, disclosed with their fixes. Nothing here repeats the full
  suite: that run belongs to the final commit, and Acceptance 6's existing stamp describes `87f1ab7`, not the code
  committed since.

- 2026-10-31 worker (Qoder Desktop): **Acceptance 6 run, Acceptance 7's first pass returned, and one of its findings is
  about my own tick, not about the code.** The full suite at `87f1ab7` (clean tree, `PASS`, 30:34) adds 108 test
  identities over the base and **removes or changes none**; the skips and xfails are the same nine names in both runs and
  there are no failures or errors, all of it recorded test by test in `FULL_SUITE_COMPARISON.md`. The AQR Auditor then
  read the branch without running anything, confirmed H1–H4 and the five-kind enumeration closed in the built code, and
  raised **H-A**: Acceptance 4 was ticked for a clause — *"absent-button for a read-only session"* — that no code
  implements and no test tests. It is right, and the correction is not to build a permission model the application does
  not have: `WRITE_ACTIONS` is one constant list, nothing in `web\src` consumes `write_actions`, and the only refusals
  are the Origin and token checks, which are not read-only permissions. The clause is kept, quoted verbatim, and carried
  as **Amendment A-1** with **H-A OPEN** pending an independent assessment of that amendment. Five further reporting
  defects it named were each re-verified against their artifact before being fixed here — the seed stamp that was
  recorded clean but is not, a response total no artifact holds, an *UNKNOWN* that a measurement had already replaced,
  links that do not resolve from `docs\tasks\`, and the keyboard gap. The duplicated R-36 sentence was repaired properly:
  the service now sends `effect_note`, the page prints it, and the frontend test proves the page cannot be keeping its
  own copy by serving it different words and watching it fail (14:49:18) before it passes (14:50:04).

- 2026-10-31 worker (Qoder Desktop): **Acceptance 5 closed by operating the rendered page; one defect found there and
  fixed.** The served bundle (`581f662d` + the copy repair, built 13:57:52) was driven in headless Edge over CDP on port
  8801 against a stamped throwaway demo home: **52/52 interaction checks over 11 steps**, 0 console errors or warnings, 0
  failed API responses, 9 screenshots with the scroll offset recorded beside each file. The run found
  `· pinned nothing pinned` on the pointer lines — visible only in the rendered page — and repaired it test-first: the new
  assertion seen red against the defect itself (13:56:16, production line deliberately reverted), then green (13:56:58,
  **19 passed**), typecheck green (13:57:19), rebuilt and re-rendered (13:59:25). Committed as `bafb3d9`, 2 paths. Three
  limitations are disclosed in *Observations* rather than absorbed: the section exists only in the `ui=simple` shell
  (terminal panel deferred to the owner, not retired), `innerText` drops glyphs in this harness so every assertion reads
  `textContent`, and viewport screenshots of a section 1285–2501 px down the page prove nothing until the subject is
  scrolled in. **Nothing outside the task's own paths was written; no integration, no push.**
- 2026-10-31 worker (Qoder Desktop): **Acceptance 5's two named proofs stamped green.** The frontend slice is written
  test-first at `e2e9b6e6`: `savedQuestion.test.tsx` seen red on its own (12:56:41, the component file did not exist yet),
  then `npm --prefix web run typecheck` FAIL from three `u.select` calls (13:06:40, user-event 14 has only
  `selectOptions`; fixed in the test, no assertion weakened), then typecheck PASS, the suite **18 passed**, and the whole
  frontend suite **28 files · 352 passed** with no existing test edited. Six paths changed — `schemas.ts`, `api.ts`,
  `lib.ts`, `pages\SavedQuestions.tsx` (new), `pages\Research.tsx`, `savedQuestion.test.tsx` (new) — no backend file, no
  migration, no new dependency. The box itself stays open until the rendered page has been operated, per its own note.
- 2026-10-31 lead: **review dispositioned, base re-stated to `fcef4ed`, screen drift repaired and listed.** The focused
  review returned READY WITH FINDINGS (0/4/4/1); its four High findings are closed — the address rule and Acceptance 1
  were already corrected against the same evidence, the screen was repaired rather than only listed (10-row drift table
  above), and the broken T-022 links are re-pointed. Two of the lead's claims proved false in the process and are
  recorded in the review file. `node work/tools/static_check.cjs --file …question.html` → 0 FAIL after repair. **No
  application file touched; nothing integrated or pushed.**
- 2026-10-31 lead: **re-numbered to T-023 and re-based to `c286a18`** on the owner's correction; scope reduced per the
  reuse challenge (items 3–10 above); the record is 12 fields, one new module, zero migrations, zero new storage code.
- 2026-10-30 lead: original draft (as T-022) written after the owner's D-25(b)/D-20 answers; design — an append-only
  `docs` record with a revision chain — chosen over the layouts-style mutable JSON (`api\layouts.py`) and over a new
  table, which is what makes the migration answer "none".

## Next action

**Owner:** decide separately on any push (D5). Integrated locally as `3841c26`; not pushed. Worktree removal: the
owner agreed in chat on 2026-10-31 ("Remove both"); after this record is committed and the integration branch
fast-forwarded to it, `T-023` and `T-023-check` are removed with `git worktree remove` (both clean, no untracked files);
the branch `task/T-023` stays. Carried, not closed:
Amendment A-1 (app-wide read-only sessions are deferred to the owner, and if ever built the gate must be the generic
one over all write actions, never a saved-question-only carve-out); a terminal-shell *Saved questions* panel is not
built and deferred; the reviewer's UNKNOWNs and the other limitations in *Observations* stand; the index and
`schema_005_saved_question.sql` stay unwritten. Checks are software evidence only — no investment or production-data
validation. The text below is the REVIEW-time record, kept as written.

Acceptance steps **0–5 are done, stamped and ticked above** (each test-first, seen red through `verify.ps1` before the
code existed, and 5 additionally proved by operating the rendered page, keyboard travel included), and both baselines
are stamped at the untouched base `baeb33f6`. The commit chain on `task/T-023` is `baeb33f` → `184dc9f` → `e492f5a` →
`214a0a9` → `e2e9b6e` (API) → `581f662` (frontend) → `bafb3d9` (the copy repair the render found) → `87f1ab7` (the
rendered-page record) → `eea1b3a` (the served sentence and the reporting repairs) → `4f28886` (the sentence made
required) → `1569a17` (that round's record) → **`e02d70c` (the last commit that changes application code** — the page
refuses a blank sentence too, and the backend lock names the field it refuses) → `c185123` (this record, docs-only).

- **Acceptance 6 — done, at the state the acceptance asked for.** One full-suite run at the clean tree of `c185123`,
  whose application bytes are `e02d70c`'s: `PASS` (exit 0), **3057 identities — 3048 passed, 0 failed, 0 errors, 4
  skipped, 5 xfailed, 29 deselected, 1 warning**, 1842.00 s. Against the base: **+109 identities, 0 removed, 0 outcome
  changes**, all 109 passing. Against the previous HEAD run (`b95137` at `87f1ab7`): **1 removed and 2 added** — the
  rename `test_the_session_advertises_the_actions_whose_buttons_it_offers` → `test_the_session_advertises_save_question`
  and the new sentence lock — reported as removal-and-addition rather than smoothed into the base diff's 0, because both
  names live in a file this slice created and so the base comparison *cannot* see the rename. Stamp
  `runs\20261031T161109085Z_804265_c185123b`, comparison `outputs\tasks\T-023\FULL_SUITE_COMPARISON.md`.
- **Acceptance 7 — four passes** recorded in *Review*: the plan review, the implementation review (**H-A opened**), the
  scope re-review (**A-1 accepted with changes**, H-A's closure made contingent on the stamp), and this round's
  confirmation on `e02d70c` (**ACCEPT WITH FINDINGS**, 0 Blocking / 0 High — its 1 Low and 2 Nits are all record wording
  and are corrected in this file). The third pass's F-01 through F-08 are each named in its row now, five of them
  repaired or disclosed and F-04, F-07 and F-08 graded by the reviewer as needing no repair.
- **H-A — its single condition is met.** The fourth pass confirmed the full-suite stamp at the final commit was the only
  unmet condition and added no second one; that stamp is the row above. What this worker does *not* do is mark the task
  DONE: a worker may not close its own consequential task (`docs\tasks\README.md:19`), and the owner integrates.

Next, in order:

1. The final `T-023: …` commit carrying this record, with **Status: REVIEW**.
2. The handoff: the tested commit (`e02d70c`, stamped as the clean tree of `c185123`), the stamps, the test-by-test
   comparison, the four reviewer verdicts, representative screenshots, the remaining limitations, and an integration
   recommendation. No integration and no push (D5) — the owner integrates.
3. **Nothing above rebinds the stamp unless application code changes**; if it does, the full suite runs again and this
   row is restamped. Prose edits to this file do not rebind it, and `scripts\verify.ps1:322-324` digests the tree *after*
   the run, which is why no file was written while the suite was in flight.

Two questions are carried to that handoff rather than decided here: whether the terminal shell should also carry a
*Saved questions* panel (not built, not retired — *Observations*), and whether the owner wants app-wide read-only
sessions, which is the capability *Amendment A-1* removes from this task's acceptance and which nothing in this
application provides today.

The index and `schema_005_saved_question.sql` stay unwritten unless a later measured scan cost justifies them; the step-0
count does not.
