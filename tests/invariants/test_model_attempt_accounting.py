"""Crash-safe, conservative accounting of external model requests (review F1/F2 of 78180c3).

Synthetic providers only: no network, no API key, no paid request. Costs come from the application's own list-price
table, which is an estimate, not a provider bill. DEMO data; these tests establish software behaviour only."""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from egxlab import contracts as C
from egxlab.agents import attempts as AT
from egxlab.agents import providers as P
from egxlab.agents import roles as R
from egxlab.agents.research_fixtures import FixtureResearchProvider, _payload, researcher_rules
from egxlab.config import AIConfig
from egxlab.db.store import Store
from egxlab.ingest.demo import build_demo
from egxlab.research import campaign as CP
from egxlab.research import findings
from egxlab.research import loop
from tests.invariants.test_research_memory_loop import _campaign, _copy

pytestmark = pytest.mark.invariant

PRICED = "claude-opus-5-5"          # present in providers.PRICES_PER_MTOK


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    p = tmp_path_factory.mktemp("attempts") / "data.sqlite"
    with Store.open(p) as s:
        build_demo(s, sessions=170)
    return p


@pytest.fixture
def fresh(base, tmp_path):
    s = Store.open(_copy(base, tmp_path / "w.sqlite"))
    yield s
    s.close()


class StatusError(Exception):
    status_code = 529


class ConnectionLost(Exception):
    pass


def fake_anthropic(create, model: str = PRICED) -> P.AnthropicProvider:
    """An AnthropicProvider whose SDK client is a local function (no network)."""
    prov = P.AnthropicProvider.__new__(P.AnthropicProvider)
    prov.model = model
    prov._anthropic = SimpleNamespace(APIStatusError=StatusError, APIConnectionError=ConnectionLost)
    prov.client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return prov


def response(text: str, stop: str = "end_turn", tin: int | None = 1000, tout: int | None = 50, model: str = PRICED):
    return SimpleNamespace(stop_reason=stop, model=model, stop_details=None,
                           content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=tin, output_tokens=tout))


def proposal_reply(kwargs) -> str:
    return json.dumps(researcher_rules(_payload(kwargs["messages"][0]["content"])))


class SentThenLost(FixtureResearchProvider):
    """Reserves (the request has left) and then the process dies before any response is stored."""

    name = "synthetic"

    def __init__(self):
        super().__init__()
        self.lose, self.sent = True, 0

    def complete(self, *, role, system, user, schema, max_output_tokens, budget):
        if self.lose:
            budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                           max_output_tokens=0, is_mock=True, est_input_tokens=0)
            self.sent += 1
            raise KeyboardInterrupt("killed after the request was sent, before its response was stored")
        self.sent += 1
        return super().complete(role=role, system=system, user=user, schema=schema,
                                max_output_tokens=max_output_tokens, budget=budget)


def _journal(s: Store, scope: str = "test:1", **kw) -> AT.StoreJournal:
    return AT.StoreJournal(s, scope=scope, origin=C.Origin.DEMO, **kw)


def _only_attempt(s: Store) -> tuple[AT.ModelAttempt, AT.ModelAttemptOutcome | None]:
    (a,) = AT.attempts_where(s, "1=1", ())
    return a, AT.outcome_of(s, a.attempt_id)


# F1 ---------------------------------------------------------------------------------------------------------------
def test_a_request_whose_response_was_lost_is_counted_and_never_resent_automatically(fresh):
    s, path = fresh, fresh.path
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=3))
    prov = SentThenLost()
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
    s.close()
    for _ in range(2):                                    # two restarts: neither sends anything
        with Store.open(path) as s:
            rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
            u = CP.usage(s, camp)
            assert rep.stop_reason.startswith("CALL_OUTCOME_UNKNOWN") and not rep.iterations
            assert (prov.sent, u["model_calls"], u["model_requests_unresolved"]) == (1, 1, 1)
            assert findings.campaign_summary(s, camp)["pending_call"]["role"] == loop.RESEARCHER
    with Store.open(path) as s:
        loop.resolve_call(s, camp.campaign_id, decision="abandon", by="owner", reason="lost; not worth a retry")
        rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
        assert prov.sent == 1 and rep.iterations[0].proposal_status == "PROPOSER_UNAVAILABLE"
        assert rep.stop_reason == "PROPOSER_UNAVAILABLE" and CP.usage(s, camp)["model_calls"] == 1
        call = CP.model_calls(s, camp.campaign_id)[0]
        assert call.provider == "synthetic" and len(call.attempt_ids) == 1 and call.flags[0].startswith("AI_CALL_ABANDONED")


