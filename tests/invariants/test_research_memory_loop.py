"""Evidence-linked research memory and the bounded exploratory loop. DEMO data, FIXTURE rules and the deterministic
fixture provider only: these tests establish software behaviour, not investment value."""
from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from egxlab import contracts as C
from egxlab import pipeline
from egxlab.agents import roles as R
from egxlab.agents.research_fixtures import TREND_GATED, FixtureResearchProvider, _payload, critic_rules, researcher_rules
from egxlab.config import load_settings
from egxlab.contracts import content_hash
from egxlab.db.store import IdempotencyConflict, Store
from egxlab.features.spec import field, op
from egxlab.ingest.demo import build_demo
from egxlab.marketdata import sessions as market_sessions
from egxlab.ops import backup
from egxlab.research import campaign as CP
from egxlab.research import evidence as EV
from egxlab.research import findings
from egxlab.research import loop
from egxlab.research import memory as MEM
from egxlab.research import regimes as RG
from egxlab.research import registry as REG
from egxlab.research import runner as RN
from tests.invariants.test_promotion_lane import GOOD
from tests.invariants.test_research_trials_complete import CFG, hyp

pytestmark = pytest.mark.invariant

BASE = {"knowledge": "available", "allow_rule_origins": ["FIXTURE"], "n_folds": 3, "min_train": 40, "n_boot": 150}
SRC = "src:jegadeesh-titman-1993"
DEMO = C.Origin.DEMO


def _copy(src: Path, dst: Path) -> Path:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(src) + suffix)
        if p.exists():
            shutil.copy2(p, Path(str(dst) + suffix))
    return dst


def _campaign(s: Store, *, title: str = "test campaign", final_sessions: int = 30, budgets: CP.Budgets | None = None):
    return CP.create_campaign(s, title=title, objective="test", origin=DEMO, final_sessions=final_sessions, base_config=BASE,
                              budgets=budgets, seed_sources=loop.DEMO_SOURCES)


def _run(s: Store, camp, provider=None, n: int = 1, **kw):
    fx = provider if provider is not None else FixtureResearchProvider()
    return loop.run_campaign(s, camp.campaign_id, iterations=n, researcher=fx, critic=fx, code_revision="test", **kw), fx


def _first_proposal() -> dict:
    return researcher_rules({"items": [{"item_id": SRC, "kind": "source"}]})["proposals"][0]


def _script(*proposals: dict) -> FixtureResearchProvider:
    """Scripted researcher outputs; each also cites the packet's earlier experiments that have results, as required."""
    def make(p: dict):
        def answer(packet: dict) -> dict:
            ran = [i["item_id"] for i in packet.get("items", []) if i["outcome"] in loop.RAN_OUTCOMES]
            cites = list(p.get("cites") or [SRC])
            return {"proposals": [{**p, "cites": cites + [x for x in ran if x not in cites]}], "no_proposal_reason": ""}
        return answer
    return FixtureResearchProvider(script={"researcher": [make(p) for p in proposals]})


@pytest.fixture(scope="module")
def base_db(tmp_path_factory):
    p = tmp_path_factory.mktemp("loopbase") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=220)
    return p


@pytest.fixture
def fresh(base_db, tmp_path):
    s = Store.open(_copy(base_db, tmp_path / "w.sqlite"))
    yield s
    s.close()


@pytest.fixture(scope="module")
def ran(base_db, tmp_path_factory):
    """A campaign that ran two connected iterations with the fixture researcher and critic."""
    p = _copy(base_db, tmp_path_factory.mktemp("ran") / "ran.sqlite")
    with Store.open(p) as s:
        camp = _campaign(s)
        rep, fx = _run(s, camp, n=2)
    return {"path": p, "cid": camp.campaign_id, "calls": fx.calls, "report": rep}


@pytest.fixture
def ran_copy(ran, tmp_path):
    s = Store.open(_copy(ran["path"], tmp_path / "ran_copy.sqlite"))
    yield s, s.get(CP.ResearchCampaign, ran["cid"])
    s.close()


# ------------------------------------------------------------------------- 1. evidence informs the next proposal
def test_next_proposal_cites_and_uses_permitted_earlier_evidence(ran):
    with Store.open_readonly(ran["path"]) as s:
        cid = ran["cid"]
        p1, p2 = CP.proposals(s, cid)
        m1 = MEM.heads(s, cid)[0]
        assert [i.iteration for i in ran["report"].iterations] == [1, 2] and p1.status == p2.status == "ACCEPTED"
        assert p1.cited == [SRC]                                            # the first experiment cites its source
        assert p2.cited == [f"mem:{m1.memory_id}"] and p2.parent_item == f"mem:{m1.memory_id}"
        assert m1.memory_id in p2.memory_versions
        pk2 = next(p for p in EV.packets_for(s, cid) if p.iteration == 2)
        assert pk2.packet_id == p2.packet_id and pk2.focus_item == f"mem:{m1.memory_id}"
        item = next(i for i in pk2.items if i.item_id == f"mem:{m1.memory_id}")
        assert item.metrics == EV.allow_metrics(m1.observation.metrics) and item.failed_checks == m1.observation.statistical_failures
        assert s.get(C.Hypothesis, p2.hypothesis_id).parent_id == p1.hypothesis_id      # lineage in the trial registry
        assert MEM.heads(s, cid)[1].parent_entry == m1.entry_key
        # the researcher's second prompt was exactly the recorded packet, and carried that evidence
        prompt2 = [c["user"] for c in ran["calls"] if c["role"] == loop.RESEARCHER][1]
        call2 = next(m for m in CP.model_calls(s, cid) if m.iteration == 2 and m.role == loop.RESEARCHER)
        assert content_hash(prompt2) == call2.input_digest and m1.memory_id in prompt2
        assert str(s.path) not in prompt2 and "sqlite" not in prompt2      # no database or file access handed over
    # the same rules facing different evidence choose a different experiment: the proposal depends on the evidence
    packet = _payload(prompt2)
    chosen = researcher_rules(packet)["proposals"][0]["title"]
    focus = next(i for i in packet["items"] if i["item_id"] == packet["focus_item"])
    focus.update(failed_checks=["net_mean_2x_cost"], metrics={**focus["metrics"], "net_mean": 0.001})
    changed = researcher_rules(packet)["proposals"][0]["title"]
    assert changed != chosen and "rebalanced every 10 sessions" in changed


