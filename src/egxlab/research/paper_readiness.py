"""Deterministic research-paper readiness packet builder, exporter, and integrity verifier (T-104).

Assembles reproducible methods inventory, strict origin-separated data lineage (never conflating DEMO,
SYNTHETIC, FIXTURE, or STAGED_RESEARCH records with verified real-market evidence), experiment/trial
records, scorecard counts, and disclosed limitations with canonical SHA-256 verification.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from egxlab import contracts as C
from egxlab.config import ROOT
from egxlab.contracts import content_hash
from egxlab.db.store import Store
from egxlab.quant import workbench as W
from egxlab.quant.experiments import QuantHome
from egxlab.research import campaign as CP
from egxlab.research import registry
from egxlab.research import scorecard as SC

PACKET_VERSION = "paper-readiness/1"

NON_EQUIVALENCE_STATEMENT = (
    "Synthetic, DEMO, FIXTURE, HYPOTHETICAL_COMPETITION_SHORTING, and STAGED_RESEARCH records are software "
    "verification or exploratory artifacts only; none establishes verified real-market EGX performance, "
    "historical point-in-time admission, or investment validation."
)

DISCLOSED_LIMITATIONS: tuple[str, ...] = (
    "Historical EGX point-in-time market data purchase remains pending (owner gate); historical real-market claims are UNVERIFIED.",
    "Worker Rule 7 ('No shorting, leverage or derivatives') stays enforced on all default portfolio, replay, and scorecard paths.",
    "Execution/fee scenario profiles (OWNER_MODEL, SCENARIO, FIXTURE) state editable modeling assumptions rather than verified exchange microstructure or broker tariffs.",
    "Statistical software tests confirm internal code invariants and deterministic hashing only; investment_validated stays NO without separate prospective evidence.",
)


def default_code_revision() -> str:
    """Resolve short git HEAD revision for the configured project root."""
    r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return (r.stdout or "").strip() or "unknown" if r.returncode == 0 else "unknown"


def _scalar_map(mapping: Mapping[str, Any] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in sorted(mapping or {}):
        v = (mapping or {})[k]
        if isinstance(v, (bool, int, float, str)) or v is None:
            out[str(k)] = v
    return out


def build_paper_packet(
    store: Store | None,
    *,
    quant_home: QuantHome | None = None,
    code_revision: str | None = None,
    as_of_utc: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic research-paper readiness summary packet from read-only store & quant records."""
    resolved_rev = str(code_revision) if code_revision else default_code_revision()
    W.load_engines()
    methods_inventory = [
        {
            "engine": name,
            "version": spec.version,
            "family": spec.family,
            "uses_costs": bool(spec.uses_costs),
            "panel_kinds": list(spec.panel_kinds),
            "capability": dict(sorted(spec.capability.items())),
            "limitations_count": len(spec.limitations),
        }
        for name, (spec, _) in sorted(W.ENGINES.items())
    ]

    hypotheses = sorted(store.query(C.Hypothesis), key=lambda h: h.hypothesis_id) if store else []
    trials = sorted(store.query(C.TrialRecord), key=lambda t: t.trial_id) if store else []
    packets = sorted(store.query(registry.PromotionPacket), key=lambda p: p.packet_id) if store else []
    approvals = sorted(store.query(registry.ApprovalRecord), key=lambda a: a.approval_id) if store else []
    retirements = store.query(registry.RetirementRecord) if store else []
    retired_approval_ids = {r.approval_id for r in retirements}
    campaigns = sorted(store.query(CP.ResearchCampaign), key=lambda c: c.campaign_id) if store else []
    scorecards = sorted(SC.list_scorecards(store), key=lambda s: str(s.selection_id)) if store else []
    experiments = sorted(quant_home.list(), key=lambda e: e.experiment_id) if quant_home else []

    origin_counts: Counter[str] = Counter()
    for h in hypotheses:
        origin_counts[f"hypothesis:{h.origin.value}"] += 1
    for t in trials:
        origin_counts[f"trial:{t.origin.value}"] += 1
    for p in packets:
        origin_counts[f"packet:{p.origin.value}"] += 1
    for a in approvals:
        origin_counts[f"approval:{a.origin.value}"] += 1
    for s in scorecards:
        origin_counts[f"scorecard:{s.origin.value}"] += 1
    for e in experiments:
        origin_counts[f"quant_experiment:{e.origin}"] += 1

    synthetic_or_demo_count = sum(
        cnt for key, cnt in origin_counts.items()
        if key.split(":", 1)[1] in {"DEMO", "FIXTURE", "SYNTHETIC", "HYPOTHETICAL_INPUTS"}
    )
    manual_records_count = sum(
        cnt for key, cnt in origin_counts.items()
        if key.split(":", 1)[1] == "MANUAL"
    )
    staged_count = sum(
        cnt for key, cnt in origin_counts.items()
        if key.split(":", 1)[1] == "STAGED_RESEARCH"
    )
    real_records_count = sum(
        cnt for key, cnt in origin_counts.items()
        if key.split(":", 1)[1] == "REAL"
    )
    active_real_approvals = [
        {
            "approval_id": a.approval_id,
            "packet_id": a.packet_id,
            "packet_hash": a.packet_hash,
            "strategy_version": a.strategy_version,
            "approved_by": a.approved_by,
        }
        for a in approvals
        if a.origin == C.Origin.REAL and a.retired_at is None and a.approval_id not in retired_approval_ids
    ]

    experiment_rows = [
        {
            "experiment_id": e.experiment_id,
            "engine": e.engine,
            "engine_version": e.engine_version,
            "origin": e.origin,
            "status": e.status,
            "seed": e.seed,
            "panel_digest": (e.panel or {}).get("digest") if isinstance(e.panel, Mapping) else None,
            "code_revision": e.code_revision,
            "summary": _scalar_map(e.summary),
        }
        for e in experiments
    ]
    trial_rows = [
        {
            "trial_id": t.trial_id,
            "hypothesis_id": t.hypothesis_id,
            "family": t.family,
            "trial_number": t.trial_number,
            "origin": t.origin.value,
            "status": t.status.value,
            "data_hash": t.data_hash,
            "config_hash": t.config_hash,
            "used_holdout": bool(t.used_holdout),
            "metrics": _scalar_map(t.metrics),
        }
        for t in trials
    ]
    packet_rows = [
        {
            "packet_id": p.packet_id,
            "hypothesis_id": p.hypothesis_id,
            "family": p.family,
            "strategy_version": p.strategy_version,
            "origin": p.origin.value,
            "all_passed": bool(p.all_passed),
            "n_trials_family": int(p.n_trials_family),
            "gates": [
                {"name": g.name, "passed": bool(g.passed), "value": g.value, "threshold": g.threshold}
                for g in p.gates
            ],
            "input_hashes": dict(sorted(p.input_hashes.items())),
        }
        for p in packets
    ]

    content: dict[str, Any] = {
        "packet_version": PACKET_VERSION,
        "code_revision": resolved_rev,
        "non_equivalence_statement": NON_EQUIVALENCE_STATEMENT,
        "disclosed_limitations": list(DISCLOSED_LIMITATIONS),
        "methods_inventory": methods_inventory,
        "data_lineage": {
            "origin_counts": dict(sorted(origin_counts.items())),
            "synthetic_or_demo_count": synthetic_or_demo_count,
            "manual_records_count": manual_records_count,
            "staged_research_count": staged_count,
            "real_records_count": real_records_count,
            "active_real_approvals": active_real_approvals,
            "real_market_validated": len(active_real_approvals) > 0,
            "campaigns_count": len(campaigns),
            "scorecards_count": len(scorecards),
        },
        "experiments": experiment_rows,
        "trials": trial_rows,
        "promotion_packets": packet_rows,
    }
    return {
        "packet_version": PACKET_VERSION,
        "generated_at_utc": as_of_utc or "DETERMINISTIC_SNAPSHOT",
        "manifest_sha256": content_hash(content),
        "content": content,
    }


