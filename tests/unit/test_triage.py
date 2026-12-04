"""Unit and graph tests for P6 Supervisor gate triage and guardrails."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from researchdesk.agents import triage as TR
from researchdesk.decision import engine
from researchdesk.decision.signals import from_analysis
from researchdesk.eval.triage import SCRIPTED_FAILURES
from researchdesk.graph.build import build_graph
from researchdesk.llm.clients import ChatResult


def test_guardrail_rules_and_scripted_suite_validity() -> None:
    # Covered bank with method_fit fail allows switch_playbook and stop_no_call
    ctx_bank = {
        "ticker": "HDFCBANK", "business_model": "bank", "playbook": "fcff",
        "attempt": 1, "passed": False,
        "checks": [{"check": "method_fit", "status": "FAIL",
                    "detail": "bank needs residual_income, got fcff"}],
    }
    assert TR.is_action_allowed("switch_playbook", ctx_bank)[0] is True
    assert TR.is_action_allowed("accept_with_lower_confidence", ctx_bank)[0] is False

    # Conglomerate NEVER allows switch_playbook
    ctx_cong = {
        "ticker": "RELIANCE", "business_model": "conglomerate", "playbook": "fcff",
        "attempt": 1, "passed": False,
        "checks": [{"check": "method_fit", "status": "FAIL",
                    "detail": "conglomerate: NOT COVERED (D2)"}],
    }
    assert TR.is_action_allowed("switch_playbook", ctx_cong)[0] is False
    assert TR.is_action_allowed("stop_no_call", ctx_cong)[0] is True

    # Retry budget > 2 forces stop_no_call only
    assert TR.allowed_actions({**ctx_bank, "attempt": 3}) == {"stop_no_call"}

    # Every one of the 20 scripted failures has its expected action allowed
    assert len(SCRIPTED_FAILURES) == 20
    for case in SCRIPTED_FAILURES:
        allowed = TR.allowed_actions(case)
        for exp in case["expected"]:
            assert exp in allowed, (case["id"], exp, allowed)


class FakeTriageAndThesisLLM:
    model = "fake"

    def __init__(self, triage_replies: list[str]) -> None:
        self.triage_replies = triage_replies
        self.calls = 0

    def chat(self, system: str, user: str, **_: Any) -> ChatResult:
        self.calls += 1
        if "fixed menu" in system:
            return ChatResult("fake", "fake", self.triage_replies.pop(0), 0.05, 50, 20, {})
        th = {
            "summary": [{"text": "The engine's call is SELL.", "cite": ["S:TST:core_call"]}],
            "valuation": [{"text": "Intrinsic value is Rs 590.32.", "cite": ["V:TST:intrinsic"]}],
            "quality_and_risk": [{"text": "Risk is shown in the tables.", "cite": []}],
            "news": [{"text": "No headlines were used.", "cite": []}],
        }
        return ChatResult("fake", "fake", json.dumps(th), 0.05, 50, 20, {})


def _bad_gate2_state() -> dict[str, Any]:
    items = {k: {"value": v, "sources": ["x"], "formula": "x"}
             for k, v in (("price", 857.25), ("beta", 1.05), ("ke", 0.131))}
    a = {
        "ticker": "TST", "business_model": "bank", "valuation_date": "2026-11-27",
        "model": {"playbook": "fcff"},
        "inputs": {"items": items, "missing": [], "notes": []},
        "intrinsic_value_per_share": 590.32,
        "relative": {"value_per_share": 903.85},
        "gate2": {
            "passed": False, "warnings": [],
            "checks": [{"check": "method_fit", "status": "FAIL",
                        "detail": "bank needs residual_income, got fcff"}],
        },
        "quality": {"q": 0.67}, "veto_flags": [],
        "risk_pillars": {p: {"score": 30.0} for p in
                         ("market", "balance_sheet", "earnings_quality")},
    }
    s = from_analysis(a, 0.0)
    c = engine.core_calls({"TST": s, "P": s})["TST"]
    return {"ticker": "TST", "company": "Test Bank", "analysis": a, "signals": asdict(s),
            "core": asdict(c), "scenarios": None, "cited": {}, "trace": []}


def test_graph_triage_recovers_from_method_fit_failure() -> None:
    llm = FakeTriageAndThesisLLM([
        json.dumps({"action": "switch_playbook", "target": "residual_income",
                    "reason": "bank requires residual_income"})
    ])

    def recover(st: dict[str, Any], dec: dict[str, str]) -> dict[str, Any]:
        assert dec["action"] == "switch_playbook"
        a = json.loads(json.dumps(st["analysis"]))
        a["model"]["playbook"] = "residual_income"
        a["gate2"] = {
            "passed": True, "warnings": [],
            "checks": [{"check": "method_fit", "status": "PASS",
                        "detail": "bank -> residual_income"}],
        }
        s = from_analysis(a, -0.5)
        peer = from_analysis({**a, "ticker": "P", "intrinsic_value_per_share": 1200.0,
                              "relative": {"value_per_share": 1200.0}}, 0.5)
        c = engine.core_calls({"TST": s, "P": peer})["TST"]
        return {"analysis": a, "signals": asdict(s), "core": asdict(c)}

    out = build_graph(llm, news_client=None, triage_client=llm, triage_handler=recover).invoke(
        _bad_gate2_state()
    )
    assert out["triage_attempts"] == 1
    assert out["triage_log"][0]["action"] == "switch_playbook"
    assert out["triage_log"][0]["allowed"] is True
    assert out["call"]["final_call"] == "SELL"
    nodes = [x["node"] for x in out["trace"]]
    assert nodes[:4] == ["analyse", "triage", "news", "decide"]


def test_graph_triage_blocks_disallowed_action_with_no_call() -> None:
    st = _bad_gate2_state()
    st["analysis"]["business_model"] = "conglomerate"
    st["analysis"]["gate2"]["checks"] = [
        {"check": "method_fit", "status": "FAIL", "detail": "conglomerate: NOT COVERED (D2)"}
    ]
    llm = FakeTriageAndThesisLLM([
        json.dumps({"action": "switch_playbook", "target": "fcff",
                    "reason": "wrongly trying to value conglomerate"})
    ])
    out = build_graph(llm, news_client=None, triage_client=llm).invoke(st)
    assert out["triage_log"][0]["allowed"] is False
    assert out["triage_log"][0]["action"] == "stop_no_call"
    assert out["call"]["final_call"] == "NO CALL"
    assert any("guardrail fallback" in x for x in out["status"])
