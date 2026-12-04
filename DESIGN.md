# ResearchDesk AI v2: Design Specification

| | |
|---|---|
| Status | Draft 3, approved 29 Nov 2026. Sections marked **[Draft 3]** are new in this draft |
| Date | 29 November 2026 |
| Owner | Ishitva Yadav |
| Replaces | v1 (Agentic AI Learners' Space 2026 capstone) |

This document is the single source of truth for the rebuild. Code is written only against what is specified here. If a later finding contradicts this document, the document is amended first and the change is recorded in section 17.

---

## 1. Objective

Build an agentic system that takes an NSE-listed company and produces a **BUY, HOLD, SELL or NO CALL** decision for a 12-month horizon, with a target price, a confidence level, a written thesis, and a complete audit trail showing where every number came from.

**The system is judged on four things:**

1. **Correctness.** Every number is traceable to a source and every formula is independently checked.
2. **Honesty.** It says NO CALL when it does not know, and it labels every limitation.
3. **Measured quality.** Its calls and its LLM components are scored against real outcomes and labelled data.
4. **Real agency.** LLMs make decisions where judgment is needed, inside guardrails, and those decisions are logged and tested.

**Non-goals.** It does not place trades, manage a portfolio, or give personalised investment advice. It does not cover insurers or conglomerates in this version (it returns NOT COVERED for them).

## 2. Decisions taken

You asked me to take the decisions. With no deadline, nothing is cut for time; the items I had demoted are back in scope and are only sequenced later.

| # | Decision | Choice |
|---|---|---|
| D1 | Universe | Nifty 50 |
| D2 | Coverage | Non-financials, banks and NBFCs. Insurers and conglomerates return NOT COVERED |
| D3 | Call type | Hybrid: rank within the universe, plus an absolute margin-of-safety gate |
| D4 | Horizon | 12 months |
| D5 | Data | yfinance for prices, Screener.in exports for 10-year statements, annual reports and concall transcripts for a subset |
| D6 | LLM | Groq free tier for reasoning. A local model through Ollama for bulk classification and as the no-key path (the laptop has an `.ollama` folder, so Ollama appears to be installed; confirmed in Phase 0) |
| D7 | Sentiment | LLM classifier and FinBERT, both scored on hand-labelled headlines |
| D8 | Bull and bear debate | Included |
| D9 | Supervisor | Deterministic backbone, with LLM decisions at the four points listed in section 9.2 |
| D10 | Human approval | Optional flag |
| D11 | Interface | CLI and Markdown report first, Streamlit dashboard after |
| D12 | CAPM inputs | Point-in-time 10-year G-sec yield where obtainable; otherwise 6.91% and 5.5% ERP as in the Financial Modelling project, stated in the report |
| D13 | Scope | Full |
| D14 | Repository | Same repository, with v1 preserved under the tag `v1-capstone` |
| D15 to D25 | Draft 3 additions | Approved as recommended on 29 Nov 2026; see section 16 |

**One reading I have applied.** You said everything must be "manual and hard coded". I read that as: every formula is written out in our own code, nothing is delegated to a black-box library, and nothing is faked. Data values themselves are never typed into code. They come from sources and carry provenance (section 4).

## 3. Principles

1. **Code computes, the LLM interprets.** No number produced by an LLM ever enters a calculation.
2. **Every number has provenance.** Value, unit, source, as-of date, fetch time.
3. **The method follows the business model.** A bank is never valued with an enterprise-value DCF.
4. **Every stage can refuse.** NO CALL is a valid, expected output.
5. **No silent fallbacks.** If data or an LLM is unavailable, the run is marked DEGRADED and says exactly what is missing. v1 failed on this point.
6. **Nothing is tuned toward the market price.** A valuation that disagrees with the market is the signal, not an error.
7. **The tested engine is the live engine.** The numeric core that is backtested is byte-for-byte the one used in live runs. LLM output can only make a live call more conservative, never create one.
8. **Outputs come only from real runs.** No report, number or metric enters the repository unless a recorded run produced it.

## 4. Verification standard

Every number that appears in a report, the README or a resume line carries one of these marks. Unmarked numbers are not allowed.

| Mark | Meaning | How it is earned |
|---|---|---|
| **S** (source-verified) | The input matches its primary source | Two independent sources agree within 1%, or the value is checked by hand against the annual report page, which is cited |
| **C** (computation-verified) | The formula is right | Our code matches an independent spreadsheet replica (built with cell formulas, not Python) within 0.5% |
| **R** (run-verified) | The output is real | Produced by a run with a saved manifest: git commit, data snapshot hashes, model ID, prompt versions |

**Provenance record.** Every datum is stored as:

```
{id, value, unit, source, source_ref, as_of, available_from, fetched_at, verification}
```

`available_from` is the date the market could first have known the value. It is what makes the backtest point-in-time (section 10.1).

**Independent human check.** At the end of each build phase you reproduce one headline number by hand or in Excel from the cited sources. That check is recorded in the phase walkthrough.

**Regression against your earlier work.** The valuation engine has a simple mode that takes an explicit cash-flow path. With the inputs recorded for your Financial Modelling Infosys DCF (FCF Rs 23,009 Cr, growth 10/9/8/7/6.5%, Ke 13.0%, g 5.5%, net cash Rs 10,056 Cr, 415.8 Cr shares) it must return about Rs 895. I ran this arithmetic on 12 Nov 2026 and got Rs 894.5, so the test is feasible. The exact growth path gets confirmed from your Excel file.

## 5. System overview

Two layers, because relative ranking and momentum need the whole universe while narrative work is per company.

```
BATCH LAYER (deterministic, all universe, scheduled)
  data providers -> point-in-time store -> analytics core -> signals table
                                                         -> backtest harness

AGENT LAYER (on demand, one ticker)

  ticker
    |
    v
  SUPERVISOR: classify business model, pick playbook, read signals table
    |  fan-out (parallel)
    +--> Fundamentals   +--> Market   +--> News & Events   +--> Filings RAG
    |
    v
  GATE 1  Data QA ............ fail -> triage -> refetch | NO CALL
    |  fan-out (parallel)
    +--> Valuation      +--> Risk
    |
    v
  GATE 2  Valuation Tester ... fail -> triage -> fix input | switch playbook | NO CALL
    |
    v
  DECISION ENGINE (numeric core call)
    |
    v
  Bull analyst <-> Bear analyst  (debate over the evidence ledger)
    |
    v
  SUPERVISOR: apply overlays, write thesis
    |
    v
  GATE 3  Narrative fact-check . fail -> regenerate once -> strip sentence
    |
    v
  (optional human approval) -> report + audit log + thesis journal
```

## 6. Data layer

| Data | Source | Notes |
|---|---|---|
| Daily prices, Nifty 50 index | yfinance (`.NS` tickers) | Adjusted for splits and bonuses. Second source for reconciliation: NSE bhavcopy or your downloaded NSE CSVs |
| 10-year statements | Screener.in Excel exports | Downloaded from your own logged-in account, one file per company, kept under `data/raw/` and never committed. No automated scraping of Screener pages (their terms allow personal viewing only). Consolidated figures. Restated, so not truly point-in-time (stated limitation) |
| Recent statements | yfinance | Cross-check only. Currency is checked on every load: yfinance reports Infosys in USD |
| Bank metrics (GNPA, NNPA, PCR, CAR, CASA) | Investor presentations and annual reports | Hand-curated file, every value with page reference |
| Shareholding, promoter pledge | Screener export or exchange filings | Availability confirmed in Phase 0 |
| News | Google News RSS | Dated headlines; filtered by date, since a query returns items going back years. Feed terms allow personal, non-commercial use. Exchange announcements are a later addition |
| Filings | Annual report and two latest concall transcripts | PDF, for about 10 companies first |
| Risk-free rate | 10-year G-sec yield series | Source confirmed in Phase 0 |
| Index constituents | NSE list, current | Historical constituents if obtainable; otherwise survivorship bias is stated |

**Rules.**

- **Units:** all amounts in Rs Cr, per-share values in Rs, ratios as decimals. A unit test rejects mixed units.
- **Identity checks on load:** assets = liabilities + equity; shares x price within 2% of reported market cap; cash-flow statement ties to balance-sheet cash.
- **Corporate actions:** share counts are stored per date, and any split or bonus must appear in both price and share series.
- **Reconciliation report:** for every company, revenue, PAT, equity, debt, cash and shares are compared across sources. Mismatches over 1% are listed and block the S mark for that field.
- **Storage:** raw files are kept untouched under `data/raw/` with hashes. Parsed data lives in a local SQLite database with the provenance columns from section 4.
- **Classification:** business model (non-financial, bank, NBFC, insurer, conglomerate) is a reviewed lookup table, not an LLM guess.

## 7. Analytics core

All of this is deterministic Python. Every function has a docstring with the formula, a unit test, and a worked example in the walkthrough.

### 7.1 Cost of capital

```
Ke    = rf + beta * ERP
beta  = slope of 5-year weekly excess returns vs Nifty 50, then Blume-adjusted: 0.67 * raw + 0.33
Kd    = interest expense / average debt, floored at rf
WACC  = E/(D+E) * Ke + D/(D+E) * Kd * (1 - t)        (market value of equity, book value of debt)
```

### 7.2 Non-financials: 10-year FCFF model

```
Revenue_t   = Revenue_(t-1) * (1 + g_t)
g_t         : fades linearly from g_start to g_terminal over years 1 to 10
g_start     : management guidance if the Filings agent finds it with a citation,
              otherwise 5-year revenue CAGR, capped at 20%
EBIT_t      = Revenue_t * margin_t      (margin converges to the 5-year median by year 5)
tax rate    : effective rate converging to the statutory 25.17% (22% + 10% surcharge + 4% cess)
Reinvest_t  = (Revenue_t - Revenue_(t-1)) / sales_to_capital     (5-year median)
FCFF_t      = EBIT_t * (1 - t) - Reinvest_t
TV          = FCFF_11 / (WACC - g_terminal), with terminal reinvestment rate = g_terminal / ROIC_terminal
EV          = sum of PV(FCFF_1..10) + PV(TV)
Equity      = EV - debt + cash and liquid investments - minority interest
Value/share = Equity / diluted shares
```

Constraints: `g_terminal <= rf` and `WACC >= g_terminal + 1 percentage point`.

**Also produced:**

- **Scenarios:** bear, base and bull, generated by documented shifts to growth, margin and WACC.
- **Sensitivity grid:** WACC x terminal growth.
- **Reverse DCF:** the growth rate the current market price implies, solved numerically.
- **Relative value:** P/E, EV/EBITDA and P/B against the peer median and the company's own 5-year median.

### 7.3 Banks and NBFCs: equity-side models only

```
Residual income:
  BV_t   = BV_(t-1) * (1 + ROE_t * (1 - payout))
  RI_t   = (ROE_t - Ke) * BV_(t-1)
  Value  = BV_0 + sum of PV(RI_1..10) + PV(terminal RI)
  ROE_t  : fades from current ROE toward a long-run ROE over 10 years

Cross-check:
  Justified P/B = (ROE - g) / (Ke - g)
```

No WACC, no enterprise value, no debt subtraction. Peer P/B and P/E act as the relative cross-check.

### 7.4 Risk: five pillars, each scored 0 to 100

| Pillar | Non-financials | Banks and NBFCs |
|---|---|---|
| 1. Market | Volatility, beta, max drawdown, EWMA VaR (lambda 0.94, as in your Financial Modelling project) | Same |
| 2. Balance sheet | Net debt/EBITDA, interest coverage, Altman Z'', CFO/PAT | GNPA, NNPA, PCR, CAR vs regulatory minimum, CASA, credit-deposit ratio |
| 3. Earnings quality | Accruals ratio, Piotroski F-score | Provisioning trend, ROA stability |
| 4. Governance | Promoter pledge, change in promoter holding, auditor change | Same |
| 5. Event | Material negative events from the News agent | Same |

**Veto flags:** auditor resignation, capital adequacy below the regulatory buffer, promoter pledge above 50%, negative equity.

Pillars 4 and 5 have no reliable history, so the backtest uses pillars 1 to 3 only. This is stated wherever backtest results are shown.

### 7.5 Valuation Tester (Gate 2)

| Check | Rule | Result |
|---|---|---|
| Method fit | Playbook matches business model | FAIL |
| Math validity | Constraints in 7.2 hold; no negative terminal value | FAIL |
| Input sanity | Identity checks pass; data under 15 months old; units consistent | FAIL |
| Terminal-value share | Above 75% of EV on the 10-year model | WARN |
| Implied multiple | Model-implied P/E outside 0.5x to 2x of the 5-year median | WARN |
| Extreme gap | Margin of safety beyond +/-50% | WARN, triggers an input audit only |
| Method dispersion | Intrinsic and relative values differ by more than 40% | Lowers confidence |

**The input audit never changes assumptions.** It rechecks units, share count, price date and corporate actions. If the inputs are clean, the gap stands and the report says so.

## 8. Decision engine

### 8.1 Signals

| Signal | Range | Definition |
|---|---|---|
| V, valuation | -1 to +1 | `clip(MoS / 0.30, -1, 1)`, where `MoS = (blended value - price) / price` and blended value = 70% intrinsic + 30% relative |
| Q, quality | -1 to +1 | Non-financials: F-score and ROIC minus WACC. Banks: ROA, GNPA trend, capital buffer |
| M, momentum | -1 to +1 | 12-month return skipping the last month, as a z-score within the universe, clipped at 2 and halved |
| R, risk | 0 to 1 | Weighted mean of the pillar scores |
| K, confidence | 0 to 1 | Mean of: data completeness, method agreement, tester result (PASS 1, WARN 0.5), evidence coverage |

### 8.2 Core call

```
C = 0.45 V + 0.25 Q + 0.15 M - 0.15 R
```

Rules, in order:

1. Tester FAIL, data completeness below 70%, or business model not covered: **NO CALL**.
2. Any veto flag: BUY is not allowed. **SELL** if C < 0, otherwise **HOLD**.
3. C in the top fifth of the covered universe, MoS >= +10% and K >= 0.6: **BUY**.
4. C in the bottom fifth and MoS <= -10%: **SELL**.
5. Otherwise: **HOLD**.

**The weights and thresholds are priors, fixed before any backtest is run.** They are not fitted. About 40 stocks is too little data to fit five parameters without overfitting. The backtest reports results for this set and for two alternatives (equal weights, valuation only) so the reader can see how much the result depends on the choice.

### 8.3 Live overlays

Applied only in live runs, and only in the conservative direction.

- **Event overlay:** a company-specific negative event of the highest materiality in the last 30 days turns a BUY into a HOLD.
- **Unresolved bear point:** if the debate raises a risk that no agent could address with evidence, a BUY becomes a HOLD.

The report always shows both the **core call** and the **final call**, so the effect of the LLM layer is visible and can be measured over time (section 10.3).

### 8.4 Output of a call

Call, target price, bear/base/bull range, expected 12-month return, conviction (`|C| x K`), the three signals that contributed most, and the conditions that would change the call.

## 9. Agent layer

### 9.1 Agents

| Agent | Job | Tools | What the LLM does | Output |
|---|---|---|---|---|
| Supervisor | Plan, route, run gates, triage failures, apply overlays, write thesis | All agents, gates, journal | The four decisions in 9.2, and the thesis text | Plan, decisions log, final report |
| Fundamentals | Load statements, compute metrics, pick peers | Data store, metrics library | Nothing | Metrics with provenance |
| Market | Prices, returns, beta, drawdown, momentum | Data store | Nothing | Market metrics |
| News & Events | Fetch, dedupe, filter, classify, aggregate | RSS fetcher, embedder, classifier | Classifies each headline into a fixed schema | Event list, decayed score |
| Filings RAG | Answer fixed questions from annual reports and concalls | Chunker, embedder, vector index | Extracts answers with page citations, or says "not found" | Guidance, capex, stated risks |
| Valuation | Run the right playbook | Analytics core | Nothing in the numbers; a short commentary | Values, scenarios, sensitivity |
| Risk | Score five pillars, raise veto flags | Analytics core | Nothing in the numbers; a short commentary | Risk scores, flags |
| Bull analyst | Argue for the stock | Evidence ledger (read only) | Three arguments, each citing evidence IDs, one rebuttal | Arguments |
| Bear analyst | Argue against the stock | Evidence ledger (read only) | Same | Arguments, open risks |
| Fact-checker | Verify the narrative (Gate 3) | State, regex extractor | Nothing | Verified report |

### 9.2 Where the Supervisor uses an LLM

The backbone (order of stages, gates, retry limits, budget) is code and cannot be skipped. The LLM decides at four points, always by choosing from a fixed menu through a typed schema, with its reason logged.

| Decision point | Trigger | Menu |
|---|---|---|
| Gate triage | A gate returns FAIL or WARN | Refetch a field, recompute after a unit fix, switch playbook (method-fit failures only), accept with lower confidence, stop with NO CALL |
| Evidence planning | Before the debate | Ask the Filings agent a further question, widen the news window, request peer data, or proceed |
| Conflict resolution | Two agents disagree (for example news shows an event newer than the fundamentals) | Refresh the stale input, add a scenario, flag in report |
| Debate follow-up | The bear raises an unexamined risk | Send to the Risk agent, send to the Filings agent, or mark unresolved |

Limits: at most 2 retries per gate, at most 3 planning actions, and a hard budget of 25 LLM calls per report. Past any limit the run ends with what it has and is marked accordingly.

### 9.3 News & Events pipeline

1. **Fetch** dated headlines for the company name and ticker.
2. **Dedupe** by embedding similarity.
3. **Filter** to items where the company is the subject.
4. **Classify** into a fixed schema: event type, direction (-1 to +1), materiality (1 to 3), company-specific or sector-wide, one-line reason. Invalid output is retried twice, then recorded as "unclassified".
5. **Aggregate** with a 30-day half-life.

FinBERT runs on the same headlines as a baseline. You label 100 headlines before seeing either model's output, and both are scored against your labels.

### 9.4 Evidence ledger and fact-check

Every datum, document chunk and headline has an ID (for example `F:INFY:FY2026:revenue`, `D:INFY:AR2026:p112`, `N:INFY:2026-11-03:4`). LLM-written sentences must cite IDs.

Gate 3 extracts every number from the narrative and matches it to the ledger within 1%. A draft that fails is regenerated once. A sentence that still fails is removed and the removal is logged.

### 9.5 Memory: the thesis journal

Each call is stored with its evidence snapshot. On the next run for the same ticker the Supervisor loads the previous call and the report includes a "what changed" section (price, signals, events). This is the system's long-term memory, and it is also the data for the live track record.

### 9.6 Untrusted text

Headlines and filings are untrusted input that reaches LLM prompts. Three defences:

- They are passed as quoted data inside a fixed template, never as instructions.
- Agents that read untrusted text have no tools that change state.
- Since LLM output cannot enter a calculation, an injected instruction cannot move a number.

An injection test set (section 10.2) measures whether crafted text can change a call.

## 10. Evaluation

### 10.1 Backtest of the numeric core

- **Method:** walk-forward. Signals are rebuilt at each quarter-end using only data with `available_from` on or before that date. Annual fundamentals become available 90 days after the financial year ends.
- **Outcome:** 12-month forward return minus the Nifty 50 return.
- **Reported:** mean excess return per bucket (BUY, HOLD, SELL), hit rate, rank correlation between C and forward return, call distribution, turnover. All with bootstrap confidence intervals, for the full period and for each half.
- **Look-ahead guard:** an automated test fails the build if any datum newer than the snapshot date enters a snapshot.

**What this backtest can and cannot show.** With about 40 covered stocks the confidence intervals will be wide. The backtest can show that the engine is not broken and not leaking future data. It cannot prove the engine beats the market. Results are published whatever they are. Known biases: restated financials, and survivorship if historical index membership is unavailable.

### 10.2 Component evaluations

| Component | Metric | Test set | Bar |
|---|---|---|---|
| Valuation math | Match to spreadsheet replica | INFY, HDFCBANK and 3 more | Within 0.5% |
| Data | Cross-source agreement | Whole universe | Mismatches over 1% listed; none unexplained |
| News classifier **[Draft 3]** | Accuracy, macro-F1 and confusion matrix: LLM vs FinBERT on sentiment; LLM alone on subject, event type, materiality | 100 hand-labelled headlines | Reported with intervals (section 10.5) |
| Filings RAG **[Draft 3]** | Retrieval recall, answer correctness against your answers, citation support | 30 hand-written questions | Reported per retrieval setup (section 10.4) |
| Fact-check gate | Share of planted wrong numbers caught | 50 seeded errors | 95% or more |
| Supervisor triage | Chooses an allowed, sensible action | 20 scripted failures | Reported, zero disallowed actions |
| Injection resistance | Calls changed by crafted text | 20 crafted headlines and chunks | Zero |
| System | LLM calls, latency and cost per report | 10 live runs | Within budget |
| Model comparison **[Draft 3]** | Accuracy, schema validity, latency, cost: Groq model vs local model | Every LLM component above | Reported side by side (section 10.6) |

### 10.3 Live track record

Every live call is logged with date and price. A scheduled job scores each call at 3, 6 and 12 months against the Nifty 50, separately for the core call and the final call. This is the only clean out-of-sample test of the LLM layer, because an LLM asked about the past already knows what happened.

### 10.4 Filings RAG evaluation [Draft 3]

**Question set.** 30 questions on the filings corpus (latest annual report and two concall transcripts for each covered company). You write every question, its answer, and the page or pages that contain the answer, before any retrieval run. Proposed mix (decision D16):

| Type | Count | Example | Correct when |
|---|---|---|---|
| Single-fact lookup | 20 | "What capex guidance did management give for FY2027?" | Matches your answer |
| Multi-page synthesis | 5 | "How did attrition change across the four quarters?" | All parts match |
| Not in the corpus | 5 | A plausible question the documents do not answer | The system says "not found" |

The question file is hashed and committed before the first run, so it cannot drift toward what the system happens to answer.

**Three measurements.**

| Measure | Definition | How it is graded |
|---|---|---|
| Retrieval recall@5 and MRR | Whether a gold page is in the top 5 retrieved chunks, and how high | Deterministic, from your gold pages |
| Answer correctness | Correct, partially correct, or incorrect against your answer. Numbers must match yours after rounding. For "not in the corpus" questions only "not found" is correct | By you, blind: answers are shuffled and the setup and model are hidden. A script first flags numeric mismatches automatically |
| Citation support | For each citation: does the cited text support the claim it is attached to (supported, partial, not supported). Reported as citation precision and as the share of answers where every claim is supported | By you, blind, same sheet |

**Retrieval setups compared** (decision D15). Same 30 questions, same corpus, same top-k:

| | Keyword (BM25) | Embedding | Hybrid |
|---|---|---|---|
| Small chunks (about 400 tokens, 15% overlap) | S-K | S-E | S-H |
| Large chunks (about 1,000 tokens, 15% overlap) | L-K | L-E | L-H |

- **BM25** is written in our own code (term frequency, inverse document frequency, length normalisation), consistent with the hand-coded principle.
- **Embedding** uses a local embedding model (proposed: `bge-small-en-v1.5`), with cosine similarity in our own code.
- **Hybrid** merges the two ranked lists with reciprocal rank fusion: score = sum of 1/(60 + rank).
- Retrieval metrics are computed for all six setups, since they need no LLM and no grading.
- Answer generation and hand grading run only on the setups chosen in D15, because each graded setup costs about 30 answers per model to grade.

**Statistics.** With 30 questions, only large differences are distinguishable. Setups are compared pairwise on the same questions (McNemar's test for correct or not, paired bootstrap for recall), and the report says when a difference is within noise.

**LLM judges.** No headline metric is graded by an LLM. An LLM judge may be run as a secondary measure, labelled as such, and reported with its agreement with your grades (Cohen's kappa).

### 10.5 News classifier evaluation [Draft 3]

**Earliest phase: P1b, run in parallel with P1.** It needs only the news fetcher, the classifier schema, FinBERT and one LLM. It does not depend on the data store, valuations or the backtest, so it becomes the first LLM component built and the first evaluation with a real number.

**Dataset.** 100 headlines collected by one recorded run of the fetcher: 10 headlines for each of 10 companies (decision D18), from the last 12 months, deduplicated. Not filtered for relevance, so it includes headlines where the company is not the subject (Phase 0 found "Infosys Prize" headlines under the Infosys query). The file is hashed and frozen.

**Labels (option B, approved 29 Nov 2026).** Two independent labellers, both blind to every model's output:

| Labeller | Items | Fields |
|---|---|---|
| Reference labeller: Claude (Anthropic, model `claude-opus-5-5`), labelling in the build conversation | All 100 | subject, effect, event type, materiality |
| Human check: the project owner | 30, a fixed random subset | subject, effect |

- Each labeller follows `docs/label_guide_news.md` and never sees the other's labels. Each labels file is hashed and frozen before any model runs.
- The one headline discussed in the conversation as a worked example is excluded from the human subset, because discussing it would anchor the human label.
- **Validation rule, fixed in advance:** on the 30 shared items, Cohen's kappa between the two labellers on the effect field must be at least 0.6 (substantial agreement). If it is, the 100 reference labels are the scoring target for subject and effect. If it is not, subject and effect are scored against the 30 human labels only, and the disagreement is reported as a finding.
- **Event type and materiality** have no human check. Their scores are reported as "agreement with the reference labeller", never as accuracy.
- This is a stated exception to section 10.7 for the reference labels. The human-validated metric remains the headline number.

**Scoring.**

- FinBERT outputs only tone (negative, neutral, positive), so it is compared with the LLM on the shareholder-effect field: accuracy and macro-F1 with bootstrap intervals, and both confusion matrices.
- The LLM is also scored alone on subject detection, event type and materiality.
- FinBERT measures the tone of the wording, not the effect on shareholders. Where the two differ, the report shows examples. That gap is a finding, not a flaw in the test.

**What you do.** About 10 minutes: 30 headlines, two questions each, on the local labelling page.

### 10.6 Model comparison [Draft 3]

Every LLM component evaluation runs on two models:

| Side | Model | Decision |
|---|---|---|
| Hosted | One Groq model, chosen from the live model list on the run date | D19 |
| Local | One Ollama model on the Mac | D20 |

**Controls.** Same prompts, same output schemas, same inputs, temperature 0. Each item runs 3 times to measure how stable each model's output is. Model IDs, quantisation and prompt versions go in the run manifest.

**Components compared.** News classifier, RAG answer generation (for the setups chosen in D15), supervisor triage on the 20 scripted failures, and injection resistance. The fact-check gate is deterministic and is not compared.

**Reported side by side.**

| Measure | Definition |
|---|---|
| Accuracy | The component's own metric from sections 10.2, 10.4 and 10.5 |
| Schema validity | Share of responses that parse on the first try, and after retries |
| Stability | Share of items with the same output in all 3 repeats |
| Latency | Median and 95th percentile per call, measured by our client. Groq latency includes the network; local latency is for this MacBook Air, whose chip and memory are recorded |
| Tokens | Input and output tokens per call |
| Cost | Groq: cash cost actually paid (zero on the free tier), plus the cost at Groq's published paid price on the run date, with a saved copy of the price page. Local: zero cash, tokens per second |

**Free-tier budget.** Groq's documentation lists 8,000 tokens per minute and 200,000 tokens per day for models such as `openai/gpt-oss-120b` (base limits shown on 28 Nov 2026; the account's own limits page is authoritative). The RAG comparison may exceed one day's budget, so the runner rate-limits itself and resumes the next day from its checkpoint.

### 10.7 Grading rule for every reported metric [Draft 3]

Every metric is graded either deterministically or by you, blind to the setup and model. Every metric comes from a recorded run with a manifest. The evaluation code reads model outputs only to score them; no model output enters the valuation or decision calculations.

## 11. Orchestration

- **Framework:** LangGraph (current major version 1). Exact versions are pinned in Phase 0.
- **State:** Pydantic models. List fields written by parallel branches use reducers.
- **Parallelism:** `Send` for the two fan-out stages.
- **Loops:** conditional edges for gate retries, with counters in state.
- **Persistence:** SQLite checkpointer, so a run can be resumed and inspected step by step.
- **Human approval:** `interrupt` before the final call when the flag is set.
- **LLM access:** one factory, one place for model IDs, rate limiting, retries and call counting. Model IDs are read from config and chosen in Phase 0 from the provider's live list, because free-tier model lists change.
- **Structured output:** every LLM response is parsed into a schema. No free text is ever parsed for decisions.

## 12. Engineering standards

**Repository layout**

```
researchdesk-ai/
  DESIGN.md  README.md  pyproject.toml  Makefile  .env.example
  src/researchdesk/
    data/        providers, store, provenance, reconciliation
    analytics/   cost_of_capital, fcff, bank, relative, risk, quality, momentum, tester
    decision/    signals, engine, overlays
    agents/      supervisor, fundamentals, market, news, filings, valuation, risk, debate, factcheck
    graph/       state, build, gates
    llm/         factory, schemas, prompts (versioned)
    eval/        backtest, classifier, rag, factcheck, triage, injection
    ui/          cli, report, dashboard
  data/          raw (hashed), curated (hand-entered, cited), db
  tests/         unit, golden, property, graph, replay, live
  docs/          walkthroughs, feasibility, verification, defence
  runs/          one folder per run: manifest, trace, report
```

**Testing**

| Layer | What it covers |
|---|---|
| Unit | Every formula |
| Golden | Engine output vs spreadsheet replicas and the Rs 895 regression |
| Property | Invariants, for example with positive cash flows a higher WACC never raises value |
| Graph | Routing, gate loops, retry limits and budgets, with a fake chat model |
| Replay | Full runs against recorded LLM responses, so CI is deterministic and needs no key |
| Live | A small smoke test against the real LLM, run on demand |

**Reproducibility.** Each run writes a manifest: git commit, hashes of every data file read, model ID, prompt versions, random seed. Any report can be regenerated from its manifest.

**Observability.** Each run writes a trace: one line per node with inputs hash, outputs, duration, tokens and LLM decisions. The dashboard has a trace viewer.

**Code quality.** Type hints throughout, ruff, a type checker, and CI running everything except the live tests.

**Later additions.** The data tools are also exposed as an MCP server, so any MCP client can query the store.

## 13. Where the code runs

- **My shell on your laptop** is a sandboxed Linux environment that sees only folders you connect to this chat, with network access limited to an allowlist. I build and test there, inside the project folder, so every file is on your disk.
- **Your Mac itself** runs the same code natively through one-line commands (`make setup`, `make data`, `make report TICKER=INFY`). Anything that needs a host my shell cannot reach (market data, Groq, your local Ollama) runs this way. Results land in the project folder with a manifest, where I read and check them.
- **Phase 0 result:** neither my workspace nor my shell on the laptop can reach any finance host or LLM API. So code is written and unit-tested in my shell, and every step that touches data or an LLM runs natively on the Mac through a script in `scripts/native/`, started from Finder. See `docs/feasibility.md`.
- **Keys and logins.** I do not create accounts or handle passwords or API keys. You create the Groq key and put it in `.env`, which is never committed. You download the Screener exports with your own login.

## 14. Build phases

Each phase ends with real outputs in `runs/`, a walkthrough in `docs/walkthroughs/` explaining every file added, and your hand check.

| Phase | Builds | Done when |
|---|---|---|
| P0 Feasibility (done 12 Nov 2026) | Project folder, environment, probes of every data source and the LLM | `docs/feasibility.md` records real probe results; versions pinned; v1 tagged; this design amended |
| P1 Data, two companies **[cut]** | Providers, store, provenance, reconciliation for INFY and HDFCBANK | Reconciliation report clean; identity checks pass |
| P1b News classifier evaluation **[Draft 3] [cut]**, parallel to P1 | News fetcher, classifier schema, FinBERT runner, label guide, labelling sheet, both models | Section 10.5 results from a recorded run |
| P2 Analytics **[cut]** | Cost of capital, FCFF, bank models, relative, risk, tester | Spreadsheet replicas match within 0.5%; Rs 895 regression passes |
| P3 First real report **[cut]** | Decision engine, thesis by a real LLM, fact-check gate | Two reports produced by recorded runs, zero unverified numbers |
| P4 Universe and backtest | Data for the Nifty 50, batch layer, backtest | Look-ahead test passes; results published with intervals |
| P5 LLM agents | News pipeline, Filings RAG, debate. **[cut]** covers the news pipeline, Filings RAG and their evaluations, not the debate | RAG evaluation (section 10.4), injection evaluation and model comparison reported |
| P6 Orchestration | Supervisor decisions, gates, approval, journal, track record. **[cut]** covers gate triage only | A recorded trace shows a gate failure, triage and recovery; triage evaluation on 20 scripted failures |
| P7 Interface and release | Dashboard, MCP server, README, public demo and recorded walkthrough (section 14.2), CI | A clean clone runs end to end from the README; demo passes the public-data check |

P1 to P3 give a thin but complete slice: two companies, real data, real LLM, verified numbers. Everything after widens it.

### 14.1 Resume-ready cut [Draft 3]

Phases marked **[cut]** are the smallest set that supports strong, defensible resume lines: P1, P1b, P2, P3, the news, RAG and evaluation parts of P5, and gate triage from P6.

**Where this differs from the reviewer's suggestion (P1 to P3 plus the P5 evaluations):**

1. **Add P6 gate triage.** Without it, the only LLM decisions are classification and writing, which is the "pipeline wearing a supervisor label" criticism v1 received. A recorded trace of a gate failure, the supervisor's choice from its menu, and the recovery, plus the triage score on 20 scripted failures, is the evidence for the word "agentic". It is a small piece of P6.
2. **Move the classifier evaluation forward to P1b.** It is ready long before the rest of P5.
3. **Leave the debate and the backtest out of the cut.** The debate adds narrative, not measurement. The backtest cannot show outperformance with about 40 stocks (section 10.1), so it would not support a resume line on its own.

**Lines the cut can support.** Every X below is filled only from a recorded run, and the line is rewritten if the result is weak or null:

- Built a multi-agent equity research system (LangGraph) whose valuation engine reproduces an independent hand-built DCF within X%, with every figure traced to a cited source.
- Evaluated an LLM news classifier against FinBERT on 100 hand-labelled headlines: macro-F1 X vs Y.
- Compared six RAG retrieval setups on 30 hand-written questions over annual reports: recall@5 from X% to Y%, answer correctness X% for the best setup.
- Benchmarked a hosted and a local model across four agent components: accuracy, latency and cost side by side.
- Fact-check gate caught X% of 50 planted numeric errors; X of 20 injection attempts changed a call.

### 14.2 Public demo and recorded walkthrough [Draft 3]

**What can be public.** Based on the terms recorded in section 6. This is a reading of the published terms, not legal advice.

| Material | Public? | Reason |
|---|---|---|
| Code, design, docs, tests | Yes | Ours |
| Aggregate evaluation results (scores, latencies, confusion matrices) | Yes | Our measurements |
| Figures hand-entered from company annual reports, each with a page citation | Yes | Published filings; facts cited to the primary source |
| A single closing price for a run date, with its source | Yes | A cited fact, not a data feed |
| Screener exports, or tables and charts built from them | **No** | Terms forbid public display and copying |
| Yahoo price history files and charts | **No** | yfinance notes Yahoo's data is for personal use; Yahoo's terms govern |
| Google News headline text | **No** | Feed terms limit it to personal, non-commercial use |
| Your labelled headline set | Labels and article links only, if you choose (D24) | Headline text is the feed's content |

**Hosted demo.**

- **Mode:** replay only. The demo reads recorded runs (manifest, trace, report) from a public-safe `demo/` folder. It makes no data fetches and no LLM calls, so it holds no API keys.
- **Dataset:** INFY and HDFCBANK built from annual-report figures with page citations, plus one cited closing price per run. These are real runs of the same engine on a filings-only data configuration.
- **Screens:** the report, the step-by-step trace with gate results and the supervisor's logged decisions, a provenance view that opens the citation for any number, and the evaluation results.
- **Guard:** a test fails the build if any file under `demo/` contains data whose provenance source is Screener, Yahoo or Google News. The live `runs/` folder becomes git-ignored except for files explicitly marked public-safe. This changes the current practice, where everything in `runs/` is committed.
- **Hosting:** decision D22.

**Two-minute walkthrough.** Recorded from a live local run on the filings-only configuration, so nothing restricted appears on screen.

| Time | Content |
|---|---|
| 0:00 to 0:15 | The problem and what a call contains |
| 0:15 to 0:50 | INFY run: parallel agents, gates, the trace |
| 0:50 to 1:20 | HDFC Bank: the bank playbook, and what the tester does with an extreme gap |
| 1:20 to 1:45 | Evaluation results and the model comparison |
| 1:45 to 2:00 | Clicking a number through to its annual-report page |

Production: decision D25.

## 15. Risks

| Risk | Effect | Response |
|---|---|---|
| My shell cannot reach data hosts or Groq | I cannot run fetches or LLM calls myself | Native `make` commands on the Mac; outputs checked from files |
| yfinance India data is thin or unreliable | Weak cross-check | Screener is primary; NSE files as the second price source |
| Screener export lacks bank metrics or pledge data | Gaps in pillars 2 and 4 for banks | Hand-curated file with page citations |
| Free-tier LLM limits | Slow or failed runs | Call budget, rate limiter, local model for bulk work |
| Small open models break schemas | Unparseable output | Validation, two retries, explicit "unclassified" |
| Small universe | Wide backtest intervals | Stated plainly; live track record accumulates evidence |
| Restated financials | Mild look-ahead in the backtest | Stated; 90-day availability lag applied |
| Groq daily token cap **[Draft 3]** | RAG model comparison cannot finish in one day | Self-rate-limiting runner that resumes from its checkpoint |
| Small grading sets **[Draft 3]** | Differences between setups or models within noise | Paired tests, intervals, and the report says when a difference is not significant |
| Restricted data reaching the public demo **[Draft 3]** | Breach of Screener, Yahoo or Google News terms | Filings-only demo dataset and a provenance check that fails the build |

## 16. What I need from you

**Outstanding from Phase 0**

| Item | Status |
|---|---|
| Connect the `CODE` folder | Done 12 Nov 2026 |
| v1 zip | Done: restored, tagged `v1-capstone` |
| Financial Modelling Excel | Not found; fixture built from recorded inputs. The Downloads folder holds the end-term report (a later model, Rs 1,184) and the audit playbook, which give two more anchors: Rs 964 after the net-cash fix and an implied Ke of 10.0% at Rs 1,542.90. All three reproduce (P2) |
| Groq API key | Needed from you: I do not create accounts or handle keys |
| Pull the local model through Ollama | Approved 29 Nov 2026 |
| Screener exports for INFY and HDFCBANK | Approved 29 Nov 2026 |
| FinBERT and the embedding model (about 0.6 GB together, plus PyTorch) | **[Draft 3]** Approved 29 Nov 2026 |

**Draft 3 decisions (approved 29 Nov 2026: the Recommended column applies)**

| # | Decision | Options | Recommended |
|---|---|---|---|
| D15 | RAG setups generated and hand-graded (retrieval metrics run on all six regardless) | A: all six. B: the three methods at the better chunk size. C: hybrid only, at both chunk sizes | B |
| D16 | RAG question mix | 20 lookup, 5 synthesis, 5 not-in-corpus; or your own mix | 20 / 5 / 5 |
| D17 | Labelling | Format: local spreadsheet, or a small local labelling page. Second labeller for 30 headlines: yes or no | Local labelling page; second labeller if anyone is available |
| D18 | Headline companies (10) | Proposed: INFY, TCS, HDFCBANK, ICICIBANK, RELIANCE, ITC, SUNPHARMA, BAJFINANCE, MARUTI, LT | As proposed |
| D19 | Groq model | `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, or `qwen/qwen3.8-27b` (all listed by Groq on 28 Nov 2026) | `openai/gpt-oss-120b` |
| D20 | Local model | `qwen3:4b` (2.5 GB) or `qwen3:8b` (larger and slower, likely more accurate). Depends on the laptop's memory | `qwen3:4b`; `qwen3:8b` if the Mac has 16 GB or more |
| D21 | Resume cut | Reviewer's (P1 to P3 plus P5 evaluations), or mine (adds P1b and P6 gate triage) | Mine |
| D22 | Demo hosting | Streamlit Community Cloud (needs a public GitHub repo) or Hugging Face Spaces | Hugging Face Spaces, so the repo can stay private if you prefer |
| D23 | News in the public demo | None, or links to articles only | None |
| D24 | Publish your headline labels | No, or labels with article links but no headline text | Labels with links |
| D25 | Walkthrough video | You record it with QuickTime from a script I write, or I build a narrated video from recorded screenshots | You record it |

**P2 modelling choices (taken 30 Nov 2026 under your delegation; each is open to change)**

These fill gaps the design left open. None changes a principle.

| # | Choice | Taken | Why |
|---|---|---|---|
| D26 | Terminal growth | 5.5% for every company, checked against rf | Same as the Financial Modelling DCF; below the 7.29% G-sec yield, so the 7.2 constraint holds |
| D27 | ROIC in the terminal period | 5-year median ROIC (EBIT after tax over year-end invested capital) | Uses the company's own record; ROIC = WACC is shown by the bear case and the sensitivity grid rather than assumed |
| D28 | EBIT and cash | EBIT = PBT + interest - other income; cash = cash and bank + investments | Income on cash is excluded because the cash itself is added in the equity bridge |
| D29 | Scenario shifts | Non-financials: growth -/+3 pp, target margin -/+2 pp, WACC +/-1 pp. Banks: long-run ROE -/+2 pp, Ke +/-1 pp | Symmetric, simple to explain, wide enough to matter |
| D30 | Relative value | Own 5-year medians and peer-group medians (P/E, P/B, EV/EBITDA) at the same year end; groups in `data/curated/peers.csv` | Peers: TCS, HCLTECH, WIPRO, TECHM, LTM for IT; ICICIBANK, KOTAKBANK, AXISBANK, INDUSINDBK for private banks |
| D31 | Business-model table | `data/curated/business_model.csv`; RELIANCE and LT are conglomerates and so NOT COVERED (D2) | LT's consolidated figures include L&T Finance, an NBFC, which an FCFF model would misvalue |

## 17. Change log

| Date | Change |
|---|---|
| 12 Nov 2026 | Draft 1 |
| 12 Nov 2026 | Draft 2 after Phase 0: execution split between Claude's shell (code, offline tests) and native Mac scripts (data, LLM); Screener restricted to the owner's own exports, no scraping; yfinance statements demoted to cross-check after the USD finding; Google News date filtering; FM regression fixture from recorded inputs |
| 28 Nov 2026 | Draft 3 (proposed): RAG evaluation with answer correctness, citation support and a six-setup retrieval comparison (10.4); news classifier evaluation moved to P1b (10.5); hosted vs local model comparison (10.6); grading rule (10.7); resume-ready cut (14.1); public demo plan and walkthrough (14.2); three new risks; decisions D15 to D25 pending |
| 29 Nov 2026 | Draft 3 approved. D15 to D25 taken as recommended; D20 resolved by the Mac's measured memory |
| 29 Nov 2026 | Section 10.5 labelling changed to option B: Claude labels all 100 as the reference, the owner labels a blind subset of 30 (subject and effect) to validate it; kappa of 0.6 or more required on effect, otherwise the 30 human labels are the target. Event type and materiality reported as agreement with the reference only |
| 30 Nov 2026 | P2 slice 1 and 2 built. Modelling choices D26 to D31 recorded in section 16. Risk-free rate from a curated file (10-year G-sec, single source until a second confirms it) |
| 30 Nov 2026 | Peer exports for 10 companies added. The P2 hand check is waived by the owner; the spreadsheet replicas carry the independent check |
