"""``egxlab`` command line. Run ``uv run egxlab --help``."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from egxlab import contracts as C
from egxlab.config import ROOT, load_settings


def _settings(a):
    kw = {}
    if a.mode:
        kw["mode"] = a.mode
    if a.home:
        kw["home"] = Path(a.home)
    if getattr(a, "profile", None):
        kw["risk_profile"] = a.profile
    return load_settings(a.config, **kw)


def _store(st):
    from egxlab.db.store import Store

    return Store.open(st.db_path)


def cmd_env(a):
    from egxlab.ops.env import measure

    st = _settings(a)
    print(json.dumps({**measure(st.home), "mode": st.mode, "data_home": "<configured>", "ai_provider": st.ai.provider}, indent=2))


def cmd_demo(a):
    from egxlab.ops import demo

    st = _settings(a)
    if st.mode != "demo":
        sys.exit("demo requires --mode demo (or app.mode = 'demo')")
    s = demo.build(st, with_strategy=not a.no_strategy)
    try:
        rs = demo.replay(s, st, a.replay)
        if rs:
            r = rs[-1]
            print(f"DEMO report ({r.status}) for {r.report.as_of_session}: {r.paths['md']}")
        else:
            print(f"DEMO home built at {st.home} (no replay requested)")
    finally:
        s.close()


def cmd_daily(a):
    from egxlab import pipeline

    st = _settings(a)
    s = _store(st)
    try:
        r = pipeline.run_daily(s, st, as_of=date.fromisoformat(a.as_of) if a.as_of else None)
        print(json.dumps({"status": r.status, "reused": r.reused, "report_id": r.report.report_id,
                          "files": {k: str(v) for k, v in r.paths.items()}, "flags": r.report.body["coverage"]["flags"]}, indent=2))
    finally:
        s.close()


def cmd_import(a):
    from egxlab.ingest.csv_import import import_csv
    from egxlab.ops.entry import append_imported_event

    st = _settings(a)
    s = _store(st)
    try:
        # ledger rows go through the owner-entry boundary (rebuild check, mode scope, hash-chained writer, one transaction)
        rep = import_csv(s, a.path, a.kind, ledger_sink=lambda ev: append_imported_event(s, ev, st.mode))
        print(rep if isinstance(rep, str) else json.dumps(getattr(rep, "as_dict", lambda: rep.__dict__)(), indent=2, default=str))
    finally:
        s.close()


def cmd_news(a):
    from egxlab.extract.feeds import extract_feed
    from egxlab.extract.html import extract_html
    from egxlab.extract.pdf import extract_pdf
    from egxlab.news import ingest_document

    st = _settings(a)
    s = _store(st)
    origin = C.Origin(a.origin)
    kw = dict(origin=origin, source_id=a.source_id, source_identity=a.source_identity,
              fetched_at=datetime.fromisoformat(a.fetched_at) if a.fetched_at else C.utcnow(), retention_basis=a.retention)
    p = Path(a.path)
    try:
        docs = (extract_feed(p, **kw) if p.suffix in (".xml", ".rss") else
                [extract_pdf(p, source_url=a.url, **kw)] if p.suffix == ".pdf" else [extract_html(p, source_url=a.url, **kw)])
        n = sum(len(ingest_document(s, d)) for d in docs)
        print(f"{len(docs)} document(s), {n} issuer-linked claim(s)")
    finally:
        s.close()


def _entry_origin(st):
    """Owner entries are labelled by the home: DEMO in a demo home, MANUAL (owner-entered) in a real one."""
    return C.Origin.DEMO if st.mode == "demo" else C.Origin.MANUAL


def cmd_fill(a):
    from egxlab.ops.entry import record_fill

    st = _settings(a)
    s = _store(st)
    try:
        eid, new = record_fill(s, account_id=st.account_id, side=a.side, security_id=a.security_id, trade_date=date.fromisoformat(a.date),
                               quantity=Decimal(a.qty), price=Decimal(a.price), fees=Decimal(a.fees),
                               settlement_date=date.fromisoformat(a.settlement_date) if a.settlement_date else None,
                               submission_id=a.submission_id or uuid.uuid4().hex, note=a.note or "",
                               origin=_entry_origin(st), mode=st.mode)
        print(f"{'recorded' if new else 'already recorded (idempotent retry)'}: {eid}")
    except ValueError as e:
        sys.exit(f"Not recorded: {e}")
    finally:
        s.close()


def cmd_cash(a):
    from egxlab.ops.entry import record_cash

    st = _settings(a)
    s = _store(st)
    try:
        eid, new = record_cash(s, account_id=st.account_id, kind=a.kind, on=date.fromisoformat(a.date), amount=Decimal(a.amount),
                               submission_id=a.submission_id or uuid.uuid4().hex, security_id=a.security_id, reference_id=a.reference,
                               note=a.note or "", origin=_entry_origin(st), mode=st.mode)
        print(f"{'recorded' if new else 'already recorded (idempotent retry)'}: {eid}")
    except ValueError as e:
        sys.exit(f"Not recorded: {e}")
    finally:
        s.close()


def cmd_correct(a):
    from egxlab.ops.entry import record_correction

    st = _settings(a)
    s = _store(st)
    try:
        eid, new = record_correction(s, account_id=st.account_id, corrects_event_id=a.event_id, on=date.fromisoformat(a.date),
                                     reason=a.reason, submission_id=a.submission_id or uuid.uuid4().hex,
                                     origin=_entry_origin(st), mode=st.mode)
        print(f"{'recorded' if new else 'already recorded'}: {eid} (corrects {a.event_id})")
    except ValueError as e:
        sys.exit(f"Not recorded: {e}")
    finally:
        s.close()


def cmd_verify(a):
    from egxlab import pipeline
    from egxlab.ledger.writer import verify_chain

    st = _settings(a)
    s = _store(st)
    try:
        ok, bad = verify_chain(s)
        print(f"ledger chain: {'ok' if ok else f'BROKEN at seq {bad}'}")
        if a.report_id:
            probs = pipeline.verify_report(s, a.report_id, Path(a.json) if a.json else None)
            print("report reproduces stored records" if not probs else "\n".join(probs))
    finally:
        s.close()


def cmd_backup(a):
    from egxlab.ops import backup

    st = _settings(a)
    res = backup.snapshot(st.home, st.db_path.name, Path(a.dest) if a.dest else st.backups_dir)
    cp = backup.checkpoint(st.db_path, st.home / "checkpoints.jsonl", note=f"backup {res.path.name}")
    print(json.dumps({"backup": str(res.path), "restic": res.restic, "ledger_head": res.manifest["ledger_head"],
                      "integrity": res.manifest["integrity_check"], "checkpoint": cp}, indent=2))


def cmd_restore(a):
    from egxlab.ops import backup

    m = backup.restore(Path(a.backup_dir), Path(a.target))
    print(f"restored {len(m['files'])} files to {a.target}; ledger head {m['ledger_head']}")


def cmd_paper(a):  # one-command reproducible paper compiler (T-150)
    from egxlab.research import paper_build

    out = paper_build.build(a.lakehouse_home, a.snapshot, a.out, a.quarto)
    print(json.dumps({"label": "RESEARCH_ONLY", "out": str(out), "manifest": str(out / "MANIFEST.json")}, indent=2))


def cmd_research(a):
    if a.action == "crash-warning":
        from egxlab.lakehouse.research_snapshot import PREFIX
        from egxlab.research import crash_warning

        snap = Path(a.snapshot) if a.snapshot else sorted((Path(a.lakehouse_home) / "derived").glob(PREFIX + "*"))[-1]
        d = crash_warning.run(snap)
        print(json.dumps({"snapshot": snap.name, "out": str(snap / "crash_warning"), "panel": d["panel"]}, indent=2))
        return
    if a.action == "model-lab":  # sealed walk-forward model lab on a lakehouse research snapshot (T-148)
        from egxlab.lakehouse.research_snapshot import PREFIX
        from egxlab.research import model_lab

        snap = Path(a.snapshot) if a.snapshot else sorted((Path(a.lakehouse_home) / "derived").glob(PREFIX + "*"))[-1]
        out = model_lab.run(snap, horizons=tuple(int(x) for x in a.horizons.split(",")), models=tuple(a.models.split(",")),
                            top_liquid=a.top_liquid)
        print(json.dumps({"label": "RESEARCH_ONLY", "out": str(out)}, indent=2))
        return
    from egxlab.research import registry

    if a.action == "factors":  # RESEARCH_ONLY factor library on a lakehouse research snapshot (T-145)
        from egxlab.quant.egx_factors import write_factors

        snaps = sorted((Path(a.lakehouse_home) / "derived").glob("research_snapshot_*"))
        out = write_factors(a.snapshot or snaps[-1], home=a.lakehouse_home, min_tier=a.min_tier, numeraire=a.numeraire)
        print(json.dumps({"label": "RESEARCH_ONLY", "out": str(out)}, indent=2))
        return
    st = _settings(a)
    if a.action == "paper-packet":
        from egxlab.db.store import Store
        from egxlab.quant.experiments import QuantHome
        from egxlab.api.quant_view import quant_home_folder
        from egxlab.research import paper_readiness as PR

        out_dir = Path(a.out_dir) if getattr(a, "out_dir", None) else (st.home / "paper_packet")
        if getattr(a, "verify", False):
            ok, errs = PR.verify_paper_packet(out_dir)
            print(json.dumps({"ok": ok, "out_dir": str(out_dir), "errors": errs}, indent=2))
            if not ok:
                sys.exit(1)
            return
        if not st.db_path.exists():
            sys.exit(f"no database in this home yet ({st.db_path})")
        ro = Store.open_readonly(st.db_path)
        try:
            qfolder = quant_home_folder(st.home, st.mode)
            qh = QuantHome(qfolder) if (qfolder / "quant.sqlite").exists() else None
            pkt = PR.build_paper_packet(ro, quant_home=qh)
        finally:
            ro.close()
        paths = PR.export_paper_packet(pkt, out_dir)
        print(json.dumps({
            "ok": True,
            "manifest_sha256": pkt["manifest_sha256"],
            "out_dir": str(out_dir),
            "files": {k: str(v) for k, v in paths.items()},
        }, indent=2))
        return

    s = _store(st)
    try:
        if a.action == "list":
            for h, status in registry.queue(s):
                n = len(registry.family_trials(s, h.family))
                print(f"{h.hypothesis_id}  [{status.value if status else '?'}]  family={h.family} trials={n}  {h.title}")
        elif a.action == "add":
            h = C.Hypothesis.model_validate_json(Path(a.file).read_text(encoding="utf-8"))
            print("registered" if registry.register_hypothesis(s, h) else "already registered")
        elif a.action == "run":
            from egxlab.db.store import Store
            from egxlab.research import workflow

            h = s.get(C.Hypothesis, a.hypothesis_id)
            if h is None:
                sys.exit(f"unknown hypothesis {a.hypothesis_id}")
            cfg = json.loads(a.config or "{}")
            if st.mode == "demo":
                cfg = {"origin": "DEMO", "allow_rule_origins": ["FIXTURE", "DEMO"], "knowledge": "available", **cfg}
            ro = Store.open_readonly(st.db_path)          # research reads through a read-only handle
            try:
                out, pkt = workflow.evaluate_and_package(ro, s, h, config=cfg, seed=a.seed, code_revision=_git_rev(),
                                                         packets_dir=st.home / "registry" / "packets",
                                                         requeue_reason=a.requeue_reason, requeue_by=a.owner or "Owner")
            finally:
                ro.close()
            print(json.dumps({"trials_written": len(out.trials), "metrics": out.metrics,
                              "packet": None if pkt is None else pkt.packet_id,
                              "gates": [] if pkt is None else [g.model_dump() for g in pkt.gates],
                              "all_passed": None if pkt is None else pkt.all_passed}, indent=2, default=str))
        elif a.action == "judge":
            from egxlab.agents.providers import RunBudget, make_provider
            from egxlab.agents.roles import judge_packet

            pkt = s.get(registry.PromotionPacket, a.packet_id)
            if pkt is None:
                sys.exit(f"unknown packet {a.packet_id}")
            from egxlab.agents.attempts import StoreJournal

            budget = RunBudget.from_config(st.ai)
            # accounting only: each judge command is its own scope, so a later command asks again
            budget.journal = StoreJournal(s, scope=f"judge:{pkt.packet_id}:{uuid.uuid4().hex[:8]}", origin=C.Origin.MANUAL)
            out = judge_packet(make_provider(st.ai), budget, registry.packet_json(pkt), pkt.all_passed)
            if out.data:
                registry.add_judge_note(s, pkt, reviewer=f"Independent Judge ({st.ai.provider}:{st.ai.model or '-'})",
                                        note=json.dumps(out.data, ensure_ascii=False), recommendation=out.data["recommendation"])
            print(json.dumps({"status": out.status, "data": out.data, "flags": out.flags}, indent=2, ensure_ascii=False))
        elif a.action == "approve":
            rec = registry.approve(s, a.packet_id, approved_by=a.owner, statement=a.statement)
            print(f"approved {rec.strategy_version} as {rec.approval_id}")
        elif a.action == "retire":
            registry.retire(s, a.approval_id, by=a.owner, reason=a.statement, origin=C.Origin.MANUAL)
            print("retired")
    finally:
        s.close()


def cmd_scheduled(a):
    """What the OS scheduler runs after the close: daily report (idempotent) → coherent backup → checkpoint."""
    from egxlab import pipeline
    from egxlab.db.store import WriterLocked
    from egxlab.ops import backup

    st = _settings(a)
    try:
        s = _store(st)
    except WriterLocked as e:
        sys.exit(f"another writer is active, retry later: {e}")
    try:
        r = pipeline.run_daily(s, st)
    except Exception as e:  # noqa: BLE001 - run_daily recorded the outcome (egx_run_state) and re-raised
        # Known limitation: no backup or checkpoint is taken after a failed run; the next scheduled run (a FAILED run is
        # restartable) takes them once the report completes.
        state = getattr(e, "egx_run_state", None) or {}
        outcome = state.get("outcome")
        run_note = {
            "recorded_failed": "the run is recorded FAILED and can be retried",
            "not_registered": "no run was registered, so nothing was recorded",
            "finalized_kept": f"the run's earlier final status was kept ({state.get('reason')})",
            "not_recorded": "the failure could not be recorded; the run may still show STARTED (a same-run retry recovers it)",
        }.get(outcome, "the run state is unknown; the run may still show STARTED")
        sys.exit(f"daily run FAILED ({type(e).__name__}: {e}); {run_note}; no backup or checkpoint was taken")
    finally:
        s.close()
    res = backup.snapshot(st.home, st.db_path.name, st.backups_dir, label="scheduled")
    cp = backup.checkpoint(st.db_path, st.home / "checkpoints.jsonl", note=f"after {r.report.report_id}")
    problems = backup.check_against_checkpoints(st.db_path, st.home / "checkpoints.jsonl")
    print(json.dumps({"report": r.report.report_id, "status": r.status, "reused": r.reused, "backup": str(res.path),
                      "restic": res.restic, "checkpoint_seq": cp["seq"], "checkpoint_problems": problems}, indent=2))


def cmd_outcomes(a):
    """Matured forward forecasts: interval coverage and pinball loss per model and horizon."""
    import pandas as pd

    from egxlab.marketdata import bars_asof
    from egxlab.pipeline import origins_for
    from egxlab.research.scoring import evaluate_mature

    st = _settings(a)
    s = _store(st)
    try:
        allowed = origins_for(st.mode)
        bars = bars_asof(s, origins=sorted(allowed, key=lambda o: o.value))
        if bars.empty:
            sys.exit("no price data")
        panel = bars.pivot(index="session", columns="security_id", values="close").sort_index()
        cal = list(panel.index)
        fcs = [f for f in s.query(C.ForecastDistribution) if f.origin in allowed]
        rows = []
        for (m, h) in sorted({(f.model_id, f.horizon_sessions) for f in fcs}):
            res = evaluate_mature([f for f in fcs if f.model_id == m and f.horizon_sessions == h], panel, cal[-1], sessions=cal)
            rows.append({"model": m, "h": h, **res.counts, "coverage_90": res.coverage_90.get("coverage"),
                         "coverage_50": res.coverage_50.get("coverage"), "crps": res.crps_mean})
        print(pd.DataFrame(rows).to_string(index=False))
        print("Overlapping daily forecasts are dependent: effective outcomes ~ n_scored / h.")
    finally:
        s.close()


def cmd_selfcheck(a):
    from egxlab.ops import selfcheck

    work = Path(a.work)
    out = Path(a.out) if a.out else ROOT / "data" / "verification" / f"selfcheck_{C.utcnow().strftime('%Y%m%dT%H%M%SZ')}.json"
    ev = selfcheck.run(work, out, set(a.skip or []))
    for k, v in ev["checks"].items():
        print(f"{k:18} {v['status']}  {v.get('error', '')}")
    print(f"verdict: {ev['verdict']}" + (f" (skipped: {', '.join(ev['skipped'])})" if ev["skipped"] else ""))
    print(f"evidence: {out}")
    sys.exit({"PASS": 0, "PARTIAL": 2}.get(ev["verdict"], 1))


def cmd_verify_scheduled(a):
    """Verify a home written by the scheduled command (used by the Windows Task Scheduler test)."""
    from egxlab.ops import selfcheck

    st = _settings(a)
    r = selfcheck.verify_scheduled_home(st.home, st.mode, expect_reports=a.expect_reports)
    print(json.dumps(r, indent=2, default=str))
    sys.exit(0 if not r["problems"] else 1)


def cmd_dashboard(a):
    st = _settings(a)
    app = ROOT / "src" / "egxlab" / "ui" / "app.py"
    env_args = ["--", "--mode", st.mode] + (["--home", str(st.home)] if a.home else [])
    # run from the repository root so its .streamlit/config.toml (theme) applies
    sys.exit(subprocess.call([sys.executable, "-m", "streamlit", "run", str(app), "--server.headless", "true",
                              "--server.address", "127.0.0.1", *env_args], cwd=str(ROOT)))


def _app_running(port: int) -> dict | None:
    import httpx

    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/v1/session", timeout=1.5)
        if r.status_code == 200 and r.json().get("meta", {}).get("api_version", "").startswith("egx-api/"):
            return r.json()["data"]
    except Exception:  # noqa: BLE001 - nothing listening, or something else is
        return None
    return None


def _port_free(port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def cmd_app(a):
    """The browser interface (local only, 127.0.0.1). Closing the browser does not stop scheduled jobs; stopping this
    command stops only the interface."""
    import threading
    import time
    import webbrowser

    import uvicorn

    from egxlab.api.app import DIST, create_app

    st = _settings(a)
    # resolve every folder this interface would serve (options first, then environment defaults) before deciding anything
    root = a.collector_root or os.environ.get("EGXLAB_COLLECTOR_ROOT")
    collector_root = Path(root) if root else None
    staging = getattr(a, "staging_home", None) or os.environ.get("EGXLAB_STAGING_HOME")
    staging_home = Path(staging) if staging else None
    bridge = getattr(a, "bridge_home", None) or os.environ.get("EGXLAB_BRIDGE_HOME")
    bridge_home = Path(bridge) if bridge else None
    market = getattr(a, "market_home", None) or os.environ.get("EGXLAB_MARKET_HOME")
    market_home = Path(market) if market else ROOT / "data" / "market"
    macro = getattr(a, "macro_home", None) or os.environ.get("EGXLAB_MACRO_HOME")
    macro_home = Path(macro) if macro else None
    disclosure = getattr(a, "disclosure_home", None) or os.environ.get("EGXLAB_DISCLOSURE_HOME")
    disclosure_home = Path(disclosure) if disclosure else None
    enrichment = getattr(a, "enrichment_home", None) or os.environ.get("EGXLAB_ENRICHMENT_HOME")
    enrichment_home = Path(enrichment) if enrichment else None
    aer_db = getattr(a, "aer_db", None) or os.environ.get("EGXLAB_AER_DB")
    aer_db_path = Path(aer_db) if aer_db else None
    if st.mode == "demo" and (
        getattr(a, "collector_root", None)
        or getattr(a, "staging_home", None)
        or getattr(a, "bridge_home", None)
        or getattr(a, "macro_home", None)
        or getattr(a, "disclosure_home", None)
        or getattr(a, "enrichment_home", None)
        or getattr(a, "aer_db", None)
    ):
        # those folders hold real research-only data, which a demo interface never shows
        print("Note: demo mode never shows the collector, staging, bridge, macro, disclosure, or enrichment folders "
              "(they hold real research-only data), so those options are ignored here. Start in real mode (-Mode real) "
              "to see them.", file=sys.stderr)
    from uuid import UUID

    desktop_launch = os.environ.get("AQR_DESKTOP_LAUNCH_ID")
    if desktop_launch is not None:
        desktop_launch = UUID(desktop_launch).hex
    desktop_demo = os.environ.get("AQR_DESKTOP_DEMO_HOME")
    if desktop_demo:
        if (desktop_launch is None or st.mode != "demo" or not a.home or not Path(a.home).is_absolute()
                or st.home != Path(desktop_demo) or st.home.name != "demo"
                or any((staging_home, bridge_home, collector_root, market))):
            sys.exit("Desktop Demo must use its own home without Real data links.")
        market_home = st.home / "market"
    if st.mode != "real":
        collector_root = None
        aer_db_path = None
    elif aer_db_path is None:
        from egxlab.market.live_feed import default_aer_db_path

        aer_db_path = default_aer_db_path(mode="real", home_dir=st.home, migrate=True)
    port = a.port
    running = _app_running(port)
    if running is not None:
        from egxlab.api.service import config_identity, home_identity
        # reuse only the same home (resolved database path, mode, account) serving the same staging, bridge and collector
        # folders; a missing or different identity is refused and the other interface is left running
        if not running.get("home_id") or running.get("home_id") != home_identity(st):
            sys.exit(f"Port {port} already serves a different EGX Quant Lab home ({running.get('mode')}, "
                     f"{running.get('home_name')}). It was left running. Stop it first, or start this one with --port.")
        if running.get("config_id") != config_identity(
            st, staging_home, bridge_home, collector_root, market_home,
            macro_home=macro_home, disclosure_home=disclosure_home, enrichment_home=enrichment_home,
            aer_db_path=aer_db_path,
        ):
            sys.exit(f"Port {port} already serves this home ({running.get('home_name')}) with different data folders than "
                     f"requested or a different build (staging {staging_home or 'none'}, bridge {bridge_home or 'none'}, collector "
                     f"{collector_root or 'none'}, market {market_home}, macro {macro_home or 'none'}, disclosure "
                     f"{disclosure_home or 'none'}, enrichment {enrichment_home or 'none'}). It was left running. "
                     "Stop it first, or start this one on another port (-Port with egx_app.cmd, --port with egxlab app).")
        if desktop_launch is not None:
            try:
                reused_instance = UUID(running["instance_id"]).hex
            except (KeyError, ValueError, TypeError, AttributeError):
                sys.exit("The existing server could not prove its instance identity. It was left running.")
            print(f"AQR_DESKTOP_REUSE={reused_instance}", flush=True)
        print(f"EGX Quant Lab is already running at http://127.0.0.1:{port}/ ({running.get('home_name')}, the same data "
              "folders).")
        if not a.no_browser:
            webbrowser.open(f"http://127.0.0.1:{port}/")
        return
    if not _port_free(port):
        sys.exit(f"Port {port} is in use by another program. Start with --port <another port>.")
    if desktop_demo:
        from egxlab.ops.demo import initialize_desktop

        try:
            initialize_desktop(st)
        except (OSError, ValueError) as exc:
            sys.exit(str(exc))
    if not (DIST / "index.html").exists():
        print("Note: the interface is not built yet (web/dist). The API runs; build the interface with "
              "`npm ci` then `npm run build` in the web folder.", file=sys.stderr)
    if st.mode == "demo":
        # Demo mode never exposes real research-only data folders even if inherited via env or flags
        collector_root = None
        staging_home = None
        bridge_home = None
        macro_home = None
        disclosure_home = None
        enrichment_home = None
        aer_db_path = None
    app = create_app(st, port=port, collector_root=collector_root, staging_home=staging_home, bridge_home=bridge_home,
                     market_home=market_home, instance_id=desktop_launch, macro_home=macro_home,
                     disclosure_home=disclosure_home, enrichment_home=enrichment_home, aer_db_path=aer_db_path)
    url = f"http://127.0.0.1:{port}/"

    def open_when_ready() -> None:
        for _ in range(60):
            if _app_running(port) is not None:
                webbrowser.open(url)
                return
            time.sleep(0.25)

    print(f"EGX Quant Lab ({st.mode} mode, home {st.home}) at {url}\nPress Ctrl+C here to stop the interface. "
          "Scheduled jobs run separately and are not affected.")
    if not a.no_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    if collector_root is not None:
        # the first read of every capture's provenance takes seconds; do it now so Home's Collection widget answers at once
        from egxlab.api.catch_up import collection_catch_up
        threading.Thread(target=lambda: collection_catch_up(collector_root), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


def cmd_lakehouse(a):
    if a.action == "snapshot":
        from datetime import timezone

        from egxlab.lakehouse.research_snapshot import build_research_snapshot

        ts = datetime.fromisoformat(a.as_of.replace("Z", "+00:00")) if a.as_of else datetime.now(timezone.utc)
        m = build_research_snapshot(a.lakehouse_home, knowledge_ts=ts)
        print(json.dumps({**m, "input_batches": len(m["input_batches"])}, indent=2))
        return
    from egxlab.lakehouse.build import build_bars

    out = build_bars(a.lakehouse_home, collector_root=a.collector_root, eodhd_root=a.eodhd_root,
                     expansion_root=a.expansion_root)
    print(json.dumps(out, indent=2, default=str))


def cmd_market(a):
    """Assemble the one snapshot the interface displays: collected quotes, history coverage, financial summaries,
    announcements and every failure, with its source and time. Read-only on the collector; no provider is called and no
    admission decision is made or changed."""
    from egxlab.market.build import build, write_snapshot

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")     # Arabic names on a Windows console
    root = a.collector_root or os.environ.get("EGXLAB_COLLECTOR_ROOT")
    if not root:
        sys.exit("--collector-root (or EGXLAB_COLLECTOR_ROOT) is required: it is the collector's data folder.")
    if not (Path(root) / "captures").is_dir():
        sys.exit(f"{root} does not look like the collector's data folder (no captures/).")
    home = a.market_home or os.environ.get("EGXLAB_MARKET_HOME") or str(ROOT / "data" / "market")
    units = Path(a.units) if a.units else ROOT / "config" / "mubasher_units.json"
    now = None
    if a.now:
        try:
            now = datetime.fromisoformat(a.now.replace("Z", "+00:00"))
        except ValueError:
            sys.exit(f"--now {a.now!r} is not an ISO timestamp.")
    disc_home = getattr(a, "disclosure_home", None) or os.environ.get("EGXLAB_DISCLOSURE_HOME")
    retired = [x.strip() for x in (getattr(a, "retire_components", None) or "").split(",") if x.strip()]
    doc = build(Path(root), mubasher_export=a.mubasher_export,
                units_path=units if units.is_file() else None, now=now,
                disclosure_home=disc_home, retired_components=retired)
    path = write_snapshot(doc, home)
    outcome = doc.get("outcome") or {}
    code = int(outcome.get("exit_code") or 0)
    if a.json:
        # The document as published, not the pre-publication object: it carries published_at_utc as well.
        print(json.dumps(json.loads(path.read_text(encoding="utf-8")), indent=1, default=str, ensure_ascii=False))
    else:
        c = doc["counts"]
        print(f"Market snapshot {doc['built_at_utc']} -> {path}")
        print(f"  outcome: {outcome.get('state', 'UNKNOWN')} (exit {code}); "
              f"{'published' if outcome.get('publishable') else 'NOT published'}")
        # One machine-readable line beside the human summary. The cloud pilot has to accept an expected PARTIAL only
        # when the EGX components succeeded and the only missing component is the one deliberately out of scope; the
        # component states are already computed here, so no second guess from the prose labels is needed.
        print("  outcome-json: " + json.dumps(outcome, ensure_ascii=False, sort_keys=True, default=str))
        for reason in outcome.get("reasons") or []:
            print(f"  ! {reason}")
        print(f"  securities {c['securities']} ({c['equities']} equities, {c['non_equity_instruments']} other instruments)")
        print(f"  with a quote {c['with_quote']}, with admitted history {c['with_history']}, "
              f"with financial summaries {c['with_financials']}, needing review {c['needing_review']}")
        for comp in doc["collection"]:
            print(f"  [{comp['state']:<11}] {comp['label']}")
            for e in comp.get("errors") or []:
                print(f"      ! {e['text']}")
            if comp.get("recovered"):
                print(f"      ~ {comp['recovered']['rows']} rows recovered from retained pages "
                      f"({comp['recovered']['captures']} failed capture(s))")
    if code and not (code == 2 and getattr(a, "allow_partial", False)):
        raise SystemExit(code)


def cmd_library(a):
    """Governed document library. Writes take the writer lock; `list` and `ask` read only and call no model."""
    from egxlab import library as LIB
    from egxlab.db.store import Store
    from egxlab.extract.common import end_of_day_cairo

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")     # Arabic titles on a Windows console
    st = _settings(a)
    if a.action in ("list", "ask", "verify"):
        if not st.db_path.exists():
            sys.exit(f"No store at {st.db_path}.")
        with Store.open_readonly(st.db_path) as s:
            if a.action == "list":
                for d in LIB.catalogue(s, st):
                    print(f"{d['doc_key']}  v{d['version']}  {d['sensitivity']}  uses={','.join(d['uses']) or 'none'}  "
                          f"{d['language'] or '?'}  {d['title']}")
                return
            if a.action == "verify":
                problems = LIB.verify(s, st)
                print("\n".join(problems) if problems else "Library verified: every original and passage matches its hash.")
                sys.exit(1 if problems else 0)
            as_of = end_of_day_cairo(date.fromisoformat(a.as_of)) if a.as_of else C.utcnow()
            scope = LIB.Scope(as_of=as_of)
            if a.campaign:
                from egxlab.research import campaign as CP
                camp = s.get(CP.ResearchCampaign, a.campaign)
                if camp is None:
                    sys.exit(f"No campaign {a.campaign} in this home.")
                scope = LIB.Scope(as_of=as_of, research_end=camp.policy.research_end, origin=camp.origin)
            print(json.dumps(LIB.ask(s, st, a.question, scope).model_dump(mode="json"), ensure_ascii=False, indent=2))
            return
    s = _store(st)
    try:
        if a.action == "add":
            pub = None
            if a.published:
                pub = datetime.fromisoformat(a.published) if "T" in a.published else date.fromisoformat(a.published)
            r = LIB.add_document(s, st, a.path, doc_key=a.key, source=a.source, granted_by=a.granted_by, basis=a.basis,
                                 title=a.title, source_url=a.url, published_at=pub, language=a.language,
                                 sensitivity=a.sensitivity, uses=a.use or ["search"], reason=a.reason)
            print(r.message)
        elif a.action == "permit":
            rec = LIB.set_permission(s, a.key, uses=a.use, granted_by=a.granted_by, basis=a.basis)
            print(f"Permission {rec.seq} for {a.key}: {', '.join(rec.uses) or 'every use withdrawn'}.")
    except LIB.LibraryError as e:
        sys.exit(f"Not changed: {e}")
    finally:
        s.close()


def cmd_quant(a):
    """Quant workbench (DR-011): engines, runs into <home>/quant_workbench, saved experiments, exports and an integrity
    check of every saved artifact. Research only: nothing here orders, values a portfolio or admits data."""
    from egxlab.db.store import Store
    from egxlab.quant import workbench as QW
    from egxlab.quant.experiments import QuantHome

    st = _settings(a)
    from egxlab.api.quant_view import quant_home_folder

    q = QuantHome(quant_home_folder(Path(st.home), st.mode))
    if a.quant_action == "engines":
        print(json.dumps([spec.describe() for spec, _ in QW.load_engines().values()], indent=1))
        for u in QW.unavailable_engines():
            print(f"UNAVAILABLE engine {u['engine']}: {u['error']}", file=sys.stderr)
        return
    if a.quant_action == "run":
        panel = json.loads(a.panel or '{"kind": "none"}')
        demo = Store.open_readonly(st.db_path) if st.mode == "demo" and panel.get("kind") == "demo" else None
        staging = None
        if panel.get("kind") == "staged":
            if st.mode != "real" or not a.staging_home:
                sys.exit("Refused: a staged panel needs --mode real and --staging-home.")
            staging = Store.open_readonly(load_settings(a.config, mode="real", home=Path(a.staging_home)).db_path)
        try:
            rec, new = QW.run_experiment(q, a.engine, panel_spec=panel, params=json.loads(a.params or "{}"), seed=a.seed,
                                         costs=json.loads(a.costs) if a.costs else None, demo_store=demo,
                                         staging_store=staging, code_revision=_git_rev())
        except ValueError as e:
            sys.exit(f"Refused (nothing recorded): {e}")
        finally:
            for s_ in (demo, staging):
                if s_ is not None:
                    s_.close()
        print(json.dumps({"experiment_id": rec.experiment_id, "new": new, "status": rec.status, "error": rec.error,
                          "label": rec.label, "summary": rec.summary}, indent=1, default=str))
        return
    if a.quant_action == "list":
        for r in q.list():
            print(f"{r.experiment_id}  {r.status:9}  {r.engine:12}  {r.origin:20}  {r.created_at_utc}")
        return
    if a.quant_action == "show":
        rec = q.get(a.id or "")
        if rec is None:
            sys.exit(f"no experiment {a.id}")
        print(json.dumps(rec.model_dump(mode="json"), indent=1, default=str))
        return
    if a.quant_action == "export":
        data, meta = q.artifact(a.id or "", a.artifact or "")
        Path(a.out).write_bytes(data)
        print(f"wrote {a.out} ({len(data)} bytes, sha256 {meta['sha256']} verified)")
        return
    if a.quant_action == "compare":
        print(json.dumps(QW.compare(q, list(a.ids)), indent=1, default=str))
        return
    bad = []
    recs = q.list()
    for r in recs:
        for name in r.artifacts:
            try:
                q.artifact(r.experiment_id, name)
            except (OSError, ValueError, KeyError) as e:
                bad.append({"experiment_id": r.experiment_id, "artifact": name, "problem": str(e)})
    print(json.dumps({"experiments": len(recs), "artifacts_checked": sum(len(r.artifacts) for r in recs),
                      "problems": bad, "by_status": {s_: sum(r.status == s_ for r in recs)
                                                     for s_ in ("SUCCEEDED", "FAILED", "REFUSED")}}, indent=1))
    if bad:
        sys.exit(2)


def cmd_staging(a):
    """Source staging (research-only): import the owner's data pilot package, publish the coverage manifest."""
    from egxlab.staging import pilot
    from egxlab.staging.core import EgxCalendar

    if a.action in ("permissions", "calendar-status", "calendar-confirm"):
        from egxlab.staging import admission_evidence as ae
        import csv as _csv
        if a.action == "permissions":
            rows = ae.load_permissions()
            print(json.dumps({"permitted_for_recommendation": sorted(ae.permitted_for_recommendation()), "registry": rows}, indent=2))
            return
        if a.action == "calendar-status":
            st_, why = ae.calendar_status(list(_csv.DictReader(ae.CALENDAR_CSV.read_text(encoding="utf-8").splitlines())))
            print(json.dumps({"verification": st_, "not_verified_because": why}, indent=2))
            return
        cal_csv = Path(a.calendar) if a.calendar else None
        ev_root = Path(a.evidence_root) if a.evidence_root else None
        try:
            if a.owner_capture:                      # DR-012: research-only VERIFIED_OWNER_CAPTURE, never VERIFIED
                c = ae.confirm_calendar_row_owner_capture(
                    day=date.fromisoformat(a.date), kind=a.kind, evidence_rule_id=a.evidence_rule_id, evidence=a.evidence,
                    quote=a.quote, calendar_csv=cal_csv, owner_root=ev_root)
            else:
                c = ae.confirm_calendar_row(day=date.fromisoformat(a.date), kind=a.kind, evidence_rule_id=a.evidence_rule_id,
                                            evidence=a.evidence, quote=a.quote, calendar_csv=cal_csv, evidence_root=ev_root)
        except ae.CalendarConfirmRefused as e:
            print(f"REFUSED: {e}")
            sys.exit(2)
        print(json.dumps(c.__dict__, indent=2, ensure_ascii=False))
        return
    if a.action == "import-expansion-master":
        from egxlab.staging import expansion_master as XM

        review = Path(a.review_home).resolve()
        if review == Path(_settings(a).home).resolve():
            sys.exit("Refused: --review-home must be a separate folder, not the configured home.")
        try:
            print(json.dumps(XM.import_master(Path(a.package), review), indent=2, ensure_ascii=False))
        except XM.MasterRefused as e:
            sys.exit(f"Refused (nothing written): {e}")
        return
    if a.action == "collector-bridge":
        from egxlab.staging import collector_bridge as CB

        dest = Path(a.dest).resolve()
        if a.bridge_action == "status":
            print(json.dumps(CB.status(dest), indent=1, ensure_ascii=False, default=str))
            return
        if not a.collector_root:
            sys.exit("Refused: import needs --collector-root.")
        if dest == Path(_settings(a).home).resolve():
            sys.exit("Refused: --dest must be a separate integration home, not the configured home.")
        try:
            out = CB.import_collector(Path(a.collector_root), dest)
        except (FileNotFoundError, PermissionError, CB.CollectorSchemaError, CB.BridgeEnvironmentError) as e:
            sys.exit(f"Refused (nothing imported): {e}")
        print(json.dumps({k: v for k, v in out.items() if k != "status"}, indent=1, ensure_ascii=False, default=str))
        return
    if a.action == "price-candidate":
        from egxlab.db.store import Store
        from egxlab.staging import candidate_integration as CI
        from egxlab.staging import price_candidate as PC

        review = Path(a.review_home).resolve()
        if review == Path(_settings(a).home).resolve():
            sys.exit("Refused: --review-home must be a separate folder, not the configured home.")
        rs = Store.open(load_settings(a.config, mode="real", home=review).db_path)
        try:
            if a.candidate_action == "import":
                out = PC.import_candidates(rs, Path(a.package), tuple(a.keys))
            elif a.candidate_action == "verify-raw":
                if not a.collector_root:
                    sys.exit("Refused: verify-raw needs --collector-root (read only through collector_bridge.snapshot).")
                out = CI.verify_raw_evidence(rs, Path(a.collector_root))
            elif a.candidate_action == "reconcile":
                out = CI.reconcile_sources(rs)
            elif a.candidate_action == "provenance":
                if not a.reviewed_checkpoint:
                    sys.exit("Refused: provenance needs --reviewed-checkpoint.")
                clar = CI.provenance_clarification(Path(a.package), reviewed_checkpoint=a.reviewed_checkpoint,
                                                   review_dir=Path(a.review_dir) if a.review_dir else None)
                out = {"new": CI.record_provenance_clarification(rs, clar), **clar.model_dump(mode="json")}
            else:
                out = CI.candidate_status(rs)
        except (PC.CandidateRefused, PermissionError, FileNotFoundError) as e:
            sys.exit(f"Refused (nothing written): {e}")
        finally:
            rs.close()
        print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
        return
    if a.action in ("import-expansion", "review-expansion"):
        from egxlab.db.store import Store
        from egxlab.staging import expansion

        review = Path(a.review_home).resolve()
        configured = Path(_settings(a).home).resolve()
        if review == configured:
            sys.exit("Refused: --review-home must be a separate folder, not the configured home.")
        rst = load_settings(a.config, mode="real", home=review)
        rs = Store.open(rst.db_path)        # creates the review home explicitly on first import
        try:
            if a.action == "import-expansion":
                try:
                    summary = expansion.import_package(rs, Path(a.package))
                except PermissionError as e:
                    sys.exit(f"Refused: {e}")
                print(json.dumps({k: v for k, v in summary.items() if k != "series"} | {"series": len(summary["series"])},
                                 indent=2, ensure_ascii=False))
            else:
                now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else C.utcnow()
                print(json.dumps(expansion.review_decision(rs, now=now, out_dir=review / "decisions"), indent=2))
        finally:
            rs.close()
        return
    st = _settings(a)
    s = _store(st)
    try:
        if a.action == "import-collection":
            from egxlab.staging import collection
            summary = collection.import_collection(s, Path(a.collector_root), pilot_dir=Path(a.pilot_dir) if a.pilot_dir else None)
            if a.summary_out:
                Path(a.summary_out).write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
            brief = {k: v for k, v in summary.items() if k not in ("snapshot_label_evidence", "history_series")}
            brief["history_series"] = len(summary["history_series"])
            print(json.dumps(brief, indent=2, ensure_ascii=False))
        elif a.action == "matrix":
            from egxlab.staging import matrix
            now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else C.utcnow()
            rows = matrix.usage_matrix(s, now=now, calendar=EgxCalendar.load())
            matrix.write_matrix(rows, Path(a.out_json), Path(a.out_csv))
            print(json.dumps(matrix.summarize(rows), indent=2))
        elif a.action == "import-pilot":
            summary = pilot.import_pilot(s, Path(a.pilot_dir))
            if a.register_securities:
                summary["securities_registered"] = pilot.register_snapshot_securities(s, Path(a.pilot_dir))
            print(json.dumps(summary, indent=2, ensure_ascii=False))
        else:
            now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else C.utcnow()
            isins = [r[0] for r in s.conn.execute("SELECT DISTINCT isin FROM staged_series WHERE isin IS NOT NULL ORDER BY isin")]
            rows = pilot.coverage_manifest(s, isins, now=now, calendar=EgxCalendar.load())
            pilot.write_coverage(rows, Path(a.out_json), Path(a.out_csv))
            print(f"coverage for {len(rows)} ISINs: admitted {sum(r['admitted'] for r in rows)}; wrote {a.out_json} and {a.out_csv}")
    finally:
        s.close()


