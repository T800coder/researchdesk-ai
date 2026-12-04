"""The report pipeline as a LangGraph state graph (DESIGN.md 5, 9, 11).

    analyse -> [NO CALL?] -> decide ------------------------------------> render
           \\-> news -> decide -> ledger -> thesis -> factcheck -> [pass] -> render
                                              ^            |
                                              +-- [fail, 1 retry] --+
                                                           [fail again] -> strip -> render

The backbone is code: the order of stages, the gate, the single retry and the LLM budget
cannot be skipped. LLM output enters only the thesis text and the bounded news score,
and the news score can only turn a BUY into a HOLD.

Every node appends one line to the trace: node, seconds, and a short summary.
"""

from __future__ import annotations

import operator
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from researchdesk.agents import factcheck as FC
from researchdesk.agents import ledger as LG
from researchdesk.agents import news as NW
from researchdesk.agents import thesis as TH
from researchdesk.agents import triage as TR
from researchdesk.decision import engine
from researchdesk.decision.signals import Signals

LLM_BUDGET = 25
MAX_THESIS_ATTEMPTS = 2


class ReportState(TypedDict, total=False):
    ticker: str
    company: str
    analysis: dict[str, Any]
    signals: dict[str, Any]
    core: dict[str, Any]
    scenarios: dict[str, float] | None
    cited: dict[str, Any]
    news: dict[str, Any] | None
    call: dict[str, Any]
    ledger: Any
    draft: dict[str, Any] | None
    thesis_attempts: int
    triage_attempts: int
    triage_accepted: bool
    triage_log: Annotated[list[dict[str, Any]], operator.add]
    feedback: str | None
    check: dict[str, Any] | None
    best_check: dict[str, Any] | None
    attempts_log: Annotated[list[dict[str, Any]], operator.add]
    final_sentences: list[dict[str, Any]]
    removed: list[dict[str, Any]]
    llm_calls: int
    tokens: int
    status: list[str]
    trace: Annotated[list[dict[str, Any]], operator.add]


