"""Unit verification for T-103: DR-014 (Younit) and complete 29-candidate OSS decision register."""
from __future__ import annotations

import re

from egxlab.config import ROOT

DR_PATH = ROOT / "docs" / "decisions" / "DR-014-younit-efg-hermes-decision.md"
OSS_PATH = ROOT / "docs" / "research" / "open_source_evaluation_decisions_2026-11-19.md"

EXPECTED_DISPOSITIONS = {
    "Playwright + @axe-core/playwright": "Adopt",
    "Goldman Sachs GS Quant": "Adopt",
    "OpenFIGI API v3": "Adopt",
    "skfolio": "Adopt",
    "Man Group D-Tale": "Adopt",
    "Point72 CSP": "Adopt",
    "Reverse API Engineer (RAE)": "Decline",
    "Younit by EFG Hermes ONE": "Defer",
    "Lightpanda + agent-browser": "Defer",
    "Arelle (XBRL)": "Defer",
    "QuantConnect LEAN": "Defer",
    "OpenSourceAP / CrossSection": "Defer",
    "letianzj / QuantResearch": "Defer",
    "BlackArbsCEO / Adv_Fin_ML_Exercises": "Defer",
    "Heerozh / Spectre": "Defer",
    "Open Source Risk Engine (ORE)": "Defer",
    "Meta Astryx": "Defer",
    "Anomaly Rune": "Decline",
    "OpenSandbox": "Defer",
    "Jane Street Agent Skills": "Defer",
    "Jane Street magic-trace": "Decline",
    "Inside at HRT": "Defer",
    "HRT Bookbuilder Workshop": "Defer",
    "Man Group ArcticDB": "Defer",
    "Two Sigma Flint": "Defer",
    "Two Sigma BeakerX": "Decline",
    "D. E. Shaw Pyflyby": "Decline",
    "IMC DevSchool Pre-Course Work": "Decline",
    "Duemig Stanford CS230 LSTM": "Decline",
}

ALLOWED_DISPOSITIONS = {"Adopt", "Defer", "Decline"}


def test_dr014_younit_defer_decision_structure():
    assert DR_PATH.is_file(), f"missing {DR_PATH}"
    text = DR_PATH.read_text(encoding="utf-8")
    assert "**DEFER**" in text
    assert "DR-014" in text
    assert "## 1. Decision" in text
    assert "## 2. Verified Capabilities vs. Blocking Gaps" in text
    assert "## 3. Gate Conditions to Reopen" in text
    assert "read-only" in text.lower()
    assert "younit-sdk" in text


def test_oss_decision_register_completeness_and_valid_dispositions():
    assert OSS_PATH.is_file(), f"missing {OSS_PATH}"
    lines = OSS_PATH.read_text(encoding="utf-8").splitlines()
    rows: dict[str, tuple[str, str]] = {}
    row_re = re.compile(
        r"^\|\s*\d+\s*\|\s*\*\*(.+?)\*\*\s*\|\s*[^|]+\|\s*\*\*(Adopt|Defer|Decline)\*\*[^|]*\|\s*[^|]+\|\s*(.+?)\s*\|$"
    )
    table_lines = [ln.strip() for ln in lines if ln.strip().startswith("| ") and not ln.strip().startswith("| #") and not ln.strip().startswith("| ---")]
    assert len(table_lines) == 29, f"expected 29 table rows, got {len(table_lines)}"

    for line in table_lines:
        m = row_re.match(line)
        assert m is not None, f"malformed table row: {line}"
        name, disp, rationale = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
        assert name not in rows, f"duplicate row: {name}"
        assert disp in ALLOWED_DISPOSITIONS
        assert len(rationale) >= 20, f"rationale too brief for {name}"
        rows[name] = (disp, rationale)

    assert set(rows) == set(EXPECTED_DISPOSITIONS)
    for name, expected_disp in EXPECTED_DISPOSITIONS.items():
        assert rows[name][0] == expected_disp, f"{name}: expected {expected_disp}, got {rows[name][0]}"
    assert "132.2 ms" in rows["Heerozh / Spectre"][1]
    assert "381.67 ms" in rows["Heerozh / Spectre"][1]
    assert "not installed/run" in OSS_PATH.read_text(encoding="utf-8")