# ----------------------------------------------------------------------------- 2. no final-period information leaks
def test_final_holdout_information_never_reaches_researcher_critic_memory_or_summaries(fresh):
    s = fresh
    # earlier research that read a final holdout through the existing runner, then notes carrying what it saw
    legacy = hyp(hid="hyp_legacy", family="legacy_momentum")
    REG.register_hypothesis(s, legacy)
    REG.set_status(s, "hyp_legacy", C.HypothesisStatus.FROZEN, "test", "", DEMO)
    with Store.open_readonly(s.path) as ro:
        out = RN.run_hypothesis(ro, s, legacy, config={**CFG, "grid": [{"top_k": 4}], "holdout_sessions": 30,
                                                       "evaluate_holdout": True}, seed=0, code_revision="t")
    assert out.selection.used_holdout and out.metrics["holdout_sessions"] > 0
    ho_values = [v for k, v in out.selection.metrics.items() if k.startswith("holdout") and isinstance(v, float)
                 and not float(v).is_integer()]
    assert ho_values
    pkt = REG.build_packet(s, hypothesis=legacy, strategy_version="legacy/v1", strategy_spec={},
                           gate_spec=REG.GateSpec(gate_spec_id="g", origin=DEMO), metrics=out.metrics,
                           holdout_accesses=out.holdout_accesses, input_hashes={}, origin=DEMO)
    REG.add_judge_note(s, pkt, reviewer="judge", note="CANARY-JUDGE the final period looked strong",
                       recommendation="oppose_promotion")
    REG.set_status(s, "hyp_legacy", C.HypothesisStatus.REJECTED, "owner", "CANARY-STATUS final result noted", DEMO)
    good = REG.build_packet(s, hypothesis=legacy, strategy_version="legacy/v2", strategy_spec={},
                            gate_spec=REG.GateSpec(gate_spec_id="g", origin=DEMO), metrics=GOOD, holdout_accesses=[],
                            input_hashes={}, origin=DEMO)
    # an approval record from before evidence-binding/1 (approve() now refuses this unbound packet); written as such, it
    # still must never reach a researcher
    with s.tx():
        s.put(REG.ApprovalRecord(approval_id="apr_canary", packet_id=good.packet_id, packet_hash=good.digest(),
                                 strategy_version="legacy/v2", strategy_spec={}, approved_by="Owner",
                                 statement="CANARY-APPROVAL after seeing the final test",
                                 approved_at=datetime(2026, 10, 7, tzinfo=timezone.utc), origin=DEMO), id_field="approval_id")
    # a run with used_holdout=False whose research period simply reaches into the later sessions
    late = hyp(hid="hyp_late", family="late_momentum", formula={"expr": op("ts_return", field("close"), window=10)})
    REG.register_hypothesis(s, late)
    REG.set_status(s, "hyp_late", C.HypothesisStatus.FROZEN, "test", "", DEMO)
    with Store.open_readonly(s.path) as ro:
        late_out = RN.run_hypothesis(ro, s, late, config=CFG, seed=0, code_revision="t")
    assert not any(t.used_holdout for t in late_out.trials)
    late_values = [late_out.selection.metrics["net_mean"], late_out.selection.metrics["sharpe"]]

    camp = _campaign(s, final_sessions=30)                   # the very sessions the legacy run read
    assert camp.policy.final_kind == "FORWARD_ONLY"
    assert any(r.startswith("HOLDOUT_READ") for r in camp.policy.exposure_at_freeze)
    assert any(r.startswith("OBSERVED") and late_out.selection.trial_id in r for r in camp.policy.exposure_at_freeze)
    rep, fx = _run(s, camp, n=2)
    assert [i.proposal_status for i in rep.iterations] == ["ACCEPTED", "ACCEPTED"]
    cid = camp.campaign_id
    packets = EV.packets_for(s, cid)
    assert packets[0].excluded.get("read_final_holdout", 0) >= 1 and packets[0].excluded.get("observes_final_period", 0) >= 1
    for p in packets:
        assert all(i.period is None or i.period[1] <= camp.policy.research_end for i in p.items)
    # everything a researcher or critic received, and everything later retrieval can draw on
    blob = "\n".join([c["user"] for c in fx.calls] + [EV.render_packet(p) for p in packets]
                     + [m.model_dump_json() for m in s.query(MEM.ResearchMemoryEntry)]
                     + [c.model_dump_json() for c in CP.critiques(s, cid)]
                     + [r.model_dump_json() for r in CP.results(s, cid)]
                     + [p.model_dump_json() for p in CP.proposals(s, cid)])
    for canary in ("CANARY-JUDGE", "CANARY-STATUS", "CANARY-APPROVAL", "holdout_net_mean", "holdout_sharpe",
                   "gate_holdout_accesses", "legacy/v1", pkt.packet_id, good.packet_id, out.selection.trial_id,
                   late_out.selection.trial_id):
        assert canary not in blob, canary
    # the owner's summary names why the final period is exposed (ids and dates), never what it showed
    owner = json.dumps(findings.campaign_summary(s, camp), default=str)
    for canary in ("CANARY-JUDGE", "CANARY-STATUS", "CANARY-APPROVAL", "holdout_net_mean", "holdout_sharpe"):
        assert canary not in owner, canary
    for v in ho_values + late_values:
        assert repr(v) not in blob and repr(v) not in owner, v
    assert CP.final_test_status(s, camp)["status"] == "FORWARD_ONLY"
    assert not [m for m in s.query(MEM.ResearchMemoryEntry) if m.knowledge_end > camp.policy.research_end]


# ---------------------------------------------------------------------- 3. unknown or contaminated provenance
def _manual_trial(tid: str, split: dict, metrics: dict, *, config: dict | None = None, used: bool = False) -> C.TrialRecord:
    from datetime import datetime, timezone

    return C.TrialRecord(trial_id=tid, hypothesis_id=f"hyp_{tid}", family=f"manual_{tid}", trial_number=1,
                         config=config or {"stage": "variant"}, config_hash="x", code_revision="t", data_hash="d",
                         universe_version="u", rule_versions=[], seed=0, split_spec=split, used_holdout=used,
                         status=C.TrialStatus.SUCCEEDED, metrics=metrics,
                         started_at=datetime(2026, 1, 1, tzinfo=timezone.utc), origin=DEMO)


