#!/bin/bash
# P2: download Yahoo prices for the covered universe (INFY, HDFCBANK and their peers) and
# the Nifty 50 index. LTIMindtree is tried under both NSE symbols because it was renamed.
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p2
.venv/bin/researchdesk fetch-market --tickers "INFY.NS,TCS.NS,HCLTECH.NS,WIPRO.NS,TECHM.NS,LTM.NS,LTIM.NS,HDFCBANK.NS,ICICIBANK.NS,KOTAKBANK.NS,AXISBANK.NS,INDUSINDBK.NS,SBIN.NS,^NSEI" 2>&1 | tee runs/p2/fetch_market.log
echo "Finished. You can close this window."
