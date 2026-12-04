"""Unit tests for P5 Filings RAG retrieval, chunking, generation, and scoring."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from researchdesk.agents import filings as F
from researchdesk.eval import rag as R
from researchdesk.llm.clients import ChatResult


def test_chunk_pages_tracks_overlap_and_pages() -> None:
    p1 = F.Page("T", "doc.pdf", "0" * 64, 1, " ".join(f"w{i}" for i in range(250)))
    p2 = F.Page("T", "doc.pdf", "0" * 64, 2, " ".join(f"x{i}" for i in range(200)))
    small = F.chunk_pages([p1, p2], "S")
    assert len(small) == 2
    assert small[0].pages == (1, 2)
    assert small[1].pages == (2,)
    assert small[0].chunk_id.startswith("D:T:doc:p1-2:c0")
    # Overlap check: 45 words from end of chunk 0 start chunk 1
    assert small[0].text.split()[-45:] == small[1].text.split()[:45]

    large = F.chunk_pages([p1, p2], "L")
    assert len(large) == 1
    assert large[0].pages == (1, 2)


def test_tokenize_and_bm25_hand_check() -> None:
    assert F.tokenize("Revenue was Rs 1,78,650 crore in FY2026.") == [
        "revenue", "was", "rs", "178650", "crore", "in", "fy2026"
    ]
    c0 = F.Chunk("c0", "INFY", "d.pdf", "0" * 64, (13,), "revenue from operations 178650 crore")
    c1 = F.Chunk("c1", "INFY", "d.pdf", "0" * 64, (30,), "goodwill manufacturing 3523 crore")
    idx = F.BM25Index([c0, c1])
    ranked = idx.rank("What was revenue 1,78,650?")
    assert ranked[0][0] == 0 and ranked[0][1] > ranked[1][1]


def test_cosine_scores_and_rrf_by_hand() -> None:
    mat = np.array([[3.0, 4.0], [0.0, 2.0]], dtype=np.float32)
    q = np.array([6.0, 8.0], dtype=np.float32)
    sims = F.cosine_scores(mat, q)
    assert sims[0] == pytest.approx(1.0)
    assert sims[1] == pytest.approx(0.8)

    fused = F.rrf_fuse([[(0, 10.0), (1, 5.0)], [(1, 0.9), (2, 0.8)]], k_rrf=60)
    scores = dict(fused)
    assert scores[0] == pytest.approx(1 / 61)
    assert scores[1] == pytest.approx(1 / 62 + 1 / 61)
    assert scores[2] == pytest.approx(1 / 62)
    assert fused[0][0] == 1


class FakeEmbedder:
    def encode(self, texts: Any, **_: Any) -> np.ndarray:
        def vec(t: str) -> list[float]:
            return [1.0 if "gnpa" in t.lower() else 0.0,
                    1.0 if "goodwill" in t.lower() else 0.0,
                    0.1]
        if isinstance(texts, str):
            return np.asarray(vec(texts), dtype=np.float32)
        return np.asarray([vec(x) for x in texts], dtype=np.float32)


def test_retriever_and_answer_question_with_fake_llm() -> None:
    chunks = [
        F.Chunk("c0", "H", "ar.pdf", "0" * 64, (400,), "Gross NPA ratio stood at 1.15%."),
        F.Chunk("c1", "H", "ar.pdf", "0" * 64, (30,), "Manufacturing goodwill stood at 3523."),
    ]
    ret = F.FilingsRetriever(chunks, embedder=FakeEmbedder())
    assert ret.retrieve("gnpa ratio", "K", top_k=1)[0].chunk.pages == (400,)
    assert ret.retrieve("gnpa ratio", "E", top_k=1)[0].chunk.pages == (400,)
    hits = ret.retrieve("gnpa ratio", "H", top_k=2)
    assert hits[0].chunk.pages == (400,)

    class FakeClient:
        model = "fake"

        def __init__(self, replies: list[str]) -> None:
            self.replies = replies

        def chat(self, system: str, user: str, **_: Any) -> ChatResult:
            assert "<context>" in user and "UNTRUSTED DATA" in system
            return ChatResult("fake", "fake", self.replies.pop(0), 0.1, 20, 10, {})

    good = json.dumps({"found": True, "answer": "GNPA was 1.15%.",
                       "citations": [{"document": "ar.pdf", "page": 400,
                                      "quote": "Gross NPA ratio stood at 1.15%."}],
                       "reason": "explicit"})
    rec = F.answer_question(FakeClient(["bad json", good]), "Q1", "What was GNPA?", "S-H", hits)
    assert rec.ok and rec.attempts == 2 and rec.answer is not None
    assert rec.answer["citations"][0]["page"] == 400

    nf = F.answer_question(
        FakeClient([json.dumps({"found": False, "answer": "ignored", "citations": [],
                                "reason": "absent"})]),
        "Q2", "Guidance?", "S-H", hits)
    assert nf.ok and nf.answer is not None and nf.answer["answer"] == "not found"


def test_check_frozen_and_scoring_helpers(tmp_path: Path) -> None:
    q = tmp_path / "q.jsonl"
    q.write_text('{"id":"1"}\n', encoding="utf-8")
    lock = tmp_path / "q.lock.json"
    lock.write_text(json.dumps({"sha256": hashlib.sha256(q.read_bytes()).hexdigest()}),
                    encoding="utf-8")
    R.check_frozen(q, lock)
    q.write_text('{"id":"tampered"}\n', encoding="utf-8")
    with pytest.raises(RuntimeError):
        R.check_frozen(q, lock)

    nums = R.extract_plain_numbers("Revenue Rs 1,78,650 crore; buyback 21.62 crore shares.")
    assert R.number_matched(178650, nums)
    assert R.number_matched(216233685, nums)
    assert R.quote_grounded("Gross NPA ratio stood at 1.15%",
                            "Bank Gross NPA ratio stood at 1.15% as at March 31 2026")
    mc = R.mcnemar_exact([True, True, False, True], [False, True, False, True])
    assert mc["b01"] == 1 and mc["b10"] == 0 and mc["p_value"] == 1.0


def test_rag_run_cli_accepts_setups_option() -> None:
    from typer.testing import CliRunner

    from researchdesk.ui.cli import app

    res = CliRunner().invoke(app, ["rag-run", "--help"])
    assert res.exit_code == 0 and "--setups" in res.output


def test_score_rag_handles_partial_setup_cleanly(tmp_path: Path) -> None:
    from types import SimpleNamespace

    curated = tmp_path / "data" / "curated"
    curated.mkdir(parents=True)
    data_raw = tmp_path / "data" / "raw"
    (data_raw / "filings").mkdir(parents=True)
    runs = tmp_path / "runs"

    qs = [
        {"id": "Q1", "ticker": "INFY", "document": "d.pdf", "category": "lookup",
         "question": "Rev?", "gold_answer": "100", "gold_pages": [1], "gold_numbers": [100]},
        {"id": "Q2", "ticker": "INFY", "document": "d.pdf", "category": "not_in_corpus",
         "question": "Guidance?", "gold_answer": "not found", "gold_pages": [],
         "gold_numbers": []},
        {"id": "Q3", "ticker": "INFY", "document": "d.pdf", "category": "lookup",
         "question": "PAT?", "gold_answer": "20", "gold_pages": [2], "gold_numbers": [20]},
    ]
    q_path = curated / "rag_questions_v1.jsonl"
    q_path.write_text("\n".join(json.dumps(x) for x in qs) + "\n", encoding="utf-8")
    lock_path = curated / "rag_questions_v1.lock.json"
    lock_path.write_text(json.dumps({"sha256": hashlib.sha256(q_path.read_bytes()).hexdigest()}),
                         encoding="utf-8")

    priv = runs / "p5" / "private"
    priv.mkdir(parents=True)
    calls_path = priv / "rag_calls_ollama_fake_rag-v1.jsonl"
    rows = [
        {"model": "fake", "question_id": "Q1", "setup": "S-H", "repeat": 1, "ok": True,
         "attempts": 1, "latency_s": 1.0, "prompt_tokens": 100, "completion_tokens": 20,
         "answer": {"found": True, "answer": "100",
                    "citations": [{"document": "d.pdf", "page": 1, "quote": "100"}]}},
        {"model": "fake", "question_id": "Q2", "setup": "S-H", "repeat": 1, "ok": True,
         "attempts": 1, "latency_s": 1.1, "prompt_tokens": 100, "completion_tokens": 20,
         "answer": {"found": False, "answer": "not found", "citations": []}},
    ]
    calls_path.write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")

    fake_settings = SimpleNamespace(
        data_curated=curated,
        data_raw=data_raw,
        runs_dir=runs,
    )
    out = R.score_rag([calls_path], settings=fake_settings)  # type: ignore[arg-type]
    entry = out["models"]["ollama:fake"]["S-H"]
    assert entry["evaluated_r1_questions"] == 2
    assert entry["complete_30q"] is False
    assert entry["deterministic_checks"]["overall_strict_deterministic"] == "2/2"
    assert out["mcnemar_pairwise"] == {}


def test_ollama_client_sets_num_ctx_and_num_predict(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from researchdesk.llm.clients import OllamaClient

    captured: dict[str, Any] = {}

    class FakeResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {
                "message": {"content": '{"found": false}'},
                "prompt_eval_count": 10,
                "eval_count": 5,
            }

    def fake_post(url: str, json: dict[str, Any], timeout: int) -> FakeResp:
        captured["url"] = url
        captured["json"] = json
        captured["timeout"] = timeout
        return FakeResp()

    monkeypatch.setattr("researchdesk.llm.clients.requests.post", fake_post)
    client = OllamaClient(
        SimpleNamespace(ollama_base_url="http://127.0.0.1:11434", ollama_model="qwen3:8b")
    )  # type: ignore[arg-type]
    client.chat("sys", "usr", json_schema={"type": "object"}, max_tokens=768)
    opts = captured["json"]["options"]
    assert opts["num_ctx"] == 8192
    assert opts["num_predict"] == 768
    assert captured["json"]["format"] == {"type": "object"}
