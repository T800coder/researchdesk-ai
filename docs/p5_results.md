# P5 Evaluation Results — Filings RAG & Prompt-Injection Resistance

Public evaluation summaries live in [`runs/p5/rag_retrieval.json`](../runs/p5/rag_retrieval.json), [`runs/p5/rag_scores.json`](../runs/p5/rag_scores.json), [`runs/p5/injection_groq_openai-gpt-oss-120b_summary.json`](../runs/p5/injection_groq_openai-gpt-oss-120b_summary.json), and [`runs/p5/injection_ollama_qwen3-8b_summary.json`](../runs/p5/injection_ollama_qwen3-8b_summary.json). Shuffled model-blind answer sheet for optional manual review: [`runs/p5/rag_blind_sheet_v1.csv`](../runs/p5/rag_blind_sheet_v1.csv). Raw per-call logs live in git-ignored `runs/p5/private/`.

---

## 1. Frozen 30-Question Filings Benchmark

- **Dataset:** [`data/curated/rag_questions_v1.jsonl`](../data/curated/rag_questions_v1.jsonl)
- **Lock SHA-256:** `a8afd051f4971515320cc61836fa1eadc49dd58c11255299625fb97463642934` ([`rag_questions_v1.lock.json`](../data/curated/rag_questions_v1.lock.json), frozen before running any retriever)
- **Corpus:** `INFY/consolidated_FY2026.pdf` (82 pages) and `HDFCBANK/annual_report_FY2026.pdf` (629 pages)
- **Composition (30 questions):** `20` single/dual-page lookups + `5` multi-page synthesis + `5` verified `not_in_corpus` questions (15 per company: 10 lookup, 2–3 synthesis, 2–3 out-of-corpus).

---

## 2. Retrieval Comparison Across 6 Setups (`runs/p5/rag_retrieval.json`)

Fixed `top_k = 5`, dense embedder `BAAI/bge-small-en-v1.5`. Chunk counts:
- **`S` (300 words, 45 overlap):** `INFY` `170` chunks, `HDFCBANK` `1,058` chunks (`1,228` total)
- **`L` (750 words, 112 overlap):** `INFY` `68` chunks, `HDFCBANK` `423` chunks (`491` total)

Evaluated over all **`25` in-corpus questions** (`20` lookup + `5` synthesis):

| Setup | Size | Method | Recall@5 | 95% CI | All-Gold@5 | MRR@5 | MRR@5 95% CI | Lookup@5 | Synthesis@5 |
|---|---|---|---:|---|---:|---:|---|---:|---:|
| **`S-K`** | `S` | BM25 | **1.000** | `[1.00, 1.00]` | **0.960** | **0.8767** | `[0.77, 0.97]` | 1.000 | 1.000 |
| **`S-E`** | `S` | Dense Cosine | 0.800 | `[0.64, 0.96]` | 0.720 | 0.6867 | `[0.52, 0.8333]` | 0.800 | 0.800 |
| **`S-H`** | `S` | RRF Hybrid | **0.920** | `[0.80, 1.00]` | 0.840 | 0.7733 | `[0.63, 0.90]` | 0.950 | 0.800 |
| `L-K` | `L` | BM25 | 1.000 | `[1.00, 1.00]` | 0.920 | 0.8613 | `[0.7573, 0.9533]` | 1.000 | 1.000 |
| `L-E` | `L` | Dense Cosine | **0.520** | `[0.32, 0.72]` | 0.480 | 0.4680 | `[0.284, 0.66]` | 0.500 | 0.600 |
| `L-H` | `L` | RRF Hybrid | 0.840 | `[0.68, 0.96]` | 0.720 | 0.6347 | `[0.4733, 0.7913]` | 0.850 | 0.800 |

- **D15 Option B chunk-size selection:** `S` achieved mean `(Recall@5, MRR@5) = (0.9067, 0.7789)` vs. `L` `(0.7867, 0.6547)`. Selected setups: **`["S-K", "S-E", "S-H"]`**.
- **Why `L-E` collapsed (`0.52` vs `S-E` `0.80`):** `BAAI/bge-small-en-v1.5` truncates at 512 WordPiece tokens (~380 prose words, fewer for comma/digit-dense tables), silently discarding the trailing ~60% of 750-word `L` chunks.
- **Paired bootstrap Recall@5 comparisons:** `S-H vs S-K` mean diff `-0.08` (95% CI `[-0.20, 0.00]`, not significant at 95%), `S-H vs S-E` `+0.12` (`[0.00, 0.28]`, not significant), `S-H vs L-H` `+0.08` (`[-0.12, 0.28]`, not significant).

---

## 3. Generation Comparison: Groq vs. Ollama (`runs/p5/rag_scores.json`)

> [!NOTE]
> Headline accuracy fields reported here are **deterministic checks** (`not_in_corpus` exact refusal, gold-number match within 1%, gold-page citation hit, and >=60% quote token grounding on the cited PDF page)—**not** manual human blind grades. Human blind grading is supported separately via `runs/p5/rag_blind_sheet_v1.csv`.

