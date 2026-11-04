# News and document evidence index — 2026-11-03 (T-037)

Append-only index of the bytes this task's news work is built on. **No raw bytes are stored here or in
`fixtures/`**: every artifact below lives outside the repository, and each row records where it is, what it
contains, who supplied the route, and on what retention basis — so a fresh checkout can re-hash what is on
this machine and can see exactly what it cannot see.

`docs/evidence/**` is an index under this task's `## Scope`; the assignment's own rule is why nothing was
copied in: *accessibility or robots permission is not a licence to reuse or redistribute*, and the acquisition
record for the statement PDFs says their storage permission is **NOT_ESTABLISHED** (section 4).

## 1. Web routes probed from this machine, 2026-11-03 (15 recorded requests)

Owner of the bytes: this task's probe session. Authority for the full row set (including request times in UTC
and Africa/Cairo, and a note per request) is `outputs/aqr_news_evidence_20261103/manifest.csv`; the files
themselves are `outputs/aqr_news_evidence_20261103/raw/<n>_<host>_<path>.<ext>`. Four routes in this table are
registered as named gaps in `src/egxlab/ingest/sources.py` (`egx.beta_disclosures` rows 1-4 and 6-7,
`enterpriseam.wp_rest` rows 8-11, `cibeg.ir` rows 12-14, `mubasher.api` row 15) with
`config/source_permissions.csv` mirroring each as `UNDECIDED`. A fifth registered gap, `egx.xbrl`, appears in no
row: no route was located from this machine, so no request to one was made and it is registered with `url=None`
and that reason recorded (`sources.py:97`) — which is why the register holds five rows while this table covers
four.

| n | URL | status | bytes | sha256 | registered as |
| --- | --- | --- | --- | --- | --- |
| 1 | https://beta.egx.com.eg/ | 307 | 25 | `2fd944369ee30b7cd557608bd12c6473d699aa178d0f8cd36e39aac1ecf91c3b` | `egx.beta_disclosures` |
| 2 | http://beta.egx.com.eg/en | 302 | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `egx.beta_disclosures` |
| 3 | https://beta.egx.com.eg/en | 200 | 376,364 | `538222882cb45a74d60f63aea975de25dd42725f312abc4c057e4ca3546b46af` | `egx.beta_disclosures` |
| 4 | https://beta.egx.com.eg/robots.txt | 200 (F5 BIG-IP ASM 'Request Rejected') | 246 | `f5a121240023c799cfd9de9f787cd02295fb94d7b774efe4611720d132a72f04` | `egx.beta_disclosures` |
| 5 | https://www.egx.com.eg/ | no response (TLS reset by remote host) | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | not registered — a different host from row 3-4/6-7, and the row this task's earlier record over-attributed to `egx.beta_disclosures` |
| 6 | https://beta.egx.com.eg/en/news/296947 | 200 | 159,048 | `d2f643fc84343fb0345863ee1d82de08e033c41587bc4bfcb7de48b16f4ddd66` | `egx.beta_disclosures` |
| 7 | https://beta.egx.com.eg/sitemap.xml | 200 (F5 BIG-IP ASM 'Request Rejected') | 246 | `8897599df1a7ed01a3bd5667ecc62687f46a8ae3471ff9193dc8c45f025b9101` | `egx.beta_disclosures` |
| 8 | https://enterpriseam.com/egypt/wp-json/wp/v2/posts | 200 | 192,783 | `57775ea7ee8d1e73540c214d74e9c80afbff240038683285b9b72f9a59c1ca5b` | `enterpriseam.wp_rest` |
| 9 | https://enterpriseam.com/egypt/wp-json/wp/v2/posts?per_page=3&search=CIB | 200 | 52,206 | `b659e8474f44dc8ce645b01daac9bd023ffd73779f1f1bfab8e233543355c71d` | `enterpriseam.wp_rest` |
| 10 | https://enterpriseam.com/egypt/robots.txt | 404 | 273,547 | `d63b39ded53a531eb414cea0c890dfb2a5dbfc6d5ca44a081e84842a241be327` | `enterpriseam.wp_rest` |
| 11 | https://enterpriseam.com/robots.txt | 200 | 833 | `704b6ecff37f44cc2344374b280b958baf5bd003acc0f47fb408b988b62f355a` | `enterpriseam.wp_rest` |
| 12 | https://www.cib.eg/en/investor-relations | 302 to a cibeg.com not-found page | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `cibeg.ir` |
| 13 | https://www.cibeg.com/en/investor-relations | 200 (Imperva Incapsula JS-challenge stub) | 212 | `d02032286070b4dd9d8fbd985a7bdca8af8edf52b89ff177db3bfcb2c8a9c43d` | `cibeg.ir` |
| 14 | https://www.cibeg.com/robots.txt | 200 (Incapsula block page) | 957 | `16206e54e7bf7df00ec058fb9498b804f77e95065387c274ba376976a72dae59` | `cibeg.ir` |
| 15 | https://www.mubasher.info/robots.txt | 200 | 3,391 | `8f2904615ce308c959b0964830b7833ef6b6c22ce27da2e7853285098542bd0a` | `mubasher.api` |

