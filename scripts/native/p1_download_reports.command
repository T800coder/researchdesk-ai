#!/bin/bash
# P1: download annual-report PDFs from the companies' own websites, with hashes.
cd "$(dirname "$0")/../.." || exit 1
OUT=data/raw/filings; mkdir -p "$OUT/INFY" "$OUT/HDFCBANK" runs/p1
LOG=runs/p1/download_reports.log
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) researchdesk"
get() { # dest url ; reports FAIL unless curl succeeded AND a non-empty file exists
  if curl -fsSL -A "$UA" --retry 2 -o "$1" "$2" && [ -s "$1" ]; then
    echo "OK   $(shasum -a 256 "$1" | cut -c1-64)  $(du -h "$1" | cut -f1)  $1  <- $2"
  else
    rm -f "$1"; echo "FAIL $1 <- $2"
  fi
}
{
echo "== run at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
get $OUT/INFY/consolidated_FY2026.pdf "https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/2025-26/consolidated.pdf"
get $OUT/INFY/consolidated_FY2025.pdf "https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/2024-25/consolidated.pdf"
get $OUT/HDFCBANK/annual_report_FY2026.pdf "https://www.hdfc.bank.in/content/dam/hdfcbankpws/in/en/pdf/annual-reports/2025-26/reports/HDFC_Bank_IR26.pdf"
get $OUT/HDFCBANK/annual_report_FY2025.pdf "https://www.hdfc.bank.in/content/dam/hdfcbankpws/in/en/pdf/annual-reports/2024-25/HDFC_Bank_Annual_Report_2024_25-310202.pdf"
echo "== done"
} 2>&1 | tee $LOG
echo "Finished. You can close this window."
