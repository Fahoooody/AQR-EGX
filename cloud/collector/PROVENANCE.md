# Provenance of the collector files copied into this repository (T-094)

The daily run executes the owner's collector, which lives outside this repository at
`C:\Users\mofah\Documents\ChatGPT\AQR\outputs\egx_collection_v1`. A cloud job cannot read that folder, so the four
files it needs are copied here verbatim. This file records exactly what was copied, from where, and why each file is
needed — and what was deliberately *not* copied.

Copied 2026-11-16 from the installed collector (read-only source, nothing in the owner's folder was modified):

| File | SHA-256 | Needed by |
|---|---|---|
| `collect.py` | `5A2D8611A7031D3F3F698099DF2ED42123D91D598772592083ED9D549283C821` | every collection step, and `status` |
| `inspect_data.py` | `3EB6DD26205B1D5D33B58A7CB982FA8CB5E614656C8E4870AD0C0FDC7F72A18B4` | imported by `collect.py` to parse EGX and Yahoo payloads |
| `collect_documents.py` | `35F9AE3E1D992DC8F4484895D6950846B0AB4F5386EB1CB5E08DEFB8B1A8F28D` | the optional public-document sample step |
| `build_report.py` | `3BCAFBA1F2222B9C81E2C078A7D51B43E0FA304552931903AAC3F7C2D329E818` | the human-readable collection report step |

`collect.py` is the **T-093 fix** (`5A2D8611…`, reviewed in `outputs/tasks/T-093/REVIEW_64c9762.md`, installed
2026-11-16 over the pre-fix `EE6AD44F…`). The copy here is byte-identical to the installed file, so the cloud job runs
the reviewed code and not the version that crashed the 14 and 15 November scheduled runs.

The mapping is copied too, because the collector refuses to collect before a plan exists:

| File | SHA-256 | Note |
|---|---|---|
| `../mapping/egx_current_mapping.csv` | `3F2C928537B309F3A58BDEC28D84FA862CB770559B0110CB51D78F143A7AA55D` | 222 current EGX identities, public reference data, `RESEARCH_ONLY`; the file name is its own hash |

## Not copied, on purpose

* `data/` — the collector's state (1.1 GB: 643 captures, raw payloads, the SQLite manifest). It is evidence, it belongs
  to the owner, and moving it into a repository or a cloud bucket is a separate decision that has not been taken.
* `Run-Collection.ps1` — replaced by `egxlab.ops.cloudjob`, which reproduces its steps, limits and verdicts. Keeping the
  PowerShell alongside would leave two launchers that can drift.
* `RESULTS.md`, `README.md`, `CLAUDE_HANDOFF.md`, `verification/`, `test_collection.py`, `test_launcher.py`,
  `fixtures/` — documentation and tests for the collector's own development, not needed to run it.
* `data/staging/` (322 MB) — derived import staging written by a different tool. The job neither reads nor produces it.

## Updating this copy

The collector is the owner's code. A change to it is a change to what the daily run does, so it is made in
`outputs/egx_collection_v1` first, reviewed there, and only then copied here — with the new hashes recorded in this
table in the same commit. A drift check is available:

```bash
sha256sum cloud/collector/*.py cloud/mapping/*.csv
```

and the values above are the expected ones.
