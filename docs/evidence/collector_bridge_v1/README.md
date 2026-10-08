# Offline collector bridge: before/after evidence (7 October 2026)

What this records: the offline bridge (`egxlab staging collector-bridge import`, module
`egxlab.staging.collector_bridge`, version `collector_bridge/1.0.0`) read the research collector's recorded observations
into a separate integration home, `data/collector_bridge_v1` (git-ignored; it holds copies of real provider payloads).
Only counts and hashes are copied here; no price, payload or real-data file is in Git.

* Collector read: `C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1` (read only). No network, no provider
  request, no change to the collector's database, settings or scheduled task.
* The bridge's own evidence files (in the integration home, not in Git): `evidence/input_fingerprints_<run>.json`, one per run.

## Runs

| Run (UTC) | Who | New records | Collector manifest sha256 | Raw files / capture files | Extra files fingerprinted | Before = after |
|---|---|---|---|---|---|---|
| 2026-10-07 19:57:34 | bridge worker, first import | 84 observations, 72 blobs, 27 derivations, 3 gaps, 1 run | `49167c29d3299368…` | 72 / 234 | 5 expansion-package files read by the worker | yes |
| 2026-10-07 19:57:39 | bridge worker, exact repeat | none (all unchanged) | `49167c29d3299368…` | 72 / 234 | the same 5 | yes |
| 2026-10-07 20:57:26 | `egxlab staging collector-bridge import`, after the review fixes (WAL-safe snapshot, capture-state rule) | none (all unchanged) | `49167c29d3299368…` | 72 / 234 | 2 (the copied parser sources) | yes |

The aggregate fingerprint differs between the first two runs (`6a8381f4…`) and the third (`aedb7746…`) only because the
third fingerprinted 2 extra package files instead of 5; the collector's own files (manifest, raw, captures) hashed the same
in every run, and the collector snapshot digest was `cb88c8f47bfa2a2e…` each time.

Independent check of the third run (outside the bridge, my own hash of every file under the collector folder, 444 files
including `manifest.sqlite-shm` and `manifest.sqlite-wal`): `18057d07403702da…` before and after, `-shm`/`-wal` byte-identical.

## Status after the third run (from `bridge_status.json`; recomputed on read)

* 84 observations (78 provider calls, 3 cache attempts without a call row, 3 archive imports); 72 blobs verified, 0 missing,
  0 mismatched; 27 derivations (26 parsed, 1 parse-failed); 3 gaps (`ATTEMPT_WITHOUT_PROVIDER_CALL`); 28 quarantined.
* Mapping: 66 resolved, 18 not applicable (market-wide snapshots, archives), 0 ambiguous, 0 unresolved.
* Per use: inspect 84 (labelled, research-only); close-only descriptive 0; OHLC analysis 0; backtest 0; recommendation 0.
  Close-only blockers: no expansion parser for EGX payloads 43, collector quarantine 28, multi-security mapping 18,
  capture state missing 14, parse failure 12, provenance gaps 3, archive not parsed 3.

## Limits

These totals come from the bridge's own run on this PC. The independent audit of `ad23e9f` did not recount them through a
complete real-package import; contract tests (`tests/unit/test_collector_bridge.py`, synthetic collectors) are what was
independently verified. Nothing here is admission for any use beyond labelled inspection.