Vintage: one bounded session, spaced ≥3 s, no retry storms, no bypass of any challenge. Zero of these rows is
evidence that a route will keep answering, and rows 2, 5 and 12 have the same digest because an empty body has
one hash — three different failures, one `e3b0c442…`.

## 2. Statement corpus the extraction scorecard was run over

Held outside the repo at `outputs/deepseek_statement_documents_20261019/raw/`, acquired on 2026-10-19 by an
earlier task (this task did not fetch them). Hashes below were recomputed on 2026-11-03 and each MATCHED that
task's `SHA256SUMS.txt`.

| file | bytes | sha256 | role in the scorecard |
| --- | --- | --- | --- |
| `011_infi_fy2025_financial_position_auditor.pdf` | 4,052,995 | `5ee1cbeefadfaf2b4d2560fc6c56ef493b4cf002e83baf9a5647f3edabe14ee7` | 22 reference cells, p.5 — INFI scanned Arabic |
| `013_infi_fy2024_financial_position_apr2025.pdf` | 3,503,513 | `f9ae745f7ac475012d4810a784c2f31b726e84899f3d041f3fe78909787ecd0b` | 25 reference cells, p.4 — the doc whose equity block the reference builder's later revision disagrees about (`T037-03`) |
| `025_jufo_financial_statements_2020.pdf` | 4,022,953 | `f668b09eceb86b32ca245ff19eff4e4080dbbea1118d58a103bec19a5e12ee50` | 17 reference cells, p.33 — JUFO, font-mapping artefacts |
| `027_jufo_fy2025_consolidated_fs.pdf` | 1,671,625 | `8471e73426b746df1142d0e4103643907e7abed499140b15c6a4e77730fb7707` | 22 reference cells, pp.5-6 — JUFO consolidated |
| `028_jufo_fy2025_standalone_fs.pdf` | 1,943,800 | `9d6b488392963d2f0038c2fa8ec486d4c174a9c020ac7dd8c09ce0f91fe5dad8` | 16 reference cells, pp.5-6 — JUFO standalone |
| `024_jufo_annual_report_2025.pdf` | 4,780,241 | `f5f3abab2d167c78bf46f7f4ea6941259c72cc900d87b4f09ea26f9f4cdf711d` | decoy, 0 cells — English headings, body in images |

The five scored documents are 15,194,886 bytes together. The acquisition folder holds 30 files /
60,572,484 bytes — 10 PDFs (57,382,734 bytes) plus 20 supporting route captures (15 `.html`, 3 `.json`, 2 `.txt`;
3,189,750 bytes).
`probe_summary.csv` (961 bytes, sha256 `8b21422a1987bb6d…` prefix) carries the per-file text-layer census for all
ten PDFs, and it produced the corpus's most consequential fact: **0 Arabic-Indic digits in the native text layer
of every one of the ten documents** (`pages_with_any_arabic_indic_digit = 0` throughout), and 0 Arabic letters in
nine of them — `028` alone reports 2 Arabic letters on 1 of its 61 pages, a marginal artefact, not a reading
layer. Against that, the same layers hold 1,638–13,731 ASCII digits per file (`024` lowest, `027` highest), so the
"text layer" on the Arabic scans is a garbled scanner transliteration, not
recoverable Arabic.

