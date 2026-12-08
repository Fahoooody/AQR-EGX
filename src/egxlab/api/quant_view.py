"""The quant workbench through the local API (DR-011): engines, saved experiments and the one run action.

Experiments live in their own register (``<home>/quant_workbench``), never in the ledger or a report home. Reads open
the register read-only; an artifact is served only when its bytes still match the sha256 recorded when it was written.
A run uses a read-only handle on the configured demo home (demo mode) or the review home (real mode with a staging
home), and records nothing when the request is refused. Nothing here places an order or feeds a report."""
from __future__ import annotations

import io
import json
from dataclasses import fields
from pathlib import Path
from typing import Any

import pandas as pd

from egxlab.api import contracts as A
from egxlab.api.service import NotFound
from egxlab.config import ROOT, Settings, load_settings
from egxlab.db.store import Store
from egxlab.quant import study as ST
from egxlab.quant import workbench as W
from egxlab.quant.costs import CostAssumptions
from egxlab.quant.experiments import QuantExperiment, QuantHome

MAX_ROWS = 5000
QUANT_EFFECT = ("RESEARCH_ONLY: an experiment record in the separate quant register. It feeds no report, recommendation, "
                "portfolio value or order. Not investment validation.")
COST_HELP = {
    "fee_profile": "modeled order fee profile (owner-flat-egp2: EGP 2 per executed order, OWNER_MODEL)",
    "spread_bps": "ASSUMPTION: half-spread paid per side, in basis points",
    "slippage_bps": "ASSUMPTION: slippage per side, in basis points",
    "impact_bps_at_full_volume": "ASSUMPTION: impact at full participation, scaled by the square root of participation",
    "linear_impact_bps": "ASSUMPTION: linear market impact in basis points at full volume",
    "cash_reserve_pct": "ASSUMPTION: percentage of capital held as cash reserve",
    "min_trade_egp": "ASSUMPTION: minimum order size threshold in EGP",
    "settlement_days": "ASSUMPTION: settlement lag in sessions (T+N) or None for default",
    "effective_from": "ASSUMPTION: optional ISO date from which the execution profile applies",
    "excluded": "ASSUMPTION: ticker symbols excluded under the scenario profile",
    "borrow_bps_annual": "HYPOTHETICAL: annual borrow cost for short research; no verified EGX borrowing exists",
    "short_rebate_bps_annual": "HYPOTHETICAL: annual rebate on short proceeds, in basis points",
    "cash_rate_annual": "ASSUMPTION: annual return on idle cash",
}



def quant_home_folder(home: Path, mode: str) -> Path:
    """Where the experiment register lives: inside a demo home, but BESIDE a real home (``<home>_quant_workbench``),
    because real homes are protected and never gain new contents from research tools."""
    home = Path(home)
    return home / "quant_workbench" if mode == "demo" else home.parent / f"{home.name}_quant_workbench"

class Conflict(Exception):
    """A stored artifact no longer matches its recorded sha256 (or is missing): it is not served."""


def _code_revision() -> str:
    build_file = ROOT / "BUILD_COMMIT"
    if not build_file.is_file():
        return "unknown"
    return build_file.read_text(encoding="utf-8-sig").strip() or "unknown"