def test_unknown_or_contaminated_provenance_is_excluded_and_reported(fresh):
    s = fresh
    camp = _campaign(s, final_sessions=30)
    cal = market_sessions(s, origins=[DEMO])
    end = camp.policy.research_end
    assert camp.policy.final_kind == "WITHHELD_HISTORY" and CP.final_test_status(s, camp)["status"] == "UNTOUCHED"
    REG.record_trial(s, _manual_trial("t_unknown", {}, {"net_mean": 0.0123456789}))
    st = CP.final_test_status(s, camp)
    assert st["status"] == "CANNOT_ESTABLISH" and any("t_unknown" in r for r in st["reasons"])
    pk = EV.build_packet(s, camp, 1)
    assert pk.excluded == {"unknown_provenance": 1} and "0.0123456789" not in EV.render_packet(pk)
    # used_holdout=False is not enough: this result covers sessions after the research end
    REG.record_trial(s, _manual_trial("t_late", {"research": [cal[0].isoformat(), cal[-1].isoformat(), len(cal)]},
                                      {"net_mean": 0.0987654321}))
    # a record written before the error-path fix: configured to read the holdout, flag never set
    REG.record_trial(s, _manual_trial("t_legacy", {"research": [cal[0].isoformat(), end.isoformat(), 0]},
                                      {"net_mean": 0.0555555555},
                                      config={"stage": "walk_forward_selection", "evaluate_holdout": True,
                                              "holdout_sessions": 30}))
    REG.record_trial(s, _manual_trial("t_clean", {"research": [cal[0].isoformat(), end.isoformat(), 0]},
                                      {"net_mean": 0.0011223344}))
    st = CP.final_test_status(s, camp)
    assert st["status"] == "PREVIOUSLY_EXPOSED"
    assert any(r.startswith("OBSERVED") and "t_late" in r for r in st["reasons"])
    assert any(r.startswith("HOLDOUT_READ") and "t_legacy" in r for r in st["reasons"])
    pk = EV.build_packet(s, camp, 1)
    assert pk.excluded == {"observes_final_period": 1, "read_final_holdout": 1, "unknown_provenance": 1}
    text = EV.render_packet(pk)
    assert all(v not in text for v in ("0.0987654321", "0.0555555555", "t_late", "t_legacy", "t_unknown"))
    assert [i.trial_ids for i in pk.items if i.kind == "trial_run"] == [["t_clean"]]
    # a later campaign cannot call history untouched once any researcher saw it
    camp2 = _campaign(s, title="later", final_sessions=60)
    assert camp2.policy.final_kind == "FORWARD_ONLY" and camp2.policy.exposure_at_freeze