## 3. Extraction-eval artifacts (the scorecard itself)

All at `outputs/aqr_news_extraction_eval_20261103/`. Recomputed here on 2026-11-03 (first 16 hex digits):

| artifact | bytes | sha256 prefix | what it holds |
| --- | --- | --- | --- |
| `out/reference.json` | 185,587 | `66018461cff0f309` | 102 cells over 5 docs / 7 document-page pairs (PDF pages 4, 5, 6 and 33 — four distinct page numbers), 34 foot-pinned, `n_null_cells = 3`; every cell `provenance = "agent-inspected (independent visual reading)"`, `owner_confirmed = false` |
| `out/scorecard.csv` | 9,270 | `e1993ec16c31db8d` | the per-arm, per-cell scores |
| `out/scorecard.json` | 167,699 | `9bc72616d2d82de5` | same, machine-readable |
| `FINDINGS.md` | 15,988 | `e0cea6f743f5df1c` | denominators, exclusions, and the audit of the package's own scorer |
| `SCORECARD.md` | 9,344 | `e32c28f4439835b1` | the headline numbers with their sample composition |
| `REFERENCE.md` | 19,337 | `9ed5d93704d5ef23` | how each reference cell was read and pinned |
| `renders/` | 45 files, 6,482,680 bytes | — | the page images the reference reading was made from; cells cite render sha256 |
| `out/arm1_repo_native_path/`, `arm2_pymupdf_geom/`, `arm3_pdftotext_layout/`, `arm4_paddleocr_local/` | — | — | the four arms, including arm1 = the repository's own `egxlab.extract.pdf` path |

Headline denominators, quoted so a fresh checkout has them even when the artifacts are not reachable:
47.1% (40/85) of addressable value cells for arm1, 0/45 for its Arabic-Indic scanned cells, arm4 covering
exactly 4 of the 7 document-pages. These are a capability-designed sample of 7 statement pages, not a
statistical sample of anything, and no number here is a reliability claim about future documents. The outside
`FINDINGS.md` and `SCORECARD.md` write this same denominator as "5 docs / 7 pages" (once as "7 doc+pages"),
which is the 7 document-page pairs above — four distinct PDF page numbers, not seven pages of one document.

**Known artifact conflict, unresolved deliberately:** `out/reference.json` (file mtime 2026-11-03 04:22:47
Africa/Cairo = 02:22:47 UTC) was produced by an earlier revision of `scripts/build_reference.py` (mtime
04:42:53 Cairo = 02:42:53 UTC). The difference is measurable, not inferred: the current builder cites **15**
re-read renders (14 at zoom 16/24 plus `013_p04_eq23a_z12.png`; 20 such files exist in `renders/`) and **none of
the 15 appears anywhere in the delivered JSON**, and the builder's `CA_FOOT_2023` pins the 2023 current-asset
leaf at **29,102,824** where the delivered JSON still carries the agent's earlier **29,602,824** reading — a
correction the builder says it made from `013_p04_cust23_z16.png` after the JSON was written. So re-running the
builder would change *adopted cells and their footing identities*, not the exclusions: its `EXCLUDED` list and
the JSON's `excluded_readings` are both 4 blocks over docs 013, 013, 011, 024. The delivered JSON is the oracle
the scores use; the conflict is owner-decision-pending as `T037-03`, and no cell from either revision is
owner-confirmed.

## 4. Why none of this is committed into `fixtures/news_20261103/`

The acquisition record for the statement PDFs — `outputs/deepseek_statement_documents_20261019/SOURCE_ACCESS_AND_PERMISSION.csv`
— says, in its own fields:

- INFI (row `S01`, host `foodico.com`): `permission_for_ongoing_storage = NOT_ESTABLISHED`,
  `permission_unknown = YES`, principal restriction "robots is guidance, not a licence. No statement about
  reuse or bulk storage".
- JUFO (row `S02`, host `www.juhayna.com`): same `NOT_ESTABLISHED`, and the host's own guidance
  `Disallow: /*.pdf$` was fetched **after** the PDFs were downloaded — the record states the documents were
  obtained from a route the site asks crawlers not to fetch.