class QuantService:
    def __init__(self, settings: Settings, staging_home: Path | None, enrichment_home: Path | None = None):
        self.settings = settings
        self.staging_home = Path(staging_home) if staging_home else None
        self.enrichment_home = Path(enrichment_home) if enrichment_home else None
        self.home = QuantHome(quant_home_folder(settings.home, settings.mode))

    def _staging_db(self) -> Path | None:
        return load_settings(None, mode="real", home=self.staging_home).db_path if self.staging_home else None

    def available_panels(self) -> list[str]:
        out = ["synthetic"]
        if self.settings.mode == "demo" and self.settings.db_path.exists():
            out.append("demo")
        if self.settings.mode == "real" and self.staging_home is not None:
            out.append("staged")
        return out

    # ------------------------------------------------------------------------------------------------ reads
    def engines(self) -> A.QuantEngines:
        avail = self.available_panels()
        engines = []
        for spec, _ in W.load_engines().values():
            d = spec.describe()
            d["available_panels"] = [k for k in d["panel_kinds"] if k in avail or k == "none"]
            engines.append(d)
        cost_fields = [
            {
                "name": f.name,
                "default": list(f.default) if isinstance(f.default, tuple) else f.default,
                "help": COST_HELP.get(f.name, ""),
            }
            for f in fields(CostAssumptions)
        ]
        return A.QuantEngines(engines=engines, available_panels=avail + ["none"], cost_fields=cost_fields,
                              capability_columns=list(W.CAPABILITY_COLUMNS), unavailable=W.unavailable_engines())

    def experiments(self) -> A.QuantExperimentList:
        rows = []
        for r in self.home.list():
            items = [{"key": k, "value": v if not isinstance(v, str) else v[:120]} for k, v in r.summary.items()
                     if v is None or isinstance(v, (bool, int, float, str))][:8]
            rows.append({"experiment_id": r.experiment_id, "engine": r.engine, "origin": r.origin, "label": r.label,
                         "status": r.status, "created_at_utc": r.created_at_utc, "error": (r.error or "")[:300] or None,
                         "summary": items})
        return A.QuantExperimentList(experiments=rows)

    def _record(self, eid: str) -> QuantExperiment:
        rec = self.home.get(eid)
        if rec is None:
            raise NotFound("No such quant experiment.")
        return rec

    def _verified(self, eid: str, name: str) -> tuple[bytes, dict[str, Any]]:
        self._record(eid)
        try:
            return self.home.artifact(eid, name)
        except KeyError:
            raise NotFound(f"No artifact {name!r} for this experiment.") from None
        except (ValueError, OSError) as e:
            raise Conflict(f"Artifact {name} is not served: {e}") from None

    def detail(self, eid: str) -> A.QuantExperimentDetail:
        rec = self._record(eid)
        contents: dict[str, dict[str, Any]] = {}
        for name, meta in rec.artifacts.items():
            data, _ = self._verified(eid, name)
            if meta["kind"] == "table":
                df = pd.read_csv(io.BytesIO(data), index_col=0).reset_index()
                part = json.loads(df.head(MAX_ROWS).to_json(orient="split", date_format="iso"))
                contents[name] = {"kind": "table", "columns": part["columns"], "rows": part["data"],
                                  "rows_total": len(df), "truncated": len(df) > MAX_ROWS}
            else:
                contents[name] = {"kind": "json", "value": json.loads(data)}
        return A.QuantExperimentDetail(experiment=rec.model_dump(mode="json"), contents=contents)

    def export(self, eid: str, name: str) -> tuple[bytes, str, str]:
        data, meta = self._verified(eid, name)
        table = meta["kind"] == "table"
        return data, "text/csv" if table else "application/json", f"{eid}_{name}.{'csv' if table else 'json'}"

    def compare(self, ids: list[str]) -> A.QuantCompare:
        if not 2 <= len(ids) <= 6 or len(set(ids)) != len(ids):
            raise ValueError("Choose 2 to 6 different experiments to compare.")
        try:
            return A.QuantCompare(**W.compare(self.home, ids))
        except KeyError as e:
            raise NotFound(str(e.args[0])) from None

    # ------------------------------------------------------------------------------------------------ the run
    def run(self, p: A.QuantRunIn) -> A.QuantRunResult:
        def refuse(why: str) -> A.QuantRunResult:
            return A.QuantRunResult(ok=False, message=f"Refused (nothing recorded): {why}", effect="")

        engines = W.load_engines()
        if p.engine not in engines:
            note = W.unavailable_note(p.engine)
            return refuse(f"unknown engine {p.engine!r}." if not note else
                          f"unknown engine {p.engine!r}{note}.")
        kind = p.panel.get("kind", "none")
        if kind not in self.available_panels() + ["none"]:
            return refuse(f"the {kind!r} panel is not available in this application.")
        demo_store = staging_store = fee_store = None
        try:
            if self.settings.mode == "demo" and self.settings.db_path.exists():
                demo_store = Store.open_readonly(self.settings.db_path)
            if self.settings.db_path.exists():
                fee_store = demo_store or Store.open_readonly(self.settings.db_path)
            if self.settings.mode == "real" and kind == "staged":
                db = self._staging_db()
                if db is None or not db.exists():
                    return refuse("the review home has no database yet.")
                staging_store = Store.open_readonly(db)
            try:
                rec, new = W.run_experiment(self.home, p.engine, panel_spec=p.panel, params=p.params, seed=p.seed,
                                            costs=p.costs, demo_store=demo_store, staging_store=staging_store,
                                            code_revision=_code_revision(), store=fee_store,
                                            enrichment_home=self.enrichment_home)
            except (ValueError, TypeError, OverflowError) as e:   # OverflowError: backstop, never an HTTP 500
                return refuse(str(e))
        finally:
            for s in (demo_store, staging_store, fee_store if fee_store is not demo_store else None):
                if s is not None:
                    s.close()
        ok = rec.status == "SUCCEEDED"
        if new:
            msg = f"Experiment {rec.experiment_id} recorded: {rec.status}." + ("" if ok else f" {(rec.error or '')[:200]}")
        else:
            msg = f"Already recorded (same inputs): {rec.experiment_id} ({rec.status}). Not recomputed."
        return A.QuantRunResult(ok=ok, message=msg, effect=QUANT_EFFECT if ok else "", experiment_id=rec.experiment_id,
                                status=rec.status, new=new, error=rec.error)

    # ---------------------------------------------------------------------------------------- studies and presets
    def presets(self) -> A.QuantPresetList:
        rows = []
        for r in ST.list_presets(self.home):
            rows.append({"preset_id": r.preset_id, "name": r.name, "description": r.description,
                         "created_at_utc": r.created_at_utc, "panel": r.panel, "costs": r.costs, "seed": r.seed,
                         "members": [{"engine": m["engine"], "label": m["label"], "params": m["params"],
                                      "seed": m.get("seed")} for m in r.members],
                         "feeds": r.feeds})
        return A.QuantPresetList(presets=rows)

    def save_preset(self, p: A.QuantPresetIn) -> A.QuantPresetSaved:
        demo_store = None
        try:
            if self.settings.mode == "demo" and self.settings.db_path.exists():
                demo_store = Store.open_readonly(self.settings.db_path)
            rec, new = ST.save_preset(self.home, name=p.name, description=p.description, panel=p.panel,
                                      members=p.members, feeds=p.feeds, costs=p.costs, seed=p.seed,
                                      demo_store=demo_store, code_revision=_code_revision())
        except (ValueError, TypeError, OverflowError) as e:
            return A.QuantPresetSaved(ok=False, message=f"Refused (nothing saved): {e}")
        finally:
            if demo_store is not None:
                demo_store.close()
        return A.QuantPresetSaved(ok=True, preset_id=rec.preset_id, new=new,
                                  message=("Preset saved: " if new else "Preset already saved (same selection): ")
                                          + rec.preset_id)

    def studies(self) -> A.QuantStudyList:
        rows = []
        for s in self.home.list_kind(ST.QuantStudy):
            j = s.joint or {}
            rows.append({"study_id": s.study_id, "preset_id": s.preset_id, "name": s.name,
                         "created_at_utc": s.created_at_utc,
                         "n_run": len(j.get("methods_run") or []), "n_not_run": len(j.get("methods_not_run") or []),
                         "panel_consistent": (j.get("panel") or {}).get("consistent"),
                         "members": [{"engine": m["engine"], "status": m["status"],
                                      "experiment_id": m.get("experiment_id")} for m in s.members]})
        return A.QuantStudyList(studies=rows)

    def study(self, sid: str) -> A.QuantStudyDetail:
        s = self.home.get_kind(ST.QuantStudy, sid)
        if s is None:
            raise NotFound("No such study.")
        return A.QuantStudyDetail(study=s.model_dump(mode="json"))

    def run_study(self, p: A.QuantStudyIn) -> A.QuantStudyRun:
        preset = self.home.get_kind(ST.QuantPreset, p.preset_id)
        if preset is None:
            return A.QuantStudyRun(ok=False, message="Refused (nothing recorded): no such preset.", effect="")
        demo_store = staging_store = fee_store = None
        try:
            kind = (preset.panel or {}).get("kind", "none")
            if kind not in self.available_panels() + ["none"]:
                return A.QuantStudyRun(ok=False, effect="",
                                       message=f"Refused (nothing recorded): the {kind!r} panel is not available here.")
            if self.settings.mode == "demo" and self.settings.db_path.exists():
                demo_store = Store.open_readonly(self.settings.db_path)
            if self.settings.db_path.exists():
                fee_store = demo_store or Store.open_readonly(self.settings.db_path)
            if self.settings.mode == "real" and kind == "staged":
                db = self._staging_db()
                if db is None or not db.exists():
                    return A.QuantStudyRun(ok=False, effect="",
                                           message="Refused (nothing recorded): the review home has no database yet.")
                staging_store = Store.open_readonly(db)
            try:
                study, new = ST.run_study(self.home, preset, demo_store=demo_store, staging_store=staging_store,
                                          code_revision=_code_revision(), store=fee_store,
                                          enrichment_home=self.enrichment_home)
            except (ValueError, TypeError, OverflowError) as e:
                return A.QuantStudyRun(ok=False, message=f"Refused (nothing recorded): {e}", effect="")
        finally:
            for s in (demo_store, staging_store, fee_store if fee_store is not demo_store else None):
                if s is not None:
                    s.close()
        ran = [m for m in study.members if m["status"] == "SUCCEEDED"]
        msg = (f"Study {study.study_id} recorded: {len(ran)} of {len(study.members)} methods ran."
               + ("" if new else " Already recorded (same preset and members): not recomputed."))
        return A.QuantStudyRun(ok=bool(ran), message=msg, effect=QUANT_EFFECT if ran else "",
                               study_id=study.study_id, new=new,
                               members=[{"engine": m["engine"], "label": m["label"], "status": m["status"],
                                         "experiment_id": m.get("experiment_id"), "error": (m.get("error") or "")[:300]
                                         or None} for m in study.members])


__all__ = ["QuantService", "Conflict", "QUANT_EFFECT"]