def _explore_provider(kind: str, st):
    from egxlab.agents.providers import make_provider
    from egxlab.agents.research_fixtures import FixtureResearchProvider

    if kind == "fixture":
        return FixtureResearchProvider()
    if kind == "ai":
        return make_provider(st.ai)            # "none" unless the owner configured a provider and model
    return None                                # checklist critic: software only, no model


def cmd_explore(a):
    """Exploratory research: frozen campaigns, an evidence-linked memory and a bounded loop. Research only: it never
    approves a strategy, reads a final period, changes the daily strategy or places orders."""
    from egxlab.agents.providers import RunBudget
    from egxlab.pipeline import origins_for
    from egxlab.research import campaign as CP
    from egxlab.research import findings, loop
    from egxlab.research import memory as MEM

    if (a.competition or a.dated_source) and a.action != "create":
        sys.exit("--competition and --dated-source are explore create options")
    st = _settings(a)
    if a.action == "demo":
        if st.mode != "demo":
            sys.exit("explore demo requires --mode demo (it uses fictional demo data)")
        if not st.db_path.exists():
            from egxlab.ops import demo as D

            D.build(st).close()
    s = _store(st)
    try:
        def camp_or_exit():
            c = s.get(CP.ResearchCampaign, a.campaign or "")
            if c is None:
                sys.exit(f"unknown campaign {a.campaign!r}; list them with `egxlab explore status`")
            return c

        def budgets() -> CP.Budgets:
            given = {k: getattr(a, k) for k in ("max_proposals", "max_trials", "max_model_calls", "max_runtime",
                                                "max_variants", "iterations_per_run") if getattr(a, k) is not None}
            if "max_runtime" in given:
                given["max_runtime_s"] = given.pop("max_runtime")
            return CP.Budgets(**given)

        if a.action in ("create", "demo"):
            if a.action == "demo":
                camp = loop.demo_campaign(s, budgets=budgets(), final_sessions=a.final_sessions or 60)
            else:
                if not a.title:
                    sys.exit("explore create needs --title")
                sources = []
                for i, raw in enumerate(a.source or []):
                    sid, _, rest = raw.partition("|")
                    citation, _, text = rest.partition("|")
                    sources.append({"source_id": sid.strip() or f"source-{i + 1}", "citation": citation.strip() or sid,
                                    "text": text.strip()})
                for raw in a.dated_source or []:
                    parts = [part.strip() for part in raw.split("|", 3)]
                    if len(parts) != 4:
                        sys.exit("expected --dated-source 'id|YYYY-MM-DD|citation|text'")
                    sources.append(dict(zip(("source_id", "available_on", "citation", "text"), parts)))
                camp = CP.create_campaign(
                    s, title=a.title, objective=a.objective or a.title, competition=a.competition,
                    origin=C.Origin.DEMO if st.mode == "demo" else C.Origin.REAL,
                    research_end=date.fromisoformat(a.research_end) if a.research_end else None,
                    final_sessions=a.final_sessions, base_config=json.loads(a.base_config) if a.base_config else None,
                    budgets=budgets(), seed_sources=sources, created_by=a.by or "owner")
            print(json.dumps({"campaign_id": camp.campaign_id, "origin": camp.origin.value,
                              "research_end": camp.policy.research_end, "final": camp.policy.final_kind,
                              "mode": camp.mode,
                              "exposure_at_freeze": camp.policy.exposure_at_freeze,
                              "budgets": camp.budgets.model_dump()}, indent=2, default=str))
            if a.action == "create":
                return
            a.campaign = camp.campaign_id
        if a.action in ("run", "demo"):
            camp = camp_or_exit()
            if camp.mode == "competition" and camp.origin == C.Origin.REAL and a.proposer != "ai":
                sys.exit("real competition research requires the configured AI proposer")
            uses_ai = "ai" in (a.proposer, a.critic)
            rep = loop.run_campaign(s, camp.campaign_id, iterations=a.iterations, researcher=_explore_provider(a.proposer, st),
                                    critic=_explore_provider(a.critic, st),
                                    ai_budget=RunBudget.from_config(st.ai) if uses_ai else None, code_revision=_git_rev(),
                                    allowed_origins=origins_for(st.mode), seed=a.seed)
            print(json.dumps(rep.as_dict(), indent=2, default=str))
        elif a.action == "status":
            camps = [camp_or_exit()] if a.campaign else CP.campaigns(s)
            out = []
            for c in camps:
                f = findings.campaign_summary(s, c)
                row = {k: f[k] for k in ("campaign_id", "title", "origin", "research_end", "final", "budgets", "last_stop",
                                         "selected_base", "memory_problems")}
                if c.mode == "competition":
                    row["mode"] = c.mode
                row["experiments"] = [{"iteration": e["iteration"], "title": e["title"], "outcome": e["outcome_text"],
                                       "failed_checks": e["failed_checks"], "net_mean": e["metrics"].get("net_mean"),
                                       "builds_on": e["builds_on"],
                                       **({"development_net_return_pct": e["metrics"].get("development_net_return_pct")}
                                          if c.mode == "competition" else {})} for e in f["experiments"]]
                out.append(row)
            print(json.dumps(out, indent=2, default=str))
        elif a.action == "memory":
            camp = camp_or_exit()
            for m in MEM.heads(s, camp.campaign_id):
                print(m.model_dump_json(indent=2) if a.json else
                      f"{m.iteration}. v{m.version} {m.memory_id} [{m.outcome}] {m.proposal.title if m.proposal else ''}")
        elif a.action == "select":
            camp = camp_or_exit()
            ev = CP.select_base(s, camp, a.memory_id or "", by=a.by or "owner", reason=a.reason or "")
            print(f"research base for {camp.campaign_id}: {ev.detail['memory_id']} (daily lane unchanged)")
        elif a.action == "correct":
            m = MEM.correct(s, a.memory_id or "", reason=a.reason or "", by=a.by or "owner",
                            concerns=a.concern if a.concern else None)
            print(f"appended {m.memory_id} (version {m.version}, supersedes {m.supersedes})")
        elif a.action == "resolve-call":
            camp = camp_or_exit()
            if not a.decision:
                sys.exit("explore resolve-call needs --decision retry|abandon, --by and --reason")
            try:
                out = loop.resolve_call(s, camp.campaign_id, decision=a.decision, by=a.by or "", reason=a.reason or "")
            except ValueError as e:
                sys.exit(str(e))
            print(json.dumps(out, indent=2))
        elif a.action == "verify":
            problems = MEM.verify(s)
            print(json.dumps({"memory_head": MEM.head_digest(s), "problems": problems}, indent=2))
            if problems:
                sys.exit(1)
    finally:
        s.close()


