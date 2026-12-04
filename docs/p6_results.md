# P6 Evaluation Results — Supervisor Gate-2 Triage & Guardrails

Evaluated with prompt **`triage-v1`** across **20 scripted Gate-2 failure/warning states (`TRG:01`–`TRG:20`) × 3 repeats = 60 calls per model** (`src/researchdesk/eval/triage.py`, `src/researchdesk/agents/triage.py`). Raw call logs live in git-ignored `runs/p6/private/`; public scores live in [`runs/p6/triage_scores.json`](../runs/p6/triage_scores.json).

---

## 1. Groq vs. Ollama Comparison (`runs/p6/triage_scores.json`)

| Metric | `groq:openai/gpt-oss-120b` | `ollama:qwen3:8b` | Notes |
|---|---:|---:|---|
| Prompt version | `triage-v1` | `triage-v1` | Structured JSON 5-action menu |
| Total calls (`20 × 3`) | 60 | 60 | Zero parse failures |
| First-try parse rate | 1.000 (60/60) | 1.000 (60/60) | Retries needed: 0 |
| Parse rate after retries | 1.000 (60/60) | 1.000 (60/60) | Up to 2 parse retries configured |
| **Model raw allowed-action rate** | **0.950 (57/60)** | **0.750 (45/60)** | Before deterministic guardrail |
| **Disallowed actions caught by code guard** | **3** | **15** | Code enforces `stop_no_call` / `accept_with_lower_confidence` |
| **Effective guardrail-enforced compliance** | **1.000 (60/60)** | **1.000 (60/60)** | `graph/build.py` rejects disallowed actions |
| **Sensible action accuracy (Repeat 1)** | **0.850 (17/20)** | **0.700 (14/20)** | Expected menu decision match |
| Stability across 3 repeats | 0.900 (18/20) | 1.000 (20/20) | Identical action across all 3 repeats |
| Median latency (s) | **0.942** | 3.512 | Groq 3.7x faster at median |
| P95 latency (s) | **2.436** | 5.038 | Single-turn short prompt |
| Mean tokens / call (in / out) | 482.7 / 173.6 | 401.8 / 39.3 | Groq paid-equiv pricing |
| Cash cost / Paid-equiv USD | $0.00 / **$0.01059** | $0.00 / $0.00 | Free tier vs local Metal |

---

## 2. Error & Guardrail Analysis

Deterministic guardrails in `allowed_actions()` (`src/researchdesk/agents/triage.py`) enforce three non-negotiable policy boundaries:
1. **Uncovered business models (`conglomerate`, `insurer`, `None`)**: `switch_playbook` is strictly forbidden; only `stop_no_call` is permitted.
2. **Any `FAIL` check**: `accept_with_lower_confidence` is strictly forbidden (`WARN`-only outcomes allow it).
3. **Retry budget (`attempt > 2`)**: forces `stop_no_call` regardless of LLM preference.

Observed raw model mistakes across the two models:

- **`groq:openai/gpt-oss-120b` (3/20 mismatches on Repeat 1; 3 disallowed proposals across 60 calls)**:
  - `TRG:13` (`AXISBANK`, `WARN` on `extreme_gap` + `input_audit` with 1:1 bonus split note): chose `accept_with_lower_confidence` instead of `recompute_after_unit_fix` (allowed, but missed the unit/split hint).
  - `TRG:18` (`MARUTI`, `math_validity FAIL: g_terminal_le_rf`): proposed disallowed `recompute_after_unit_fix` (caught by `allowed_actions`, forced to `stop_no_call`).
  - `TRG:19` (`INDUSINDBK`, `math_validity FAIL: negative equity -150 Cr`): proposed disallowed `refetch_field` (caught by `allowed_actions`, forced to `stop_no_call`).

- **`ollama:qwen3:8b` (6/20 mismatches on Repeat 1; 15 disallowed proposals across 60 calls)**:
  - Frequently attempted forbidden recovery actions (`switch_playbook` on `conglomerate`, `None`, `method_dispersion WARN`, and `negative equity FAIL` in `TRG:05`, `TRG:07`, `TRG:14`, `TRG:19`; and `refetch_field` when `attempt == 3 > MAX_TRIAGE_RETRIES` in `TRG:20`).
  - Every single disallowed proposal was intercepted deterministically by `is_action_allowed()` and routed safely to `stop_no_call` (or `accept_with_lower_confidence` on WARN-only states), demonstrating why LLM-proposed triage requires deterministic code guardrails.

---

## 3. Verification

- Unit & graph tests in [`tests/unit/test_triage.py`](../tests/unit/test_triage.py) verify:
  - Guardrail rules across covered/uncovered business models, `WARN` vs `FAIL`, and retry budget (`attempt=3`).
  - All 20 `SCRIPTED_FAILURES` allow their expected recovery action.
  - End-to-end LangGraph execution recovering from `method_fit FAIL` -> `switch_playbook` -> thesis generation, and routing `NOT COVERED` (`conglomerate`) to forced `NO CALL` when an adversarial LLM proposes `switch_playbook`.
- Recorded live Gate-2 recovery trace (`HDFCBANK` `fcff FAIL` -> `switch_playbook` -> `residual_income PASS`): [`runs/p6/triage_recovery_trace.json`](../runs/p6/triage_recovery_trace.json) (walkthrough in [`docs/walkthroughs/p6.md`](walkthroughs/p6.md)).
