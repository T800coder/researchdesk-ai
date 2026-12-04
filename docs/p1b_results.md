# P1b results: news classifier evaluation (prompt news-v1)

Run: `runs/p1b/scores_news-v1.json` (scored 2026-11-30 05:41 UTC). Raw calls are in
`runs/p1b/private/` and are not committed (Google News text is personal-use only).

## 1. Which labels are the target

Two labellers, both frozen with sha256 locks before any model ran:

| Labeller | Items | Fields |
|---|---|---|
| reference (Claude) | 100 | subject, effect, event_type, materiality |
| human (Ishitva, blind) | 30 | subject, effect |

Rule fixed in advance (DESIGN 10.5): the reference labels become the scoring target only if
Cohen's kappa on effect is at least 0.6 on the 30 shared items.

| Field | Raw agreement | Cohen's kappa |
|---|---|---|
| subject | 0.867 | 0.586 |
| effect | 0.433 | **0.105** |

Result: the reference is **not validated**. Subject and effect are scored against the 30
human labels only. Event type and materiality are reported only as agreement with the
reference, never as accuracy.

Why they disagree: the reference called 21 of the 30 items neutral; the human called 12
neutral, 12 positive and 6 negative. 14 of the 17 effect disagreements are reference
neutral vs human positive or negative. The two labellers use different thresholds for
"this moves the stock", which is the reason a human check exists. This is a finding, not
a failure to hide.

## 2. Scores against the human labels (n = 30, 95% percentile bootstrap CIs)

Effect label mix in the target: positive 12, neutral 12, negative 6.

| Model | Effect accuracy | Effect macro-F1 | Subject accuracy | Subject macro-F1 |
|---|---|---|---|---|
| FinBERT (ProsusAI/finbert) | 0.633 [0.467, 0.800] | 0.582 [0.392, 0.748] | n/a | n/a |
| gpt-oss-120b (Groq) | **0.700** [0.533, 0.867] | **0.661** [0.474, 0.814] | **0.933** [0.833, 1.000] | **0.907** [0.744, 1.000] |
| qwen3:8b (local, Ollama) | 0.533 [0.367, 0.700] | 0.510 [0.324, 0.679] | 0.767 [0.600, 0.900] | 0.610 [0.412, 0.814] |

Scores use repeat 1 of each LLM. All confidence intervals overlap: with 30 items the
ranking is suggestive, not proven. The one clear pattern in the confusion matrices is
that every model gets positive news mostly right and struggles with neutral.

## 3. Agreement with the reference on all 100 items

| Model | Event type agreement | Materiality agreement |
|---|---|---|
| gpt-oss-120b | 0.85 [0.78, 0.92] | 0.28 [0.20, 0.38] |
| qwen3:8b | 0.74 [0.65, 0.82] | 0.20 [0.13, 0.28] |

Materiality agreement is low for a systematic reason: the reference rated 89 of 100
items "1" (unlikely to move the price), while both models mostly chose "2". That is the
same cautious-reference pattern seen on effect, so it says as much about the reference as
about the models.

## 4. Reliability, speed and cost

| Model | Calls | Parse rate (first try) | Stable across 3 repeats | Latency median / p95 (s) | Tokens per call (in / out) |
|---|---|---|---|---|---|
| FinBERT | 100 | 1.00 | n/a (deterministic) | 0.012 / 0.155 | n/a |
| gpt-oss-120b | 300 | 1.00 | 0.64 all labels (effect 0.81, subject 0.99) | 1.43 / 6.53 | 433 / 280 |
| qwen3:8b | 300 | 1.00 | 1.00 | 4.25 / 5.15 | 359 / 63 |

Stability is the share of the 100 items whose label fields are identical in all three
repeats (the free-text reason is excluded). qwen3:8b runs at temperature 0 with a fixed
seed and is fully repeatable; gpt-oss-120b on Groq is not, even at temperature 0.

Cost equivalent (DESIGN 10.6): at Groq's listed $0.15 per million input and $0.60 per
million output tokens for gpt-oss-120b (checked 30 Nov 2026), the 300 calls cost about
$0.07, or about $0.023 per 100 headlines. The free tier covered all of it. qwen3:8b and
FinBERT cost nothing beyond the Mac's electricity.

## 5. What this means for the build

- gpt-oss-120b is the best classifier here on every field, but a third of its outputs
  change between runs. Any pipeline use must take a majority vote of 3 calls or cache one
  run, and the report must record which.
- qwen3:8b is the private, repeatable fallback, clearly weaker on subject.
- FinBERT is a cheap, fast effect baseline that the 8B LLM does not beat.
- Materiality from these models is not usable as a calculation input; it stays
  descriptive, consistent with "no LLM output enters a calculation".
- Known limitations: 30 target items; one human labeller; the headline set contains
  paraphrased duplicates; a single prompt version (news-v1).
