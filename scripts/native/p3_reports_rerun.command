#!/bin/bash
# P3 re-run: same as p3_reports.command but reuses the News agent's classified headlines
# from the latest private report of each ticker, so only the thesis calls the LLM again.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p3
.venv/bin/researchdesk report --tickers INFY,HDFCBANK --provider groq --reuse-news 2>&1 | tee -a runs/p3/reports.log
echo "Finished. You can close this window."
