# Infosys (INFY): HOLD

Valuation date 2026-11-27. Report run 2026-12-03. Every number below is from the evidence ledger at the end; the thesis sentences passed the fact-check gate.

**Run status:** DEGRADED: no news model

## The call

| | |
|---|---|
| Core call (deterministic engine) | HOLD |
| Final call (after overlays) | HOLD |
| Price | Rs 1,151.30 |
| Target price (70% intrinsic, 30% relative) | Rs 1,080.69 |
| Expected 12-month return | -6.1% |
| Bear / base / bull value | Rs 800 / Rs 1,081 / Rs 1,507 |
| Composite C, rank | +0.146, 1 of 2 |
| Confidence K, conviction | 0.59, 0.087 |

**Why:** C = +0.146, rank 1 of 2 (a fifth is 1) top fifth but MoS -6.1% or K 0.59 short of the BUY bar

**Largest contributions to C:** Q +0.250, V -0.092, R -0.012

## Thesis

### Summary

The engine assigns a core HOLD and final HOLD to Infosys. [S:INFY:core_call; S:INFY:final_call] The composite score C is +0.15, placing the stock in the top fifth of the universe (rank 1 of 2) but the margin of safety is -6.1%, below the BUY threshold of 10.0%. [S:INFY:C; S:INFY:rank; S:INFY:universe_size; S:INFY:mos; S:INFY:rule_mos_buy] Confidence K is +0.59, short of the required 0.60 for a BUY, leading to a HOLD recommendation. [S:INFY:K; S:INFY:rule_k_buy]

### Valuation

The current share price is Rs 1,151.30 while the blended intrinsic value is Rs 1,080.69. [M:INFY:price; V:INFY:intrinsic] This yields a negative margin of safety of -6.1% and an expected 12‑month return of -6.1%. [S:INFY:mos; S:INFY:expected_return_12m] Both metrics fall short of the BUY criteria and do not breach the SELL threshold of -10.0%, supporting a HOLD stance. [S:INFY:rule_mos_buy; S:INFY:rule_mos_sell]

### Quality and risk

The balance‑sheet risk pillar scores 2.2 and earnings‑quality risk scores 13.5, indicating moderate risk. [S:INFY:risk_balance_sheet; S:INFY:risk_earnings_quality] Signal V is -0.20, Q is +1.00 and R is +0.08, reflecting mixed quality signals. [S:INFY:V; S:INFY:Q; S:INFY:R] Overall, the composite score C of +0.15 and confidence K of +0.59 suggest limited upside, consistent with a HOLD. [S:INFY:C; S:INFY:K]

### News

No news items were provided. []

## What would change the call (computed)

- BUY needs the price at or below 982.44 (MoS +10% or more), C in the top fifth and K of 0.60 or more
- SELL needs the price at or above 1,200.76 (MoS -10% or less) and C in the bottom fifth
- BUY is blocked while K is below 0.60 (now 0.59)

## Gate 2, Valuation Tester

| Check | Result | Detail |
|---|---|---|
| method_fit | PASS | non_financial -> fcff |
| math_validity | PASS | 6 constraints hold |
| terminal_value_share | PASS | 54.7% of value (warn above 75%) |
| implied_multiple | INFO | no positive EPS or P/E history |
| extreme_gap | PASS | intrinsic value vs price -6.1% (warn beyond +/-50%; the call uses the blended value) |
| method_dispersion | INFO | no relative value available |
| input_sanity | PASS | 1 identity checks pass; statements 241 days old |

## Risk pillars (0 low to 100 high)

| Pillar | Score |
|---|---|
| market | not available |
| balance sheet | 2.2 |
| earnings quality | 13.5 |
| governance | not available |

Veto flags: none. Unchecked: auditor resignation (not extracted); promoter pledge above 50% (no source on file).

## Limitations stated by the run

- Filings-only public demo (DESIGN 14.2): all statement figures come from audited annual reports with page citations; restricted third-party vendor feeds and news feeds are excluded.
- Beta = 1.0 neutral prior (260-week price history excluded from public demo)
- ERP 5.5% is the D12 assumption; no independent source (audit M17)
- g_start uses 2-year annual-report revenue growth (9.6%) and no relative multiples because 5-year vendor/market histories are excluded

## Evidence ledger

