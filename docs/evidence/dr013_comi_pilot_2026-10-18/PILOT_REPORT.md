# DR-013 v1 COMI evidence pilot: stopped at an owner capture (2026-10-18)

**Owner authorisation (relayed verbatim, summary).** A bounded COMI-only pilot with the DR-013 v1 tools; "not v2 or any
eligibility change". "If the capture route requires a manual owner action, provide the exact page and minimal saving
instructions, then stop dependent work."

## Outcome
- **STOPPED_AT_OWNER_ACTION.** No acceptable notice artifact exists yet.
  - The only preserved CIB release text is a 2026-10-17 lab curl fetch of Investegate's republished copy
    (sha256 `4d0b9458…8208`).
  - It is not an owner capture. Filing it through `rules owner-capture` would falsely attest an owner browser save.
  - Under DR-013 it would in any case only corroborate, as republisher text.
  - The direct CIB route (`cibeg.com`) was refused on 2026-10-17 (Incapsula bot challenge) and was not retried.
- **Consequences:**
  - No issuer was registered and no notice recorded.
  - No report was run; the one authorised report is reserved for after the capture.
  - No eligibility, tolerance, calendar or gate was changed.

## What was done (checks verified by command output)
| Step | Result | Evidence |
|---|---|---|
| Ownership and instructions | HEAD `d4d5dd5`; only the owner's unrelated WIP is uncommitted (CLAUDE.md, docs/APP.md, web/src/*, .claude/*), untouched | `git status` |
| Preserved evidence | Investegate copy and Mubasher article found and hashed. Neither is usable as a notice record (republisher; news) | `EVIDENCE_MANIFEST.json` |
| Locating sources | A web search (no fetch of CIB or EGX) found CIB's share page `https://www.cibeg.com/en/about-us/share-and-bank-information` and mirrors of the 3 Dec 2025 release (Investegate, ticker.app). It found no confirmable direct cibeg.com URL for the release | manifest |
| Isolation | Supported: `--root`, `--evidence-root` and `--sources` on every `ca-notice` command. Empty pilot folders `data/pilot_dr013_comi_20261018/{captures,notices}`. The production `data/verification/ca_notices` is absent before and after | `state_before/after.json` |
| Home snapshot | Byte copy of `research_home_v14_eventsource_20261018/egxlab.sqlite`; the original was never opened with SQLite. Condition: WAL 0 bytes, writer-lock pid 7308 not running, no process referencing the home, original sha and size identical before and after. Copy sha `737d7485…2c3e` equals the original; `quick_check` ok | `SNAPSHOT_MANIFEST.json` |
| Imports | `egxlab`, `ca_notice`, `notice_events` and `collection` resolve to `C:\Users\mofah\Desktop\AQR-EGX\src`; the three modules match HEAD byte-for-byte; no uncommitted change in `src/egxlab` | `inspect_copy.json` |
| COMI series (copy, read-only) | ISIN `EGS60121C018` (COMI.CA). 9 current EGX_PUBLIC_BETA history series (705-708 rows, 2023-10 to 2026-10), all `EVENT_EVIDENCE_UNRESOLVED / NO_ACCEPTABLE_SOURCE`. All nine have traded bars on Tue 16 Dec 2025 (close 117.5, vol 2,434,340) and Wed 17 Dec 2025 (close 103.8, vol 4,036,800), with no flags and no day between them | `inspect_copy.json` |
| Originals unchanged | v14 home files (sha and size): unchanged. Collector `fingerprint_inputs`: identical (`17978d24…812b`). `config/ca_notice_sources.json` and `config/egx_calendar.csv`: unchanged | `state_after.json` |

The pilot files (`SNAPSHOT_MANIFEST.json`, `inspect_copy.json`, `state_*.json`, the copy) live in the git-ignored
`data/pilot_dr013_comi_20261018/`. That new folder was created with scripts. The repo's `protect_paths` hook blocks the
Write tool under `data/`, so this report and the manifest are kept here instead.

