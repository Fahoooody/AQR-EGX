# Capabilities selected for building EGX Quant Lab

Discovery pass, 5 October 2026, in a Claude Code cloud session (Linux container, 4 vCPU, 15 GB RAM, no GPU).
These are development aids. The application itself depends on none of the connectors below.

| Capability | Why | Where used | Status / cost / access |
|---|---|---|---|
| Native tools (Bash, Read/Edit/Write, Grep/Glob) | Code, tests, inspection | Everywhere | Available, no extra cost |
| `uv` 0.8 + `uv.lock` | Locked, reproducible environment that also works on Windows | `pyproject.toml`, `uv.lock` | Available |
| pytest + Hypothesis | Financial invariants and property tests | `tests/` | Installed through the lock |
| Agent tool with explicit `model` per worker | Bounded parallel workers under the owner's model policy | Stage workers (see `docs/IMPLEMENTATION_LOG.md`) | Available. `sonnet` gave `claude-sonnet-5-5` and `opus` gave `claude-opus-5-5`, both confirmed from worker transcript metadata. Spawn depth is capped at 1 (`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1`), so workers cannot recurse |
| Google Drive connector (read-only use) | The handoff package lives on the owner's Drive; the Windows path is unreachable from the cloud | Read START_HERE, the architecture report and the catalogue | Owner's existing connector. Nothing was written to Drive |
| GitHub (git remote + MCP) | Push to `Fahoooody/AQR-EGX` on branch `claude/egx-quant-lab-build-xrej1s`; clone upstream candidates | Pinned Vibe-Trading checkout; Qlib from PyPI | Available. Public clones work |
| Chromium/Playwright (pre-installed) | Screenshot check of the Streamlit dashboard | Stage 3 verification | Available. No download needed |
| Skill `dataviz` | Chart and dashboard conventions | Dashboard worker | Read before chart code |
| Skill `code-review` | Critical review of integrated patches | Lead review before each push | Available |
| Skill `run` | Launch and drive the app to confirm behaviour | Dashboard verification | Available |

**Evaluated and not used**
- Bigdata.com and Quiver Quant MCP: Quiver is US-focused. Bigdata.com is a third-party news service, and the app must not depend on a connector the owner hasn't chosen for runtime. It could later be a candidate *source*, subject to its terms and the owner's choice.
- Gmail, Claude Docs and Artifacts: not needed to build the app. Nothing is published.
- No new plugins or MCP servers were installed. No billable service was activated.

**Environment limits that affect evidence**
- The network policy here **blocks** egx.com.eg, api.worldbank.org, fred.stlouisfed.org, api.gdeltproject.org, Yahoo and Stooq. PyPI and GitHub are allowed. So no live EGX source could be certified in this session, and real data enters through the documented CSV import route (`docs/schemas/csv_import.md`). On the owner's PC these hosts may be reachable. Each still needs source certification (terms, timestamps, identity) before admission.
- No GPU, so foundation-model challengers (Chronos-2, TimesFM 2.5, Kronos) were not run. They stay optional and unbenchmarked.
- Hardware measurements in reports describe this container, not the owner's Windows PC. Run `egxlab env` on the PC.
