#!/bin/bash
# Phase 0 probe. Runs natively on macOS (double-click in Finder).
# Records the Mac's toolchain and tests every data/LLM host from the Mac's own network.
cd "$(dirname "$0")/../.." || exit 1
OUT="runs/phase0/probe_native.txt"
{
echo "== probe run at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "== system"; sw_vers 2>/dev/null; uname -m
echo "== python"
for p in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if command -v "$p" >/dev/null 2>&1; then echo "$p -> $("$p" --version 2>&1) [$(command -v "$p")]"; fi
done
echo "brew: $(command -v brew || echo none)"
echo "uv: $(command -v uv || echo none)"
echo "git: $(git --version 2>&1)"
echo "== ollama"
OLL=$(command -v ollama || ls /usr/local/bin/ollama /opt/homebrew/bin/ollama /Applications/Ollama.app/Contents/Resources/ollama 2>/dev/null | head -1)
echo "ollama binary: ${OLL:-none}"
[ -n "$OLL" ] && "$OLL" --version 2>&1 && "$OLL" list 2>&1
echo "ollama server: $(curl -s -m 5 http://127.0.0.1:11434/api/tags | head -c 600)"
echo "== hosts (http status)"
for u in \
 "https://query1.finance.yahoo.com/v8/finance/chart/INFY.NS?range=5d&interval=1d" \
 "https://api.groq.com/openai/v1/models" \
 "https://news.google.com/rss/search?q=Infosys&hl=en-IN&gl=IN&ceid=IN:en" \
 "https://www.screener.in/company/INFY/consolidated/" \
 "https://www.nseindia.com/" \
 "https://nsearchives.nseindia.com/" \
 "https://www.rbi.org.in/" \
 "https://huggingface.co/ProsusAI/finbert/resolve/main/config.json" \
 "https://pypi.org/simple/yfinance/"; do
  code=$(curl -s -o /dev/null -w "%{http_code}" -m 15 -A "Mozilla/5.0" "$u"); echo "$code $u"
done
echo "== yahoo sample"
curl -s -m 15 -A "Mozilla/5.0" "https://query1.finance.yahoo.com/v8/finance/chart/INFY.NS?range=5d&interval=1d" | head -c 700; echo
echo "== google news sample"
curl -s -m 15 -A "Mozilla/5.0" "https://news.google.com/rss/search?q=Infosys&hl=en-IN&gl=IN&ceid=IN:en" | head -c 700; echo
echo "== spreadsheets in home (Spotlight)"
mdfind -onlyin "$HOME" 'kMDItemFSName == "*.xlsx"c || kMDItemFSName == "*.xlsm"c || kMDItemFSName == "*.xls"c' 2>/dev/null | grep -v "/Library/" | head -200
echo "== done"
} 2>&1 | tee "$OUT"
echo
echo "Probe finished. Output saved to $OUT. You can close this window."
