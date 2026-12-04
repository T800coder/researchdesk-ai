#!/bin/bash
# P1b: open the local labelling page in your browser. Close this window to stop it.
cd "$(dirname "$0")/../.." || exit 1
(sleep 2; open "http://127.0.0.1:8765") &
.venv/bin/researchdesk label --labeller human
