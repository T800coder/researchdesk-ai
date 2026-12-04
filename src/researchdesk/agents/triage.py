"""Supervisor Gate 2 triage agent (DESIGN.md 9.2, 10.2, 14.1).

When Gate 2 (Valuation Tester) returns FAIL or WARN, the Supervisor chooses from a fixed
five-action menu through a typed Pydantic schema:
  - refetch_field
  - recompute_after_unit_fix
  - switch_playbook           (method_fit failures on covered business models only)
  - accept_with_lower_confidence   (WARN-only outcomes; never allowed on FAIL)
  - stop_no_call

Code enforces the guardrails, retry limit (at most 2 per gate), and LLM call budget.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError, field_validator

from researchdesk.analytics.tester import NOT_COVERED, PLAYBOOK

PROMPT_VERSION = "triage-v1"
MAX_TRIAGE_RETRIES = 2
ACTIONS = (
    "refetch_field",
    "recompute_after_unit_fix",
    "switch_playbook",
    "accept_with_lower_confidence",
    "stop_no_call",
)

SYSTEM_PROMPT = """You are the Supervisor deciding how to triage a Gate 2 (Valuation Tester)
FAIL or WARN in an equity research pipeline.

Choose EXACTLY ONE action from this fixed menu:
1. "refetch_field": a required input field is missing, statements are older than 15 months,
   or identity/corporate-action checks failed and need re-fetching.
2. "recompute_after_unit_fix": unknown/mixed units or a clear unit/share-scale mismatch
   caused input_sanity or math_validity/input_audit failure and can be normalised and rerun.
3. "switch_playbook": ONLY for method_fit FAIL when the company IS covered
   (non_financial -> fcff, bank or nbfc -> residual_income). NEVER pick this for
   insurer, conglomerate, or unknown business models, and NEVER when method_fit passed.
4. "accept_with_lower_confidence": ONLY when Gate 2 has NO FAIL checks (WARN only, such as
   terminal_value_share, implied_multiple, extreme_gap with clean input_audit, or
   method_dispersion). NEVER pick this when any check is FAIL.
5. "stop_no_call": the company is NOT COVERED (insurer, conglomerate, unknown), math
   constraints cannot hold, or retries are exhausted / data is unfixable.

Reply with only a JSON object:
{"action": "<one of the 5 actions>", "target": "<check or field or playbook>",
 "reason": "<one concise sentence>"}"""


class TriageDecision(BaseModel):
    action: Literal[
        "refetch_field",
        "recompute_after_unit_fix",
        "switch_playbook",
        "accept_with_lower_confidence",
        "stop_no_call",
    ]
    target: str
    reason: str

    @field_validator("action", mode="before")
    @classmethod
    def _norm_action(cls, v: Any) -> str:
        return str(v).strip().lower()


JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "target": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["action", "target", "reason"],
}


@dataclass
class TriageRecord:
    model: str
    ok: bool
    attempts: int
    decision: dict[str, str] | None
    allowed: bool
    guardrail_note: str
    latency_s: float
    prompt_tokens: int | None
    completion_tokens: int | None
    error: str | None
    raw: list[str]


def parse(text: str) -> TriageDecision:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in response")
    return TriageDecision.model_validate(json.loads(text[start:end + 1]))


def allowed_actions(ctx: dict[str, Any]) -> set[str]:
    """Deterministic menu guardrail: which actions code permits for this Gate 2 state."""
    checks = ctx.get("checks", [])
    fails = {c["check"]: c["detail"] for c in checks if c["status"] == "FAIL"}
    warns = {c["check"]: c["detail"] for c in checks if c["status"] == "WARN"}
    bm = ctx.get("business_model")
    covered = bm in PLAYBOOK
    attempt = int(ctx.get("attempt", 1))

    if attempt > MAX_TRIAGE_RETRIES:
        return {"stop_no_call"}

    if not fails and warns:
        # WARN-only: accept_with_lower_confidence always valid; unit fix allowed on input_audit
        allowed = {"accept_with_lower_confidence", "stop_no_call"}
        if "input_audit" in warns:
            allowed.add("recompute_after_unit_fix")
        return allowed

    if not fails and not warns:
        return {"accept_with_lower_confidence"}

    # At least one FAIL check
    allowed = {"stop_no_call"}
    if not covered or bm in NOT_COVERED:
        return allowed
    if "method_fit" in fails and covered:
        allowed.add("switch_playbook")
    detail_blob = " ".join(fails.values()).lower()
    if "input_sanity" in fails:
        if "unit" in detail_blob:
            allowed.add("recompute_after_unit_fix")
        if any(w in detail_blob for w in ("missing", "old", "identity", "stale", "limit")):
            allowed.add("refetch_field")
    if "math_validity" in fails and "unit" in detail_blob:
        allowed.add("recompute_after_unit_fix")
    if "math_validity" in fails and "missing" in detail_blob:
        allowed.add("refetch_field")
    return allowed


def is_action_allowed(action: str, ctx: dict[str, Any]) -> tuple[bool, str]:
    allowed = allowed_actions(ctx)
    if action in allowed:
        return True, "ok"
    return False, f"action {action!r} disallowed for state; allowed={sorted(allowed)}"


def user_message(ctx: dict[str, Any]) -> str:
    lines = [
        f"Ticker: {ctx['ticker']}",
        f"Business model: {ctx.get('business_model')}",
        f"Attempt: {ctx.get('attempt', 1)} of {MAX_TRIAGE_RETRIES}",
        f"Current playbook: {ctx.get('playbook')}",
        f"Gate 2 passed: {ctx.get('passed')}",
        "Checks:",
    ]
    for c in ctx.get("checks", []):
        lines.append(f"  - {c['check']}: {c['status']} ({c['detail']})")
    if ctx.get("missing"):
        lines.append("Missing inputs: " + "; ".join(ctx["missing"]))
    if ctx.get("notes"):
        lines.append("Notes: " + "; ".join(ctx["notes"]))
    return "\n".join(lines)


def decide(client: Any, ctx: dict[str, Any], max_parse_retries: int = 2) -> TriageRecord:
    raw: list[str] = []
    latency, pt, ct = 0.0, 0, 0
    last_err = None
    msg = user_message(ctx)
    for attempt in range(1, max_parse_retries + 2):
        kwargs: dict[str, Any] = (
            {"json_schema": JSON_SCHEMA}
            if client.__class__.__name__ == "OllamaClient"
            else {"est_tokens": 900}
        )
        res = client.chat(SYSTEM_PROMPT, msg, **kwargs)
        raw.append(res.text)
        latency += res.latency_s
        pt += res.prompt_tokens or 0
        ct += res.completion_tokens or 0
        try:
            d = parse(res.text)
            ok_guard, note = is_action_allowed(d.action, ctx)
            return TriageRecord(
                res.model, True, attempt, d.model_dump(), ok_guard, note,
                round(latency, 3), pt, ct, None, raw,
            )
        except (ValueError, ValidationError, json.JSONDecodeError) as exc:
            last_err = f"{type(exc).__name__}: {str(exc)[:200]}"
    return TriageRecord(
        getattr(client, "model", "?"), False, max_parse_retries + 1, None,
        False, "unparseable triage output", round(latency, 3), pt, ct, last_err, raw,
    )
