# P1 reconciliation findings (29 Nov 2026)

Runs: `researchdesk ingest-screener data/raw/screener/20261129` and `researchdesk reconcile 20261129T150456Z`. Full numbers are in `runs/p1/private/` (git-ignored, because they are Screener-derived). This note contains only statuses and percentage differences.

## Identity checks on the Screener exports

| Company | Values loaded | Years | Unmapped labels | Checks passed |
|---|---|---|---|---|
| INFY | 325 | FY2017 to FY2026 | 0 | 51 of 51 |
| HDFCBANK | 300 | FY2017 to FY2026 | 0 | 51 of 51 |

Informational check, profit before tax minus tax against net profit:
- INFY: within 0.4% every year (small minority interests).
- HDFCBANK: within 0.6% to FY2023, then 2.1%, 3.6% and 4.0% for FY2024 to FY2026. Consistent with the July 2023 merger bringing in subsidiaries with outside shareholders, whose share of profit is excluded from net profit.

## Screener against Yahoo

| Item | INFY | HDFCBANK |
|---|---|---|
| Year-end prices, FY2017 to FY2026 | 10 of 10 match (largest gap 0.81%, Mar 2019) | 10 of 10 match (largest gap 0.70%, Mar 2019) |
| Share count | 4 of 4 match exactly | FY2026 matches; FY2023 to FY2025 differ by exactly 2x |
| Net profit, equity, total assets | Not compared: Yahoo reports Infosys in USD | 1 of 12 match; 11 differ by 1.8% to 34% |

## Explanations, and what is still open

1. **HDFCBANK share count, 2x.** Yahoo back-adjusts history for the 1:1 bonus of August 2025; Screener reports counts as filed. Definitional, not an error. Rule added for P2: per-share values use a share count consistent with the price series, and both are adjusted for the same corporate actions.
2. **HDFCBANK equity, assets and net profit from FY2024.** The two sources draw the consolidation boundary differently after the merger. Neither is accepted yet: the S mark needs the annual report. **Open item:** hand-check these fields against HDFC Bank's FY2024 and FY2026 annual reports, with page references, in `data/curated/`.
3. **INFY statements.** No second machine source in rupees. **Open item:** hand-check revenue, net profit, equity and cash against the Infosys FY2026 annual report.
4. **Mar 2019 price gaps (0.7 to 0.8%).** Yahoo has no close for 29 Mar 2019, the last trading day of FY2019, so it falls back to 28 Mar. Within tolerance.

No number from the Screener export receives an S mark until the open items are done.

## Resolution against the annual reports (29 Nov 2026)

Figures transcribed from the audited consolidated statements, with printed page numbers and file hashes, are in `data/curated/annual_report_figures.csv`. `researchdesk verify-reports` loads them and marks matching Screener values S (tolerance 0.1%).

| Company | Fields checked | Verified | Mismatch |
|---|---|---|---|
| INFY (FY2025, FY2026) | revenue, net profit, equity, cash, total assets | 8 | 2: total assets, Screener 0.7% and 1.1% below the report |
| HDFCBANK (FY2024 to FY2026) | total assets, net profit, equity, share capital | 12 | 0 |

Conclusions:
1. **HDFC Bank: Yahoo, not Screener, was wrong.** Every Screener figure matches the annual report to the paisa or within 0.01%. Yahoo's equity, assets and net profit do not match the report. Yahoo statements are dropped as a cross-check for banks.
2. **Screener's "Net profit" is profit attributable to owners.** This explains the informational identity gap exactly: for HDFC Bank FY2026, the gap is the reported minority interest of Rs 3,193.49 Cr.
3. **Screener's HDFC Bank "Reserves" include employee stock options outstanding**, shown as a separate line in the report.
4. **Infosys total assets:** Screener's balance-sheet total is below the reported total. Not yet explained. Valuation uses the annual-report figure; the Screener value keeps no S mark.

Open: FY2024 Infosys figures (needs the FY2025 statements, which Chrome blocked as a second automatic download).
