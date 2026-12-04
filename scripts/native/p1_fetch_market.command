#!/bin/bash
# P1: download Yahoo prices and statements for INFY, HDFCBANK and the Nifty 50 index.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p1
.venv/bin/researchdesk fetch-market 2>&1 | tee runs/p1/fetch_market.log
echo "Finished. You can close this window."
