"""The default suite must not read the owner's live market data or collector files (T-021).

Mechanism (static, so it needs no machine state and cannot be skipped by a missing folder):

* A string literal that points into the owner's output store (``Documents/ChatGPT/AQR/outputs``), data home
  (``Desktop/AQR-EGX/data``) or the frozen v4 candidate under the output store is allowed only as the value of a
  MODULE-LEVEL constant whose name starts with ``LIVE_``. Docstrings are exempt: they read nothing.
* A ``LIVE_*`` name may be used only inside a function that is marked ``@pytest.mark.live_data`` or
  ``@pytest.mark.frozen_candidate``, or whose name starts with ``live_`` / ``_live_`` (a live fixture or helper). A default
  test never mentions one.
* A test that is not marked ``live_data`` or ``frozen_candidate`` must not request a fixture whose name starts with
  ``live_``.

``conftest.py`` deselects ``live_data`` tests unless ``--live-data`` is given and ``frozen_candidate`` tests unless
``--frozen-candidate`` is given, so together the default suite reaches no external path. The scan is run on planted
violations below so that the guard is shown to fail when it should.

Limits (it is a tripwire, not a proof): it matches forbidden path segments in non-docstring string literals, so it does
NOT catch a segment split by concatenation (``"Chat" + "GPT"``), a path chosen only from an environment variable or from
outside ``tests`` (``src`` may choose a home), a ``live_``-named helper called from a default test (only fixture argument
names are checked), or a ``LIVE_*`` constant imported under another name (``from m import LIVE_ROOT as ROOT``; the name is
what is checked). A literal segment is caught however the path is assembled, including ``Path.home() / "ChatGPT"``. The
behavioural guarantees are the ``conftest.py`` deselection, the tmp-only fixtures, and the in-session check at the end of
this module.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parents[1]
# Whole-path forms, then the single segments that identify the owner's stores however a path is spelled.
FORBIDDEN = ("documents/chatgpt/aqr/outputs", "desktop/aqr-egx/data", "chatgpt", "egx_collection_v1",
             "aqr_market_data_foundation")

# Modules outside T-021's scope that still carry an external path. They are named here, with the reason, so the guard stays
# green without hiding them; ``test_the_known_exceptions_are_still_violations`` fails once one is migrated, to force removal.
KNOWN_UNMIGRATED = {
    "unit/test_ca_notice.py": "line 445 uses the folder names egx_collection_v1 / Egx_Collection_V1 as path segments of a pure string classifier; it reads nothing",
}
EXTERNAL_MARKS = ("live_data", "frozen_candidate")


def _is_external_mark(node: ast.expr) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in EXTERNAL_MARKS and isinstance(node.value, ast.Attribute) \
        and node.value.attr == "mark"


def violations(source: str) -> list[str]:
    tree = ast.parse(source)
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)
                  and isinstance(n.body[0].value.value, str)}
    live_values: set[int] = set()
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if targets and all(isinstance(t, ast.Name) and t.id.startswith("LIVE_") for t in targets):
            live_values.update(id(d) for d in ast.walk(n))

    def enclosing_functions(node: ast.AST) -> list[ast.FunctionDef]:
        out = []
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append(node)
        return out

    def is_external_context(fn: ast.FunctionDef) -> bool:
        return any(_is_external_mark(d) for d in fn.decorator_list) or fn.name.startswith(("live_", "_live_"))

    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            text = node.value.lower().replace("\\", "/")
            if any(f in text for f in FORBIDDEN) and id(node) not in live_values:
                found.append(f"line {node.lineno}: an external path outside a module-level LIVE_* constant")
        elif (isinstance(node, ast.Name) and node.id.startswith("LIVE_") and isinstance(node.ctx, ast.Load)) or \
                (isinstance(node, ast.Attribute) and node.attr.startswith("LIVE_") and isinstance(node.ctx, ast.Load)):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if not any(is_external_context(f) for f in enclosing_functions(node)):
                found.append(f"line {node.lineno}: {name} used outside a live_data/frozen_candidate test or live helper")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            marked = any(_is_external_mark(d) for d in node.decorator_list)
            args = [a.arg for a in node.args.args]
            if not marked and any(a.startswith("live_") for a in args):
                found.append(f"line {node.lineno}: {node.name} requests a live fixture but is not marked "
                             f"live_data or frozen_candidate")
    return found


def _modules() -> list[Path]:
    """Every test module except this one, whose planted examples must name the paths they are testing for."""
    return sorted(p for p in TESTS.rglob("*.py") if "__pycache__" not in p.parts and p != Path(__file__).resolve())


def test_no_default_test_module_names_an_external_path_outside_a_live_context():
    offenders = {}
    for path in _modules():
        rel = path.relative_to(TESTS).as_posix()
        if rel in KNOWN_UNMIGRATED:
            continue
        found = violations(path.read_text(encoding="utf-8-sig"))
        if found:
            offenders[rel] = found
    assert offenders == {}


def test_the_known_exceptions_are_still_violations():
    """An exception that no longer violates the rule is stale: remove it from ``KNOWN_UNMIGRATED``."""
    for rel in KNOWN_UNMIGRATED:
        assert violations((TESTS / rel).read_text(encoding="utf-8-sig")), f"{rel} is clean now; drop it from KNOWN_UNMIGRATED"


def test_the_six_isolated_modules_declare_their_live_paths_in_live_constants():
    declared = {}
    for rel in ("unit/test_market_build.py", "unit/test_market_api.py", "unit/test_instrument_kind.py",
                "unit/test_market_watch.py", "unit/test_collection_adapter.py", "unit/test_collector_bridge.py"):
        tree = ast.parse((TESTS / rel).read_text(encoding="utf-8-sig"))
        declared[rel] = sorted(t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets
                               if isinstance(t, ast.Name) and t.id.startswith("LIVE_"))
    assert all(declared.values()), declared


# --------------------------------------------------------------------------- the scan fails on a planted violation
PLANT = "from pathlib import Path\n"


@pytest.mark.parametrize("source", [
    PLANT + 'ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/egx_collection_v1/data")\n',
    PLANT + 'LIVE_ROOT = Path("x")\nROOT = Path(r"C:\\Users\\mofah\\Desktop\\AQR-EGX\\data")\n',
    PLANT + 'def test_a():\n    p = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/x")\n',
    PLANT + 'LIVE_ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/x")\n\ndef test_a():\n    assert LIVE_ROOT.exists()\n',
    PLANT + 'def test_a(live_build):\n    pass\n',
    PLANT + 'ROOT = Path.home() / "egx_collection_v1"\n',
    PLANT + 'ROOT = Path("x") / "ChatGPT"\n',
    PLANT + 'ROOT = "aqr_market_data_foundation_20261025"\n',
    PLANT + 'import m\n\ndef test_a():\n    assert m.LIVE_ROOT\n',
])
def test_the_scan_detects_a_planted_violation(source):
    assert violations(source), source


@pytest.mark.parametrize("source", [
    '"""Mentions C:/Users/mofah/Documents/ChatGPT/AQR/outputs in a docstring only."""\n',
    'from pathlib import Path\nLIVE_ROOT = Path("C:/Users/mofah/Documents/ChatGPT/AQR/outputs/x")\n',
    'import pytest\nLIVE_ROOT = "C:/Users/mofah/Desktop/AQR-EGX/data"\n\n@pytest.mark.live_data\ndef test_live_a():\n    assert LIVE_ROOT\n',
    'LIVE_ROOT = "C:/Users/mofah/Desktop/AQR-EGX/data"\n\n@pytest.fixture\ndef live_state():\n    return LIVE_ROOT\n',
    'import pytest\n\n@pytest.mark.live_data\ndef test_live_a(live_state):\n    pass\n',
    'import pytest\nLIVE_ROOT = "C:/Users/mofah/Documents/ChatGPT/AQR/outputs/x"\n\n'
    '@pytest.mark.frozen_candidate\ndef test_frozen_a():\n    assert LIVE_ROOT\n',
    'import pytest\nLIVE_ROOT = "C:/Users/mofah/Documents/ChatGPT/AQR/outputs/x"\n\n@pytest.fixture\n'
    'def live_frozen():\n    return LIVE_ROOT\n\n@pytest.mark.frozen_candidate\ndef test_frozen_a(live_frozen):\n    pass\n',
])
def test_the_scan_accepts_a_declared_live_context(source):
    assert violations(source) == [], source


def test_a_default_run_collects_no_live_data_test(request):
    """The deselection in ``conftest.py`` works: unless ``--live-data`` was given, no collected item carries the marker."""
    if request.config.getoption("--live-data"):
        return
    assert [i.nodeid for i in request.session.items if i.get_closest_marker("live_data")] == []


def test_a_default_run_collects_no_frozen_candidate_test(request):
    """Unless ``--frozen-candidate`` was given, no collected item carries the frozen-artifact marker."""
    if request.config.getoption("--frozen-candidate"):
        return
    assert [i.nodeid for i in request.session.items if i.get_closest_marker("frozen_candidate")] == []


def test_a_test_carrying_both_markers_is_deselected_and_reported_once():
    """The two markers can coincide; ``pytest_collection_modifyitems`` must report such an item once, not twice."""
    from tests import conftest as root

    class Item:
        def __init__(self, *marks):
            self.marks = set(marks)

        def get_closest_marker(self, name):
            return object() if name in self.marks else None

    class Hook:
        def __init__(self):
            self.reported = []

        def pytest_deselected(self, items):
            self.reported.extend(items)

    class Config:
        def __init__(self, enabled):
            self.enabled, self.hook = enabled, Hook()

        def getoption(self, name):
            return self.enabled

    both, live, frozen, plain = (Item("live_data", "frozen_candidate"), Item("live_data"),
                                 Item("frozen_candidate"), Item())
    items = [both, live, frozen, plain]
    config = Config(False)
    root.pytest_collection_modifyitems(config, items)
    assert config.hook.reported == [both, live, frozen]
    assert items == [plain]

    items = [both, live, frozen, plain]
    config = Config(True)
    root.pytest_collection_modifyitems(config, items)
    assert config.hook.reported == [] and items == [both, live, frozen, plain]
