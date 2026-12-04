#!/bin/bash
# Phase 0 setup. Runs natively on macOS (double-click in Finder).
# Creates the project venv with Homebrew Python, installs pinned deps, starts Ollama,
# runs tests and the Python feasibility probe. Full log goes to runs/phase0/setup_native.log.
cd "$(dirname "$0")/../.." || exit 1
LOG="runs/phase0/setup_native.log"
mkdir -p runs/phase0
{
echo "== setup run at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
make setup || { echo "SETUP FAILED"; exit 1; }
echo "== ollama"
if ! curl -s -m 3 http://127.0.0.1:11434/api/tags >/dev/null; then
  (nohup /opt/homebrew/bin/ollama serve > runs/phase0/ollama_serve.log 2>&1 &)
  sleep 4
fi
/opt/homebrew/bin/ollama list
echo "== tests"
make test
echo "== lint"
make lint
echo "== probe"
make probe
echo "== done"
} 2>&1 | tee "$LOG"
echo
echo "Setup finished. Log saved to $LOG. You can close this window."
