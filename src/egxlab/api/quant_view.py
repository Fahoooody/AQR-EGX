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
from egxlab.config import Settings, load_settings
from egxlab.db.store import Store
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


class QuantService:
    def __init__(self, settings: Settings, staging_home: Path | None):
        self.settings = settings
        self.staging_home = Path(staging_home) if staging_home else None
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
        cost_fields = [{"name": f.name, "default": f.default, "help": COST_HELP[f.name]} for f in fields(CostAssumptions)]
        return A.QuantEngines(engines=engines, available_panels=avail + ["none"], cost_fields=cost_fields,
                              capability_columns=list(W.CAPABILITY_COLUMNS))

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
            return refuse(f"unknown engine {p.engine!r}.")
        kind = p.panel.get("kind", "none")
        if kind not in self.available_panels() + ["none"]:
            return refuse(f"the {kind!r} panel is not available in this application.")
        demo_store = staging_store = None
        try:
            if self.settings.mode == "demo" and self.settings.db_path.exists():
                demo_store = Store.open_readonly(self.settings.db_path)
            if self.settings.mode == "real" and kind == "staged":
                db = self._staging_db()
                if db is None or not db.exists():
                    return refuse("the review home has no database yet.")
                staging_store = Store.open_readonly(db)
            try:
                rec, new = W.run_experiment(self.home, p.engine, panel_spec=p.panel, params=p.params, seed=p.seed,
                                            costs=p.costs, demo_store=demo_store, staging_store=staging_store,
                                            code_revision="unknown")
            except (ValueError, TypeError) as e:
                return refuse(str(e))
        finally:
            for s in (demo_store, staging_store):
                if s is not None:
                    s.close()
        ok = rec.status == "SUCCEEDED"
        if new:
            msg = f"Experiment {rec.experiment_id} recorded: {rec.status}." + ("" if ok else f" {(rec.error or '')[:200]}")
        else:
            msg = f"Already recorded (same inputs): {rec.experiment_id} ({rec.status}). Not recomputed."
        return A.QuantRunResult(ok=ok, message=msg, effect=QUANT_EFFECT if ok else "", experiment_id=rec.experiment_id,
                                status=rec.status, new=new, error=rec.error)


__all__ = ["QuantService", "Conflict", "QUANT_EFFECT"]
