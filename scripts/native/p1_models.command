#!/bin/bash
# P1/P1b model setup. Runs natively on macOS (double-click in Finder).
# Records the Mac's memory, starts Ollama, pulls the local model chosen by memory (D20),
# installs the NLP extras, and downloads FinBERT and the embedding model into the HF cache.
cd "$(dirname "$0")/../.." || exit 1
LOG="runs/p1/models_native.log"; mkdir -p runs/p1
{
echo "== run at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
MEM=$(sysctl -n hw.memsize); GB=$((MEM/1073741824))
echo "chip: $(sysctl -n machdep.cpu.brand_string)  memory_gb: $GB"
if [ "$GB" -ge 16 ]; then MODEL="qwen3:8b"; else MODEL="qwen3:4b"; fi
echo "D20 local model: $MODEL"
if ! curl -s -m 3 http://127.0.0.1:11434/api/tags >/dev/null; then
  (nohup /opt/homebrew/bin/ollama serve > runs/p1/ollama_serve.log 2>&1 &); sleep 5
fi
/opt/homebrew/bin/ollama pull "$MODEL" && /opt/homebrew/bin/ollama list
echo "== smoke test"
/opt/homebrew/bin/ollama run "$MODEL" "Reply with exactly: ok" --think=false 2>&1 | tail -2
echo "== nlp extras"
.venv/bin/python -m pip install -q "torch>=2.4" "transformers>=4.44" "sentence-transformers>=3.0" && echo installed
.venv/bin/python - <<'PY'
from transformers import pipeline
from sentence_transformers import SentenceTransformer
clf = pipeline("text-classification", model="ProsusAI/finbert")
print("finbert:", clf("Infosys raises full-year revenue guidance"))
emb = SentenceTransformer("BAAI/bge-small-en-v1.5")
print("bge-small dim:", emb.encode(["test"]).shape)
PY
.venv/bin/python -m pip freeze --exclude-editable > requirements-lock.txt
echo "== done"
} 2>&1 | tee "$LOG"
echo "Finished. Log: $LOG"
