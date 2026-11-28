"""Retrieval eval: BM25, kNN, hybrid and hybrid+rerank on the Evaluation set, scored with
recall@5 and MRR by page match against `expected_pages`. Unanswerable questions are skipped.
hybrid+rerank runs only when the reranker answers its health check.
A second table scores BM25, kNN and hybrid at HYBRID_TOP_K (20): the candidate pool the reranker sees.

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


async def ranked_pages(r: Retriever, question: str, method: str, vector: list[float], k: int = K) -> list[int]:
    s = r.s
    if method == "bm25":
        chunks = await r.bm25(question, k)
    elif method == "knn":
        chunks = await r.knn(vector, k)
    elif method == "hybrid":
        chunks = await r.hybrid(question, vector, k)
    else:
        chunks = await r.rerank(question, await r.hybrid(question, vector, s.hybrid_top_k), k)
    return [c.page for c in chunks]


async def reranker_reachable(r: Retriever) -> bool:
    try:
        (await r.http.get(f"{r.s.vllm_rerank_url}/health", timeout=5)).raise_for_status()
        return True
    except httpx.HTTPError:
        return False


async def evaluate(
    r: Retriever, questions: list[dict], methods: list[str] = METHODS, k: int = K
) -> dict[str, tuple[float, float]]:
    answerable = [q for q in questions if not is_unanswerable(q)]
    totals = {m: [0.0, 0.0] for m in methods}
    for q in answerable:
        vector = await r.embed_query(q["question"])
        for m in methods:
            recall, rr = page_scores(await ranked_pages(r, q["question"], m, vector, k), q["expected_pages"], k)
            totals[m][0] += recall
            totals[m][1] += rr
    n = len(answerable) or 1
    return {m: (t[0] / n, t[1] / n) for m, t in totals.items()}


def _table(scores: dict[str, tuple[float, float]], k: int) -> str:
    rows = "\n".join(f"| {m} | {rec:.3f} | {mrr:.3f} |" for m, (rec, mrr) in scores.items())
    return f"| Method | Recall@{k} | MRR@{k} |\n|---|---|---|\n{rows}\n"


def to_markdown(
    scores: dict[str, tuple[float, float]], n: int, candidates: dict[str, tuple[float, float]] | None = None, pool: int = 20
) -> str:
    md = (
        f"# Retrieval eval ({date.today()})\n\n"
        f"{n} answerable Questions. A hit is a retrieved Chunk whose page is in `expected_pages`.\n\n"
        f"## What the agent gets (top {K})\n\n{_table(scores, K)}"
    )
    if candidates:
        md += (
            f"\n## Candidate pool for the reranker (top {pool})\n\n"
            f"The reranker can only reorder what first-stage search returns, so recall@{pool} is the ceiling.\n\n"
            f"{_table(candidates, pool)}"
        )
    return md


async def main() -> None:
    questions = load_questions(Path(os.environ.get("QUESTIONS", EVAL_DIR / "questions.yaml")))
    async with httpx.AsyncClient(timeout=120) as http:
        r = Retriever(http, get_settings())
        methods = METHODS if await reranker_reachable(r) else METHODS[:-1]
        scores = await evaluate(r, questions, methods)
        pool = r.s.hybrid_top_k
        candidates = await evaluate(r, questions, METHODS[:-1], pool)
    out = EVAL_DIR / "results" / "retrieval.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(to_markdown(scores, sum(not is_unanswerable(q) for q in questions), candidates, pool))
    print(out.read_text())


if __name__ == "__main__":
    asyncio.run(main())
