# HDFC Bank (HDFCBANK): SELL

Valuation date 2026-11-27. Report run 2026-12-03. Every number below is from the evidence ledger at the end; the thesis sentences passed the fact-check gate.

**Run status:** Gate 2 warnings accepted with lower confidence by Supervisor triage; DEGRADED: no news model

## The call

| | |
|---|---|
| Core call (deterministic engine) | SELL |
| Final call (after overlays) | SELL |
| Price | Rs 857.25 |
| Target price (70% intrinsic, 30% relative) | Rs 726.20 |
| Expected 12-month return | -15.3% |
| Bear / base / bull value | Rs 394 / Rs 595 / Rs 904 |
| Composite C, rank | -0.109, 2 of 2 |
| Confidence K, conviction | 0.38, 0.042 |

**Why:** C = -0.109, rank 2 of 2 (a fifth is 1) bottom fifth, MoS -15.3% <= -10%

**Largest contributions to C:** V -0.229, Q +0.166, R -0.046

## Thesis

### Summary

The engine assigns a core and final call of SELL, driven by a composite score C of –0.11, a margin of safety of –15.3%, and a rank of 2 out of 2 placing the stock in the bottom fifth of the universe. [S:HDFCBANK:core_call; S:HDFCBANK:final_call; S:HDFCBANK:C; S:HDFCBANK:mos; S:HDFCBANK:rank; S:HDFCBANK:universe_size; S:HDFCBANK:rule_fifth] Both the margin of safety (–15.3%) and the confidence K (+0.38) fall short of the design thresholds of –10% for a sell signal and 0.60 for a buy confidence, respectively, reinforcing the sell recommendation. [S:HDFCBANK:mos; S:HDFCBANK:rule_mos_sell; S:HDFCBANK:K; S:HDFCBANK:rule_k_buy] Signal V is negative (–0.51) while Q (+0.66) and R (+0.31) are positive, indicating mixed momentum but not enough to offset the negative valuation metrics. [S:HDFCBANK:V; S:HDFCBANK:Q; S:HDFCBANK:R]

### Valuation

The current share price is Rs 857.25, above the intrinsic value estimate of Rs 594.87 and the target price of Rs 726.20, implying limited upside. [M:HDFCBANK:price; V:HDFCBANK:intrinsic; S:HDFCBANK:target_price] Relative valuation methods suggest a median value of Rs 1,032.64, further confirming that the market price is substantially higher than model-based estimates. [V:HDFCBANK:relative] Even the bear-case scenario values the share at Rs 394.30, well below the market price, highlighting the downside risk. [V:HDFCBANK:scenario_bear]

### Quality and risk

Asset quality metrics show a GNPA ratio around 1.1‑1.3% and an NNPA ratio of 0.4%, with provision coverage near 67%. [D:HDFCBANK:gnpa_ratio:2026-03-31:p400; D:HDFCBANK:gnpa_ratio:2025-03-31:p400; D:HDFCBANK:nnpa_ratio:2026-03-31:p400; D:HDFCBANK:provision_coverage:2026-03-31:p400] Capital adequacy is strong, with a CAR of 19.7% and CET1 of 17.3%, comfortably above the regulatory minimum of 11.9%. [D:HDFCBANK:car_total:2026-03-31:p378; D:HDFCBANK:cet1:2026-03-31:p378; D:HDFCBANK:car_minimum:2026-03-31:p377] The CASA ratio stands at 34.1%, deposits total Rs 3,105,251 Cr and advances Rs 2,937,166 Cr, while the balance‑sheet risk pillar score is 30.7, indicating higher relative risk. [D:HDFCBANK:casa_ratio:2026-03-31:p255; D:HDFCBANK:deposits:2026-03-31:p255; D:HDFCBANK:advances:2026-03-31:p255; S:HDFCBANK:risk_balance_sheet]

### News

No news items were identified. []

## Supervisor triage (Gate 2)

| Attempt | Action | Target | Allowed | Reason |
|---|---|---|---|---|
| 1 | switch_playbook | residual_income | True | method_fit fails for bank, needs residual_income playbook |
| 2 | accept_with_lower_confidence | method_dispersion | True | Only a WARN (method_dispersion) present, no FAILs, so can accept with lower confidence. |

## What would change the call (computed)

- SELL lapses if the price falls below 806.89 (MoS above -10%) or if C leaves the bottom fifth
- BUY needs the price at or below 660.18 (MoS +10% or more), C in the top fifth and K of 0.60 or more
- BUY is blocked while K is below 0.60 (now 0.38)

## Gate 2, Valuation Tester

| Check | Result | Detail |
|---|---|---|
| method_fit | PASS | bank -> residual_income |
| math_validity | PASS | 2 constraints hold |
| terminal_value_share | PASS | 24.5% of value (warn above 75%) |
| implied_multiple | PASS | model P/E 12.0 is 0.59x the 5-year median 20.3 |
| extreme_gap | PASS | intrinsic value vs price -30.6% (warn beyond +/-50%; the call uses the blended value) |
| method_dispersion | WARN | intrinsic and relative differ by 73.6% (limit 40%) |
| input_sanity | PASS | 1 identity checks pass; statements 241 days old |

