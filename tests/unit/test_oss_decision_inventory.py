"""Unit verification for T-103: DR-014 (Younit) and complete 29-candidate OSS decision register."""
from __future__ import annotations

import re

from egxlab.config import ROOT

DR_PATH = ROOT / "docs" / "decisions" / "DR-014-younit-efg-hermes-decision.md"
OSS_PATH = ROOT / "docs" / "research" / "open_source_evaluation_decisions_2026-11-19.md"

REQUIRED_CANDIDATES = (
    "Playwright + @axe-core/playwright",
    "Goldman Sachs GS Quant",
    "OpenFIGI API v3",
    "skfolio",
    "Man Group D-Tale",
    "Point72 CSP",
    "Reverse API Engineer (RAE)",
    "Younit by EFG Hermes ONE",
    "Lightpanda + agent-browser",
    "Arelle (XBRL)",
    "QuantConnect LEAN",
    "OpenSourceAP / CrossSection",
    "letianzj / QuantResearch",
    "BlackArbsCEO / Adv_Fin_ML_Exercises",
    "Heerozh / Spectre",
    "Open Source Risk Engine (ORE)",
    "Meta Astryx",
    "Anomaly Rune",
    "OpenSandbox",
    "Jane Street Agent Skills",
    "Jane Street magic-trace",
    "Inside at HRT",
    "HRT Bookbuilder Workshop",
    "Man Group ArcticDB",
    "Two Sigma Flint",
    "Two Sigma BeakerX",
    "D. E. Shaw Pyflyby",
    "IMC DevSchool Pre-Course Work",
    "Duemig Stanford CS230 LSTM",
)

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
    row_re = re.compile(r"^\|\s*\d+\s*\|\s*\*\*(.+?)\*\*\s*\|\s*[^|]+\|\s*\*\*(Adopt|Defer|Decline)\*\*[^|]*\|\s*[^|]+\|\s*(.+?)\s*\|$")
    for line in lines:
        m = row_re.match(line.strip())
        if m:
            name, disp, rationale = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
            assert disp in ALLOWED_DISPOSITIONS
            assert len(rationale) >= 20, f"rationale too brief for {name}"
            rows[name] = (disp, rationale)

    missing = [c for c in REQUIRED_CANDIDATES if c not in rows]
    assert not missing, f"missing OSS candidates from inventory: {missing}"
    assert rows["Younit by EFG Hermes ONE"][0] == "Defer"
    assert rows["Heerozh / Spectre"][0] == "Defer"
    assert "132.2 ms" in rows["Heerozh / Spectre"][1]
    assert "381.67 ms" in rows["Heerozh / Spectre"][1]
