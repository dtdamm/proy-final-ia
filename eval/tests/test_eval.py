"""Eval scripts on a 2-question fixture: one answerable, one Unanswerable."""

import asyncio
import os

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

import httpx
from pydantic_ai.models.test import TestModel

from app.config import Settings
from app.retrieval import RetrievedChunk
from eval import answer_eval, retrieval_eval

QUESTIONS = [
    {"question": "Which roles do agents take?", "expected_answer": "Planner, coder, tester.", "expected_pages": [4], "type": "factual"},
    {"question": "What is the capital of France?", "expected_answer": "", "expected_pages": [], "type": "unanswerable"},
]


def test_page_scores_recall_and_reciprocal_rank():
    assert retrieval_eval.page_scores([2, 4, 4, 7, 9], [4, 7]) == (1.0, 0.5)
    assert retrieval_eval.page_scores([1, 2, 3, 5, 6, 4], [4]) == (0.0, 0.0)  # page 4 is 6th: outside top 5


class FakeRetriever:
    s = Settings()

    async def embed_query(self, q):
        return [0.0]

    def _chunks(self, pages):
        return [RetrievedChunk(f"c{i}", "S", p, "text", "t", 0.0) for i, p in enumerate(pages)]

    async def bm25(self, q, k):
        return self._chunks([1, 2, 3, 5, 6])

    async def knn(self, v, k):
        return self._chunks([1, 2, 4, 5, 6])

    async def hybrid(self, q, v, k):
        return self._chunks([1, 4, 2, 3, 5, 6, 7][:k])

    async def rerank(self, q, chunks, top_n):
        return sorted(chunks, key=lambda c: c.page != 4)[:top_n]


def test_retrieval_eval_scores_each_method_and_skips_unanswerable():
    scores = asyncio.run(retrieval_eval.evaluate(FakeRetriever(), QUESTIONS))
    assert scores == {"bm25": (0.0, 0.0), "knn": (1.0, 1 / 3), "hybrid": (1.0, 0.5), "hybrid+rerank": (1.0, 1.0)}
    assert "| hybrid+rerank | 1.000 | 1.000 |" in retrieval_eval.to_markdown(scores, 1)


def test_retrieval_eval_without_reranker_reports_three_methods():
    scores = asyncio.run(retrieval_eval.evaluate(FakeRetriever(), QUESTIONS, retrieval_eval.METHODS[:-1]))
    assert list(scores) == ["bm25", "knn", "hybrid"]


def test_retrieval_eval_candidate_pool_uses_larger_k():
    pool = asyncio.run(retrieval_eval.evaluate(FakeRetriever(), QUESTIONS, ["hybrid"], k=7))
    assert pool == {"hybrid": (1.0, 0.5)}
    md = retrieval_eval.to_markdown({"hybrid": (0.0, 0.0)}, 1, pool, 7)
    assert "## Candidate pool for the reranker (top 7)" in md and "| hybrid | 1.000 | 0.500 |" in md


def test_answer_eval_judges_answers_and_checks_refusals():
    def api(request: httpx.Request) -> httpx.Response:
        refuse = b"France" in request.content
        return httpx.Response(200, json={
            "answer": "Not covered." if refuse else "Planner, coder and tester (Section 4, p. 4).",
            "unanswerable": refuse,
            "citations": [] if refuse else [{"chunk_id": "c1", "section": "4", "page": 4, "text": "planner coder tester"}],
        })

    judge = TestModel(custom_output_args={"faithfulness": 5, "relevance": 4, "reason": "ok"})
    rows = asyncio.run(answer_eval.evaluate(httpx.AsyncClient(transport=httpx.MockTransport(api)), "http://api", QUESTIONS, judge))

    md = answer_eval.to_markdown(rows, "judge")
    assert "| Faithfulness (avg, 1-5) | 5.00 |" in md
    assert "| Unanswerable refused | 1/1 |" in md