def test_an_authorised_retry_is_exactly_one_new_budgeted_request(fresh):
    s, path = fresh, fresh.path
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=2))
    prov = SentThenLost()
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
    s.close()
    with Store.open(path) as s:
        with pytest.raises(ValueError, match="who and why"):
            loop.resolve_call(s, camp.campaign_id, decision="retry", by="owner", reason=" ")
        loop.resolve_call(s, camp.campaign_id, decision="retry", by="owner", reason="network dropped; retry once")
        with pytest.raises(ValueError):                   # the decision is single-use and cannot be repeated
            loop.resolve_call(s, camp.campaign_id, decision="retry", by="owner", reason="again")
        prov.lose = False
        rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
        assert rep.iterations[0].resumed and rep.iterations[0].proposal_status == "ACCEPTED"
        atts = CP.attempts(s, camp.campaign_id)
        assert prov.sent == 2 and len(atts) == 2 and atts[1].retry_of == atts[0].attempt_id
        assert CP.usage(s, camp)["model_calls"] == 2 and CP.pending_call(s, camp) is None
        assert CP.model_calls(s, camp.campaign_id)[0].attempt_ids == [a.attempt_id for a in atts]


def test_a_retry_cannot_be_authorised_beyond_the_request_budget(fresh):
    s, path = fresh, fresh.path
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=1))
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=SentThenLost(), critic=None)
    s.close()
    with Store.open(path) as s:
        with pytest.raises(ValueError, match="no model-request budget remains"):
            loop.resolve_call(s, camp.campaign_id, decision="retry", by="owner", reason="retry")
        assert CP.pending_call(s, camp) is not None       # still waiting; abandoning remains possible


def test_the_reviewers_lost_response_reproduction_is_replayed_not_resent(fresh):
    """review F1 reproducer: the response arrives, then an interruption before the loop saves it; budget of 1 call."""
    class LostResponse(FixtureResearchProvider):
        name = "synthetic-lost-response"

        def complete(self, **kwargs):
            super().complete(**kwargs)
            raise KeyboardInterrupt("synthetic interruption after response, before persisted call record")

    s, path = fresh, fresh.path
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=1))
    prov = LostResponse()
    s.close()
    for _ in range(2):
        with Store.open(path) as s:
            try:
                loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
            except KeyboardInterrupt:
                pass
    with Store.open(path) as s:
        assert len(prov.calls) == 1                       # was 2 at 78180c3
        assert CP.usage(s, camp)["model_calls"] == 1      # was 0
        assert len(CP.model_calls(s, camp.campaign_id)) == 1 and CP.proposals(s, camp.campaign_id)[0].status == "ACCEPTED"


def test_a_transport_failure_pauses_the_iteration_and_is_not_resent(fresh):
    sent = []

    def create(**kw):
        sent.append(1)
        raise ConnectionLost("connection reset after the request was written")

    s = fresh
    camp = _campaign(s)
    prov = fake_anthropic(create)
    for _ in range(2):
        rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
        assert rep.stop_reason.startswith("CALL_OUTCOME_UNKNOWN")
    assert len(sent) == 1
    kinds = [e.kind for e in CP.events(s, camp.campaign_id)]
    assert "ITERATION_PAUSED" in kinds and "ITERATION_FINISHED" not in kinds
    _, o = _only_attempt(s)
    assert o.outcome == "OUTCOME_UNKNOWN" and o.input_tokens is None and not o.usage_known
    assert not CP.model_calls(s, camp.campaign_id) and not CP.proposals(s, camp.campaign_id)


def test_the_reservation_is_committed_before_the_request_is_sent(fresh):
    seen = []

    def create(**kw):
        with Store.open_readonly(fresh.path) as other:         # a separate connection sees only committed data
            seen.append(len(other.query(AT.ModelAttempt, where="json_extract(payload,'$.scope')='test:1'")))
        return response('{"items": []}')

    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = _journal(fresh)
    fake_anthropic(create).complete(role="r", system="s", user="u", schema={}, max_output_tokens=100, budget=b)
    assert seen == [1]