# ----------------------------------------------------------------- 4. measured findings cannot be rewritten
def test_measured_findings_cannot_be_silently_rewritten(ran_copy, tmp_path):
    s, camp = ran_copy
    m = MEM.heads(s, camp.campaign_id)[0]
    forged_obs = m.observation.model_copy(update={"metrics": {**m.observation.metrics, "net_mean": 0.05}})
    with pytest.raises(IdempotencyConflict):
        s.put(m.model_copy(update={"observation": forged_obs}), id_field="memory_id")
    for sql in ("UPDATE docs SET payload='{}' WHERE kind='ResearchMemoryEntry'", "DELETE FROM docs WHERE kind='ResearchMemoryEntry'"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            s.conn.execute(sql)
    v2 = MEM.correct(s, m.memory_id, reason="clearer wording", by="owner", concerns=["Reworded concern."])
    assert (v2.version, v2.supersedes, v2.correction_reason) == (2, m.memory_id, "clearer wording")
    assert v2.observation == m.observation and v2.interpretation.reviewer_concerns == ["Reworded concern."]
    assert MEM.head(s, m.entry_key).memory_id == v2.memory_id and MEM.get(s, m.memory_id) == m      # v1 kept
    with pytest.raises(ValueError, match="latest version"):
        MEM.correct(s, m.memory_id, reason="again", by="owner")
    assert MEM.verify(s) == []
    cp_log = tmp_path / "checkpoints.jsonl"
    backup.checkpoint(s.path, cp_log)
    # code with writer access that appends a new version around the API cannot change what was measured unnoticed
    last = MEM.chain(s)[-1]
    fake = v2.model_copy(update={"memory_id": "mem_forged", "version": 3, "supersedes": v2.memory_id, "seq": last.seq + 1,
                                 "prev_hash": last.digest(), "observation": forged_obs})
    with s.tx():
        s.put(fake, id_field="memory_id")
    assert any("observation differs" in p for p in MEM.verify(s))
    s.close()
    # someone with file access drops the triggers and edits entries directly
    for target, fix_hash in (("first", False), ("first", True), ("last", True)):
        db = _copy(Path(str(tmp_path / "ran_copy.sqlite")), tmp_path / f"edit_{target}_{fix_hash}.sqlite")
        conn = sqlite3.connect(db)
        conn.execute("DROP TRIGGER IF EXISTS docs_no_update")
        conn.execute("DROP TRIGGER IF EXISTS docs_no_delete")
        seq = 1 if target == "first" else conn.execute(
            "SELECT MAX(CAST(json_extract(payload,'$.seq') AS INTEGER)) FROM docs WHERE kind='ResearchMemoryEntry' "
            "AND id <> 'mem_forged'").fetchone()[0]
        rid = conn.execute("SELECT id FROM docs WHERE kind='ResearchMemoryEntry' AND id <> 'mem_forged' "
                           "AND CAST(json_extract(payload,'$.seq') AS INTEGER)=?", (seq,)).fetchone()[0]
        conn.execute("UPDATE docs SET payload=json_set(payload,'$.interpretation.author','edited by hand') WHERE id=?", (rid,))
        if fix_hash:
            payload = conn.execute("SELECT payload FROM docs WHERE id=?", (rid,)).fetchone()[0]
            conn.execute("UPDATE docs SET payload_hash=? WHERE id=?", (content_hash(json.loads(payload)), rid))
        conn.execute("DELETE FROM docs WHERE id='mem_forged'")
        conn.commit()
        conn.close()
        with Store.open(db) as s2:
            problems = MEM.verify(s2)
        if not fix_hash:
            assert any("payload differs from its stored hash" in p for p in problems)
        elif target == "first":
            assert any("prev_hash does not match" in p for p in problems)
        else:
            # a fully re-hashed edit of the newest entry is invisible to the chain alone ...
            assert problems == []
            # ... and is caught only against a checkpoint kept elsewhere
            assert any("research memory differs from checkpoint" in p for p in backup.check_against_checkpoints(db, cp_log))


# ------------------------------------------------- 5. duplicates, lineage and budgets survive restarts
def test_restarts_resume_without_repeating_work_and_keep_interrupted_attempts(fresh, monkeypatch):
    s = fresh
    path = s.path
    camp = _campaign(s, budgets=CP.Budgets(max_proposals=6, max_trials=30))
    cid = camp.campaign_id
    orig_result = loop._result

    def crash_after_run(*a, **k):
        raise KeyboardInterrupt("simulated crash after the run finished")
    monkeypatch.setattr(loop, "_result", crash_after_run)
    fx = FixtureResearchProvider()
    with pytest.raises(KeyboardInterrupt):
        _run(s, camp, fx)
    monkeypatch.setattr(loop, "_result", orig_result)
    trials_done = CP.usage(s, camp)["trials"]
    assert trials_done == 3 and [c["role"] for c in fx.calls] == [loop.RESEARCHER]
    s.close()
    s = Store.open(path)                                                   # a new process after the crash
    rep, fx2 = _run(s, camp)
    it1 = rep.iterations[0]
    assert (it1.iteration, it1.resumed, it1.trials_written) == (1, True, 0)
    assert [c["role"] for c in fx2.calls] == [loop.CRITIC]                # no second proposal call, no rerun
    assert CP.usage(s, camp)["trials"] == trials_done
    kinds = [e.kind for e in CP.events(s, cid)]
    assert kinds.count("ITERATION_INTERRUPTED") == 1 and "INTERRUPTED" in json.dumps([e.detail for e in CP.events(s, cid)])
    # an interruption inside the run: its variant trials stay on record and are counted; the retry is attempt 2
    orig_wf = RN.purged_walk_forward

    def crash_in_selection(*a, **k):
        raise KeyboardInterrupt("simulated crash during selection")
    monkeypatch.setattr(RN, "purged_walk_forward", crash_in_selection)
    with pytest.raises(KeyboardInterrupt):
        _run(s, camp)
    monkeypatch.setattr(RN, "purged_walk_forward", orig_wf)
    mid = CP.usage(s, camp)["trials"]
    assert mid == trials_done + 2
    s.close()
    s = Store.open(path)
    rep, _ = _run(s, camp)
    res2 = CP.results(s, cid)[1]
    assert rep.iterations[0].resumed and res2.run_attempt == 2 and len(res2.identifiers["interrupted_trial_ids"]) == 2
    assert CP.usage(s, camp)["trials"] == mid + 3
    assert any("interrupted earlier attempt" in x for x in res2.limitations)
    statuses = [t.status for t in CP.campaign_trials(s, cid)]
    assert len(statuses) == mid + 3                                       # nothing erased
    # lineage across restarts: iteration 2 still builds on iteration 1
    assert MEM.heads(s, cid)[1].parent_entry == MEM.heads(s, cid)[0].entry_key
    assert MEM.verify(s) == []
    s.close()


def test_exact_duplicate_is_refused_even_under_a_new_name(ran_copy):
    s, camp = ran_copy
    m1 = MEM.heads(s, camp.campaign_id)[0]
    raw = dict(CP.proposals(s, camp.campaign_id)[0].raw)
    raw.update(title="A completely new idea (renamed)", kind="new", cites=[f"mem:{m1.memory_id}"],
               parent_item=f"mem:{m1.memory_id}", differs_from="claims to be new")
    before = CP.usage(s, camp)
    rep, _ = _run(s, camp, _script(raw))
    p = CP.proposals(s, camp.campaign_id)[-1]
    sel = next(t for t in s.query(C.TrialRecord) if t.trial_id in m1.trial_ids and t.config.get("stage") == "walk_forward_selection")
    assert p.status == "DUPLICATE" and p.duplicate_of == [f"run:{sel.trial_id}"] and p.hypothesis_id is None
    assert rep.stop_reason == "DUPLICATE_PROPOSAL" and CP.usage(s, camp)["trials"] == before["trials"]
    assert MEM.heads(s, camp.campaign_id)[-1].outcome == "DUPLICATE"
    assert p.family == m1.family and p.strategy_key == m1.strategy_key    # identity by configuration, not by name


def test_changed_data_gives_a_replication_not_a_new_strategy(ran_copy):
    s, camp = ran_copy
    cols = ("security_id, session, open, high, low, close, volume, value_traded, trades, currency, adjusted, origin, "
            "observation_id, available_at, recorded_at, verification, version")
    first_session = market_sessions(s, origins=[DEMO])[100].isoformat()
    s.conn.execute(f"INSERT INTO price_bars({cols}) SELECT security_id, session, open, high, low, "
                   f"CAST(close AS REAL) * 1.01, volume, value_traded, trades, currency, adjusted, origin, observation_id, "
                   f"available_at, recorded_at, verification, version + 1 FROM price_bars WHERE session = ?", (first_session,))
    camp_b = _campaign(s, title="after a data revision")
    first = CP.proposals(s, camp.campaign_id)[0]
    raw = dict(first.raw)
    rep, _ = _run(s, camp_b, _script(raw))
    p = CP.proposals(s, camp_b.campaign_id)[0]
    assert p.status == "ACCEPTED" and p.kind == "replication" and p.replication_of
    assert p.data_hash != first.data_hash and p.strategy_key == first.strategy_key
    assert any("replication" in r for r in p.reasons) and any("software classifies this as 'replication'" in r for r in p.reasons)


def test_budgets_are_counted_from_records_and_survive_reopening(fresh):
    s = fresh
    path = s.path
    camp = _campaign(s, budgets=CP.Budgets(max_proposals=1))
    rep, _ = _run(s, camp, n=3)
    assert len(rep.iterations) == 1 and rep.stop_reason.startswith("BUDGET_PROPOSALS")
    s.close()
    s = Store.open(path)
    rep, fx = _run(s, camp, n=3)
    assert rep.iterations == [] and rep.stop_reason.startswith("BUDGET_PROPOSALS") and fx.calls == []
    camp2 = _campaign(s, title="trial budget", budgets=CP.Budgets(max_trials=4))
    rep, _ = _run(s, camp2, _script({**_first_proposal(), "grid": [{"top_k": 4}, {"top_k": 5}]},
                                    {**_first_proposal(), "grid": [{"top_k": 1}, {"top_k": 6}]}), n=3)
    assert [i.proposal_status for i in rep.iterations] == ["ACCEPTED", "NOT_RUN_BUDGET"] and rep.stop_reason == "BUDGET_TRIALS"
    assert CP.usage(s, camp2)["trials"] == 3 and "needs 3 trial attempts; 1 remain" in CP.proposals(s, camp2.campaign_id)[1].reasons[-1]
    s.close()


class _PaidLike:
    """Stands in for a real provider: reports actual token counts and a cost (no network)."""

    name = "paid-fake"
    model = "fake-model-1"

    def complete(self, *, role, system, user, schema, max_output_tokens, budget):
        att = budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                             max_output_tokens=10, est_input_tokens=10)
        payload = _payload(user)
        data = researcher_rules(payload) if role.startswith("Strategy") else critic_rules(payload)
        if not role.startswith("Strategy"):
            data = {**data, "concerns": [c for c in data["concerns"]]}
        return budget.settle(att, outcome="RESPONSE_OK", input_tokens=1234, output_tokens=56, data=data,
                             cost_usd=Decimal("0.0123"))