def _t(node: str, t0: float, **summary: Any) -> list[dict[str, Any]]:
    return [{"node": node, "seconds": round(time.perf_counter() - t0, 3),
             "at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), **summary}]


def build_graph(
    llm_client: Any,
    news_client: Any | None,
    news_fetcher: Callable[..., dict[str, Any]] | None = None,
    triage_client: Any | None = None,
    triage_handler: Callable[[dict[str, Any], dict[str, str]], dict[str, Any]] | None = None,
) -> Any:
    """``news_fetcher(client, ticker, query, as_of)`` defaults to the live News agent."""
    fetch_news = news_fetcher or NW.run

    def analyse(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        call = s["core"]
        return {"llm_calls": 0, "tokens": 0, "thesis_attempts": 0, "triage_attempts": 0,
                "triage_accepted": False, "removed": [], "status": [], "best_check": None,
                "trace": _t("analyse", t0, core_call=call["core"])}

    def route_after_analyse(s: ReportState) -> str:
        if triage_client is not None and not s.get("triage_accepted"):
            g2 = (s.get("analysis") or {}).get("gate2") or {}
            if (not g2.get("passed", True) or g2.get("warnings")) and (
                s.get("triage_attempts", 0) < TR.MAX_TRIAGE_RETRIES
            ):
                return "triage"
        return "decide" if s["core"]["core"] == "NO CALL" else "news"

    def triage(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        attempt = s.get("triage_attempts", 0) + 1
        a = s["analysis"]
        g2 = a.get("gate2") or {}
        has_fail = not g2.get("passed", True)
        status = list(s.get("status") or [])
        if s["llm_calls"] >= LLM_BUDGET:
            status.append("LLM budget reached before gate triage")
            upd: dict[str, Any] = {
                "triage_attempts": attempt, "triage_accepted": True, "status": status,
                "triage_log": [{"attempt": attempt, "action": "stop_no_call",
                                "allowed": True, "reason": "LLM budget reached"}],
                "trace": _t("triage", t0, skipped="budget"),
            }
            if has_fail:
                upd["core"] = asdict(engine.Call(
                    s["ticker"], "NO CALL", "NO CALL", None, reasons=["LLM budget reached"]))
            return upd

        ctx = {
            "ticker": s["ticker"],
            "business_model": a.get("business_model"),
            "playbook": (a.get("model") or {}).get("playbook", "none"),
            "attempt": attempt,
            "passed": g2.get("passed", False),
            "checks": g2.get("checks", []),
            "missing": (a.get("inputs") or {}).get("missing", []),
            "notes": (a.get("inputs") or {}).get("notes", []),
        }
        rec = TR.decide(triage_client, ctx)
        calls = s["llm_calls"] + rec.attempts
        toks = s["tokens"] + (rec.prompt_tokens or 0) + (rec.completion_tokens or 0)
        if rec.ok and rec.allowed and rec.decision is not None:
            action = rec.decision["action"]
            target = rec.decision["target"]
            reason = rec.decision["reason"]
        else:
            action = "stop_no_call" if has_fail else "accept_with_lower_confidence"
            target = "gate2"
            reason = rec.guardrail_note or (rec.error or "invalid triage response")
            status.append(f"DEGRADED: triage guardrail fallback ({reason})")

        log_entry = {
            "attempt": attempt, "model": rec.model, "action": action, "target": target,
            "reason": reason, "allowed": rec.allowed, "guardrail_note": rec.guardrail_note,
        }
        out_upd: dict[str, Any] = {
            "triage_attempts": attempt, "llm_calls": calls, "tokens": toks,
            "triage_log": [log_entry], "status": status,
            "trace": _t("triage", t0, attempt=attempt, action=action, target=target,
                        allowed=rec.allowed, model=rec.model),
        }
        if action == "accept_with_lower_confidence":
            out_upd["triage_accepted"] = True
            status.append("Gate 2 warnings accepted with lower confidence by Supervisor triage")
        elif action == "stop_no_call":
            out_upd["triage_accepted"] = True
            out_upd["core"] = asdict(engine.Call(
                s["ticker"], "NO CALL", "NO CALL", None,
                reasons=[f"Supervisor triage: {reason}"]))
        elif triage_handler is not None:
            recovered = triage_handler(dict(s), {"action": action, "target": target,
                                                 "reason": reason})
            out_upd.update(recovered)
        else:
            out_upd["triage_accepted"] = True
            status.append(f"DEGRADED: no recovery handler for {action}")
            if has_fail:
                out_upd["core"] = asdict(engine.Call(
                    s["ticker"], "NO CALL", "NO CALL", None,
                    reasons=[f"no recovery handler for {action}"]))
        return out_upd

    def route_after_triage(s: ReportState) -> str:
        if (not s.get("triage_accepted")
                and s.get("triage_attempts", 0) < TR.MAX_TRIAGE_RETRIES
                and s.get("llm_calls", 0) < LLM_BUDGET):
            g2 = (s.get("analysis") or {}).get("gate2") or {}
            if not g2.get("passed", True) or g2.get("warnings"):
                return "triage"
        return "decide" if s["core"]["core"] == "NO CALL" else "news"

    def news(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if news_client is None:
            return {"news": None, "status": s["status"] + ["DEGRADED: no news model"],
                    "trace": _t("news", t0, skipped="no client")}
        try:
            n = fetch_news(news_client, s["ticker"], s["company"],
                           datetime.now(timezone.utc))
        except Exception as e:  # noqa: BLE001 - the run continues, marked DEGRADED
            return {"news": None,
                    "status": s["status"] + [f"DEGRADED: news failed ({type(e).__name__})"],
                    "trace": _t("news", t0, error=f"{type(e).__name__}: {e}")}
        return {"news": n, "llm_calls": s["llm_calls"] + n["llm_calls"],
                "tokens": s["tokens"] + n["tokens"],
                "trace": _t("news", t0, headlines=len(n["items"]),
                            about_company=n["subject_count"], score=n["score"],
                            overlay_triggered=n["overlay_triggered"],
                            llm_calls=n["llm_calls"])}

    def decide(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        c = engine.Call(**s["core"])
        n = s.get("news") or {}
        engine.apply_overlays(c, bool(n.get("overlay_triggered")))
        sig = Signals(**s["signals"])
        out = engine.call_output(c, sig, s.get("scenarios"))
        return {"call": out, "trace": _t("decide", t0, core=c.core, final=c.final,
                                         overlays=c.overlays)}

    def route_after_decide(s: ReportState) -> str:
        return "render" if s["call"]["final_call"] == "NO CALL" else "ledger"

    def ledger(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        L = LG.build(s["analysis"], s["call"], s.get("news"), s.get("cited"))
        return {"ledger": L, "trace": _t("ledger", t0, entries=len(L.entries))}

    def thesis(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        if s["llm_calls"] >= LLM_BUDGET:
            return {"draft": None, "thesis_attempts": s["thesis_attempts"] + 1,
                    "status": s["status"] + ["LLM budget reached before the thesis"],
                    "trace": _t("thesis", t0, skipped="budget")}
        d = TH.write(llm_client, s["company"], s["call"], s["ledger"], s.get("feedback"))
        return {"draft": {"thesis": d.thesis.model_dump() if d.thesis else None,
                          "error": d.error, "model": d.model, "latency_s": d.latency_s},
                "thesis_attempts": s["thesis_attempts"] + 1,
                "llm_calls": s["llm_calls"] + 1,
                "tokens": s["tokens"] + d.prompt_tokens + d.completion_tokens,
                "trace": _t("thesis", t0, attempt=s["thesis_attempts"] + 1,
                            parsed=d.thesis is not None, model=d.model,
                            tokens=d.prompt_tokens + d.completion_tokens)}

    def factcheck(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        d = s.get("draft") or {}
        th = d.get("thesis")
        if th is None:
            fb = f"Your reply could not be parsed: {d.get('error')}"
            return {"check": {"passed": False, "parsed": False}, "feedback": fb,
                    "attempts_log": [{"attempt": s["thesis_attempts"], "parsed": False,
                                      "error": d.get("error")}],
                    "trace": _t("factcheck", t0, parsed=False)}
        sents = [(sec, x["text"], x["cite"]) for sec in TH.SECTIONS for x in th[sec]]
        res = FC.check([(t, c) for _, t, c in sents], s["ledger"])
        rows = [{"section": sec, "text": r.text, "cite": r.cites, "ok": r.ok,
                 "problems": r.problems} for (sec, _, _), r in zip(sents, res.sentences,
                                                                    strict=True)]
        missing = [sec for sec in TH.SECTIONS if not th[sec]]
        passed = res.passed and not missing
        fb_parts = [FC.feedback(res)] if not res.passed else []
        if missing:
            fb_parts.append("Missing sections (each needs 2 to 4 sentences): "
                            + ", ".join(missing))
        chk = {"passed": passed, "parsed": True, "sentences": rows,
               "missing_sections": missing, "numbers_checked": res.numbers_checked()}
        return {"check": chk, "best_check": chk,
                "attempts_log": [{"attempt": s["thesis_attempts"], "parsed": True,
                                  "passed": passed, "sentences": len(rows),
                                  "missing_sections": missing,
                                  "failed": [r for r in rows if not r["ok"]]}],
                "feedback": "\n".join(fb_parts) or None,
                "trace": _t("factcheck", t0, passed=passed, sentences=len(rows),
                            missing_sections=missing,
                            failed=len(res.failures), numbers=res.numbers_checked())}

    def route_after_check(s: ReportState) -> str:
        if (s.get("check") or {}).get("passed"):
            return "finalise"
        if s["thesis_attempts"] < MAX_THESIS_ATTEMPTS and s["llm_calls"] < LLM_BUDGET:
            return "thesis"
        return "finalise"

    def finalise(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        # Use the latest draft that parsed: an unparseable retry never discards an
        # earlier draft whose failing sentences can simply be removed.
        chk = s.get("check") or {}
        if not chk.get("parsed"):
            chk = s.get("best_check") or chk
        rows = chk.get("sentences", [])
        keep = [r for r in rows if r["ok"]]
        removed = [r for r in rows if not r["ok"]]
        status = list(s["status"])
        if not rows:
            status.append("thesis unavailable: no parseable draft")
        return {"final_sentences": keep, "removed": removed, "status": status,
                "trace": _t("finalise", t0, kept=len(keep), removed=len(removed))}

    def render(s: ReportState) -> dict[str, Any]:
        t0 = time.perf_counter()
        return {"trace": _t("render", t0)}

    g = StateGraph(ReportState)
    for name, fn in (("analyse", analyse), ("triage", triage), ("news", news),
                     ("decide", decide), ("ledger", ledger), ("thesis", thesis),
                     ("factcheck", factcheck), ("finalise", finalise), ("render", render)):
        # LangGraph's overloads cannot infer the node type from a loop variable.
        g.add_node(name, fn)  # type: ignore[call-overload]
    g.add_edge(START, "analyse")
    g.add_conditional_edges("analyse", route_after_analyse, ["triage", "decide", "news"])
    g.add_conditional_edges("triage", route_after_triage, ["triage", "decide", "news"])
    g.add_edge("news", "decide")
    g.add_conditional_edges("decide", route_after_decide, ["render", "ledger"])
    g.add_edge("ledger", "thesis")
    g.add_edge("thesis", "factcheck")
    g.add_conditional_edges("factcheck", route_after_check, ["thesis", "finalise"])
    g.add_edge("finalise", "render")
    g.add_edge("render", END)
    return g.compile()