def test_nothing_is_sent_when_the_reservation_cannot_be_made_durable(fresh):
    sent = []
    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = _journal(fresh)
    with pytest.raises(RuntimeError, match="open transaction"):
        with fresh.tx():
            fake_anthropic(lambda **kw: sent.append(1)).complete(role="r", system="s", user="u", schema={},
                                                                 max_output_tokens=100, budget=b)
    assert sent == [] and b.calls == 0


# F2 ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("stop,text,exc,outcome,flag", [
    ("max_tokens", "{}", P.ResponseInvalid, "RESPONSE_TRUNCATED", "AI_RESPONSE_INVALID"),
    ("refusal", "{}", P.ProviderRefused, "RESPONSE_REFUSED", "AI_REFUSED"),
    ("end_turn", "{malformed", P.ResponseInvalid, "RESPONSE_INVALID", "AI_RESPONSE_INVALID"),
])
def test_refused_truncated_and_malformed_responses_keep_their_usage(fresh, stop, text, exc, outcome, flag):
    sent = []
    prov = fake_anthropic(lambda **kw: (sent.append(1), response(text, stop))[1])
    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = _journal(fresh)
    with pytest.raises(exc):
        prov.complete(role="review", system="offline", user="offline", schema={}, max_output_tokens=100, budget=b)
    assert (len(sent), b.calls, b.input_tokens, b.output_tokens) == (1, 1, 1000, 50)
    assert b.cost_usd == Decimal("0.005")                 # 1000 x $4/M + 50 x $20/M at the recorded list price
    a, o = _only_attempt(fresh)
    assert (a.provider, o.outcome, o.input_tokens, o.output_tokens, o.usage_known) == ("anthropic", outcome, 1000, 50, True)
    assert o.cost_usd == "0.005" and o.data is None
    b2 = P.RunBudget(5, 100_000, 10_000, Decimal("1"))  # the same failure seen through a role keeps a distinct flag
    data, flags, _ = R._call(fake_anthropic(lambda **kw: response(text, stop)), "review", "s", "u", {}, b2)
    assert data is None and flags[0].startswith(flag) and b2.input_tokens == 1000


def test_an_error_status_is_definitive_and_its_unknown_usage_is_not_recorded_as_zero(fresh):
    def create(**kw):
        raise StatusError("overloaded")

    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = _journal(fresh)
    with pytest.raises(P.ProviderUnavailable):
        fake_anthropic(create).complete(role="r", system="s", user="u", schema={}, max_output_tokens=100, budget=b)
    _, o = _only_attempt(fresh)
    assert o.outcome == "HTTP_ERROR" and o.input_tokens is None and o.cost_usd is None and not o.usage_known
    assert (b.calls, b.usage_unknown_calls, b.cost_unknown_calls) == (1, 1, 1)
    assert _journal(fresh).state("r").kind == "REPLAY"   # definitive: replayed, not resent, in the same scope


def test_a_request_whose_worst_case_cost_exceeds_the_ceiling_is_not_sent(fresh):
    """review F2 case 4 at 78180c3 (a $0.001 ceiling) is now refused before sending, not relabelled afterwards."""
    sent = []
    s = fresh
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=1))
    prov = fake_anthropic(lambda **kw: (sent.append(1), response("{}"))[1])
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None,
                            ai_budget=P.RunBudget(1, 100_000, 10_000, Decimal("0.001")))
    call = CP.model_calls(s, camp.campaign_id)[0]
    assert sent == [] and CP.usage(s, camp)["model_calls"] == 0 and not CP.attempts(s, camp.campaign_id)
    assert call.provider == "anthropic" and call.attempt_ids == [] and call.flags[0].startswith("AI_NOT_SENT_BUDGET")
    assert rep.iterations[0].proposal_status == "PROPOSER_UNAVAILABLE"


