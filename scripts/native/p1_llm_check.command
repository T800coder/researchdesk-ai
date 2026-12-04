#!/bin/bash
# Checks both LLMs from the Mac: lists Groq models (key read from .env, never printed)
# and makes one tiny call to each model, recording latency. Log: runs/p1/llm_check.log
cd "$(dirname "$0")/../.." || exit 1
LOG="runs/p1/llm_check.log"; mkdir -p runs/p1
.venv/bin/python - <<'PY' 2>&1 | tee "$LOG"
import time, requests
from datetime import datetime, timezone
from researchdesk.config import load_settings
s = load_settings()
print("run at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
print("groq key present:", bool(s.groq_api_key), "| key length:", len(s.groq_api_key or ""))
if s.groq_api_key:
    h = {"Authorization": f"Bearer {s.groq_api_key}"}
    r = requests.get("https://api.groq.com/openai/v1/models", headers=h, timeout=20)
    print("groq /models status:", r.status_code)
    if r.ok:
        ids = sorted(m["id"] for m in r.json()["data"]); print("groq models:", ids)
        print("configured model listed:", s.groq_model in ids)
    t = time.perf_counter()
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=h, timeout=60,
        json={"model": s.groq_model, "temperature": 0,
              "messages": [{"role": "user", "content": "Reply with exactly the word: ok"}]})
    print(f"groq chat status: {r.status_code}  latency_s: {time.perf_counter()-t:.2f}")
    if r.ok:
        j = r.json(); print("groq reply:", j["choices"][0]["message"]["content"].strip()[:40], "| usage:", j.get("usage"))
t = time.perf_counter()
r = requests.post(f"{s.ollama_base_url}/api/chat", timeout=300, json={"model": s.ollama_model,
    "stream": False, "think": False, "options": {"temperature": 0},
    "messages": [{"role": "user", "content": "Reply with exactly the word: ok"}]})
print(f"ollama chat status: {r.status_code}  latency_s: {time.perf_counter()-t:.2f}")
if r.ok:
    j = r.json(); print("ollama reply:", j["message"]["content"].strip()[:40], "| eval_count:", j.get("eval_count"))
PY
echo "Finished. Log: $LOG"
