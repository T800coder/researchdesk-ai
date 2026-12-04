#!/bin/bash
# P1b: fetch and freeze the 100-headline evaluation set. Log: runs/p1b/build_headlines.log
cd "$(dirname "$0")/../.." || exit 1
mkdir -p runs/p1b
.venv/bin/researchdesk headlines-build 2>&1 | tee runs/p1b/build_headlines.log
echo "Finished. You can close this window."
