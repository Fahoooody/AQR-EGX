from datetime import datetime, timezone
from decimal import Decimal

import pytest

from egxlab.agents.providers import BudgetExhausted, MockProvider, NoneProvider, RunBudget
from egxlab.agents.roles import EvidenceSpan, analyse_news, judge_packet, numeric_fidelity, write_narrative

CUT = datetime(2026, 3, 1, 18, tzinfo=timezone.utc)


def budget(calls=5):
    return RunBudget(calls, 100_000, 10_000, Decimal("0.10"))


def spans():
    return [
        EvidenceSpan("s1", "o1", "fixture-wire", "https://example.invalid/a", datetime(2026, 2, 28, tzinfo=timezone.utc),
                     "Fixture Alpha Bank announced a capital increase.", ["FXA"]),
        EvidenceSpan("s2", "o2", "fixture-wire", None, datetime(2026, 3, 2, tzinfo=timezone.utc),  # after cutoff
                     "Fixture Beta reported results.", ["FXB"]),
    ]


def test_news_rejects_uncited_and_postcutoff_claims():
    mock = MockProvider({"News Evidence Analyst": {"items": [
        {"security_id": "FXA", "fact": "capital increase", "span_ids": ["s1"], "mechanism": "dilution vs funding",
         "direction": "mixed", "horizon": "20 sessions", "uncertainty": "high", "assumptions": "terms unknown"},
        {"security_id": "FXB", "fact": "results", "span_ids": ["s2"], "mechanism": "x", "direction": "unclear",
         "horizon": "x", "uncertainty": "high", "assumptions": "x"},
        {"security_id": "FXA", "fact": "rumour", "span_ids": [], "mechanism": "x", "direction": "unclear",
         "horizon": "x", "uncertainty": "high", "assumptions": "x"},
    ]}})
    out = analyse_news(mock, budget(), spans(), CUT)
    assert out.status == "MOCK"
    assert [i["fact"] for i in out.data["items"]] == ["capital increase"]
    assert {r["reject_reason"] for r in out.rejected} == {"cites unknown or post-cutoff span", "uncited"}


def test_provider_outage_and_budget_produce_flags_not_crashes():
    out = analyse_news(NoneProvider(), budget(), spans(), CUT)
    assert out.status == "UNAVAILABLE" and out.flags[0].startswith("AI_UNAVAILABLE")
    mock = MockProvider({"News Evidence Analyst": {"items": []}})
    out = analyse_news(mock, budget(calls=0), spans(), CUT)
    assert out.flags[0].startswith("AI_BUDGET_EXHAUSTED")
    b = budget(calls=0)
    with pytest.raises(BudgetExhausted):
        b.check(10, 10)


def test_numeric_fidelity_rejects_invented_numbers():
    assert numeric_fidelity("Close 12.34 EGP, median return 1.5%", [12.34, 0.015]) == []
    assert numeric_fidelity("Close 12.34 EGP, target 15", [12.34]) == ["15"]
    mock = MockProvider({"Report Writer": {"summary": "FXA closed at 12.34 and will rise 30%"}})
    out = write_narrative(mock, budget(), "FXA close 12.34 EGP.", [12.34], "")
    assert out.status == "REJECTED" and out.data["source"] == "template"


def test_judge_cannot_override_failed_gates():
    mock = MockProvider({"Independent Judge": {"recommendation": "support_promotion", "concerns": [], "omitted_evidence": []}})
    out = judge_packet(mock, budget(), "{}", gates_passed=False)
    assert out.data["recommendation"] == "oppose_promotion" and "JUDGE_OVERRIDE_BLOCKED" in out.flags


def test_strategy_researcher_requires_citation_and_declarative_spec():
    from egxlab import contracts as C
    from egxlab.agents.roles import propose_hypotheses
    good = {"family": "mom", "title": "20d momentum", "source_span_ids": ["s1"], "rationale": "r",
            "expr": {"op": "ts_log_return", "args": [{"field": "close"}], "window": 20}, "horizon_sessions": 20, "failure_conditions": "f"}
    mock = MockProvider({"Strategy Researcher": {"hypotheses": [
        good, {**good, "source_span_ids": ["nope"]}, {**good, "expr": {"op": "__import__", "args": []}}]}})
    out = propose_hypotheses(mock, budget(), spans()[:1], created_at=CUT, origin=C.Origin.FIXTURE)
    assert len(out.data["hypotheses"]) == 1 and out.data["hypotheses"][0].created_by.endswith("(mock)")
    assert len(out.rejected) == 2


def test_fundamental_analyst_admits_only_verified_cited_facts():
    from decimal import Decimal
    from egxlab import contracts as C
    from egxlab.agents.roles import analyse_fundamentals
    def fact(cid, ver=C.Verification.VERIFIED, period="2025-FY"):
        return C.EvidenceClaim(claim_id=cid, observation_id="o", origin=C.Origin.FIXTURE, claim_type="financial_fact",
                               security_id="S1", period=period, metric="net_income", value=Decimal("120.5"), unit="EGP millions",
                               currency="EGP", available_at=CUT, recorded_at=CUT, verification=ver)
    facts = [fact("f1"), fact("f2", ver=C.Verification.UNVERIFIED), fact("f3", period=None)]
    mock = MockProvider({"Fundamental Analyst": {"observations": [
        {"security_id": "S1", "claim_ids": ["f1"], "finding": "net income 120.5", "accounting_note": "n", "uncertainty": "low"},
        {"security_id": "S1", "claim_ids": ["f2"], "finding": "x", "accounting_note": "n", "uncertainty": "low"},
        {"security_id": "S1", "claim_ids": ["f1"], "finding": "net income will reach 200", "accounting_note": "n", "uncertainty": "low"},
    ]}})
    out = analyse_fundamentals(mock, budget(), facts, CUT)
    assert [o["finding"] for o in out.data["observations"]] == ["net income 120.5"]
    assert len(out.rejected) == 2
    assert analyse_fundamentals(mock, budget(), [fact("f2", ver=C.Verification.UNVERIFIED)], CUT).flags == ["NO_ADMISSIBLE_FINANCIAL_FACTS"]