def _git_rev() -> str:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5).stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:2] == ["rules", "verify-public"]:      # primary-page verification of public market rules
        from egxlab.ops.rules_evidence import main as rules_main

        sys.exit(rules_main(argv[2:]))
    if argv[:2] == ["rules", "confirm"]:            # promote ONE rule from archived evidence + verbatim operator quotes
        from egxlab.ops.rules_evidence import confirm_main

        sys.exit(confirm_main(argv[2:]))
    if argv[:2] == ["rules", "owner-capture"]:      # DR-012: record an owner-saved EGX page (research-only evidence)
        from egxlab.ops.owner_capture import main as owner_capture_main

        sys.exit(owner_capture_main(argv[2:]))
    if argv[:2] == ["staging", "ca-notice"]:        # DR-013 v1: notice records and the read-only consistency report
        from egxlab.ops.ca_notice import main as ca_notice_main

        sys.exit(ca_notice_main(argv[2:]))
    if argv and argv[0] == "discover":            # Source Scout discovery queue has its own parser
        from egxlab.discovery.runner import main as discover_main

        sys.exit(discover_main(argv[1:]))
    p = argparse.ArgumentParser(prog="egxlab", description="EGX Quant Lab (manual execution only; no orders are placed)")
    p.add_argument("--config")
    p.add_argument("--mode", choices=["demo", "real"])
    p.add_argument("--home", help="data directory (overrides config)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("env", help="measure this PC (no private info)").set_defaults(fn=cmd_env)
    d = sub.add_parser("demo", help="build the labelled demo and replay daily runs")
    d.add_argument("--replay", type=int, default=60)
    d.add_argument("--no-strategy", action="store_true")
    d.set_defaults(fn=cmd_demo)
    d = sub.add_parser("daily", help="run the daily report (idempotent)")
    d.add_argument("--as-of")
    d.add_argument("--profile")
    d.set_defaults(fn=cmd_daily)
    d = sub.add_parser("import", help="import a CSV with provenance sidecar (docs/schemas/csv_import.md)")
    d.add_argument("path")
    d.add_argument("--kind", choices=["securities", "prices", "corporate_actions", "market_rules", "ledger"])
    d.set_defaults(fn=cmd_import)
    d = sub.add_parser("ingest-news", help="extract and link a local HTML/PDF/RSS document")
    d.add_argument("path")
    d.add_argument("--source-id", required=True)
    d.add_argument("--source-identity", required=True)
    d.add_argument("--url")
    d.add_argument("--origin", default="REAL", choices=["REAL", "DEMO", "FIXTURE"])
    d.add_argument("--fetched-at")
    d.add_argument("--retention", default="owner-saved copy for private research")
    d.set_defaults(fn=cmd_news)
    d = sub.add_parser("fill", help="record a manual fill (ACTUAL lane)")
    d.add_argument("side", choices=["BUY", "SELL"])
    d.add_argument("security_id")
    d.add_argument("--date", required=True)
    d.add_argument("--qty", required=True)
    d.add_argument("--price", required=True)
    d.add_argument("--fees", required=True, help="total broker fees/taxes from the contract note")
    d.add_argument("--settlement-date")
    d.add_argument("--submission-id", help="reuse to make a retry idempotent")
    d.add_argument("--note")
    d.set_defaults(fn=cmd_fill)
    d = sub.add_parser("cash", help="record a cash movement")
    d.add_argument("kind", choices=["DEPOSIT", "WITHDRAWAL", "FEE", "DIVIDEND_PAYMENT"])
    d.add_argument("--date", required=True)
    d.add_argument("--amount", required=True)
    d.add_argument("--security-id")
    d.add_argument("--reference")
    d.add_argument("--submission-id")
    d.add_argument("--note")
    d.set_defaults(fn=cmd_cash)
    d = sub.add_parser("correct", help="append a correction that reverses a prior event")
    d.add_argument("event_id")
    d.add_argument("--date", required=True)
    d.add_argument("--reason", required=True)
    d.add_argument("--submission-id")
    d.set_defaults(fn=cmd_correct)
    d = sub.add_parser("verify", help="verify ledger chain and optionally a saved report")
    d.add_argument("--report-id")
    d.add_argument("--json")
    d.set_defaults(fn=cmd_verify)
    d = sub.add_parser("backup", help="coherent snapshot + checkpoint (+ restic if configured)")
    d.add_argument("--dest")
    d.set_defaults(fn=cmd_backup)
    d = sub.add_parser("restore", help="restore a verified backup into an EMPTY directory")
    d.add_argument("backup_dir")
    d.add_argument("target")
    d.set_defaults(fn=cmd_restore)
    d = sub.add_parser("research", help="hypothesis queue, trials, approvals, paper-packet")
    d.add_argument("action", choices=["list", "add", "run", "judge", "approve", "retire", "paper-packet", "factors",
                                      "crash-warning", "model-lab"])
    d.add_argument("--home", dest="lakehouse_home", help="factors / crash-warning: lakehouse home")
    d.add_argument("--snapshot", help="factors / crash-warning: research snapshot folder (default: latest under <home>/derived)")
    d.add_argument("--horizons", default="1,5,20", help="model-lab: forecast horizons in trading days")
    d.add_argument("--models", default="baselines,gbm,tsfm", help="model-lab: baselines, gbm, tsfm")
    d.add_argument("--top-liquid", type=int, help="model-lab: predict only the N most liquid names at each origin")
    d.add_argument("--min-tier", choices=["B", "C"], default="B", help="factors: weakest consensus tier kept")
    d.add_argument("--numeraire", choices=["excess", "nominal", "real", "usd"], default="excess", help="factors")
    d.add_argument("--out-dir", help="paper-packet: output or verified directory")
    d.add_argument("--verify", action="store_true", help="paper-packet: verify an exported packet directory")
    d.add_argument("--file")
    d.add_argument("--hypothesis-id")
    d.add_argument("--config")
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--packet-id")
    d.add_argument("--approval-id")
    d.add_argument("--owner")
    d.add_argument("--statement")
    d.add_argument("--requeue-reason", help="run: re-evaluate a REJECTED, RETIRED or APPROVED hypothesis (recorded as a "
                                            "requeue event; old results are never reused)")
    d.set_defaults(fn=cmd_research)
    d = sub.add_parser("paper", help="reproducible paper compiler: a research snapshot to a Quarto manuscript (HTML + Typst PDF)")
    d.add_argument("action", choices=["build"])
    d.add_argument("--home", dest="lakehouse_home", required=True, help="lakehouse home")
    d.add_argument("--snapshot", help="research snapshot folder (default: latest under <home>/derived)")
    d.add_argument("--out", help="output folder (default <snapshot>/paper/<stamp>; never overwritten)")
    d.add_argument("--quarto", help="quarto executable (default: the portable install, else PATH)")
    d.set_defaults(fn=cmd_paper)
    d = sub.add_parser("explore", help="exploratory research campaigns: evidence-linked memory and a bounded loop "
                                      "(research only; never approves, trades or reads a final period)")
    d.add_argument("action", choices=["create", "run", "status", "memory", "select", "correct", "verify", "demo",
                                      "resolve-call"])
    d.add_argument("--campaign")
    d.add_argument("--title")
    d.add_argument("--objective")
    d.add_argument("--research-end", help="last session researchers may see results for (YYYY-MM-DD)")
    d.add_argument("--final-sessions", type=int, help="or: withhold this many latest sessions as the final period")
    d.add_argument("--source", action="append", help="seed source 'id|citation|text' (repeatable)")
    d.add_argument("--competition", action="store_true", help="create a source-dated competition research campaign")
    d.add_argument("--dated-source", action="append", help="source 'id|YYYY-MM-DD|citation|text' (repeatable)")
    d.add_argument("--base-config", help="JSON runner settings to freeze (n_folds, min_train, n_boot, ...)")
    d.add_argument("--max-proposals", type=int)
    d.add_argument("--max-trials", type=int)
    d.add_argument("--max-model-calls", type=int)
    d.add_argument("--max-runtime", type=int, help="seconds")
    d.add_argument("--max-variants", type=int)
    d.add_argument("--iterations-per-run", type=int, help="default iterations for each run (3 unless set)")
    d.add_argument("--iterations", type=int, help="iterations for this run (default: the campaign's iterations-per-run)")
    d.add_argument("--proposer", choices=["fixture", "ai"], default="fixture",
                   help="fixture: deterministic offline rules (labelled mock); ai: the configured provider")
    d.add_argument("--critic", choices=["checklist", "fixture", "ai"], default="checklist",
                   help="checklist: deterministic software critique (no model)")
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--memory-id")
    d.add_argument("--by")
    d.add_argument("--reason")
    d.add_argument("--concern", action="append")
    d.add_argument("--decision", choices=["retry", "abandon"],
                   help="resolve-call: retry the unknown-outcome model request once (budgeted) or abandon it")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_explore)
    d = sub.add_parser("app", help="browser interface on 127.0.0.1 (opens your browser; local only)")
    d.add_argument("--port", type=int, default=8765)
    d.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    d.add_argument("--collector-root", help="the research collector's data folder, read-only for its run status "
                                            "(or set EGXLAB_COLLECTOR_ROOT)")
    d.add_argument("--staging-home", help="a separate review home to show read-only as research-only staging data "
                                          "(real mode only; or set EGXLAB_STAGING_HOME)")
    d.add_argument("--bridge-home", help="the offline collector bridge's integration home, shown read-only as status "
                                         "(real mode only; or set EGXLAB_BRIDGE_HOME)")
    d.add_argument("--market-home", help="the built market snapshots shown by the market-data screen (or set "
                                         "EGXLAB_MARKET_HOME; default <repo>/data/market)")
    d.add_argument("--macro-home", help="Egypt macro/FX SQLite directory for research views (real mode only; or set "
                                        "EGXLAB_MACRO_HOME)")
    d.add_argument("--disclosure-home", help="disclosure recovery SQLite directory for research views (real mode only; "
                                             "or set EGXLAB_DISCLOSURE_HOME)")
    d.add_argument("--enrichment-home", help="reconciliation summary directory for research views (real mode only; or "
                                             "set EGXLAB_ENRICHMENT_HOME)")
    d.add_argument("--aer-db", help="live market feed DuckDB path (real mode only; or set EGXLAB_AER_DB)")
    d.set_defaults(fn=cmd_app)
    sub.add_parser("scheduled", help="daily run + backup + checkpoint (for Task Scheduler)").set_defaults(fn=cmd_scheduled)
    sub.add_parser("outcomes", help="score matured forward forecasts").set_defaults(fn=cmd_outcomes)
    d = sub.add_parser("selfcheck", help="installation self-check with JSON evidence (uses throwaway homes)")
    d.add_argument("--work", required=True, help="empty scratch folder for throwaway homes")
    d.add_argument("--out")
    d.add_argument("--skip", nargs="*", choices=["environment", "tests", "demo_daily", "real_mode_empty", "dashboard",
                                                 "kill_and_recover", "backup_restore", "scheduled_command"])
    d.set_defaults(fn=cmd_selfcheck)
    d = sub.add_parser("verify-scheduled", help="verify the report/backup/checkpoint left by `scheduled` in --home")
    d.add_argument("--expect-reports", type=int, default=1)
    d.set_defaults(fn=cmd_verify_scheduled)
    d = sub.add_parser("quant", help="quant workbench: research engines, saved experiments, exports (research only)")
    d.add_argument("quant_action", choices=["engines", "run", "list", "show", "export", "compare", "verify"])
    d.add_argument("--engine", help="engine name (run)")
    d.add_argument("--panel", help='panel JSON, e.g. {"kind": "synthetic", "seed": 1} or {"kind": "demo"}')
    d.add_argument("--params", help="engine parameters as JSON")
    d.add_argument("--costs", help="cost assumptions as JSON (spread_bps, slippage_bps, borrow_bps_annual, ...)")
    d.add_argument("--seed", type=int)
    d.add_argument("--staging-home", help="separate review home for staged panels (real mode)")
    d.add_argument("--id", help="experiment id (show, export)")
    d.add_argument("--artifact", help="artifact name (export)")
    d.add_argument("--out", help="output file (export)")
    d.add_argument("--ids", nargs="+", default=[], help="experiment ids (compare)")
    d.set_defaults(fn=cmd_quant)
    d = sub.add_parser("staging", help="research-only source staging (data pilot import, coverage manifest)")
    ssub = d.add_subparsers(dest="action", required=True)
    sd = ssub.add_parser("import-pilot", help="stage the owner's data pilot package (idempotent; prints a summary)")
    sd.add_argument("--pilot-dir", required=True)
    sd.add_argument("--register-securities", action="store_true", help="also register the snapshot securities (valid from the snapshot's labelled session)")
    sd = ssub.add_parser("import-collection", help="stage the local research collector's captures (read-only on the collector; idempotent)")
    sd.add_argument("--collector-root", required=True, help="the collector's state directory (egx_collection_v1/data)")
    sd.add_argument("--pilot-dir", help="pilot package, to check that the collector's archives are the already-staged Kaggle zips")
    sd.add_argument("--summary-out", help="write the full JSON summary (incl. per-instrument date-label evidence) here")
    sd = ssub.add_parser("import-expansion", help="verify and stage the expansion package's selected close-only histories into "
                                                  "a SEPARATE review home (read-only on the package; idempotent)")
    sd.add_argument("--package", required=True, help="the egx_data_expansion folder")
    sd.add_argument("--review-home", required=True, help="a separate review home (never the configured home)")
    sd = ssub.add_parser("import-expansion-master", help="verify the package's security master (names, aliases, "
                                                         "relationships) and write it into the review home (idempotent)")
    sd.add_argument("--package", required=True, help="the egx_data_expansion folder (read only)")
    sd.add_argument("--review-home", required=True, help="the separate review home")
    sd = ssub.add_parser("collector-bridge", help="offline collector-to-expansion bridge: import recorded observations into "
                                                  "a separate integration home, or show its status (no network)")
    sd.add_argument("bridge_action", choices=["import", "status"])
    sd.add_argument("--collector-root", help="the egx_collection_v1 folder (import only; read only)")
    sd.add_argument("--dest", required=True, help="the integration home (e.g. data/collector_bridge_v1)")
    sd = ssub.add_parser("price-candidate", help="the frozen price-integration candidate (v4) in a SEPARATE review home: "
                                                 "import, application raw check, cross-source reconciliation, provenance "
                                                 "clarification, status (research only; admits nothing)")
    sd.add_argument("candidate_action", choices=["import", "verify-raw", "reconcile", "provenance", "status"])
    sd.add_argument("--review-home", required=True, help="a separate review home (never the configured home)")
    sd.add_argument("--package",
                    default=os.environ.get("EGXLAB_CANDIDATE_PACKAGE")
                    or str(ROOT / "data" / "egx_price_integration_candidate_v4_20261016"),
                    help="the frozen candidate folder (read only; pinned manifest digest)")
    sd.add_argument("--keys", nargs="+", default=["COMI", "INFI"], help="histories to import (identities are pinned)")
    sd.add_argument("--collector-root", help="egx_collection_v1 (verify-raw; read only)")
    sd.add_argument("--reviewed-checkpoint", help="the reviewed service checkpoint (provenance)")
    sd.add_argument("--review-dir", help="the review folder holding source.tar (provenance; read only)")
    sd = ssub.add_parser("review-expansion", help="the review home's own per-use decision for the staged package series")
    sd.add_argument("--review-home", required=True)
    sd.add_argument("--now", help="ISO timestamp (default: current UTC time)")
    sd = ssub.add_parser("matrix", help="coverage and admission matrix by security, source, date range and intended use")
    sd.add_argument("--now", help="ISO timestamp (default: current UTC time)")
    sd.add_argument("--out-json", required=True)
    sd.add_argument("--out-csv", required=True)
    sd = ssub.add_parser("coverage", help="per-ISIN coverage and admission manifest")
    sd.add_argument("--now", help="ISO timestamp (default: current UTC time)")
    sd.add_argument("--out-json", required=True)
    sd.add_argument("--out-csv", required=True)
    ssub.add_parser("permissions", help="show the owner's permitted-use registry (config/source_permissions.csv)")
    ssub.add_parser("calendar-status", help="calendar verification derived from every row, with the reasons")
    sd = ssub.add_parser("calendar-confirm", help="verify one calendar date from an archived primary page (rules verify-public)")
    sd.add_argument("--date", required=True)
    sd.add_argument("--kind", required=True, choices=["holiday", "session", "coverage"])
    sd.add_argument("--evidence-rule-id", required=True, help="the check id the page was archived under")
    sd.add_argument("--evidence", required=True, help="sha256 of the archived page")
    sd.add_argument("--quote", required=True, help="verbatim passage from the page containing the date")
    sd.add_argument("--owner-capture", action="store_true",
                    help="evidence is an owner-saved EGX page (rules owner-capture): row becomes VERIFIED_OWNER_CAPTURE, research only")
    sd.add_argument("--calendar", help="calendar CSV to rewrite (default: config/egx_calendar.csv)")
    sd.add_argument("--evidence-root", help="evidence root (default: the LIVE archive, or the owner-capture root with --owner-capture)")
    d.set_defaults(fn=cmd_staging)
    d = sub.add_parser("market", help="market data: assemble the inspectable snapshot the interface displays (read-only "
                                     "on the collector; no provider is called)")
    msub = d.add_subparsers(dest="action", required=True)
    md = msub.add_parser("build", help="build one append-only market snapshot from the collector's retained state and a "
                                       "Mubasher capture exported by the information service")
    md.add_argument("--collector-root", help="the collector's data folder (or EGXLAB_COLLECTOR_ROOT)")
    md.add_argument("--mubasher-export", help="the information service's Mubasher capture (.json); optional")
    md.add_argument("--disclosure-home", help="the official EGX disclosure recovery folder (disclosure_recovery.sqlite); optional")
    md.add_argument("--retire-components", help="comma-separated legacy components excluded from snapshot degradation/outcome")
    md.add_argument("--units", help="the recorded unit determination (default: config/mubasher_units.json when present)")
    md.add_argument("--market-home", help="where snapshots are kept (or EGXLAB_MARKET_HOME; default <repo>/data/market)")
    md.add_argument("--now", help="ISO timestamp for the build (default: now, UTC)")
    md.add_argument("--json", action="store_true", help="print the whole snapshot document")
    md.add_argument("--allow-partial", action="store_true",
                    help="exit 0 when the snapshot is PARTIAL (published, but a component is degraded); default exits 2")
    d.set_defaults(fn=cmd_market)
    d = sub.add_parser("library", help="governed document library: add, permit, verify, list and ask (cited passages only)")
    lsub = d.add_subparsers(dest="action", required=True)
    ld = lsub.add_parser("add", help="add a .txt/.md/.html/.pdf file as a document or a new version of one")
    ld.add_argument("path")
    ld.add_argument("--key", required=True, help="stable document key, e.g. cbe-rate-2026-02")
    ld.add_argument("--source", required=True, help="where it came from (publisher, person, file)")
    ld.add_argument("--granted-by", required=True, help="who allows its use")
    ld.add_argument("--basis", required=True, help="on what basis it may be used (licence, own notes, public page)")
    ld.add_argument("--title")
    ld.add_argument("--url", help="source address, kept as text and never fetched")
    ld.add_argument("--published", help="publication date or time (ISO); unknown -> the time it is added")
    ld.add_argument("--language", choices=["ar", "en"])
    ld.add_argument("--sensitivity", choices=["normal", "restricted", "holdout"], default="normal")
    ld.add_argument("--use", action="append", choices=["search", "assistant_context"], help="permitted use (repeatable; "
                    "default: search)")
    ld.add_argument("--reason", help="required for a new version of an existing key")
    ld = lsub.add_parser("permit", help="append a permission record (no --use withdraws every use)")
    ld.add_argument("key")
    ld.add_argument("--use", action="append", choices=["search", "assistant_context"], default=[])
    ld.add_argument("--granted-by", required=True)
    ld.add_argument("--basis", required=True)
    lsub.add_parser("verify", help="re-hash every original and passage; exit 1 on any problem")
    lsub.add_parser("list", help="the catalogue: latest version, permission and sensitivity of each document")
    ld = lsub.add_parser("ask", help="cited passages for a question (no model is called)")
    ld.add_argument("question")
    ld.add_argument("--as-of", help="knowledge cutoff date (YYYY-MM-DD, end of that day in Cairo); default now")
    ld.add_argument("--campaign", help="apply a research campaign's research end and data origin")
    d.set_defaults(fn=cmd_library)
    d = sub.add_parser("lakehouse", help="research lakehouse (read-only on the collector, EODHD and expansion folders)")
    lksub = d.add_subparsers(dest="action", required=True)
    lk = lksub.add_parser("build-bars", help="append the bar sources and security master to a lakehouse home, then report "
                                             "coverage and consensus tiers (idempotent)")
    lk.add_argument("--home", dest="lakehouse_home", required=True, help="lakehouse home (new research home; never inside the repo, data or collector)")
    lk.add_argument("--collector-root", required=True)
    lk.add_argument("--eodhd-root")
    lk.add_argument("--expansion-root")
    lk = lksub.add_parser("snapshot", help="materialise the research consensus and returns as of a knowledge time "
                                           "(new folder under <home>/derived; never overwrites)")
    lk.add_argument("--home", dest="lakehouse_home", required=True)
    lk.add_argument("--as-of", help="knowledge time, ISO 8601 with offset (default now, UTC)")
    d.set_defaults(fn=cmd_lakehouse)
    d = sub.add_parser("dashboard", help="start the local Streamlit dashboard (127.0.0.1)")
    d.set_defaults(fn=cmd_dashboard)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
