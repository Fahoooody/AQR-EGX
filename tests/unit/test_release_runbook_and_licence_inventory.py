"""Verification tests for the owner runbook, licence inventory, and usable-research release record (T-084)."""
from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
SCRIPTS = ROOT / "scripts"


def _cli_commands() -> set[str]:
    tree = ast.parse((ROOT / "src" / "egxlab" / "cli.py").read_text(encoding="utf-8"))
    cmds = {"discover", "rules", "staging"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_parser":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                cmds.add(node.args[0].value)
    return cmds


def test_owner_guide_and_runbook_sections_scripts_and_commands() -> None:
    doc_path = DOCS / "OWNER_GUIDE_AND_RUNBOOK.md"
    assert doc_path.exists(), f"Missing {doc_path}"
    text = doc_path.read_text(encoding="utf-8")

    for heading in (
        "## 1. Launch and Modes",
        "## 2. Permitted Workflows vs Blocked Inputs",
        "## 3. Records, Exports, Backup and Restore",
        "## 4. Interrupted Run Recovery and Stopping Services",
        "## 5. Packaging, Device and Signing Prerequisites",
    ):
        assert heading in text, f"Missing required heading: {heading}"

    # Every referenced script file must actually exist on disk.
    script_refs = re.findall(r"scripts[/\\]([A-Za-z0-9_.-]+\.(?:ps1|cmd|py))", text)
    assert script_refs, "Runbook must reference real repository launch/verification scripts"
    for name in script_refs:
        assert (SCRIPTS / name).exists(), f"Runbook references missing script: scripts/{name}"

    # Every backticked `egxlab ...` command example must invoke a real CLI subcommand.
    valid_cmds = _cli_commands()
    code_cmds = re.findall(r"`(egxlab\s+[^`\r\n]+)`", text)
    assert code_cmds, "Runbook must document concrete backticked egxlab CLI commands"
    value_flags = {
        "--config", "--mode", "--home", "--port", "--as-of", "--profile",
        "--dest", "--collector-root", "--staging-home", "--bridge-home",
        "--market-home", "--work", "--out",
    }
    for cmd in code_cmds:
        tokens = cmd.split()[1:]
        sub = None
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in value_flags:
                i += 2
                continue
            if tok.startswith("-"):
                i += 1
                continue
            sub = tok
            break
        assert sub is not None and sub in valid_cmds, f"Runbook references unknown egxlab subcommand in `{cmd}`: {sub!r}"


def test_reuse_and_licences_inventory_covers_campaign_dependencies() -> None:
    lic_path = DOCS / "REUSE_AND_LICENCES.md"
    assert lic_path.exists()
    text = lic_path.read_text(encoding="utf-8")

    for required in (
        "@playwright/test",
        "@axe-core/playwright",
        "gs-quant",
        "OpenFIGI",
        "skfolio",
        "Arelle",
        "QuantConnect LEAN",
        "D-Tale",
        "Point72 CSP",
    ):
        assert required in text, f"Licence inventory missing {required}"

    # Finance Bento status must reflect T-052..T-054 integration rather than only standalone T-051 branch.
    assert "T-052" in text and "integrated" in text.lower()

    # T-089: every declared Python & web manifest dependency must be inventoried in REUSE_AND_LICENCES.md.
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pkg_re = re.compile(r"^([A-Za-z0-9._-]+)")
    py_specs: list[str] = list(pyproject.get("project", {}).get("dependencies", []))
    for extra_pkgs in pyproject.get("project", {}).get("optional-dependencies", {}).values():
        py_specs.extend(extra_pkgs)
    for group_pkgs in pyproject.get("dependency-groups", {}).values():
        py_specs.extend(group_pkgs)
    lower_text = text.lower()
    for spec in py_specs:
        m = pkg_re.match(spec.strip())
        assert m, f"Unparseable Python dependency spec: {spec!r}"
        name = m.group(1)
        assert name.lower() in lower_text, f"REUSE_AND_LICENCES.md missing Python dependency {name!r}"

    web_pkg = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))
    for section in ("dependencies", "devDependencies"):
        for name in web_pkg.get(section, {}):
            assert name.lower() in lower_text, f"REUSE_AND_LICENCES.md missing web {section} package {name!r}"


def test_usable_research_release_acceptance_separates_software_from_validation() -> None:
    rel_path = DOCS / "RELEASE_ACCEPTANCE_USABLE_RESEARCH.md"
    assert rel_path.exists(), f"Missing {rel_path}"
    text = rel_path.read_text(encoding="utf-8")

    for phrase in (
        "NOT VALIDATED",
        "Owner Approval Gates",
        "T-071",
        "T-085",
        "T-086",
        "T-037",
        "Rule 7",
        "EGX-Research-Collector-v1",
        "Windows",
        "Android",
        "iOS",
    ):
        assert phrase in text, f"Release record missing required disclosure/gate: {phrase}"