def test_a_response_over_the_ceiling_keeps_its_provider_and_counts_and_stops_later_requests(fresh):
    """The pre-send input estimate can be low; actual usage then goes over. The request stays attributed and counted."""
    sent = []

    def create(**kw):
        sent.append(1)
        return response(proposal_reply(kw), tin=200_000, tout=50)  # far above the ~3 characters/token estimate

    s = fresh
    camp = _campaign(s, budgets=CP.Budgets(max_model_calls=4))
    prov = fake_anthropic(create)
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=prov,
                            ai_budget=P.RunBudget(4, 400_000, 10_000, Decimal("0.5")))
    calls = {m.role: m for m in CP.model_calls(s, camp.campaign_id)}
    r = calls[loop.RESEARCHER]
    assert len(sent) == 1 and CP.usage(s, camp)["model_calls"] == 1
    assert (r.provider, r.input_tokens, r.cost_usd, r.usage_known) == ("anthropic", 200_000, "0.801", True)
    assert any(f.startswith("AI_BUDGET_EXCEEDED_AFTER_RESPONSE") for f in r.flags)
    assert rep.iterations[0].proposal_status == "ACCEPTED"          # the paid answer is used, not discarded
    assert calls[loop.CRITIC].flags[0].startswith("AI_NOT_SENT_BUDGET") and not calls[loop.CRITIC].attempt_ids
    assert CP.critiques(s, camp.campaign_id)[0].status == "CHECKLIST"


def test_a_replay_after_a_crash_is_not_counted_twice(fresh, monkeypatch):
    s, path = fresh, fresh.path
    camp = _campaign(s)
    sent = []

    def create(**kw):
        sent.append(1)
        return response(proposal_reply(kw))

    prov = fake_anthropic(create)
    orig = loop.validate_proposal

    def crash(*a, **k):
        raise KeyboardInterrupt("crash after the response was stored, before the proposal record")

    monkeypatch.setattr(loop, "validate_proposal", crash)
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
    monkeypatch.setattr(loop, "validate_proposal", orig)
    s.close()
    with Store.open(path) as s:
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
        u = CP.usage(s, camp)
        assert len(sent) == 1 and u["model_calls"] == 1 and u["model_usage"]["input_tokens_known"] == 1000
        assert s.conn.execute("SELECT COUNT(*) FROM usage WHERE provider='anthropic'").fetchone()[0] == 1


def test_the_sdk_is_built_without_automatic_retries(monkeypatch):
    seen = {}

    class FakeClient:
        def __init__(self, **kw):
            seen.update(kw)

    monkeypatch.setitem(sys.modules, "anthropic", SimpleNamespace(Anthropic=FakeClient))
    monkeypatch.setenv("EGX_TEST_KEY", "not-a-real-key")
    P.AnthropicProvider(AIConfig(provider="anthropic", model=PRICED, api_key_env="EGX_TEST_KEY", max_retries=3))
    assert seen["max_retries"] == 0


# old records and identity -----------------------------------------------------------------------------------------
def test_records_from_before_the_journal_stay_readable_and_a_relabelled_request_is_counted(fresh):
    s = fresh
    camp = _campaign(s)
    real = camp.model_copy(update={"campaign_id": "cmp_real_legacy", "origin": C.Origin.REAL})
    with s.tx():
        s.put(real, id_field="campaign_id")
    at = datetime(2026, 10, 7, tzinfo=timezone.utc)
    legacy = [  # exactly as 78180c3 wrote them: a post-response budget excess saved as provider "none" with a cost
        CP.ModelCallRecord(call_id="mcl_legacy1", campaign_id=real.campaign_id, iteration=1, role=loop.RESEARCHER,
                           attempt=1, provider="none", model=PRICED, status="UNAVAILABLE", input_digest="d",
                           cost_usd="0.005", flags=["AI_BUDGET_EXHAUSTED: cost ceiling $0.001 exceeded ($0.005)"],
                           at=at, origin=C.Origin.REAL),
        CP.ModelCallRecord(call_id="mcl_legacy2", campaign_id=real.campaign_id, iteration=1, role=loop.CRITIC,
                           attempt=1, provider="none", model=None, status="UNAVAILABLE", input_digest="d",
                           flags=["AI_BUDGET_EXHAUSTED: call ceiling 1 reached"], at=at, origin=C.Origin.REAL)]
    with s.tx():
        for m in legacy:
            s.put(m, id_field="call_id")
    stored = CP.model_calls(s, real.campaign_id)
    assert [m.accounting for m in stored] == [0, 0]                 # read back unchanged
    assert CP.usage(s, real)["model_calls"] == 1                     # the request with a cost; not the refusal
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and st["reasons"][0].startswith(f"MODEL_KNOWLEDGE: unrecorded-provider:{PRICED}")


