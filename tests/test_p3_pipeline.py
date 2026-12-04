"""Tests for quality, momentum, risk pillars, signals, the decision engine, the ledger,
Gate 3, the fact-check evaluation and the report graph (with a fake LLM). Synthetic data.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date, timedelta
from typing import Any

import pytest

from researchdesk.agents import factcheck as FC
from researchdesk.agents import ledger as LG
from researchdesk.agents import news as NW
from researchdesk.analytics import momentum, quality, risk
from researchdesk.decision import engine
from researchdesk.decision.signals import from_analysis
from researchdesk.eval.factcheck import evaluate
from researchdesk.graph.build import build_graph

# ------------------------------------------------------------------ quality


def _h() -> dict[str, dict[str, float]]:
    ys = ["2024-03-31", "2025-03-31", "2026-03-31"]
    v = {
        "net_profit": [100, 120, 150], "total_assets": [1000, 1100, 1200],
        "cash_from_operations": [110, 130, 170], "borrowings": [100, 90, 80],
        "adjusted_shares": [10, 10, 10], "revenue": [800, 900, 1050],
        "profit_before_tax": [130, 160, 200], "interest_expense": [5, 5, 5],
        "other_income": [10, 10, 10], "depreciation": [20, 20, 20],
    }
    return {k: dict(zip(ys, vals, strict=True)) for k, vals in v.items()}


def test_piotroski_all_available_tests_pass() -> None:
    f = quality.piotroski(_h(), "2024-03-31", "2025-03-31", "2026-03-31")
    assert f.tests["current_ratio_up"] is None
    assert f.available == 8 and f.passed == 8
    assert f.scaled == pytest.approx(9.0)


def test_accruals_and_bank_roa() -> None:
    h = _h()
    assert quality.accruals_ratio(h, "2025-03-31", "2026-03-31") == pytest.approx(-20 / 1150)
    assert quality.bank_roa(h, "2025-03-31", "2026-03-31") == pytest.approx(150 / 1150)


def test_q_signals() -> None:
    f = quality.FScore({"a": True, "b": False, "c": None})
    q, parts = quality.q_non_financial(f, 0.20, 0.12)
    assert parts == {"f_score": pytest.approx(0.0), "roic_minus_wacc": pytest.approx(0.8)}
    assert q == pytest.approx(0.4)
    qb, pb = quality.q_bank(0.02, -0.002, 0.08)
    assert pb == {"roa": pytest.approx(1.0), "gnpa_trend": pytest.approx(0.4),
                  "capital_buffer": pytest.approx(1.0)}
    assert qb == pytest.approx(0.8)


# ------------------------------------------------------------------ momentum and risk


def test_momentum() -> None:
    d0 = date(2025, 1, 1)
    closes = [(d0 + timedelta(days=i), 100.0 + i) for i in range(300)]
    as_of = closes[-1][0]
    assert momentum.raw_momentum(closes, as_of) == pytest.approx(
        closes[-22][1] / closes[-253][1] - 1)
    m = momentum.m_signals({"a": 0.1, "b": 0.2, "c": 0.3})
    assert m["b"] == pytest.approx(0.0)
    assert m["c"] == pytest.approx(0.5) and m["a"] == pytest.approx(-0.5)


def test_risk_scale_and_pillars() -> None:
    assert risk.scale(0.30, 0.15, 0.45) == pytest.approx(50.0)
    assert risk.scale(0.90, 0.15, 0.45) == pytest.approx(100.0)
    assert risk.scale(0.85, 0.85, 0.50) == pytest.approx(0.0)      # reversed anchors
    assert risk.scale(None, 0, 1) is None
    p = risk.balance_sheet_non_financial(-500.0, 1000.0, 900.0, 0.0, 1300.0, 1000.0)
    assert p["measures"] == {"net_debt_to_ebitda": 0.0, "interest_cover": 0.0,
                             "cfo_to_pat": 0.0}
    R, missing = risk.combine({"a": {"score": 20.0}, "b": {"score": None},
                               "c": {"score": 40.0}})
    assert pytest.approx(0.30) == R and missing == ["b"]


# ------------------------------------------------------------------ signals and engine


def _analysis(t: str, price: float, intrinsic: float, rel: float, q: float,
              passed: bool = True, vetoes: list[str] | None = None) -> dict[str, Any]:
    items = {k: {"value": v} for k, v in (("price", price), ("beta", 1.0), ("ke", 0.12))}
    return {"ticker": t, "business_model": "non_financial", "inputs": {"items": items},
            "intrinsic_value_per_share": intrinsic,
            "relative": {"value_per_share": rel}, "gate2": {"passed": passed,
                                                           "warnings": []},
            "quality": {"q": q}, "veto_flags": vetoes or [],
            "risk_pillars": {p: {"score": 30.0} for p in
                             ("market", "balance_sheet", "earnings_quality")}}


def test_signal_definitions() -> None:
    s = from_analysis(_analysis("A", 100.0, 130.0, 120.0, 0.5), 0.2)
    assert s.blended == pytest.approx(0.7 * 130 + 0.3 * 120)
    assert s.mos == pytest.approx(127.0 / 100 - 1)
    assert pytest.approx(0.27 / 0.30) == s.V
    assert pytest.approx(0.30) == s.R
    assert s.completeness == pytest.approx(1.0)
    assert s.k_parts["method_agreement"] == pytest.approx(1 - (10 / 130) / 0.40)
    assert pytest.approx(sum(s.k_parts.values()) / 4) == s.K


def test_engine_rules() -> None:
    uni = {
        "BUYME": from_analysis(_analysis("BUYME", 100, 150, 150, 0.9), 0.5),
        "MID1": from_analysis(_analysis("MID1", 100, 100, 100, 0.0), 0.0),
        "MID2": from_analysis(_analysis("MID2", 100, 101, 100, 0.0), 0.0),
        "MID3": from_analysis(_analysis("MID3", 100, 99, 100, 0.0), 0.0),
        "SELLME": from_analysis(_analysis("SELLME", 100, 60, 60, -0.9), -0.5),
        "VETO": from_analysis(_analysis("VETO", 100, 160, 160, 0.9, vetoes=["x"]), 0.5),
        "FAIL": from_analysis(_analysis("FAIL", 100, 160, 160, 0.9, passed=False), 0.5),
    }
    c = engine.core_calls(uni)
    assert c["FAIL"].core == "NO CALL"
    assert c["VETO"].core == "HOLD" and "veto" in " ".join(c["VETO"].reasons)
    assert c["BUYME"].core == "BUY"
    assert c["SELLME"].core == "SELL"
    assert {c[t].core for t in ("MID1", "MID2", "MID3")} == {"HOLD"}
    assert c["BUYME"].universe_size == 6
    assert engine.fifth_size(6) == 2


def test_overlay_only_conservative() -> None:
    buy = engine.Call("A", "BUY", "BUY", 0.5)
    engine.apply_overlays(buy, True)
    assert buy.final == "HOLD" and buy.core == "BUY"
    sell = engine.Call("B", "SELL", "SELL", -0.5)
    engine.apply_overlays(sell, True)
    assert sell.final == "SELL"


def test_completeness_rule() -> None:
    a = _analysis("A", 100, 150, 150, 0.9)
    a["risk_pillars"] = {}
    a["quality"] = None
    s = from_analysis(a, None)
    assert s.completeness == pytest.approx(0.5)
    c = engine.core_calls({"A": s, "B": from_analysis(_analysis("B", 1, 1, 1, 0), 0)})
    assert c["A"].core == "NO CALL" and "below 70%" in c["A"].reasons[0]


# ------------------------------------------------------------------ ledger and Gate 3


def _ledger() -> LG.Ledger:
    L = LG.Ledger("TST")
    for e in (LG.Entry("C:TST:ke", "Cost of equity", 0.12147, "ratio", "x"),
              LG.Entry("M:TST:price", "Share price", 1151.3, "INR", "x"),
              LG.Entry("V:TST:intrinsic", "Intrinsic value per share", 1329.26, "INR", "x"),
              LG.Entry("C:TST:beta", "Beta", 0.8831, "beta", "x"),
              LG.Entry("S:TST:mos", "Margin of safety", -0.311, "ratio", "x"),
              LG.Entry("C:TST:rev", "Revenue", 178650.0, "INR_cr", "x"),
              LG.Entry("S:TST:core_call", "Core call", None, "text", "x", "HOLD")):
        L.add(e)
    return L


@pytest.mark.parametrize("text,cites,ok", [
    ("Cost of equity is 12.1%.", ["C:TST:ke"], True),
    ("Cost of equity is 12%.", ["C:TST:ke"], True),
    ("Cost of equity is 13.1%.", ["C:TST:ke"], False),
    ("The price is Rs 1,151.30 against a value of Rs 1,329.", ["M:TST:price",
                                                                "V:TST:intrinsic"], True),
    ("The value is Rs 1,329.", ["M:TST:price"], False),            # number not in cites
    ("Beta of 0.9 over 5 years.", ["C:TST:beta"], True),
    ("A discount of 31.1% to value.", ["S:TST:mos"], True),
    ("Margin of safety is +31.1%.", ["S:TST:mos"], False),         # written sign must match
    ("Revenue was Rs 178,650 Cr in FY2026.", ["C:TST:rev"], True),
    ("The call is HOLD.", ["S:TST:core_call"], True),
    ("The call is HOLD.", ["S:TST:nope"], False),                  # unknown ID
])
def test_gate3_sentences(text: str, cites: list[str], ok: bool) -> None:
    assert FC.check_sentence(text, cites, _ledger()).ok is ok


def test_factcheck_eval_on_synthetic_ledger() -> None:
    r = evaluate([_ledger()], n_planted=50)
    assert r.false_alarms == 0
    assert r.planted == 50
    assert r.caught_rate >= 0.95


# ------------------------------------------------------------------ news aggregation


def test_news_aggregate_and_overlay() -> None:
    from datetime import datetime, timezone
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    items = [
        {"id": "N:1", "published": "2026-11-30T00:00:00+00:00",
         "prediction": {"subject": "yes", "effect": "negative", "materiality": "3"}},
        {"id": "N:2", "published": "2026-10-31T00:00:00+00:00",
         "prediction": {"subject": "yes", "effect": "positive", "materiality": "3"}},
        {"id": "N:3", "published": "2026-11-30T00:00:00+00:00",
         "prediction": {"subject": "no", "effect": "positive", "materiality": "3"}},
        {"id": "N:4", "published": "2026-11-29T00:00:00+00:00", "prediction": None},
    ]
    a = NW.aggregate(items, now)
    assert a["subject_count"] == 2
    assert a["score"] == pytest.approx((-1.0 + 0.5) / 1.5)
    assert a["overlay_trigger_ids"] == ["N:1"]


# ------------------------------------------------------------------ graph with a fake LLM


class FakeLLM:
    """Returns a draft with one bad number first, then a clean draft."""

    model = "fake"

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, system: str, user: str, **_: Any) -> Any:
        self.calls += 1
        bad = "The value is Rs 9,999." if self.calls == 1 else "The value is Rs 1,329."
        th = {"summary": [{"text": "The engine's call is HOLD.",
                           "cite": ["S:TST:core_call"]}],
              "valuation": [{"text": bad, "cite": ["V:TST:intrinsic"]}],
              "quality_and_risk": [{"text": "Risk is described in the tables.",
                                    "cite": []}],
              "news": [{"text": "No headlines were used.", "cite": []}]}

        class R:
            text = json.dumps(th)
            latency_s = 0.01
            prompt_tokens = 10
            completion_tokens = 5
            model = "fake"
        return R()


def _state() -> dict[str, Any]:
    a = _analysis("TST", 1151.3, 1329.26, 1329.26, 0.1)
    a["inputs"]["items"]["price"] = {"value": 1151.3, "sources": ["x"], "formula": "x"}
    a["valuation_date"] = "2026-11-27"
    a["model"] = {"playbook": "fcff"}
    s = from_analysis(a, 0.0)
    calls = engine.core_calls({"TST": s, "B": from_analysis(_analysis("B", 1, 1, 1, 0), 0)})
    return {"ticker": "TST", "company": "Test Co", "analysis": a, "signals": asdict(s),
            "core": asdict(calls["TST"]), "scenarios": None, "cited": {}, "trace": []}


def test_graph_retries_then_passes() -> None:
    llm = FakeLLM()
    g = build_graph(llm, news_client=object(),
                    news_fetcher=lambda c, t, q, d: {"items": [], "score": None,
                                                     "subject_count": 0,
                                                     "overlay_triggered": False,
                                                     "llm_calls": 0, "tokens": 0,
                                                     "unclassified": 0})
    out = g.invoke(_state())
    assert llm.calls == 2
    assert out["check"]["passed"] is True
    assert out["removed"] == []
    nodes = [x["node"] for x in out["trace"]]
    assert nodes.count("thesis") == 2 and nodes[-1] == "render"


def test_graph_strips_after_second_failure() -> None:
    class AlwaysBad(FakeLLM):
        def chat(self, system: str, user: str, **kw: Any) -> Any:
            self.calls = 0
            return super().chat(system, user, **kw)
    out = build_graph(AlwaysBad(), news_client=None).invoke(_state())
    assert out["thesis_attempts"] == 2
    assert [r["text"] for r in out["removed"]] == ["The value is Rs 9,999."]
    assert all(r["ok"] for r in out["final_sentences"])
    assert any("DEGRADED" in x for x in out["status"])


def test_graph_no_call_skips_llm() -> None:
    st = _state()
    st["core"] = asdict(engine.Call("TST", "NO CALL", "NO CALL", None, reasons=["x"]))
    llm = FakeLLM()
    out = build_graph(llm, news_client=None).invoke(st)
    assert llm.calls == 0
    assert out["call"]["final_call"] == "NO CALL"


def test_unparseable_retry_keeps_the_first_parsed_draft() -> None:
    class ThenGarbage(FakeLLM):
        def chat(self, system: str, user: str, **kw: Any) -> Any:
            if self.calls == 1:
                self.calls += 1

                class R:
                    text = "not json"
                    latency_s = 0.01
                    prompt_tokens = 1
                    completion_tokens = 1
                    model = "fake"
                return R()
            return super().chat(system, user, **kw)
    out = build_graph(ThenGarbage(), news_client=None).invoke(_state())
    assert out["thesis_attempts"] == 2
    assert [r["text"] for r in out["final_sentences"]] == [
        "The engine's call is HOLD.", "Risk is described in the tables.",
        "No headlines were used."]
    assert [r["text"] for r in out["removed"]] == ["The value is Rs 9,999."]
    assert [x["parsed"] for x in out["attempts_log"]] == [True, False]


def test_thesis_sections_are_optional() -> None:
    from researchdesk.agents import thesis as TH
    th = TH.parse('{"summary": [{"text": "x", "cite": []}]}')
    assert th.news == [] and len(th.sentences()) == 1


@pytest.mark.parametrize("text,cites,ok", [
    ("Margin of safety is –31.1%.", ["S:TST:mos"], True),             # en dash minus
    ("Expected 12‑month return of 31.1%.", ["S:TST:mos"], True),      # non-breaking -
    ("Headlines (cite N:TST:2026-11-29:10) were neutral.", [], True),        # inline ID
    ("Year-1 growth and year 1 margin: 12.1%.", ["C:TST:ke"], True),
    ("Margin of safety is 13%.", ["S:TST:mos"], False),
    ("Several regulatory pieces reported a substantial rise in US H\u20111B approvals.", [], True),
    ("H-1B approvals, COVID-19 effects and Tier-1 capital in FY26 and FY25-26.", [], True),
    ("Growth dropped to sub-10%.", [], False),
    ("Valuation sits at sub-10x.", [], False),
    ("The stock sits in the top-5.", [], False),
    ("The price is Rs\u202f1,151.30.", ["M:TST:price"], True),
    ("The price is Rs\u202f1,151.39.", ["M:TST:price"], True),
    ("The price is Rs\u202f1,151.30.", ["V:TST:intrinsic"], False),
])
def test_gate3_text_conventions(text: str, cites: list[str], ok: bool) -> None:
    assert FC.check_sentence(text, cites, _ledger()).ok is ok


def test_extract_numbers_parses_decimals_with_commas() -> None:
    nums = FC.extract_numbers("From Rs\u202f1,108.93 to Rs 1,774.76.")
    assert [(n.value, n.decimals) for n in nums] == [(1108.93, 2), (1774.76, 2)]


def test_ledger_has_rule_thresholds() -> None:
    st = _state()
    call = {"core_call": "HOLD", "final_call": "HOLD", "signals": {}, "reasons": [],
            "overlays": []}
    L = LG.build(st["analysis"], call, None)
    s = "SELL needs a margin of safety at or below -10%."
    assert FC.check_sentence(s, ["S:TST:rule_mos_sell"], L).ok


def test_missing_sections_trigger_the_retry() -> None:
    class ShortThenFull(FakeLLM):
        def chat(self, system: str, user: str, **kw: Any) -> Any:
            self.calls += 1
            th: dict[str, Any] = {"summary": [{"text": "The engine's call is HOLD.",
                                               "cite": ["S:TST:core_call"]}]}
            if self.calls > 1:
                for sec in ("valuation", "quality_and_risk", "news"):
                    th[sec] = [{"text": "The call is HOLD.", "cite": ["S:TST:core_call"]}]

            class R:
                text = json.dumps(th)
                latency_s = 0.01
                prompt_tokens = 1
                completion_tokens = 1
                model = "fake"
            return R()
    llm = ShortThenFull()
    out = build_graph(llm, news_client=None).invoke(_state())
    assert llm.calls == 2
    assert out["attempts_log"][0]["missing_sections"] == ["valuation", "quality_and_risk",
                                                          "news"]
    assert out["check"]["passed"] is True and len(out["final_sentences"]) == 4


def test_number_words_are_claims() -> None:
    L = _ledger()
    L.add(LG.Entry("S:TST:news_count", "Headlines", 12.0, "count", "x"))
    L.add(LG.Entry("S:TST:f_score", "Piotroski F-score, scaled to a nine-point scale", 6.8,
                   "score", "x"))
    assert FC.check_sentence("Twelve headlines appeared.", ["S:TST:news_count"], L).ok
    assert not FC.check_sentence("Fifteen headlines appeared.", ["S:TST:news_count"], L).ok
    assert FC.check_sentence("It sits in the bottom fifth over two years.", [], L).ok
    assert FC.check_sentence("Piotroski F-score, scaled to a nine-point scale is 6.8.",
                             ["S:TST:f_score"], L).ok
    assert not FC.check_sentence("Piotroski F-score is nine points.", ["S:TST:f_score"], L).ok


def test_render_cleans_inline_ids() -> None:
    from researchdesk.ui.report import clean
    L = _ledger()
    assert clean("Ke is 12.1% (cite C:TST:ke).", L) == "Ke is 12.1%."
    assert clean("Ke is 12.1% (ke, price).", L) == "Ke is 12.1%."
    assert clean("Ke (the hurdle) is 12.1%.", L) == "Ke (the hurdle) is 12.1%."


def test_computed_change_conditions() -> None:
    sig = from_analysis(_analysis("A", 100.0, 80.0, 80.0, 0.0), 0.0)
    c = engine.Call("A", "SELL", "SELL", -0.3, 3, 3, [], [], {}, 0.1)
    out = engine.call_output(c, sig, None)
    lines = out["what_would_change_the_call"]
    assert lines[0].startswith("SELL lapses if the price falls below 88.89")
    assert "BUY needs the price at or below 72.73" in lines[1]