Committing 15.19 MB (15,194,886 bytes — the five scored PDFs), 19.98 MB (19,975,127 bytes — all six PDFs this
index lists) or the folder's whole 60.6 MB into a shared
repository would be redistribution under a basis the record itself calls unestablished, and the bytes would
then propagate to every other worktree of `AQR-EGX` — including the one running the quantitative-engine work
in parallel — and into any later push. The assignment's rules point the other way: do not equate accessibility
with a licence, treat a blocked source as a recorded gap with a permitted alternative, and do not take
production-data actions on an assumption.

The in-repo route that *is* permitted already exists: `src/egxlab/newsdoc/intake.py` takes a file or a folder a
person is allowed to hold, and refuses to write a single byte until `granted_by`, `retention_basis`,
`source_identity` and `run_id` are all stated. So the fixtures decision is an owner decision, not a gap in the
pipe — recorded under `## Owner decisions` in the task file.

## 5. What a fresh checkout can verify from this file alone

Nothing about the bytes themselves (they are outside by design), but everything about the claim: each hash,
size and role above is checkable with `certutil -hashfile <path> SHA256` or `hashlib.sha256(open(p,'rb').read())`
on a machine that holds the folder, and the scorecard denominators in section 3 are quoted in the record so a
reviewer can compare them against `out/scorecard.csv` rather than against prose.

## 6. Corrections appended after the first commit (`dab5796`)

This file is append-only, so a corrected line keeps its superseded wording here rather than rewriting history.
All five were found by re-running the recomputation script and by an independent review against the artifacts,
not by re-reading the prose. Four of the five narrow or fix a count; the fifth changes what a claim rests on.
Item 3 as first written failed to quote the whole of the sentence it replaced, and a third independent review
caught that: the missing clause is restored below. So this list has been corrected as well as appended to, and
saying "nothing was deleted" about the corrections themselves would have been wrong.

1. **Section 1, route count.** Was: *"Five of these routes are registered as named gaps in
   `src/egxlab/ingest/sources.py` (`egx.beta_disclosures`, `egx.xbrl`, `cibeg.ir`, `mubasher.api`,
   `enterpriseam.wp_rest`) with `config/source_permissions.csv` mirroring each as `UNDECIDED`."* Now: four of
   the fifteen probed rows map to register gaps, and `egx.xbrl` is a
   fifth registered gap that appears in **no** probe row, because no route was located from this machine. The
   old sentence made it look as though every registered gap had a probe behind it.
2. **Section 2, folder composition.** Was: *"20 supporting HTML/JSON route captures"*. Now: *"15 `.html`, 3
   `.json`, 2 `.txt`"* — the two `.txt` captures were folded into neither extension named, so the stated
   composition did not add up to the stated 20.
3. **Section 3, builder re-read renders.** Was: *"cites ~12 zoom-16/24 re-read renders that appear nowhere in the
   delivered JSON and states that a re-read corrected two agent misreads in the doc-013 equity block"*. Now:
   **15** (14 at zoom 16/24 plus one zoom-12), counted from the builder source, and still none of them in the
   delivered JSON. The second half of the superseded sentence was kept out of the first version of this
   correction; it is accurate and belongs here — `scripts/build_reference.py:580-589` records that the doc-013
   equity leaves were first read at zoom 5/10, did not foot (residual 1,000,500 for 2024 and 500 for 2023), were
   parked as unresolved rather than forced, and that the zoom-16/24 re-read corrected **two** reads (legal
   reserve 2024 = 3,733,490, where U+0663 was read as U+0662; general reserve = 426,558 in both columns, where
   two U+0665 loops were read as one U+0660 dot). Those corrections are what make the printed equity totals foot
   in both columns.
4. **Section 3, what re-running the builder would change.** Was: *"Re-running the builder would change at least
   two excluded blocks."* That is wrong in kind: the builder's `EXCLUDED` list and the JSON's
   `excluded_readings` are both 4 blocks over docs 013, 013, 011 and 024, so the exclusions would not move. What
   would change is the *adopted cells and their footing identities* — `CA_FOOT_2023` pins the 2023 current-asset
   leaf at 29,102,824 where the delivered JSON still carries the agent's 29,602,824.