def test_old_fixture_and_mock_records_are_counted_as_requests_but_not_as_unknown_usage(fresh):
    s = fresh
    camp = _campaign(s)
    at = datetime(2026, 10, 6, tzinfo=timezone.utc)
    old = [CP.ModelCallRecord(call_id=f"mcl_old_{p}", campaign_id=camp.campaign_id, iteration=1, role=loop.RESEARCHER,
                              attempt=1, provider=p, model="fixture-v1", status="OK", input_digest="d", at=at,
                              origin=camp.origin) for p in ("fixture", "mock")]
    with s.tx():
        for m in old:
            s.put(m, id_field="call_id")
    u = CP.usage(s, camp)
    assert u["model_calls"] == 2
    assert u["model_usage"]["fixture_or_mock_requests"] == 2 and u["model_usage"]["requests_with_unknown_usage"] == 0


def test_an_unresolved_request_to_a_real_model_still_counts_as_model_knowledge(fresh):
    s = fresh
    camp = _campaign(s)
    real = camp.model_copy(update={"campaign_id": "cmp_real_attempt", "origin": C.Origin.REAL})
    with s.tx():
        s.put(real, id_field="campaign_id")
    j = AT.StoreJournal(s, scope=CP.attempt_scope(real.campaign_id, 1), origin=C.Origin.REAL,
                        campaign_id=real.campaign_id, iteration=1)
    j.reserve(role=loop.RESEARCHER, provider="anthropic", model=PRICED, is_mock=False, request_digest="d",
              est_input_tokens=10, max_output_tokens=10, reserved_cost_usd=None)   # no outcome, no call record
    st = CP.final_test_status(s, real)
    assert st["status"] == "CANNOT_ESTABLISH" and st["reasons"][0].startswith(f"MODEL_KNOWLEDGE: anthropic:{PRICED}")


# independent review of the repair (2026-10-07): findings 1-8 ---------------------------------------------------------
class Clock:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t


def _reserve(j: AT.StoreJournal, role: str = "r", digest: str = "d", mock: bool = False) -> str:
    return j.reserve(role=role, provider="anthropic", model=PRICED, is_mock=mock, request_digest=digest,
                     est_input_tokens=1, max_output_tokens=1, reserved_cost_usd=None)


@pytest.mark.parametrize("second", [datetime(2026, 10, 7, 9, tzinfo=timezone.utc),     # clock stepped back an hour
                                    datetime(2026, 10, 7, 10, tzinfo=timezone.utc)])   # identical timestamps
def test_a_used_retry_decision_is_never_read_as_open_whatever_the_clock_does(fresh, second):
    clock = Clock(datetime(2026, 10, 7, 10, tzinfo=timezone.utc))
    j = AT.StoreJournal(fresh, scope="test:clock", origin=C.Origin.DEMO, clock=clock)
    first = _reserve(j)                                        # sent; the outcome never arrives
    AT.decide(fresh, AT.attempts_where(fresh, "1=1", ())[0], decision="retry", by="owner", reason="retry once")
    clock.t = second
    retry = _reserve(j)                                        # the one authorised retry; its outcome is lost too
    st = j.state("r")
    assert st.kind == "PENDING" and st.attempt.attempt_id == retry
    with pytest.raises(AT.AttemptBlocked):
        _reserve(j)                                            # the used decision cannot authorise a third request
    assert [a.attempt_id for a in j.attempts("r")] == [first, retry]


def test_a_request_with_unknown_usage_keeps_its_worst_case_in_the_ceilings(fresh):
    sent = []

    def create(**kw):
        sent.append(1)
        if len(sent) == 1:
            raise ConnectionLost("timeout after sending")
        return response('{"ok": 1}')

    b = P.RunBudget(5, 100_000, 3000, Decimal("1"))
    b.journal = _journal(fresh, scope="run:ceiling")
    prov = fake_anthropic(create)
    with pytest.raises(P.OutcomeUnknown):
        prov.complete(role="news", system="s", user="u", schema={}, max_output_tokens=2000, budget=b)
    with pytest.raises(P.BudgetExhausted, match="output-token ceiling"):
        prov.complete(role="narrative", system="s", user="u", schema={}, max_output_tokens=2000, budget=b)
    assert len(sent) == 1 and b.held_output_tokens == 2000
    b2 = P.RunBudget(5, 100_000, 3000, Decimal("1"))           # known usage replaces the hold with what was used
    fake_anthropic(lambda **kw: response('{"ok": 1}')).complete(role="a", system="s", user="u", schema={},
                                                                max_output_tokens=2000, budget=b2)
    fake_anthropic(lambda **kw: response('{"ok": 1}')).complete(role="b", system="s", user="u", schema={},
                                                                max_output_tokens=2000, budget=b2)
    assert (b2.output_tokens, b2.held_output_tokens) == (100, 0)


