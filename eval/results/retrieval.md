# Retrieval eval (2026-11-28)

15 answerable Questions. A hit is a retrieved Chunk whose page is in `expected_pages`.

## What the agent gets (top 5)

| Method | Recall@5 | MRR@5 |
|---|---|---|
| bm25 | 0.456 | 0.369 |
| knn | 0.533 | 0.506 |
| hybrid | 0.467 | 0.447 |
| hybrid+rerank | 0.767 | 0.694 |

## Candidate pool for the reranker (top 20)

The reranker can only reorder what first-stage search returns, so recall@20 is the ceiling.

| Method | Recall@20 | MRR@20 |
|---|---|---|
| bm25 | 0.778 | 0.396 |
| knn | 0.800 | 0.543 |
| hybrid | 0.889 | 0.519 |
