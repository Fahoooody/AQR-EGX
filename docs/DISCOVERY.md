# Source Scout discovery pipeline (`src/egxlab/discovery/`)

Finds candidate sources (**leads**) and records provenance. A lead is never trading evidence by itself; retrieved text is data, never instructions.

## Architecture
`adapters.py` (parse one public format each) -> `queue.py` (append-only `DiscoveryLead` + `LeadStatusEvent` docs in the canonical store)
-> `runner.py` (`run_discovery`, CLI). Network I/O exists only in `transport.py` (`HttpTransport`; `FixtureTransport` replays `fixtures/http/*.json`).
Adapters: `openalex.api`, `arxiv.api`, `semanticscholar.api`, `gdelt.api`, `github.repos` (named `owner/repo` only, no search), `rss.publisher`
(query = feed URL), `egx.disclosures` (DISABLED, layout assumed from a fixture). None is CERTIFIED; each carries terms note and retention basis.

## States
`NEW -> FETCHED -> EXTRACTED -> ADMITTED | REJECTED | DUPLICATE | FAILED`. State = highest-`seq` event (`<lead_id>:<seq>`), so history cannot fork.
FAILED keeps `attempts`, `next_attempt_at`, `last_error`; transient errors back off (900 s doubling, cap 24 h, 5 attempts), permanent ones are terminal.
REJECTED: robots disallow, oversize body, no extractable text. Paper/repo/dataset leads are admitted as `research_lead` only; news/disclosure leads from
fixtures (or a CERTIFIED real source) go through `news.ingest_document` for issuer linking; real UNCERTIFIED sources yield research leads, no claims.

## Dedupe and provenance
Canonical URL (lower-case host, no fragment/utm_*/fbclid/gclid/default port/trailing slash, sorted params); keys `doi:`, `arxiv:` (no version), `github:`;
later keys merge onto the first lead; near-duplicate titles (`normalize_title`) and identical content hashes become DUPLICATE. FIXTURE and REAL leads never share identity.
Every fetch (listing or page) stores a `SourceObservation`: origin (FIXTURE for fixture runs), status, sha256 of raw bytes, parser version, adapter retention basis;
`published_at` only if the source states it (GDELT `seendate` is not publication time).

## Limits (per run, `Limits`)
`max_leads` 50 new leads, `max_fetches` 25 requests, `max_bytes` 20 MB, `max_body_bytes` 2 MB per response. Over-budget work stays NEW and resumes next run.
HttpTransport: 15 s timeout, 3 retries on 429/5xx/connect errors with backoff, 1 s per-host interval, robots.txt for HTML pages, descriptive User-Agent
(set `EGXLAB_CONTACT` to your email). A run id is resumable; a COMPLETE run id is skipped. Run `egxlab discover queue --state FAILED` to inspect.

## Owner validation on your PC (writes to your real store, origin REAL)
```
uv run egxlab discover run --source openalex --query "momentum emerging markets" --live --max-leads 5
uv run egxlab discover run --source arxiv --query "cross-sectional momentum" --live --max-leads 5
uv run egxlab discover run --source semanticscholar --query "volatility targeting" --live --max-leads 5
uv run egxlab discover run --source gdelt --query "Egypt stock exchange" --live --max-leads 5
uv run egxlab discover run --source github --query HKUDS/Vibe-Trading --live
uv run egxlab discover run --source rss --query https://<publisher>/feed.xml --live     # review that publisher's terms first
```
Check: exit code 0, `errors: []`, `queue` shows ADMITTED leads, observations have HTTP 200 and the expected hashes. Offline demo: omit `--live` (uses `fixtures/http`).
Not yet validated against real responses: all of the above (see `docs/evidence/discovery_live_validation.md`). `egx.disclosures` must be re-characterised before enabling.