def test_the_daily_report_usage_comes_from_the_journal_after_a_restart(fresh):
    from egxlab import pipeline

    j = AT.StoreJournal(fresh, scope="run:run_r", origin=C.Origin.DEMO, run_id="run_r")
    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = j
    fake_anthropic(lambda **kw: response('{"summary": "x"}')).complete(role="Report Writer", system="s", user="u",
                                                                       schema={}, max_output_tokens=100, budget=b)
    restarted = P.RunBudget(5, 100_000, 10_000, Decimal("1"))   # a new process: nothing in memory
    restarted.journal = AT.StoreJournal(fresh, scope="run:run_r", origin=C.Origin.DEMO, run_id="run_r")
    u = pipeline._ai_usage(fresh, restarted, "run_r")
    assert (u["requests"], u["input_tokens"], u["output_tokens"], u["cost_usd"]) == (1, 1000, 50, "0.005")
    _reserve(restarted.journal, role="News Evidence Analyst", digest="n")     # sent, outcome never recorded
    u = pipeline._ai_usage(fresh, restarted, "run_r")
    assert u["requests"] == 2 and u["input_tokens"] is None and u["cost_usd"] is None   # unknown, not zero
    assert u["input_tokens_known"] == 1000 and u["by_outcome"] == {"RESPONSE_OK": 1, "UNRESOLVED": 1}


def test_a_usage_row_is_never_written_without_its_call_record(fresh, monkeypatch):
    s = fresh
    camp = _campaign(s)

    def broken(**kw):
        raise sqlite3.OperationalError("disk I/O error while writing the usage row")
    monkeypatch.setattr(s, "record_usage", broken)
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1,
                            researcher=fake_anthropic(lambda **kw: response(proposal_reply(kw))), critic=None)
    assert rep.stop_reason.startswith("LOOP_ERROR: OperationalError")
    assert not CP.model_calls(s, camp.campaign_id)               # rolled back together
    assert len(CP.attempts(s, camp.campaign_id)) == 1           # the request itself stays counted


def test_a_replayed_answer_keeps_the_provider_that_produced_it(fresh, monkeypatch):
    s, path = fresh, fresh.path
    camp = _campaign(s)
    paid = fake_anthropic(lambda **kw: response(proposal_reply(kw)))
    orig = R.propose_from_packet

    def crash(*a, **k):                      # the answer is stored in the journal; the call record is never written
        orig(*a, **k)
        raise KeyboardInterrupt("crash after the answer was stored")
    monkeypatch.setattr(R, "propose_from_packet", crash)
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=paid, critic=None)
    monkeypatch.setattr(R, "propose_from_packet", orig)
    assert not CP.model_calls(s, camp.campaign_id) and len(CP.attempts(s, camp.campaign_id)) == 1
    s.close()
    with Store.open(path) as s:                                 # restarted with no researcher configured at all
        rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=None, critic=None)
        call = CP.model_calls(s, camp.campaign_id)[0]
        assert rep.iterations[0].proposal_status == "ACCEPTED"    # the stored paid answer is used, not dropped
        assert (call.provider, call.cost_usd) == ("anthropic", "0.005")
        assert CP.usage(s, camp)["model_calls"] == 1