5. **Section 4, MB rounding.** Was: *"15.2 MB (the five scored PDFs), 19.9 MB (all six PDFs this index lists)"*.
   Now exact bytes alongside the decimal, because 19,975,127 rounds to 20.0 MB, not 19.9.
## 7. Identifier alias — the news workstream now calls this task `N-01` (appended 2026-11-04, nothing above changed)

The task that produced this index is **`N-01`** in the news workstream. It is still **`T-037`** everywhere the shared
tooling speaks, and that duplication is not drift left unexplained: `scripts/verify.ps1:38` validates `-Task` against
`^T-\d{3,}$` (so `N-01` is refused at the parameter block), `:174` puts every stamp under `<OutRoot>\<Task>\<kind>\<stampId>`,
`:181` defaults the expected branch to `task/<Task>`, and `docs/tasks/README.md:3` defines the task ID as "`T-` plus
three or more digits". Changing the identifier those tools use is a shared-tooling change this task does not own, so
`T-037` is kept as the **legacy alias** and `N-01` is the news workstream's name for the same single task.

| news ID | legacy ID | title (verbatim from the record's first line) | branch | commits | where the legacy ID is frozen |
| --- | --- | --- | --- | --- | --- |
| `N-01` | `T-037` | "T-037 — News and document evidence foundation (phase 1: evidence, then first usable pipe)" | `task/T-037` (worktree `C:\Users\mofah\Desktop\AQR-EGX-wt\T-037`) | base `d2d3bcc`; branch tip when this table was written `33870a1`; 30 commits on this branch carry `T-037` in the subject, from `9f3cdbd` onward | this file's title line; `docs/tasks/T-037-news-document-evidence-foundation.md`; every `stamp.json` `task` field and every directory under `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\tasks\T-037\`; every commit subject on `task/T-037` |

No second news task exists to number, and that is a checked fact rather than an assumption: `ls docs/tasks/` gives 24
records in this worktree and 36 in the main checkout, and exactly one of them is news-titled (`T-037`, which is not in
the main checkout at all — `git ls-files docs/tasks | grep -c T-037` returns 0 there, because nothing of this branch has
been integrated). `git branch -a | grep -i news` returns nothing. `grep -rInE "\bN-[0-9]{2}\b" docs src scripts config
tests` returns **0** hits, so `N-01` was free when it was taken and `N-02` onward are **unassigned**, not reserved by
anyone else. The deferred slices (sentiment, stance, narrative, embeddings, autonomous reports) live inside the same
record under `## Deferred work` and would receive `N-02`, `N-03`, … only if the owner opens separate records for them;
they were not given numbers here, because inventing task records is not bookkeeping.

Which root each quoted path sits in, because `outputs\` alone is ambiguous on this machine and this index cites both:
- `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\` — the research package `aqr_news_research_package_20261103`, the
  route probes `aqr_news_evidence_20261103`, the extraction scorecard `aqr_news_extraction_eval_20261103`, the statement
  corpus `deepseek_statement_documents_20261019` (§2), the harness stamps `tasks\T-037\`, and the design notes
  `aqr_news_foundation_20261103\ARCHITECTURE.md` and `REUSE_GAP_MATRIX.md`.
- `C:\Users\mofah\Desktop\AQR-EGX-wt\outputs\aqr_news_foundation_20261103\_scratch\` — the verification and mutation
  controls (`_verify_index.py`, `_stamp_census.py`, `_mutate_repair.py`, `_mutate_v2grant.py`, `_probe_v2grant.py`) and
  their run captures.

Nothing was moved, renamed or deleted for this alias: no folder path, no branch, no committed blob above this section.
The bytes §1–§6 index are the same bytes; only the task's name changed, and only forward-looking. What a reader should
**not** infer from `N-01`: that the T-numbered history below it was rewritten (it was not), that a shared tool now
accepts `N-` (it does not — see `verify.ps1:38`), or that the news workstream has several tasks (it has one).