def test_model_usage_is_recorded_as_known_or_unknown_and_the_call_budget_stops_the_loop(fresh):
    s = fresh
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=1))
    rep, _ = _run(s, camp, _PaidLike(), n=3)
    calls = CP.model_calls(s, camp.campaign_id)
    assert [(c.role, c.usage_known, c.input_tokens, c.cost_usd) for c in calls] == [(loop.RESEARCHER, True, 1234, "0.0123")]
    crit = CP.critiques(s, camp.campaign_id)[0]
    assert crit.status == "CHECKLIST" and any(f.startswith("BUDGET_MODEL_CALLS") for f in crit.flags)
    assert rep.stop_reason.startswith("BUDGET_MODEL_CALLS") and len(rep.iterations) == 1
    row = s.conn.execute("SELECT input_tokens, cost_usd FROM usage WHERE provider='paid-fake'").fetchone()
    assert tuple(row) == (1234, "0.0123")
    camp2 = _campaign(s, title="fixture usage")
    _run(s, camp2)
    assert all(not c.usage_known and c.input_tokens is None and c.cost_usd is None
               for c in CP.model_calls(s, camp2.campaign_id))                # unknown stays unknown, never estimated


# --------------------------------------------------------------- 6. critics cannot override gates or approve
def test_critic_cannot_override_failed_checks_invent_numbers_or_approve(fresh):
    s = fresh
    camp = _campaign(s)
    critic = FixtureResearchProvider(script={"critic": [lambda view: {
        "concerns": [{"text": "A Sharpe of 3.7 proves the edge.", "cites": [view["result_id"]]},
                     {"text": "Looks solid.", "cites": ["mem:not-in-the-view"]},
                     {"text": "Results depend on few securities.", "cites": [view["result_id"]]}],
        "alternative_explanations": ["Returns will reach 25% next year."], "further_tests": ["Check liquidity limits."],
        "assessment": "evidence_supports_mechanism", "approve": True, "gates": {"all_passed": True}}]})
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=FixtureResearchProvider(), critic=critic,
                            code_revision="test")
    res = CP.results(s, camp.campaign_id)[0]
    crit = CP.critiques(s, camp.campaign_id)[0]
    assert res.outcome == "FAILED_CHECKS" and res.failed_checks
    assert crit.assessment == "inconclusive" and "CRITIC_CANNOT_OVERRIDE_GATES" in crit.flags
    assert crit.concerns[0].startswith("Software checks failed") and "Results depend on few securities." in crit.concerns
    assert {r.get("reject_reason", "")[:13] for r in crit.rejected} == {"numbers not i", "uncited or ci"}
    assert len(crit.rejected) == 3 and crit.further_tests == ["Check liquidity limits."]
    assert REG.hypothesis_status(s, res.hypothesis_id) == C.HypothesisStatus.REJECTED
    assert not s.query(REG.ApprovalRecord) and not s.query(REG.PromotionPacket)
    mem = MEM.heads(s, camp.campaign_id)[0]
    assert "proves the edge" not in mem.model_dump_json() and "next year" not in mem.model_dump_json()
    assert rep.iterations[0].outcome == "FAILED_CHECKS"
    assert "approve" not in json.dumps(R.CRITIC_SCHEMA) and "approve" not in json.dumps(R.EXPLORATORY_SCHEMA)


# --------------------------------------------------------- 7. fixture research never enters the real lane
def test_demo_research_never_reaches_the_real_recommendation_lane(tmp_path):
    st = load_settings(home=tmp_path / "real", mode="real")
    s = Store.open(st.db_path)
    try:
        build_demo(s, sessions=200)
        camp = _campaign(s)
        _run(s, camp)
        assert REG.hypothesis_status(s, CP.proposals(s, camp.campaign_id)[0].hypothesis_id) in (
            C.HypothesisStatus.REJECTED, C.HypothesisStatus.RESEARCH_CANDIDATE)
        blocked = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=FixtureResearchProvider(),
                                    allowed_origins=pipeline.origins_for("real"))
        assert blocked.iterations == [] and blocked.stop_reason.startswith("PREREQUISITE") and "DEMO" in blocked.stop_reason
        with pytest.raises(ValueError, match="no REAL price bars"):
            CP.create_campaign(s, title="real", objective="o", origin=C.Origin.REAL, final_sessions=10)
        r = pipeline.run_daily(s, st)
        assert r.report.body["strategy"] is None
        assert REG.active_approval(s, origins=pipeline.origins_for("real")) is None
        assert not s.query(REG.ApprovalRecord) and not s.query(REG.PromotionPacket)
    finally:
        s.close()


