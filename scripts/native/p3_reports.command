#!/bin/bash
# P3: batch over the covered universe, then the INFY and HDFCBANK reports through the
# LangGraph pipeline (Google News + Groq), then the fact-check evaluation.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p3
.venv/bin/researchdesk report --tickers INFY,HDFCBANK --provider groq 2>&1 | tee -a runs/p3/reports.log
echo "Finished. You can close this window."
