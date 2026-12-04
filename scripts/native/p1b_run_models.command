#!/bin/bash
# P1b: run Groq, local qwen3:8b and FinBERT on the frozen headline set, then score.
# Refuses to start unless the labels are frozen. Resumable if interrupted.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p1b
{
echo "== run at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
if ! curl -s -m 3 http://127.0.0.1:11434/api/tags >/dev/null; then
  (nohup /opt/homebrew/bin/ollama serve > runs/p1b/ollama_serve.log 2>&1 &); sleep 5
fi
# Each step runs even if an earlier one stops (e.g. Groq's daily token cap); all are resumable.
[ -s runs/p1b/private/calls_finbert.jsonl ] || .venv/bin/researchdesk finbert
.venv/bin/researchdesk classify groq   || echo "groq stopped early; rerun this script to resume"
.venv/bin/researchdesk classify ollama || echo "ollama stopped early; rerun this script to resume"
.venv/bin/researchdesk score
echo "== done"
} 2>&1 | tee -a runs/p1b/run_models.log
echo "Finished. You can close this window."
