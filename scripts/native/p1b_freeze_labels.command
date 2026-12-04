#!/bin/bash
# P1b: after labelling all 100 headlines, hash and lock the labels. Refuses if any are missing.
cd "$(dirname "$0")/../.." || exit 1
.venv/bin/researchdesk labels-freeze --labeller human 2>&1 | tee runs/p1b/freeze_labels.log
echo "Finished. You can close this window."
