"""Candidate workers cannot read secrets, write canonical records or use the network; unsafe modes stay disabled."""
from __future__ import annotations

import sqlite3

import pytest

from egxlab.agents.roles import ROLES
from egxlab.db.store import ReadOnlyStore, Store
from egxlab.features.spec import validate_expr
from egxlab.research import sandbox

pytestmark = pytest.mark.invariant


def test_arbitrary_code_execution_is_disabled():
    assert sandbox.ENABLED is False
    assert ROLES["Coding Engineer"]["kind"] == "disabled"
    with pytest.raises(sandbox.CandidateExecutionDisabled):
        sandbox.run_candidate_code("import os; os.environ['ANTHROPIC_API_KEY']")


@pytest.mark.parametrize("node", [
    {"op": "__import__", "args": [{"const": "os"}]},
    {"op": "open", "args": [{"const": "/etc/passwd"}]},
    {"field": "os.environ"},
    {"op": "eval", "args": [{"const": "1"}]},
    {"op": "getattr", "args": [{"field": "close"}, {"const": "__class__"}]},
])
def test_declarative_interface_rejects_escape_attempts(node):
    with pytest.raises(Exception):
        validate_expr(node)


def test_research_handle_cannot_write_canonical_store(tmp_path):
    p = tmp_path / "c.sqlite"
    Store.open(p).close()
    ro = Store.open_readonly(p)
    try:
        with pytest.raises(ReadOnlyStore):
            ro.quarantine("x", "y", {})
        for sql in ("INSERT INTO runs(run_id,kind,status,started_at) VALUES ('a','b','c','d')", "DROP TABLE docs",
                    "UPDATE security_versions SET ticker='X'"):
            with pytest.raises(sqlite3.OperationalError):
                ro.conn.execute(sql)
    finally:
        ro.close()