def test_a_call_cost_is_unknown_while_any_of_its_requests_has_no_outcome(fresh):
    class PaidThenKilled:
        name, model = "anthropic", PRICED

        def __init__(self):
            self.kill = True

        def complete(self, *, role, system, user, schema, max_output_tokens, budget):
            if self.kill:
                budget.reserve(role=role, provider=self.name, model=self.model, system=system, user=user,
                               max_output_tokens=max_output_tokens, price=P.PRICES_PER_MTOK[PRICED])
                raise KeyboardInterrupt("killed after sending")
            return fake_anthropic(lambda **kw: response(proposal_reply(kw))).complete(
                role=role, system=system, user=user, schema=schema, max_output_tokens=max_output_tokens, budget=budget)

    s, path = fresh, fresh.path
    camp = _campaign(s)
    prov = PaidThenKilled()
    with pytest.raises(KeyboardInterrupt):
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
    s.close()
    with Store.open(path) as s:
        loop.resolve_call(s, camp.campaign_id, decision="retry", by="owner", reason="retry once")
        prov.kill = False
        loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=prov, critic=None)
        call = CP.model_calls(s, camp.campaign_id)[0]
        assert len(call.attempt_ids) == 2 and not call.usage_known
        assert call.input_tokens is None and call.cost_usd is None            # not the retry's $0.005 alone


def test_the_runtime_budget_still_stops_a_resumed_iteration_before_any_request(fresh):
    s = fresh
    camp = _campaign(s, budgets=CP.Budgets(max_runtime_s=50))
    CP.append_event(s, camp, "ITERATION_STARTED", iteration=1, detail={"resumed": False})
    CP.append_event(s, camp, "ITERATION_PAUSED", iteration=1, detail={"elapsed_s": 200.0})
    sent = []
    rep = loop.run_campaign(s, camp.campaign_id, iterations=1, researcher=fake_anthropic(
        lambda **kw: (sent.append(1), response(proposal_reply(kw)))[1]), critic=None)
    assert rep.stop_reason.startswith("BUDGET_RUNTIME") and sent == [] and not CP.proposals(s, camp.campaign_id)


def test_a_stored_answer_is_not_reused_for_a_different_request(fresh):
    sent = []
    prov = fake_anthropic(lambda **kw: (sent.append(1), response('{"answer": "to prompt A"}'))[1])
    b = P.RunBudget(5, 100_000, 10_000, Decimal("1"))
    b.journal = _journal(fresh, scope="run:digest")
    data, _, _ = R._call(prov, "Report Writer", "sys", "prompt A", {}, b)
    data2, flags, _ = R._call(prov, "Report Writer", "sys", "prompt B", {}, b)
    data3, flags3, _ = R._call(prov, "Report Writer", "sys", "prompt A", {}, b)
    assert data == {"answer": "to prompt A"} and data2 is None and flags[0].startswith("AI_REPLAY_MISMATCH")
    assert data3 == data and flags3[-1].startswith("AI_REPLAYED") and len(sent) == 1


def test_an_error_status_after_sending_is_not_reported_as_ai_switched_off(fresh):
    from egxlab.ui import plain

    def create(**kw):
        raise StatusError("overloaded")
    _, flags, _ = R._call(fake_anthropic(create), "r", "s", "u", {}, P.RunBudget(5, 100_000, 10_000, Decimal("1")))
    assert flags[0].startswith("AI_HTTP_ERROR")
    assert plain.report_flag_info(flags[0])["text"] != plain.report_flag_info("AI_UNAVAILABLE: off")["text"]


def test_a_run_scoped_ceiling_survives_a_restart_and_blocks_resending_an_unknown_outcome(fresh):
    def used() -> int:
        return len(AT.attempts_where(fresh, "json_extract(payload,'$.run_id')=?", ("run_x",)))

    def reserve(j: AT.StoreJournal, role: str) -> str:
        return j.reserve(role=role, provider="anthropic", model=PRICED, is_mock=False, request_digest=role,
                         est_input_tokens=1, max_output_tokens=1, reserved_cost_usd=None)

    def journal() -> AT.StoreJournal:                    # a fresh object, as after a process restart
        return _journal(fresh, scope="run:run_x", run_id="run_x", max_attempts=2, used=used)

    reserve(journal(), "Report Writer")                  # its outcome never arrives
    assert journal().state("Report Writer").kind == "PENDING"
    with pytest.raises(AT.AttemptBlocked):
        reserve(journal(), "Report Writer")
    reserve(journal(), "News Evidence Analyst")
    with pytest.raises(P.BudgetExhausted, match="2 of 2"):
        reserve(journal(), "Independent Judge")