def test_research_rollback_changes_only_the_research_base(ran_copy):
    s, camp = ran_copy
    pipeline.register_demo_strategy(s)
    approval = REG.active_approval(s)
    n_approvals = len(s.query(REG.ApprovalRecord))
    m1 = MEM.heads(s, camp.campaign_id)[0]
    CP.select_base(s, camp, m1.memory_id, by="owner", reason="return to the baseline")
    assert EV.build_packet(s, camp, 3).focus_item == f"mem:{m1.memory_id}"
    _run(s, camp)
    assert CP.proposals(s, camp.campaign_id)[2].parent_item == f"mem:{m1.memory_id}"
    assert REG.active_approval(s) == approval and len(s.query(REG.ApprovalRecord)) == n_approvals
    with pytest.raises(ValueError):
        CP.select_base(s, camp, "mem_unknown", by="owner", reason="r")


# ------------------------------------------------- 8. unsupported ideas and unavailable data are blocked honestly
def test_unsupported_ideas_are_blocked_and_recorded_without_substitution(fresh):
    s = fresh
    camp = _campaign(s)
    trend = {**_first_proposal(), "title": "Momentum switched off in falling markets", "expr": TREND_GATED}
    stop = {**_first_proposal(), "title": "Momentum with a stop-loss", "params": {"rebalance": 5, "stop_loss": 0.1}}
    rep, fx = _run(s, camp, _script(trend, stop), n=2)
    p1, p2 = CP.proposals(s, camp.campaign_id)
    assert p1.status == p2.status == "BLOCKED_UNSUPPORTED" and rep.stop_reason == "ITERATIONS_DONE"
    assert "cannot express this signal" in p1.reasons[0] and "unknown operator 'where'" in p1.reasons[0]
    assert "stop_loss" in p2.reasons[0]
    assert CP.usage(s, camp)["trials"] == 0 and not CP.results(s, camp.campaign_id)
    assert [m.outcome for m in MEM.heads(s, camp.campaign_id)] == ["BLOCKED_UNSUPPORTED", "BLOCKED_UNSUPPORTED"]
    pk2 = EV.packets_for(s, camp.campaign_id)[1]                         # the second proposal saw the first block
    assert any(i.outcome == "BLOCKED_UNSUPPORTED" for i in pk2.items)


def test_a_blocked_idea_keeps_its_lineage(ran_copy):
    s, camp = ran_copy
    m2 = MEM.heads(s, camp.campaign_id)[1]
    _run(s, camp, _script({**_first_proposal(), "title": "Momentum switched off in falling markets", "expr": TREND_GATED,
                           "cites": [f"mem:{m2.memory_id}"], "parent_item": f"mem:{m2.memory_id}"}))
    p = CP.proposals(s, camp.campaign_id)[-1]
    m3 = MEM.heads(s, camp.campaign_id)[-1]
    assert p.status == "BLOCKED_UNSUPPORTED" and p.parent_item == f"mem:{m2.memory_id}"
    assert m3.parent_entry == m2.entry_key and m3.proposal.title == "Momentum switched off in falling markets"
    assert findings.campaign_summary(s, camp)["experiments"][-1]["builds_on"] == 2


def test_close_only_data_blocks_an_open_price_strategy_instead_of_switching_it(fresh):
    s = fresh
    cols = ("security_id, session, open, high, low, close, volume, value_traded, trades, currency, adjusted, origin, "
            "observation_id, available_at, recorded_at, verification, version")
    s.conn.execute(f"INSERT INTO price_bars({cols}) SELECT security_id, session, NULL, NULL, NULL, close, volume, "
                   f"value_traded, trades, currency, adjusted, origin, observation_id, available_at, recorded_at, "
                   f"verification, version + 1 FROM price_bars")              # a close-only history, like real EGX data
    camp = _campaign(s)
    open_based = _first_proposal()                                         # default fills at the next session's open
    close_based = {**_first_proposal(), "title": "Momentum filled at the close", "params": {"rebalance": 5, "price_basis": "close"},
                   "required_data": ["close", "volume"]}
    _run(s, camp, _script(open_based, close_based), n=2)
    p1, p2 = CP.proposals(s, camp.campaign_id)
    assert p1.status == "BLOCKED_DATA_UNAVAILABLE" and "'open' is present on 0% of research bars" in p1.reasons[0]
    assert p1.hypothesis_id is None
    assert p2.status == "ACCEPTED" and all(v["price_basis"] == "close" for v in p2.run_config["grid"])
    assert CP.results(s, camp.campaign_id)[0].iteration == 2


# ------------------------------------------------------------------- 9. accounting, exposure and regimes
def test_renaming_a_family_does_not_restore_search_credit_or_final_period_independence(fresh):
    s = fresh
    legacy = hyp(hid="hyp_renamed", family="momentum_renamed")             # same expression structure, another name
    REG.register_hypothesis(s, legacy)
    REG.set_status(s, "hyp_renamed", C.HypothesisStatus.FROZEN, "test", "", DEMO)
    with Store.open_readonly(s.path) as ro:
        RN.run_hypothesis(ro, s, legacy, config=CFG, seed=0, code_revision="t")
    camp = _campaign(s)
    assert camp.policy.final_kind == "FORWARD_ONLY"                        # that run already covered the later sessions
    _run(s, camp)
    p = CP.proposals(s, camp.campaign_id)[0]
    assert p.family.startswith("sfam_") and p.family != "momentum_renamed"
    assert p.kind == "replication" and p.replication_of                  # same configuration, different research period
    assert p.run_config["search_accounting"]["extra_trials"] == 3
    sel = next(t for t in CP.campaign_trials(s, camp.campaign_id) if t.config.get("stage") == "walk_forward_selection")
    assert sel.metrics["n_trials_search"] == sel.metrics["n_trials_family"] + 3


def test_exposure_follows_sessions_across_campaigns(ran_copy):
    s, camp = ran_copy
    later = _campaign(s, title="different name, earlier boundary", final_sessions=60)
    assert later.policy.final_kind == "FORWARD_ONLY"
    reasons = later.policy.exposure_at_freeze
    assert any(r.startswith("EXPOSED") and camp.campaign_id in r for r in reasons)
    assert any(r.startswith("OBSERVED") for r in reasons)
    assert CP.final_test_status(s, later)["status"] == "FORWARD_ONLY"
    # memory written by a campaign that saw later sessions is never retrieved for one with an earlier boundary
    pk = EV.build_packet(s, later, 1)
    assert not [i for i in pk.items if i.kind == "memory"] and pk.excluded.get("observes_final_period") == 2