## Risk pillars (0 low to 100 high)

| Pillar | Score |
|---|---|
| market | not available |
| balance sheet | 30.7 |
| earnings quality | not available |
| governance | not available |

Veto flags: none. Unchecked: auditor resignation (not extracted); promoter pledge above 50% (no source on file).

## Limitations stated by the run

- Filings-only public demo (DESIGN 14.2): all statement figures come from audited annual reports with page citations; restricted third-party vendor feeds and news feeds are excluded.
- Beta = 1.0 neutral prior (260-week price history excluded from public demo)
- ERP 5.5% is the D12 assumption; no independent source (audit M17)

## Evidence ledger

| ID | Item | Value | Source |
|---|---|---|---|
| M:HDFCBANK:price | Share price (last close) | Rs 857.25 | NSE closing price, 2026-11-27 (cited fact; DESIGN 14.2) |
| C:HDFCBANK:rf | Risk-free rate (10-year G-sec) | 7.3% | Trading Economics https://tradingeconomics.com/india/government-bond-yield (2026-11-27) |
| C:HDFCBANK:erp | Equity risk premium (D12 assumption) | 5.5% | DESIGN.md D12 |
| C:HDFCBANK:beta | Beta, Blume-adjusted | 1.00 | DESIGN.md 14.2 filings-only mode |
| C:HDFCBANK:ke | Cost of equity | 12.8% | rf; beta; erp |
| C:HDFCBANK:g_terminal | Terminal growth | 5.5% | DESIGN.md D26 |
| C:HDFCBANK:roe_0 | Return on equity, FY ending 2026-03-31 | 13.7% | annual_report:annual_report_FY2026.pdf:p477 (PDF p.472); annual_report:annual_report_FY2026.pdf:p476 (PDF p.471); annual_report:annual_report_FY2026.pdf:p476 (PDF p.471) |
| C:HDFCBANK:roe_long | Return on equity, 5-year median | 16.1% | annual_report:annual_report_FY2026.pdf:p238-239 (PDF p.234) |
| C:HDFCBANK:payout | Dividend payout | 27.2% | annual_report:annual_report_FY2026.pdf:p479 (PDF p.474); annual_report:annual_report_FY2026.pdf:p477 (PDF p.472) |
| C:HDFCBANK:book_value_0 | Book value, 2026-03-31 | Rs 586,059 Cr | annual_report:annual_report_FY2026.pdf:p476 (PDF p.471) |
| C:HDFCBANK:eps_0 | EPS, FY ending 2026-03-31 | Rs 49.39 | annual_report:annual_report_FY2026.pdf:p477 (PDF p.472) |
| C:HDFCBANK:bvps_0 | Book value per share, 2026-03-31 | Rs 380.72 | annual_report:annual_report_FY2026.pdf:p476 (PDF p.471) |
| C:HDFCBANK:pe_median_5y | P/E, own 5-year median | 20.3x | annual_report:annual_report_FY2026.pdf:p238-239 (PDF p.234) |
| C:HDFCBANK:pb_median_5y | P/B, own 5-year median | 2.8x | annual_report:annual_report_FY2026.pdf:p238-239 (PDF p.234); annual_report:annual_report_FY2026.pdf:p238-239 (PDF p.234) |
| V:HDFCBANK:intrinsic | Intrinsic value per share | Rs 594.87 | residual_income |
| V:HDFCBANK:scenario_bear | Value per share, bear case | Rs 394.30 | documented scenario shifts (D29) |
| V:HDFCBANK:scenario_base | Value per share, base case | Rs 594.87 | documented scenario shifts (D29) |
| V:HDFCBANK:scenario_bull | Value per share, bull case | Rs 903.68 | documented scenario shifts (D29) |
| V:HDFCBANK:relative | Relative value per share (median of methods) | Rs 1,032.64 | own 5-year history; no peer set on file |
| V:HDFCBANK:relative_pe | Relative value from pe | Rs 1,003.08 | own 5-year history; no peer set on file |
| V:HDFCBANK:relative_pb | Relative value from pb | Rs 1,062.19 | own 5-year history; no peer set on file |
| V:HDFCBANK:justified_pb | Justified P/B at long-run ROE | 1.5x | (ROE - g) / (Ke - g) |
| S:HDFCBANK:risk_balance_sheet | Risk pillar score, balance sheet (higher is riskier) | 30.7 | DESIGN 7.4 anchors |
| C:HDFCBANK:roa | Return on assets | 1.6% | net profit / average total assets |
| S:HDFCBANK:V | Signal V | -0.51 | DESIGN 8.1 |
| S:HDFCBANK:Q | Signal Q | +0.66 | DESIGN 8.1 |
| S:HDFCBANK:R | Signal R | +0.31 | DESIGN 8.1 |
| S:HDFCBANK:mos | Margin of safety on the blended value | -15.3% | blended / price - 1 |
| S:HDFCBANK:C | Composite score C | -0.11 | decision engine |
| S:HDFCBANK:K | Confidence K | +0.38 | decision engine |
| S:HDFCBANK:conviction | Conviction |C| x K | +0.04 | decision engine |
| S:HDFCBANK:target_price | Target price (blended value) | Rs 726.20 | decision engine |
| S:HDFCBANK:expected_return_12m | Expected 12-month return | -15.3% | decision engine |
| S:HDFCBANK:rank | Rank of C in the covered universe | 2 | decision engine |
| S:HDFCBANK:universe_size | Covered universe size | 2 | decision engine |
| S:HDFCBANK:rule_mos_buy | Design rule: BUY needs a margin of safety of at least | 10.0% | DESIGN 8.2 (fixed before any run) |
| S:HDFCBANK:rule_mos_sell | Design rule: SELL needs a margin of safety of at most | -10.0% | DESIGN 8.2 (fixed before any run) |
| S:HDFCBANK:rule_k_buy | Design rule: BUY needs confidence K of at least | 0.60 | DESIGN 8.2 (fixed before any run) |
| S:HDFCBANK:rule_completeness | Design rule: NO CALL below data completeness of | 70.0% | DESIGN 8.2 (fixed before any run) |
| S:HDFCBANK:rule_fifth | Design rule: top and bottom share of the universe | 20.0% | DESIGN 8.2 (fixed before any run) |
| S:HDFCBANK:core_call | Core call | SELL | decision engine |
| S:HDFCBANK:final_call | Final call | SELL | decision engine + overlays |
| D:HDFCBANK:gnpa_ratio:2026-03-31:p400 | gnpa ratio, 2026-03-31 (annual report) | 1.1% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:gnpa_ratio:2025-03-31:p400 | gnpa ratio, 2025-03-31 (annual report) | 1.3% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:gnpa_ratio:2024-03-31:p210 | gnpa ratio, 2024-03-31 (annual report) | 1.2% | HDFC Bank Integrated Annual Report 2024-25, PDF page 210 |
| D:HDFCBANK:nnpa_ratio:2026-03-31:p400 | nnpa ratio, 2026-03-31 (annual report) | 0.4% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:nnpa_ratio:2025-03-31:p400 | nnpa ratio, 2025-03-31 (annual report) | 0.4% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:provision_coverage:2026-03-31:p400 | provision coverage, 2026-03-31 (annual report) | 67.2% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:provision_coverage:2025-03-31:p400 | provision coverage, 2025-03-31 (annual report) | 67.9% | HDFC Bank Integrated Annual Report 2025-26, PDF page 400 |
| D:HDFCBANK:car_total:2026-03-31:p378 | car total, 2026-03-31 (annual report) | 19.7% | HDFC Bank Integrated Annual Report 2025-26, PDF page 378 |
| D:HDFCBANK:car_total:2025-03-31:p378 | car total, 2025-03-31 (annual report) | 19.6% | HDFC Bank Integrated Annual Report 2025-26, PDF page 378 |
| D:HDFCBANK:cet1:2026-03-31:p378 | cet1, 2026-03-31 (annual report) | 17.3% | HDFC Bank Integrated Annual Report 2025-26, PDF page 378 |
| D:HDFCBANK:cet1:2025-03-31:p378 | cet1, 2025-03-31 (annual report) | 17.2% | HDFC Bank Integrated Annual Report 2025-26, PDF page 378 |
| D:HDFCBANK:car_minimum:2026-03-31:p377 | car minimum, 2026-03-31 (annual report) | 11.9% | HDFC Bank Integrated Annual Report 2025-26, PDF page 377 |
| D:HDFCBANK:car_minimum:2025-03-31:p377 | car minimum, 2025-03-31 (annual report) | 11.7% | HDFC Bank Integrated Annual Report 2025-26, PDF page 377 |
| D:HDFCBANK:casa_ratio:2026-03-31:p255 | casa ratio, 2026-03-31 (annual report) | 34.1% | HDFC Bank Integrated Annual Report 2025-26, PDF page 255 |
| D:HDFCBANK:casa_ratio:2025-03-31:p210 | casa ratio, 2025-03-31 (annual report) | 34.8% | HDFC Bank Integrated Annual Report 2024-25, PDF page 210 |
| D:HDFCBANK:deposits:2026-03-31:p255 | deposits, 2026-03-31 (annual report) | Rs 3,105,251 Cr | HDFC Bank Integrated Annual Report 2025-26, PDF page 255 |
| D:HDFCBANK:deposits:2025-03-31:p255 | deposits, 2025-03-31 (annual report) | Rs 2,714,715 Cr | HDFC Bank Integrated Annual Report 2025-26, PDF page 255 |
| D:HDFCBANK:advances:2026-03-31:p255 | advances, 2026-03-31 (annual report) | Rs 2,937,166 Cr | HDFC Bank Integrated Annual Report 2025-26, PDF page 255 |

_Batch run 2026-12-03T08:03:40+00:00 at commit 43ec2486263026848894260cf0e40ae0a5120464-dirty._
