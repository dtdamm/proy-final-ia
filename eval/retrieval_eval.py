"""Retrieval eval: BM25, kNN, hybrid and hybrid+rerank on the Evaluation set, scored with
recall@5 and MRR by page match against `expected_pages`. Unanswerable questions are skipped.
hybrid+rerank runs only when the reranker answers its health check (it is off by default).

Run: docker compose --profile eval run --rm eval eval.retrieval_eval
"""

import asyncio
import os
from datetime import date
from pathlib import Path

import httpx
import yaml

from app.config import get_settings
from app.retrieval import Retriever

EVAL_DIR = Path(__file__).parent
K = 5
METHODS = ["bm25", "knn", "hybrid", "hybrid+rerank"]


def load_questions(path: Path = EVAL_DIR / "questions.yaml") -> list[dict]:
    data = yaml.safe_load(path.read_text())
    return data["questions"] if isinstance(data, dict) else data


def is_unanswerable(q: dict) -> bool:
    return q.get("type") == "unanswerable" or not q.get("expected_pages")


def page_scores(ranked_pages: list[int], expected: list[int], k: int = K) -> tuple[float, float]:
    """recall@k = share of expected pages found in the top k; reciprocal rank of the first hit."""
    expected_set = set(expected)
    recall = len(expected_set & set(ranked_pages[:k])) / len(expected_set)
    rr = next((1 / (i + 1) for i, p in enumerate(ranked_pages[:k]) if p in expected_set), 0.0)
    return recall, rr


async def ranked_pages(r: Retriever, question: str, method: str, vector: list[float]) -> list[int]:
    s = r.s
    if method == "bm25":
        chunks = await r.bm25(question, K)
    elif method == "knn":
        chunks = await r.knn(vector, K)
    elif method == "hybrid":
        chunks = await r.hybrid(question, vector, K)
    else:
        chunks = await r.rerank(question, await r.hybrid(question, vector, s.hybrid_top_k), K)
    return [c.page for c in chunks]


async def reranker_reachable(r: Retriever) -> bool:
    try:
        (await r.http.get(f"{r.s.vllm_rerank_url}/health", timeout=5)).raise_for_status()
        return True
    except httpx.HTTPError:
        return False


async def evaluate(r: Retriever, questions: list[dict], methods: list[str] = METHODS) -> dict[str, tuple[float, float]]:
    answerable = [q for q in questions if not is_unanswerable(q)]
    totals = {m: [0.0, 0.0] for m in methods}
    for q in answerable:
        vector = await r.embed_query(q["question"])
        for m in methods:
            recall, rr = page_scores(await ranked_pages(r, q["question"], m, vector), q["expected_pages"])
            totals[m][0] += recall
            totals[m][1] += rr
    n = len(answerable) or 1
    return {m: (t[0] / n, t[1] / n) for m, t in totals.items()}


def to_markdown(scores: dict[str, tuple[float, float]], n: int) -> str:
    rows = "\n".join(f"| {m} | {rec:.3f} | {mrr:.3f} |" for m, (rec, mrr) in scores.items())
    return (
        f"# Retrieval eval ({date.today()})\n\n"
        f"{n} answerable Questions. A hit is a retrieved Chunk whose page is in `expected_pages`.\n\n"
        f"| Method | Recall@{K} | MRR@{K} |\n|---|---|---|\n{rows}\n"
    )


async def main() -> None:
    questions = load_questions(Path(os.environ.get("QUESTIONS", EVAL_DIR / "questions.yaml")))
    async with httpx.AsyncClient(timeout=120) as http:
        r = Retriever(http, get_settings())
        methods = METHODS if await reranker_reachable(r) else METHODS[:-1]
        scores = await evaluate(r, questions, methods)
    out = EVAL_DIR / "results" / "retrieval.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(to_markdown(scores, sum(not is_unanswerable(q) for q in questions)))
    print(out.read_text())


if __name__ == "__main__":
    asyncio.run(main())