**What the pilot expects, and what it does not claim.** The notice states only an entitlement cutoff (end of the
16 Dec session), so the effective session would be the derived 17 Dec 2025, labelled `RESEARCH_ASSUMPTION`. Session
context should pass, because the days are adjacent and both bars traded. **No heuristic result is claimed:** only the
report decides it, and any DROP_SEEN or NO_DROP is an outcome of the existing heuristic, not proof.

## Owner action needed (then the pilot resumes)
1. **Save the direct notice** in your browser, as "Web page, HTML only" or PDF:
   - **Page:** CIB's own release of 3 Dec 2025, "CIB Bonus Shares Distribution 2025", from CIB's investor relations on
     `www.cibeg.com`.
   - **Note** the exact URL from the address bar and the time you saved it.
2. **Save one page that links CIB to that exact host.**
   - **Preferred:** EGX's listed-company page for COMI showing the bank's website.
   - **Fallback (an issuer self-statement, weaker):** `https://www.cibeg.com/en/about-us/share-and-bank-information`.
3. **Record both pages** into the pilot capture folder, once per page:

```bash
"C:/Users/mofah/AppData/Local/egx-py312/Scripts/egxlab.exe" rules owner-capture --rule-id ca-notice --file "<saved file>" --url "<exact URL>" --captured-at "<YYYY-MM-DDTHH:MM:SS+03:00>" --captured-by "<you>" --browser "<browser and version>" --evidence-root "C:/Users/mofah/Desktop/AQR-EGX/data/pilot_dr013_comi_20261018/captures"
```

Then send the two sha256 values. The lab will run `register-issuer` and `record`, with `--root` and `--evidence-root`
pointing to the pilot folders, using:
- `action_key` `COMI-2025-BONUS-1`;
- `BONUS` under `bonus-b-per-n/1`, with b=1 and n=10;
- `entitlement-cutoff-stated` 2025-12-16, `distribution-date-stated` 2025-12-17 and `notice-published-stated`
  2025-12-03, each with a verbatim quote;
- no ex-date.

Then it runs the one report, with output to a new folder:

```bash
"C:/Users/mofah/AppData/Local/egx-py312/Scripts/egxlab.exe" staging ca-notice report --store "C:/Users/mofah/Desktop/AQR-EGX/data/pilot_dr013_comi_20261018/home_v14_copy/egxlab.sqlite" --isin EGS60121C018 --root "C:/Users/mofah/Desktop/AQR-EGX/data/pilot_dr013_comi_20261018/notices" --out "C:/Users/mofah/Desktop/AQR-EGX/data/pilot_dr013_comi_20261018/report_run1"
```

## Unresolved questions
1. **Linkage basis.** If CIB's release does not print the ISIN, the record must use `ISSUER_AND_CLASS_IN_NOTICE`.
   That needs the registered issuer name (exactly as entered in `register-issuer`) to appear verbatim in the
   release's linkage quote. Which name form appears in both pages ("Commercial International Bank")?
2. **Exact host.** The registry matches the host exactly: `www.cibeg.com` and `cibeg.com` are different hosts. The
   saved URL decides it, and the linkage page must name the same host.
3. **No direct page.** If `cibeg.com` does not offer the release as a page or PDF, there is no primary-tier artifact.
   The Investegate text stays corroborating only, so the pilot ends with no testable record. That is a valid outcome.
4. **The release's internal inconsistency.** Its stated bonus share count (307,851,000) disagrees with its own capital
   figures (307,085,100). This does not affect the 1-for-10 terms, but the record should note it, and the owner may
   want to quote the terms sentence only.
5. **Production config.** `config/ca_notice_sources.json` has no EGX or MCDR hosts, so only `ISSUER_REGISTERED` (or a
   republisher) is possible in this pilot.