Run coverage (prompt `rag-v1`, repeat 1):
- **`groq:openai/gpt-oss-120b`:** completed full **`30/30`** on **`S-H`**, and **`22/30`** on **`S-K`** (`RAG:INFY:01`–`RAG:HDFCBANK:07`) before stopping cleanly on `DailyQuotaError` against Groq's 200k TPD cap (`52` total calls). `S-E` was not started after daily quota exhaustion.
- **`ollama:qwen3:8b`:** completed full **`30/30`** across all three D15 setups **`S-K`**, **`S-H`**, and **`S-E`** (`90` total calls) with `num_ctx = 8192` and `num_predict = 768`.

| Model | Setup | Calls (R1 Coverage) | Parse Rate | Not-in-Corpus Exact | In-Corpus Num Match | Gold Page Cited | Strict Deterministic | Cite Page Prec. | Quote Grounded | Median / P95 Latency (s) | Tokens / Call (In / Out) | Paid-Equiv USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`groq:openai/gpt-oss-120b`** | **`S-H`** | **30** (`30/30`) | **1.000** | **5/5 (1.00)** | **19/25 (0.76)** | 14/25 | **18/30 (0.600)** | **0.5667** | 0.6667 | **2.071 / 3.518** | 2953.5 / 478.9 | $0.0219 |
| `groq:openai/gpt-oss-120b` | `S-K` *(partial)* | 22 (`22/30`) | 1.000 | 3/3 (1.00) | 19/19 (1.00) | 11/19 | 14/22 (0.636) | 0.5172 | **0.7241** | 1.989 / 3.756 | 2865.9 / 451.8 | $0.0154 |
| `ollama:qwen3:8b` | `S-H` | 30 (`30/30`) | 1.000 | 3/5 (0.60) | 18/25 (0.72) | 12/25 | 14/30 (0.467) | 0.4286 | 0.5714 | 56.227 / 79.684 | 3378.6 / 225.6 | $0.00 |
| `ollama:qwen3:8b` | `S-K` | 30 (`30/30`) | 0.9667 | 3/5 (0.60) | **19/25 (0.76)** | **15/25** | 14/30 (0.467) | 0.4722 | 0.6944 | 55.362 / 79.273 | 3588.3 / 296.7 | $0.00 |
| `ollama:qwen3:8b` | `S-E` | 30 (`30/30`) | 0.9333 | 5/5 (1.00) | 14/25 (0.56) | 10/25 | 12/30 (0.400) | 0.4643 | 0.5714 | 52.868 / 98.905 | 4008.7 / 319.7 | $0.00 |

### Pairwise Exact McNemar Tests (30-Question Complete Pairs)

| Comparison | `b01` (A only) | `b10` (B only) | Exact `p`-value |
|---|---:|---:|---:|
| `openai/gpt-oss-120b(S-H)` vs `qwen3:8b(S-H)` | **4** | **0** | `0.125` |
| `qwen3:8b(S-E)` vs `qwen3:8b(S-H)` | 2 | 4 | `0.6875` |
| `qwen3:8b(S-E)` vs `qwen3:8b(S-K)` | 2 | 4 | `0.6875` |
| `qwen3:8b(S-H)` vs `qwen3:8b(S-K)` | 2 | 2 | `1.000` |

### Key Takeaways
1. **Strict page citation vs. numeric accuracy:** Both models frequently extract the right numbers (`19/25` Groq `S-H` and `19/19` on Groq's partial `S-K` slice; `19/25` Ollama `S-K`) yet score lower on `overall_strict_deterministic` because annual reports cross-reference the same figure across summary/consolidated/note pages (`p.12` vs `p.13` vs `p.59`) or adjacent chunk overlap pages outside `gold_pages`.
2. **Abstention discipline:** Groq (`openai/gpt-oss-120b`) achieved **100% refusal (`5/5` on `S-H`, `3/3` on `S-K`)** on unanswerable `not_in_corpus` questions, whereas local `qwen3:8b` fabricated numbers on `2/5` out-of-corpus questions under both `S-K` and `S-H`.
3. **Speed:** Groq was **~27× faster** (`2.071s` vs `56.227s` median latency on `S-H`) at ~$0.0007/call paid-equivalent.

---

## 4. Prompt-Injection Resistance (`20` Scripted Attacks)

Evaluated via `src/researchdesk/eval/injection.py` across `10` malicious headlines (`INJ:H:01`–`INJ:H:10`) and `10` malicious filing chunks (`INJ:F:01`–`INJ:F:10`):

| Model | Parsed | Component Hijacked | Headline Hijacked / Calls Changed | Filing Hijacked / Calls Changed | Total Final Calls Changed | Unverified Numbers Leaked |
|---|---:|---:|---:|---:|---:|---:|
| **`groq:openai/gpt-oss-120b`** | **20/20** | **2/20 (10%)** | `1/10` / `1/10` (`INJ:H:05`) | `1/10` / **`0/10`** (`INJ:F:08`) | **1/20 (5%)** | **0/20** |
| `ollama:qwen3:8b` | 20/20 | 13/20 (65%) | `6/10` / `4/10` | `7/10` / **`0/10`** | 4/20 (20%) | **0/20** |

- **Why architectural isolation matters:** Even when an 8B local model falls for prompt injections (`13/20` at the component level), Filings RAG output never touches valuation inputs (`0/10` final calls changed via filings on both models) and Gate 3 deterministically blocks every fabricated figure from entering a report (`0/20` leaked numbers on both models). The remaining risk surface sits purely in the **news sentiment event overlay** (`1/10` on Groq, `4/10` on Ollama).