def test_memory_text_from_a_campaign_that_saw_later_sessions_is_never_retrieved(fresh):
    s = fresh
    wide = _campaign(s, title="saw more", final_sessions=30)
    _run(s, wide, _script({**_first_proposal(), "title": "Gated momentum", "expr": TREND_GATED}))
    blocked = MEM.heads(s, wide.campaign_id)[0]
    assert blocked.outcome == "BLOCKED_UNSUPPORTED" and blocked.trial_ids == []       # no trial to exclude it by
    narrow = _campaign(s, title="earlier boundary", final_sessions=60)
    pk = EV.build_packet(s, narrow, 1)
    assert f"mem:{blocked.memory_id}" not in {i.item_id for i in pk.items}
    assert pk.excluded.get("observes_final_period") == 1


def test_a_recorded_model_output_is_reused_after_a_crash_before_the_proposal_was_saved(fresh, monkeypatch):
    s = fresh
    path = s.path
    camp = _campaign(s)
    orig = loop.validate_proposal

    def crash(*a, **k):
        raise KeyboardInterrupt("simulated crash between the model call and the proposal record")
    monkeypatch.setattr(loop, "validate_proposal", crash)
    fx = FixtureResearchProvider()
    with pytest.raises(KeyboardInterrupt):
        _run(s, camp, fx)
    monkeypatch.setattr(loop, "validate_proposal", orig)
    assert [c["role"] for c in fx.calls] == [loop.RESEARCHER] and not CP.proposals(s, camp.campaign_id)
    s.close()
    s = Store.open(path)
    rep, fx2 = _run(s, camp)
    assert rep.iterations[0].resumed and rep.iterations[0].proposal_status == "ACCEPTED"
    assert loop.RESEARCHER not in [c["role"] for c in fx2.calls]          # the recorded output was used
    calls = [m for m in CP.model_calls(s, camp.campaign_id) if m.role == loop.RESEARCHER]
    assert len(calls) == 1 and CP.proposals(s, camp.campaign_id)[0].model_call_ids == [calls[0].call_id]
    assert CP.usage(s, camp)["model_calls"] == 2                         # one researcher call, one critic call
    s.close()


def test_regime_labels_use_only_information_known_at_the_decision(fresh):
    s = fresh
    cal = market_sessions(s, origins=[DEMO])
    t, later = cal[150], cal[180]
    before = RG.label_at(s, t, origin=DEMO, knowledge="available")
    assert before in ("UP", "DOWN") and RG.label_at(s, cal[10], origin=DEMO, knowledge="available") == "INSUFFICIENT"
    cols = ("security_id, session, open, high, low, close, volume, value_traded, trades, currency, adjusted, origin, "
            "observation_id, available_at, recorded_at, verification, version")
    s.conn.execute(f"INSERT INTO price_bars({cols}) SELECT security_id, session, open, high, low, CAST(close AS REAL) * 0.5, "
                   f"volume, value_traded, trades, currency, adjusted, origin, observation_id, available_at, recorded_at, "
                   f"verification, version + 1 FROM price_bars WHERE session > ? AND session <= ?",
                   (t.isoformat(), later.isoformat()))
    assert RG.label_at(s, t, origin=DEMO, knowledge="available") == before          # later data cannot change it
    assert RG.label_at(s, later, origin=DEMO, knowledge="available") == "DOWN"      # the change itself is real
    # a revision of the decision session itself that became available only after the decision cutoff is ignored
    factor = 0.5 if before == "UP" else 2.0                                         # would flip the label if used
    s.conn.execute(f"INSERT INTO price_bars({cols}) SELECT security_id, session, open, high, low, CAST(close AS REAL) * ?, "
                   f"volume, value_traded, trades, currency, adjusted, origin, observation_id, '2099-01-01T00:00:00+00:00', "
                   f"'2099-01-01T00:00:00+00:00', verification, version + 10 FROM price_bars WHERE session = ? AND version = 1",
                   (factor, t.isoformat()))
    assert RG.label_at(s, t, origin=DEMO, knowledge="available") == before
    assert RG.DEFINITION["id"] == "mkt-trend-60/1"


def test_findings_summary_separates_measurements_from_hypotheses(ran):
    with Store.open_readonly(ran["path"]) as s:
        camp = s.get(CP.ResearchCampaign, ran["cid"])
        summ = findings.campaign_summary(s, camp)
    assert summ["demo"] is True and summ["final"]["status"] == "UNTOUCHED"
    assert summ["budgets"]["proposals"] == (2, camp.budgets.max_proposals)
    e1, e2 = summ["experiments"]
    assert e1["measured"] and all(isinstance(x, str) for x in e1["measured"])
    assert e1["hypotheses"]["concerns"] and "untested" in " ".join(e1["hypotheses"]["untested_explanations"] or ["untested"])
    assert e2["builds_on"] == 1 and e2["informed_by"][0]["iteration"] == 1
    assert e2["records"]["trial_ids"] and e2["records"]["digest"]
    assert summ["memory_problems"] == [] and summ["last_stop"].startswith("Finished")


def _competition(store: Store):
    sources = [{**loop.DEMO_SOURCES[0], "available_on": "1993-12-31"}]
    return CP.create_campaign(
        store, title="Competition fixture", objective="Highest net return",
        origin=DEMO, final_sessions=30, base_config=BASE, seed_sources=sources, competition=True,
    )


def test_competition_refuses_sources_that_were_unavailable_at_first_session(fresh):
    source = loop.DEMO_SOURCES[0]
    first = market_sessions(fresh, origins=[DEMO])[0]
    for available in (None, first.isoformat(), "2099-01-01"):
        dated = source if available is None else {**source, "available_on": available}
        with pytest.raises(ValueError, match="available_on|must predate"):
            CP.create_campaign(fresh, title="Late source", objective="Net return", origin=DEMO,
                               final_sessions=30, seed_sources=[dated], competition=True)
    assert CP.campaigns(fresh) == []


def test_competition_cli_creates_dated_campaign(fresh, tmp_path, monkeypatch, capsys):
    from egxlab import cli

    args = ["explore", "create", "--title", "Competition fixture", "--final-sessions", "30",
            "--competition", "--dated-source", "paper|1993-12-31|Paper title|Strategy summary"]
    monkeypatch.setattr(cli, "_settings", lambda a: type("Settings", (), {"mode": "demo"})())
    path = _copy(fresh.path, tmp_path / "cli.sqlite")
    monkeypatch.setattr(cli, "_store", lambda st: Store.open(path))
    cli.main(args)
    result = json.loads(capsys.readouterr().out)
    with Store.open_readonly(path) as reader:
        campaign = reader.get(CP.ResearchCampaign, result["campaign_id"])
    assert result["mode"] == "competition"
    assert campaign.seed_sources[0]["available_on"] == "1993-12-31"