def _render_markdown(packet: Mapping[str, Any]) -> str:
    c = packet["content"]
    lin = c["data_lineage"]
    lines = [
        "# AQR Lab Research-Paper Readiness Packet",
        "",
        f"- **Packet Version:** `{packet['packet_version']}`",
        f"- **Manifest SHA-256:** `{packet['manifest_sha256']}`",
        f"- **Code Revision:** `{c['code_revision']}`",
        "",
        "## 1. Evidence Separation & Non-Equivalence Statement",
        "",
        c["non_equivalence_statement"],
        "",
        f"- Synthetic / Demo / Fixture records: `{lin['synthetic_or_demo_count']}`",
        f"- Manual owner records: `{lin['manual_records_count']}`",
        f"- Staged research-only records: `{lin['staged_research_count']}`",
        f"- Real-origin records: `{lin['real_records_count']}` (active real approvals: `{len(lin['active_real_approvals'])}`)",
        "",
        "## 2. Disclosed Limitations",
        "",
    ]
    for idx, lim in enumerate(c["disclosed_limitations"], start=1):
        lines.append(f"{idx}. {lim}")
    lines.extend([
        "",
        f"## 3. Registered Quant Methods ({len(c['methods_inventory'])})",
        "",
        "| Engine | Version | Family | Uses Costs |",
        "| --- | --- | --- | --- |",
    ])
    for m in c["methods_inventory"]:
        lines.append(f"| `{m['engine']}` | `{m['version']}` | `{m['family']}` | `{m['uses_costs']}` |")
    lines.extend([
        "",
        "## 4. Recorded Artifacts Summary",
        "",
        f"- Quant experiments: `{len(c['experiments'])}`",
        f"- Hypothesis trials: `{len(c['trials'])}`",
        f"- Promotion packets: `{len(c['promotion_packets'])}`",
        f"- Forward scorecards: `{lin['scorecards_count']}`",
        "",
    ])
    return "\n".join(lines)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_paper_packet(packet: Mapping[str, Any], out_dir: Path | str) -> dict[str, Path]:
    """Deterministically write `paper_packet.json`, `METHODS_AND_LIMITATIONS.md`, and `MANIFEST.sha256`."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / "paper_packet.json"
    md_path = target / "METHODS_AND_LIMITATIONS.md"
    manifest_path = target / "MANIFEST.sha256"

    json_bytes = (json.dumps(packet, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    md_bytes = _render_markdown(packet).encode("utf-8")

    json_path.write_bytes(json_bytes)
    md_path.write_bytes(md_bytes)
    manifest_text = (
        f"{_sha256_bytes(md_bytes)}  METHODS_AND_LIMITATIONS.md\n"
        f"{_sha256_bytes(json_bytes)}  paper_packet.json\n"
    )
    manifest_path.write_bytes(manifest_text.encode("utf-8"))
    return {
        "json": json_path,
        "markdown": md_path,
        "manifest": manifest_path,
    }


def verify_paper_packet(out_dir: Path | str) -> tuple[bool, list[str]]:
    """Verify exported packet files against `MANIFEST.sha256` and internal canonical `manifest_sha256`."""
    target = Path(out_dir)
    errors: list[str] = []
    json_path = target / "paper_packet.json"
    md_path = target / "METHODS_AND_LIMITATIONS.md"
    manifest_path = target / "MANIFEST.sha256"

    for p in (json_path, md_path, manifest_path):
        if not p.is_file():
            errors.append(f"missing required packet file: {p.name}")
    if errors:
        return False, errors

    expected_files = {"METHODS_AND_LIMITATIONS.md": md_path, "paper_packet.json": json_path}
    recorded: dict[str, str] = {}
    seen: set[str] = set()
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        parts = raw.split(None, 1)
        if len(parts) != 2:
            errors.append(f"malformed manifest line: {raw!r}")
            continue
        digest, fname = parts[0].strip(), parts[1].strip()
        if fname in seen:
            errors.append(f"duplicate MANIFEST.sha256 entry for {fname}")
            continue
        seen.add(fname)
        if fname not in expected_files:
            errors.append(f"unexpected MANIFEST.sha256 entry for {fname}")
            continue
        recorded[fname] = digest

    for fname, path in expected_files.items():
        if fname not in recorded:
            errors.append(f"MANIFEST.sha256 missing entry for {fname}")
        else:
            actual = _sha256_bytes(path.read_bytes())
            if actual != recorded[fname]:
                errors.append(f"SHA-256 mismatch for {fname}: expected {recorded[fname]}, got {actual}")

    try:
        parsed = json.loads(json_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"invalid JSON in paper_packet.json: {exc}")
        return False, errors

    if not isinstance(parsed, Mapping):
        errors.append("paper_packet.json root must be a JSON object")
        return False, errors

    content = parsed.get("content")
    if not isinstance(content, Mapping):
        errors.append("paper_packet.json missing mapping 'content'")
        return False, errors
    if content_hash(dict(content)) != parsed.get("manifest_sha256"):
        errors.append(
            f"internal manifest_sha256 mismatch: expected {content_hash(dict(content))}, got {parsed.get('manifest_sha256')}"
        )
    if not content.get("disclosed_limitations"):
        errors.append("paper_packet.json missing disclosed_limitations")
    if not str(content.get("non_equivalence_statement") or "").strip():
        errors.append("paper_packet.json missing non_equivalence_statement")

    return len(errors) == 0, errors


__all__ = [
    "DISCLOSED_LIMITATIONS",
    "NON_EQUIVALENCE_STATEMENT",
    "PACKET_VERSION",
    "build_paper_packet",
    "export_paper_packet",
    "verify_paper_packet",
]