| ID | Item | Value | Source |
|---|---|---|---|
| M:INFY:price | Share price (last close) | Rs 1,151.30 | NSE closing price, 2026-11-27 (cited fact; DESIGN 14.2) |
| C:INFY:rf | Risk-free rate (10-year G-sec) | 7.3% | Trading Economics https://tradingeconomics.com/india/government-bond-yield (2026-11-27) |
| C:INFY:erp | Equity risk premium (D12 assumption) | 5.5% | DESIGN.md D12 |
| C:INFY:beta | Beta, Blume-adjusted | 1.00 | DESIGN.md 14.2 filings-only mode |
| C:INFY:ke | Cost of equity | 12.8% | rf; beta; erp |
| C:INFY:wacc | WACC | 12.6% | market_equity; debt; ke |
| C:INFY:g_start | Revenue growth, year 1 (5-year CAGR) | 9.6% | annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p318 (PDF p.13) |
| C:INFY:g_terminal | Terminal growth | 5.5% | DESIGN.md D26 |
| C:INFY:margin_0 | EBIT margin, 2026 | 20.2% | annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p318 (PDF p.13) |
| C:INFY:margin_target | EBIT margin, 5-year median | 20.7% | annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p318 (PDF p.13) |
| C:INFY:roic_terminal | ROIC, 5-year median | 44.5% | annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p318 (PDF p.13); annual_report:consolidated_FY2026.pdf:p317 (PDF p.12) |
| C:INFY:revenue_0 | Revenue, FY ending 2026-03-31 | Rs 178,650 Cr | annual_report:consolidated_FY2026.pdf:p318 (PDF p.13) |
| C:INFY:eps_0 | EPS, FY ending 2026-03-31 | Rs 71.45 | annual_report:consolidated_FY2026.pdf:p319 (PDF p.14); annual_report:consolidated_FY2026.pdf:p375 (PDF p.70) |
| C:INFY:bvps_0 | Book value per share, 2026-03-31 | Rs 225.36 | annual_report:consolidated_FY2026.pdf:p317 (PDF p.12) |
| V:INFY:intrinsic | Intrinsic value per share | Rs 1,080.69 | fcff |
| V:INFY:scenario_bear | Value per share, bear case | Rs 800.02 | documented scenario shifts (D29) |
| V:INFY:scenario_base | Value per share, base case | Rs 1,080.69 | documented scenario shifts (D29) |
| V:INFY:scenario_bull | Value per share, bull case | Rs 1,507.40 | documented scenario shifts (D29) |
| V:INFY:reverse_dcf_growth | Year-1 growth the price implies | 11.6% | reverse DCF (bisection) |
| S:INFY:risk_balance_sheet | Risk pillar score, balance sheet (higher is riskier) | 2.2 | DESIGN 7.4 anchors |
| S:INFY:risk_earnings_quality | Risk pillar score, earnings quality (higher is riskier) | 13.5 | DESIGN 7.4 anchors |
| S:INFY:V | Signal V | -0.20 | DESIGN 8.1 |
| S:INFY:Q | Signal Q | +1.00 | DESIGN 8.1 |
| S:INFY:R | Signal R | +0.08 | DESIGN 8.1 |
| S:INFY:mos | Margin of safety on the blended value | -6.1% | blended / price - 1 |
| S:INFY:C | Composite score C | +0.15 | decision engine |
| S:INFY:K | Confidence K | +0.59 | decision engine |
| S:INFY:conviction | Conviction |C| x K | +0.09 | decision engine |
| S:INFY:target_price | Target price (blended value) | Rs 1,080.69 | decision engine |
| S:INFY:expected_return_12m | Expected 12-month return | -6.1% | decision engine |
| S:INFY:rank | Rank of C in the covered universe | 1 | decision engine |
| S:INFY:universe_size | Covered universe size | 2 | decision engine |
| S:INFY:rule_mos_buy | Design rule: BUY needs a margin of safety of at least | 10.0% | DESIGN 8.2 (fixed before any run) |
| S:INFY:rule_mos_sell | Design rule: SELL needs a margin of safety of at most | -10.0% | DESIGN 8.2 (fixed before any run) |
| S:INFY:rule_k_buy | Design rule: BUY needs confidence K of at least | 0.60 | DESIGN 8.2 (fixed before any run) |
| S:INFY:rule_completeness | Design rule: NO CALL below data completeness of | 70.0% | DESIGN 8.2 (fixed before any run) |
| S:INFY:rule_fifth | Design rule: top and bottom share of the universe | 20.0% | DESIGN 8.2 (fixed before any run) |
| S:INFY:core_call | Core call | HOLD | decision engine |
| S:INFY:final_call | Final call | HOLD | decision engine + overlays |

_Batch run 2026-12-03T08:03:40+00:00 at commit 43ec2486263026848894260cf0e40ae0a5120464-dirty._
