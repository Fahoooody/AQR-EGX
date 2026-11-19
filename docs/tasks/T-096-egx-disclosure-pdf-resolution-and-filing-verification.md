# T-096 — EGX disclosure PDF URL resolution, original filing verification, and adapter repair

Status: **IN_PROGRESS** (linked follow-up to `T-095`)
Writer: Antigravity / Orchestrator (Neon), 2026-11-19 Cairo
Worktree: `C:\Users\mofah\Desktop\AQR-EGX-wt\T-096`   Branch: `task/T-096`   Base: `b9ebb42` (`task/T-095`)
Resources: saved `T-095` HAR/replay captures, bounded read-only public PDF fetches on `www.egx.com.eg`, offline `test-home` fixtures. No credentials, cloud deployment, production collector changes, scheduler edits, or pushes.

## Why

`T-095` discovered the public disclosure feed `POST https://beta.egx.com.eg/api/bff/egx/news-search` and adopted `src/egxlab/staging/egx_disclosures.py`, but direct requests to `https://beta.egx.com.eg/downloads/Bulletins/*.pdf` returned HTTP 404, leaving original document retrieval and financial-figure verification `UNAVAILABLE`.

Inspection of `T-095`'s saved HAR (`outputs/tasks/T-095/capture/manual/evidence/capture-redacted.har`, `HAR[20]`, chunk `5d5e79beb276e1a6.js`) shows EGX's own frontend defines:
- `EGX_PUBLIC_BASE_URL = "https://www.egx.com.eg"`
- `MARKET_NEWS_DOWNLOAD_BASE_URL = "https://www.egx.com.eg/downloads/News"`
and resolves root-relative attachment links such as `/downloads/Bulletins/347732_1.pdf` against `https://www.egx.com.eg`, not `https://beta.egx.com.eg`.

## Scope and authority

- Authorized: bounded read-only public capture on approved EGX document host (`www.egx.com.eg`, <= 5 requests, >= 2.5 s spacing, zero retries on 404/refusal, stop immediately on 401/403/429/CAPTCHA); original PDF integrity & numeric verification against saved `T-095` feed data; scoped repair to `src/egxlab/staging/egx_disclosures.py` and `tests/unit/test_egx_disclosures.py`.
- Prohibited: touching `outputs/egx_collection_v1`, Windows Task Scheduler, `AQR-EGX` main checkout, `T-037`/`T-094`/`T-095` worktrees, paid models, or pushing.

## Acceptance

1. Diagnose and prove the `/downloads/Bulletins/*.pdf` 404 cause from saved HAR/JS evidence and bounded public fetch.
2. Retrieve original financial filing PDF(s) (`www.egx.com.eg`), verify issuer, publication clock status, document identity, `%PDF-` header, page count, and SHA-256 integrity.
3. Compare representative financial figures against original PDF(s) covering numerals, signs, units, currency, reporting period, and consolidated vs standalone scope (`outputs/tasks/T-096/FILING_VERIFICATION.md`).
4. Repair `src/egxlab/staging/egx_disclosures.py` (`resolve_document_url`, `DocumentCapture`, `fetch_document`, redirect allowlist, case preservation) with FAIL-first -> clean-SHA PASS `scripts\verify.ps1` stamp and independent read-only review (`APPROVE`).

## Next action

Execute bounded public capture script `outputs/tasks/T-096/capture/fetch_bulletins.py`, inspect retrieved PDFs, verify figures, then implement and verify adapter repair.

## Checks (stamps only, newest first)

| When (UTC) | Verdict | Tested identity | Command line | Stamp |
| --- | --- | --- | --- | --- |
| 2026-11-19T17:15:39Z | PASS | `HEAD e441eed8` (clean, `0` changed paths) | `python -m pytest tests/unit/test_egx_disclosures.py tests/unit/test_collector_bridge.py tests/unit/test_default_suite_isolation.py` | `outputs/tasks/T-096/runs/20261119T171539669Z_c6f3de_e441eed8/stamp.json` |
| 2026-11-19T17:13:46Z | PASS | `HEAD b9ebb426` + dirty digest `962c9527...` (`2` changed paths) | `python -m pytest tests/unit/test_egx_disclosures.py tests/unit/test_collector_bridge.py tests/unit/test_default_suite_isolation.py` | `outputs/tasks/T-096/runs/20261119T171346376Z_40e05c_b9ebb426/stamp.json` |
| 2026-11-19T17:10:48Z | FAIL | `HEAD b9ebb426` + dirty digest `89166623...` (`2` changed paths, FAIL-first TDD) | `python -m pytest tests/unit/test_egx_disclosures.py` | `outputs/tasks/T-096/runs/20261119T171048088Z_335ba7_b9ebb426/stamp.json` |

## Review

| Reviewed commit | Reviewer | Findings | Disposition |
| --- | --- | --- | --- |
| `e441eed8` | `rev-t096` (`claude-sonnet-5-5-medium`, `outputs/tasks/T-096/REVIEW_e441eed.md`) | `MAJOR-1`: `resolve_document_url` raised unwrapped `ValueError` on malformed port/IPv6 hrefs during `parse_feed`; `SHOULD_FIX-1`: unwrapped `exc.fp.read` in `_send` | **CHANGES_REQUIRED** — fixed in follow-up commit (also wrapped `ValueError` in `_AllowedRedirect`) |

## Log (newest first)

- 2026-11-19 19:22 Cairo Antigravity / Orchestrator (Neon): Fixed `MAJOR-1` (`ValueError` wrapping in `resolve_document_url` and `_AllowedRedirect`) and `SHOULD_FIX-1` (`HTTPError` body read wrapping in `_send`) with regression tests.
- 2026-11-19 19:18 Cairo Antigravity / Orchestrator (Neon): Round 1 read-only review `rev-t096` @ `e441eed8` returned `CHANGES_REQUIRED` (`MAJOR-1`, `SHOULD_FIX-1`).
- 2026-11-19 19:15 Cairo Antigravity / Orchestrator (Neon): Clean-SHA verification PASS at `e441eed8` (`68 passed, 2 deselected`).
- 2026-11-19 19:00 Cairo Antigravity / Orchestrator (Neon): Executed bounded read-only capture `outputs/tasks/T-096/capture/fetch_bulletins.py` (3 public GETs on `www.egx.com.eg`, >= 2.5 s spacing -> 3 `RemoteDisconnected`), recorded `outputs/tasks/T-096/FILING_VERIFICATION.md` (`UNAVAILABLE` original PDF agreement, `FEED-ONLY` CNFN.CA self-consistency), claimed `T-096` from `task/T-095` (`b9ebb42`).
