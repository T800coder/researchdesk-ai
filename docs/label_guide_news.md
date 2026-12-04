# Label guide: news headlines (P1b)

You label 100 headlines before any model sees them. Your labels are the ground truth every model is scored against, so consistency matters more than speed. Expect about 90 minutes.

## Rules

1. **Judge the headline text only.** Do not open the article or look anything up. The models see only the headline, so you should too.
2. **Judge from the shareholder's point of view** on the day the headline appeared.
3. **When torn between two answers, pick the more cautious one:** neutral over positive or negative, the lower materiality, "other" over a guessed event type.
4. **Do not change labels after you finish.** The file is frozen and hashed before any model runs.

## The four questions

### 1. Is the company the subject?

**Yes** if the headline is mainly about this company, its business, its shares, its results or its management.

**No** if the company is only mentioned, is one of many in a list, or the name matches something else (a foundation, a prize, a person, another company with a similar name).

| Illustrative headline (made up) | Subject? |
|---|---|
| "Acme Corp wins Rs 2,000 crore order from state utility" | yes |
| "Acme Foundation prize awarded to six scientists" | no |
| "Nifty ends higher; Acme, Beta and Gamma among top gainers" | no, unless Acme is the focus |

If the answer is **no**, still answer the other three questions for the company named, which will usually be neutral, other, 1.

### 2. Effect for the company's shareholders

| Value | Use when |
|---|---|
| positive | The news, if true, plausibly raises the company's value: better results than before, an order win, a favourable ruling, an upgrade |
| negative | It plausibly lowers value: weaker results, a penalty, a probe, a downgrade, a key exit, a lost contract |
| neutral | No clear direction, routine, mixed, or not about the company |

Wording is not the test. "Profit falls 2% but beats estimates" can be positive; an upbeat-sounding award story can be neutral.

### 3. Event type

| Value | Covers |
|---|---|
| earnings | Quarterly or annual results, profit, revenue, margins |
| guidance | Management outlook or targets for future periods |
| regulatory | Regulators, government, tax authorities, licences, policy aimed at the company |
| management_change | CEO, CFO, board or other leadership appointments and exits |
| m_and_a | Acquisitions, mergers, stake sales, demergers |
| litigation | Court cases, disputes, arbitration |
| rating_action | Broker or credit rating changes, target price changes |
| order_or_contract | New orders, deals, contracts, partnerships |
| other | Everything else, including market-movement stories and awards |

If two apply, pick the one the headline leads with.

### 4. Materiality

| Value | Meaning |
|---|---|
| 1 | Unlikely to move the share price: routine, small, or not about the company |
| 2 | Could move the price modestly or matters for the thesis over time |
| 3 | Likely to move the price meaningfully in the short term: major results surprise, large order relative to company size, a serious regulatory action, a CEO exit |

## Second labeller (optional)

If someone else can help, they label a fixed set of 30 headlines with `researchdesk label --labeller second`, without seeing your labels. The agreement between you two is the practical ceiling for any model.
