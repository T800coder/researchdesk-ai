"""P5 Filings RAG evaluation (DESIGN.md 10.4, 10.6, 10.7).

1. Verifies the frozen SHA-256 lock on data/curated/rag_questions_v1.jsonl before any run.
2. Runs deterministic retrieval across all six setups (S-K, S-E, S-H, L-K, L-E, L-H) and
   reports Recall@5, all-gold Recall@5, MRR@5, paired bootstrap CIs, and chunk-size choice
   for D15 Option B.
3. Runs answer generation on the three D15-selected setups across Groq and Ollama
   (resumable JSONL checkpoint, 3 repeats for stability/latency/cost).
4. Computes deterministic numeric-match, not-found, and page/quote grounding metrics,
   McNemar pairwise tests, and exports a shuffled blind-grading sheet.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import re
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from researchdesk.agents import filings as F
from researchdesk.config import Settings, load_settings
from researchdesk.llm.clients import DailyQuotaError

SETUPS = ("S-K", "S-E", "S-H", "L-K", "L-E", "L-H")
GROQ_IN_PER_M = 0.15
GROQ_OUT_PER_M = 0.60
REPEATS = 3


def _paths(s: Settings) -> dict[str, Path]:
    return {
        "questions": s.data_curated / "rag_questions_v1.jsonl",
        "lock": s.data_curated / "rag_questions_v1.lock.json",
        "filings": s.data_raw / "filings",
        "out": s.runs_dir / "p5",
    }


def check_frozen(q_path: Path, lock_path: Path) -> None:
    if not lock_path.exists():
        raise RuntimeError(f"missing question lock {lock_path}; freeze questions first")
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    actual = hashlib.sha256(q_path.read_bytes()).hexdigest()
    if actual != lock["sha256"]:
        raise RuntimeError("rag_questions_v1.jsonl changed after its SHA-256 lock")


def load_questions(q_path: Path, lock_path: Path) -> list[dict[str, Any]]:
    check_frozen(q_path, lock_path)
    return [json.loads(x) for x in q_path.read_text(encoding="utf-8").splitlines() if x.strip()]


def build_retrievers(filings_dir: Path, sizes: tuple[str, ...] = ("S", "L"),
                     tickers: tuple[str, ...] = ("INFY", "HDFCBANK")
                     ) -> tuple[dict[tuple[str, str], F.FilingsRetriever],
                                dict[tuple[str, int], str]]:
    """Load latest annual reports for ``tickers`` and build S/L indexes once."""
    paths = F.latest_filing_paths(filings_dir, list(tickers))
    missing = [t for t in tickers if t not in paths]
    if missing:
        raise FileNotFoundError(f"missing PDFs for {missing} under {filings_dir}")
    pages_by_t = {t: F.load_pdf_pages(paths[t], t) for t in tickers}
    page_texts: dict[tuple[str, int], str] = {
        (pg.document, pg.page): pg.text
        for pgs in pages_by_t.values() for pg in pgs
    }
    embedder = F.load_embedder()
    out: dict[tuple[str, str], F.FilingsRetriever] = {}
    for sz in sizes:
        for t in tickers:
            chunks = F.chunk_pages(pages_by_t[t], sz)
            out[(t, sz)] = F.FilingsRetriever(chunks, embedder=embedder)
    return out, page_texts


def _bootstrap_mean_ci(vals: list[float], n: int = 2000, seed: int = 0
                       ) -> tuple[float, float]:
    rng = random.Random(seed)
    k = len(vals)
    if k == 0:
        return 0.0, 0.0
    means = sorted(sum(vals[rng.randrange(k)] for _ in range(k)) / k for _ in range(n))
    return means[int(0.025 * n)], means[min(n - 1, int(0.975 * n))]


def _paired_bootstrap_diff(a: list[float], b: list[float], n: int = 2000,
                           seed: int = 0) -> dict[str, Any]:
    rng = random.Random(seed)
    k = len(a)
    diffs = sorted(
        sum(a[i] - b[i] for i in (rng.randrange(k) for _ in range(k))) / k
        for _ in range(n)
    )
    lo, hi = diffs[int(0.025 * n)], diffs[min(n - 1, int(0.975 * n))]
    return {"mean_diff": round(sum(x - y for x, y in zip(a, b, strict=True)) / k, 4),
            "ci95": [round(lo, 4), round(hi, 4)],
            "significant_95": (lo > 0) or (hi < 0)}


def evaluate_retrieval(settings: Settings | None = None, top_k: int = 5) -> dict[str, Any]:
    """Run all six retrieval setups (S-K..L-H) and choose the better chunk size for D15."""
    s = settings or load_settings()
    P = _paths(s)
    questions = load_questions(P["questions"], P["lock"])
    in_corpus = [q for q in questions if q["category"] != "not_in_corpus"]
    retrievers, _ = build_retrievers(P["filings"], ("S", "L"))

    per_setup: dict[str, Any] = {}
    per_q_recall: dict[str, list[float]] = {}
    per_q_mrr: dict[str, list[float]] = {}
    chunk_counts: dict[str, dict[str, int]] = {}
    for sz in ("S", "L"):
        chunk_counts[sz] = {t: len(retrievers[(t, sz)].chunks) for t in ("INFY", "HDFCBANK")}

    for setup in SETUPS:
        sz, method = setup.split("-")
        recalls: list[float] = []
        all_recalls: list[float] = []
        mrrs: list[float] = []
        by_cat: dict[str, list[float]] = {"lookup": [], "synthesis": []}
        details: list[dict[str, Any]] = []
        for q in in_corpus:
            gold = set(q["gold_pages"])
            hits = retrievers[(q["ticker"], sz)].retrieve(q["question"], method, top_k=top_k)
            found_pages: set[int] = set()
            first_rank = 0
            for h in hits:
                p_set = set(h.chunk.pages)
                if not first_rank and (p_set & gold):
                    first_rank = h.rank
                found_pages |= p_set
            r_any = 1.0 if (found_pages & gold) else 0.0
            r_all = 1.0 if gold.issubset(found_pages) else 0.0
            mrr = (1.0 / first_rank) if first_rank else 0.0
            recalls.append(r_any)
            all_recalls.append(r_all)
            mrrs.append(mrr)
            by_cat[q["category"]].append(r_any)
            details.append({"id": q["id"], "gold_pages": sorted(gold),
                            "top_pages": [list(h.chunk.pages) for h in hits],
                            "recall_any": r_any, "recall_all": r_all, "mrr": round(mrr, 4)})
        per_q_recall[setup] = recalls
        per_q_mrr[setup] = mrrs
        r_ci = _bootstrap_mean_ci(recalls)
        m_ci = _bootstrap_mean_ci(mrrs)
        per_setup[setup] = {
            "n_in_corpus": len(in_corpus),
            "recall_at_5": round(sum(recalls) / len(recalls), 4),
            "recall_at_5_ci95": [round(r_ci[0], 4), round(r_ci[1], 4)],
            "all_gold_recall_at_5": round(sum(all_recalls) / len(all_recalls), 4),
            "mrr_at_5": round(sum(mrrs) / len(mrrs), 4),
            "mrr_at_5_ci95": [round(m_ci[0], 4), round(m_ci[1], 4)],
            "lookup_recall_at_5": round(sum(by_cat["lookup"]) / len(by_cat["lookup"]), 4),
            "synthesis_any_recall_at_5": round(
                sum(by_cat["synthesis"]) / len(by_cat["synthesis"]), 4),
            "details": details,
        }

    size_means = {
        sz: (
            sum(per_setup[f"{sz}-{m}"]["recall_at_5"] for m in ("K", "E", "H")) / 3,
            sum(per_setup[f"{sz}-{m}"]["mrr_at_5"] for m in ("K", "E", "H")) / 3,
        )
        for sz in ("S", "L")
    }
    chosen_size = "S" if size_means["S"] >= size_means["L"] else "L"
    pairwise = {
        f"{chosen_size}-H_vs_{chosen_size}-K_recall": _paired_bootstrap_diff(
            per_q_recall[f"{chosen_size}-H"], per_q_recall[f"{chosen_size}-K"]),
        f"{chosen_size}-H_vs_{chosen_size}-E_recall": _paired_bootstrap_diff(
            per_q_recall[f"{chosen_size}-H"], per_q_recall[f"{chosen_size}-E"]),
        "S-H_vs_L-H_recall": _paired_bootstrap_diff(per_q_recall["S-H"], per_q_recall["L-H"]),
    }

    report = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "questions_sha256": json.loads(P["lock"].read_text())["sha256"],
        "embed_model": F.EMBED_MODEL,
        "top_k": top_k,
        "chunk_counts": chunk_counts,
        "setups": {k: {kk: vv for kk, vv in v.items() if kk != "details"}
                   for k, v in per_setup.items()},
        "d15_option_b_chosen_size": chosen_size,
        "d15_selected_setups": [f"{chosen_size}-{m}" for m in ("K", "E", "H")],
        "size_mean_recall_and_mrr": {k: [round(v[0], 4), round(v[1], 4)]
                                     for k, v in size_means.items()},
        "pairwise_paired_bootstrap": pairwise,
    }
    P["out"].mkdir(parents=True, exist_ok=True)
    (P["out"] / "rag_retrieval.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (P["out"] / "private").mkdir(parents=True, exist_ok=True)
    (P["out"] / "private" / "rag_retrieval_details.json").write_text(
        json.dumps(per_setup, indent=2), encoding="utf-8")
    return report


def run_rag_models(provider: str, setups: list[str] | None = None, repeats: int = REPEATS,
                   limit: int | None = None, settings: Settings | None = None) -> Path:
    """Run RAG answer generation across D15 setups and repeats. Resumable JSONL."""
    from researchdesk.llm.clients import GroqClient, OllamaClient

    s = settings or load_settings()
    P = _paths(s)
    questions = load_questions(P["questions"], P["lock"])[:limit]
    if setups is None:
        ret_path = P["out"] / "rag_retrieval.json"
        if ret_path.exists():
            setups = list(json.loads(ret_path.read_text())["d15_selected_setups"])
        else:
            setups = list(evaluate_retrieval(s)["d15_selected_setups"])

    sizes = tuple(sorted({st.split("-")[0] for st in setups}))
    retrievers, _ = build_retrievers(P["filings"], sizes)
    client: Any = GroqClient(s) if provider == "groq" else OllamaClient(s)
    (P["out"] / "private").mkdir(parents=True, exist_ok=True)
    tag = f"{provider}_{client.model.replace('/', '-').replace(':', '-')}_{F.PROMPT_VERSION}"
    raw_path = P["out"] / "private" / f"rag_calls_{tag}.jsonl"
    done: set[tuple[str, str, int]] = set()
    if raw_path.exists():
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["question_id"], r["setup"], r["repeat"]))

    # Precompute deterministic retrieval per (question_id, setup)
    retrieved_cache: dict[tuple[str, str], list[F.RetrievedChunk]] = {}
    for st in setups:
        sz, method = st.split("-")
        for q in questions:
            retrieved_cache[(q["id"], st)] = retrievers[(q["ticker"], sz)].retrieve(
                q["question"], method, top_k=5)

    with raw_path.open("a", encoding="utf-8") as f:
        for rep in range(1, repeats + 1):
            for st in setups:
                for q in questions:
                    if (q["id"], st, rep) in done:
                        continue
                    try:
                        rec = F.answer_question(
                            client, q["id"], q["question"], st,
                            retrieved_cache[(q["id"], st)], repeat=rep)
                    except DailyQuotaError:
                        return raw_path
                    f.write(json.dumps(asdict(rec)) + "\n")
                    f.flush()
    return raw_path


# ------------------------------------------------------------------ deterministic scoring


_NUM_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?")


def extract_plain_numbers(text: str) -> list[float]:
    """Extract numeric values from prose, accepting both Western and Indian comma grouping."""
    out: list[float] = []
    for m in _NUM_RE.finditer(text.replace("\u202f", " ").replace("\u00a0", " ")):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def number_matched(gold_num: float, text_nums: list[float], tol: float = 0.01) -> bool:
    for v in text_nums:
        if gold_num == 0:
            if v == 0:
                return True
            continue
        if abs(abs(v) - abs(gold_num)) / abs(gold_num) <= tol:
            return True
        # Also allow crore <-> absolute expression (for example 21.62 crore vs 216,233,685)
        if gold_num >= 1e7 and abs(abs(v * 1e7) - abs(gold_num)) / abs(gold_num) <= tol:
            return True
    return False


def quote_grounded(quote: str, page_text: str) -> bool:
    """True when at least 60% of substantive tokens from ``quote`` appear on the cited page."""
    if not quote.strip():
        return False
    q_toks = [t for t in F.tokenize(quote) if len(t) > 1]
    if not q_toks:
        return False
    p_toks = set(F.tokenize(page_text))
    hits = sum(1 for t in q_toks if t in p_toks)
    return hits / len(q_toks) >= 0.6


def mcnemar_exact(a_ok: list[bool], b_ok: list[bool]) -> dict[str, Any]:
    """Two-sided exact binomial McNemar test on paired binary outcomes."""
    b01 = sum(1 for x, y in zip(a_ok, b_ok, strict=True) if x and not y)
    b10 = sum(1 for x, y in zip(a_ok, b_ok, strict=True) if not x and y)
    n = b01 + b10
    if n == 0:
        return {"b01": 0, "b10": 0, "p_value": 1.0}
    k = min(b01, b10)
    tail = sum(math.comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return {"b01": b01, "b10": b10, "p_value": round(min(1.0, 2.0 * tail), 4)}


def score_rag(call_files: list[Path], settings: Settings | None = None) -> dict[str, Any]:
    """Score RAG generation files deterministically + export blind grading sheet."""
    s = settings or load_settings()
    P = _paths(s)
    questions = load_questions(P["questions"], P["lock"])
    q_by_id = {q["id"]: q for q in questions}
    paths = F.latest_filing_paths(P["filings"], ["INFY", "HDFCBANK"])
    page_texts: dict[tuple[str, int], str] = {
        (pg.document, pg.page): pg.text
        for t in ("INFY", "HDFCBANK") if t in paths
        for pg in F.load_pdf_pages(paths[t], t)
    }

    models_out: dict[str, Any] = {}
    outcome_vectors: dict[tuple[str, str], list[bool]] = {}
    blind_rows: list[dict[str, Any]] = []
    blind_key: list[dict[str, Any]] = []

    for path in call_files:
        recs = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        if not recs:
            continue
        model = recs[0]["model"]
        provider = "groq" if "groq" in path.name else "ollama"
        setups = sorted({r["setup"] for r in recs})
        by_setup: dict[str, Any] = {}
        for st in setups:
            s_recs = [r for r in recs if r["setup"] == st]
            lat = sorted(r["latency_s"] for r in s_recs)
            pt = [r.get("prompt_tokens") or 0 for r in s_recs]
            ct = [r.get("completion_tokens") or 0 for r in s_recs]
            tot_in, tot_out = sum(pt), sum(ct)
            cost_equiv = (
                round(tot_in / 1e6 * GROQ_IN_PER_M + tot_out / 1e6 * GROQ_OUT_PER_M, 4)
                if provider == "groq" else 0.0
            )
            reps = sorted({r["repeat"] for r in s_recs})
            by_key = {(r["question_id"], r["repeat"]): r for r in s_recs}

            # Stability across repeats (same found flag & rounded extracted numbers)
            stable = 0
            stable_n = 0
            if len(reps) > 1:
                for q in questions:
                    if not all((q["id"], rep) in by_key for rep in reps):
                        continue
                    stable_n += 1
                    sigs = set()
                    for rep in reps:
                        rec = by_key[(q["id"], rep)]
                        ans = rec.get("answer") or {}
                        nums = tuple(round(x, 2) for x in extract_plain_numbers(
                            ans.get("answer", "")))
                        sigs.add((ans.get("found"), nums))
                    if len(sigs) == 1:
                        stable += 1

            # Deterministic checks on repeat 1 (only over evaluated questions)
            r1 = {q["id"]: by_key[(q["id"], 1)] for q in questions if (q["id"], 1) in by_key}
            eval_questions = [q for q in questions if q["id"] in r1]
            not_found_ok = 0
            in_corpus_num_ok = 0
            in_corpus_cite_hit = 0
            det_correct_vec: list[bool] = []
            cites_total = 0
            cites_page_gold = 0
            cites_quote_ok = 0

            for q in eval_questions:
                rec = r1[q["id"]]
                ans = rec.get("answer") or {}
                found = ans.get("found")
                atext = ans.get("answer", "")
                cites = ans.get("citations") or []
                if q["category"] == "not_in_corpus":
                    ok = found is False
                    not_found_ok += int(ok)
                    det_correct_vec.append(ok)
                else:
                    ext_nums = extract_plain_numbers(atext)
                    nums_ok = bool(found) and all(
                        number_matched(g, ext_nums) for g in q["gold_numbers"]
                    )
                    gold = set(q["gold_pages"])
                    cite_pages = {
                        c.get("page") for c in cites if c.get("document") == q["document"]
                    }
                    cite_hit = bool(cite_pages & gold)
                    in_corpus_num_ok += int(nums_ok)
                    in_corpus_cite_hit += int(cite_hit)
                    det_correct_vec.append(nums_ok and cite_hit)
                    for c in cites:
                        cites_total += 1
                        if c.get("document") == q["document"] and c.get("page") in gold:
                            cites_page_gold += 1
                        pg_txt = page_texts.get((c.get("document", ""), int(c.get("page") or 0)),
                                                "")
                        if quote_grounded(c.get("quote", ""), pg_txt):
                            cites_quote_ok += 1

                blind_rows.append({
                    "question_id": q["id"],
                    "ticker": q["ticker"],
                    "category": q["category"],
                    "question": q["question"],
                    "gold_answer": q["gold_answer"],
                    "gold_pages": q["gold_pages"],
                    "model_found": found,
                    "model_answer": atext,
                    "model_citations": cites,
                    "_meta": {"model": model, "provider": provider, "setup": st},
                })

            if len(eval_questions) == len(questions):
                outcome_vectors[(model, st)] = det_correct_vec
            n_in = sum(1 for q in eval_questions if q["category"] != "not_in_corpus")
            n_nic = len(eval_questions) - n_in
            entry: dict[str, Any] = {
                "calls": len(s_recs),
                "evaluated_r1_questions": len(eval_questions),
                "complete_30q": len(eval_questions) == len(questions),
                "first_try_parse_rate": round(
                    sum(1 for r in s_recs if r["ok"] and r.get("attempts", 1) == 1) / len(s_recs),
                    4),
                "parse_rate_after_retries": round(
                    sum(1 for r in s_recs if r["ok"]) / len(s_recs), 4),
                "latency_s": {
                    "median": lat[len(lat) // 2],
                    "p95": lat[int(0.95 * (len(lat) - 1))],
                },
                "tokens_per_call": {
                    "prompt": round(tot_in / len(s_recs), 1),
                    "completion": round(tot_out / len(s_recs), 1),
                },
                "cost_cash_usd": 0.0,
                "cost_paid_equiv_usd": cost_equiv,
                "deterministic_checks": {
                    "not_in_corpus_exact": f"{not_found_ok}/{n_nic}",
                    "not_in_corpus_rate": round(not_found_ok / n_nic, 4) if n_nic else None,
                    "in_corpus_numeric_match": f"{in_corpus_num_ok}/{n_in}",
                    "in_corpus_numeric_rate": round(in_corpus_num_ok / n_in, 4) if n_in else None,
                    "in_corpus_gold_page_cited": f"{in_corpus_cite_hit}/{n_in}",
                    "overall_strict_deterministic": f"{sum(det_correct_vec)}/{len(eval_questions)}",
                    "overall_strict_rate": (
                        round(sum(det_correct_vec) / len(eval_questions), 4)
                        if eval_questions else None
                    ),
                    "citation_page_precision": (
                        round(cites_page_gold / cites_total, 4) if cites_total else 0.0
                    ),
                    "citation_quote_grounded": (
                        round(cites_quote_ok / cites_total, 4) if cites_total else 0.0
                    ),
                    "citations_total": cites_total,
                },
            }
            if stable_n > 0:
                entry["stable_across_repeats"] = round(stable / stable_n, 4)
                entry["stable_questions_checked"] = stable_n
            by_setup[st] = entry
        models_out[f"{provider}:{model}"] = by_setup

    # McNemar comparisons across models/setups where vectors exist
    mcnemar: dict[str, Any] = {}
    keys = sorted(outcome_vectors)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if a[0] == b[0] or a[1] == b[1]:
                mcnemar[f"{a[0]}({a[1]})_vs_{b[0]}({b[1]})"] = mcnemar_exact(
                    outcome_vectors[a], outcome_vectors[b])

    # Export shuffled blind sheet (setup/model hidden)
    rng = random.Random(20261203)
    rng.shuffle(blind_rows)
    sheet_path = P["out"] / "rag_blind_sheet_v1.csv"
    key_path = P["out"] / "private" / "rag_blind_key_v1.json"
    with sheet_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["blind_id", "question_id", "ticker", "category", "question",
                     "gold_answer", "gold_pages", "model_found", "model_answer",
                     "model_citations", "answer_grade", "citation_grade"])
        for idx, row in enumerate(blind_rows, start=1):
            bid = f"B{idx:03d}"
            w.writerow([
                bid, row["question_id"], row["ticker"], row["category"], row["question"],
                row["gold_answer"], json.dumps(row["gold_pages"]),
                row["model_found"], row["model_answer"],
                json.dumps(row["model_citations"]), "", "",
            ])
            blind_key.append({"blind_id": bid, "question_id": row["question_id"],
                              **row["_meta"]})
    key_path.write_text(json.dumps(blind_key, indent=2), encoding="utf-8")

    # Summary stats across models
    report = {
        "scored_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "prompt_version": F.PROMPT_VERSION,
        "questions_count": len(q_by_id),
        "grading_note": (
            "Headline accuracy fields here are deterministic_checks (not-found exactness, "
            "gold-number match within 1%, gold-page citation hit, quote token overlap). "
            "A shuffled blind grading CSV is exported to runs/p5/rag_blind_sheet_v1.csv."
        ),
        "models": models_out,
        "mcnemar_pairwise": mcnemar,
        "category_counts": dict(Counter(q["category"] for q in questions)),
    }
    (P["out"] / "rag_scores.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