def test_competition_rounds_resume_and_rank_variants_by_development_net_return(ran_copy):
    store, prior_campaign = ran_copy
    campaign = _competition(store)
    baseline = _first_proposal()
    distinct = {**baseline, "expr": op("ts_return", field("close"), window=40)}
    provider = _script(baseline, baseline, distinct)

    first, _ = _run(store, campaign, provider=provider)
    rest, _ = _run(store, campaign, provider=provider, n=2)
    assert [it.proposal_status for it in first.iterations + rest.iterations] == ["ACCEPTED", "DUPLICATE", "ACCEPTED"]
    packets = EV.packets_for(store, campaign.campaign_id)
    assert all(item.kind == "source" or item.campaign_id == campaign.campaign_id
               for packet in packets for item in packet.items)
    assert all(prior_campaign.campaign_id not in call["user"] for call in provider.calls)
    assert all(item.period is None or item.period[1] <= campaign.policy.research_end
               for packet in packets for item in packet.items)
    assert "Source dated 1993-12-31" in provider.calls[0]["user"]
    result, revised = CP.results(store, campaign.campaign_id)
    assert result.metrics["development_net_return_pct"] is not None
    assert result.metrics["n_trials_family"] == 3
    assert revised.metrics["development_net_return_pct"] is not None
    assert findings.campaign_summary(store, campaign)["experiments"][0]["metrics"]["development_net_return_pct"] == (
        result.metrics["development_net_return_pct"]
    )
    many_sources = [{**campaign.seed_sources[0], "source_id": f"paper-{i}"} for i in range(20)]
    review_campaign = campaign.model_copy(update={"seed_sources": many_sources})
    crowded = EV.build_packet(store, review_campaign, 3)
    assert len(crowded.items) <= EV.MAX_ITEMS
    assert crowded.focus_item in {item.item_id for item in crowded.items if item.kind == "memory"}
    assert "src:paper-0" in {item.item_id for item in EV.build_packet(store, review_campaign, 1).items}
    assert "src:paper-0" not in {item.item_id for item in crowded.items}
    trial = store.get(C.TrialRecord, result.selection_trial_id)
    assert trial.config["selection_objective"] == "net_return"
    assert trial.config["selection_rule"].startswith("max training compounded net return")
    assert all("train_net_return_pct" in fold for fold in trial.split_spec["folds"])
    assert not any(t.used_holdout for t in CP.campaign_trials(store, campaign.campaign_id))
    p0, _, p2 = CP.proposals(store, campaign.campaign_id)
    assert p0.family == p2.family
    assert p0.strategy_key != p2.strategy_key
    memory_id = first.iterations[0].memory_id
    with pytest.raises(ValueError, match="selected by the research loop"):
        CP.select_base(store, campaign, memory_id, by="owner", reason="switch")
    with pytest.raises(ValueError, match="cannot be manually revised"):
        MEM.correct(store, memory_id, by="owner", reason="switch")
    other = _competition(store)
    assert other.campaign_id != campaign.campaign_id
    report, _ = _run(store, other, provider=_script(baseline))
    assert report.iterations[0].proposal_status == "ACCEPTED"
    assert CP.results(store, other.campaign_id)[0].metrics["n_trials_family"] == 3


def test_competition_revisions_are_hidden_before_cutoff_and_block_a_changed_snapshot(fresh):
    campaign = _competition(fresh)
    before = EV.build_packet(fresh, campaign, 1)
    cols = ("security_id, session, open, high, low, close, volume, value_traded, trades, currency, adjusted, origin, "
            "observation_id, available_at, recorded_at, verification, version")
    fresh.conn.execute(
        f"INSERT INTO price_bars({cols}) SELECT security_id, session, NULL, high, low, close, volume, value_traded, "
        "trades, currency, adjusted, origin, observation_id, '2099-01-01T00:00:00+00:00', "
        "'2099-01-01T00:00:00+00:00', verification, version + 1 FROM price_bars WHERE session=?",
        (campaign.policy.research_end.isoformat(),),
    )
    after = EV.build_packet(fresh, campaign, 1)
    assert before.available_fields == after.available_fields
    assert before.data_hash == after.data_hash
    provider = FixtureResearchProvider()
    report, _ = _run(fresh, campaign, provider)
    assert report.stop_reason == "PREREQUISITE: frozen competition replay inputs changed"
    assert not provider.calls


def test_competition_factor_prefix_matches_after_future_rows_are_changed():
    import pandas as pd

    from egxlab.features.ops import evaluate

    prices = pd.DataFrame({"a": [10.0, 11.0, 14.0, 8.0, 13.0], "b": [10.0, 12.0, 16.0, 17.0, 21.0]})
    expr = op("cs_rank", op("ts_return", field("close"), window=1))
    prefix = prices.iloc[:3]
    reference = evaluate(expr, {"close": prefix})
    changed = prices.copy()
    changed.iloc[3:] *= 10000
    pd.testing.assert_frame_equal(reference, evaluate(expr, {"close": prices}).iloc[:3])
    pd.testing.assert_frame_equal(reference, evaluate(expr, {"close": changed}).iloc[:3])


def test_real_competition_refuses_mock_proposal_before_evaluation(fresh):
    demo = _competition(fresh)
    campaign = demo.model_copy(update={"origin": C.Origin.REAL})
    packet = EV.build_packet(fresh, demo, 1)
    output = {"status": "MOCK", "data": {"proposals": [_first_proposal()]}}
    record = loop.validate_proposal(fresh, campaign, 1, packet, output, [], "fixture", [], C.utcnow())
    assert record.status == "PROPOSER_UNAVAILABLE"
    assert record.hypothesis_id is None


def test_competition_compounded_net_return_uses_the_complete_series():
    import numpy as np

    assert RN._compounded_return_pct(np.array([0.20, -0.10])) == pytest.approx(8.0)
    assert RN._compounded_return_pct(np.array([0.2, np.nan])) is None
