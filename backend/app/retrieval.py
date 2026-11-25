"""Retrieval over the Article index: query embedding (Ollama, cached in Redis), BM25, kNN and
hybrid search (OpenSearch), and reranking (vLLM). Ingest and eval reuse this module."""

import hashlib
import json
import logging
import time
from dataclasses import dataclass

import httpx

from .config import Settings

log = logging.getLogger(__name__)

# Equal weights: the retrieval eval (eval/results/) is where a different split would have to earn its place.
HYBRID_WEIGHTS = [0.5, 0.5]


def index_body(dim: int, embed_model: str) -> dict:
    return {
        "settings": {"index": {"knn": True, "number_of_shards": 1, "number_of_replicas": 0}},
        "mappings": {
            # Ingest compares this with EMBED_MODEL and re-embeds the Chunks when they differ.
            "_meta": {"embed_model": embed_model},
            "properties": {
                "chunk_id": {"type": "keyword"},
                "text": {"type": "text", "analyzer": "english"},
                "section": {"type": "keyword"},
                "page": {"type": "integer"},
                "kind": {"type": "keyword"},
                "embedding": {
                    "type": "knn_vector",
                    "dimension": dim,
                    "method": {
                        "name": "hnsw",
                        "space_type": "cosinesimil",
                        "engine": "lucene",
                        "parameters": {"m": 16, "ef_construction": 128},
                    },
                },
            }
        },
    }


PIPELINE_BODY = {
    "description": "Min-max normalise BM25 and kNN scores, then average them",
    "phase_results_processors": [
        {
            "normalization-processor": {
                "normalization": {"technique": "min_max"},
                "combination": {"technique": "arithmetic_mean", "parameters": {"weights": HYBRID_WEIGHTS}},
            }
        }
    ],
}


@dataclass
class RetrievedChunk:
    chunk_id: str
    section: str
    page: int
    kind: str
    text: str
    hybrid_score: float
    rerank_score: float | None = None
    rank: int = 0


@dataclass
class Retrieval:
    chunks: list[RetrievedChunk]
    retrieval_ms: int
    rerank_ms: int


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


class Retriever:
    def __init__(self, http: httpx.AsyncClient, settings: Settings, redis=None):
        self.http = http
        self.s = settings
        self.redis = redis

    async def embed(self, texts: list[str]) -> list[list[float]]:
        r = await self.http.post(
            f"{self.s.ollama_base_url}/v1/embeddings", json={"model": self.s.embed_model, "input": texts}
        )
        r.raise_for_status()
        return [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]

    async def embed_query(self, question: str) -> list[float]:
        text = self.s.embed_query_prefix + question
        key = f"emb:{self.s.embed_model}:{hashlib.sha256(text.encode()).hexdigest()}"
        if self.redis is not None and (hit := await self.redis.get(key)):
            return json.loads(hit)
        [vector] = await self.embed([text])
        if self.redis is not None:
            await self.redis.set(key, json.dumps(vector))
        return vector

    async def _search(self, body: dict, pipeline: bool = False) -> list[RetrievedChunk]:
        params = {"search_pipeline": self.s.opensearch_pipeline} if pipeline else None
        body = {**body, "_source": {"excludes": ["embedding"]}}
        r = await self.http.post(f"{self.s.opensearch_url}/{self.s.opensearch_index}/_search", json=body, params=params)
        r.raise_for_status()
        return [
            RetrievedChunk(
                chunk_id=h["_source"]["chunk_id"],
                section=h["_source"]["section"],
                page=h["_source"]["page"],
                kind=h["_source"]["kind"],
                text=h["_source"]["text"],
                hybrid_score=h["_score"],
                rank=i + 1,
            )
            for i, h in enumerate(r.json()["hits"]["hits"])
        ]

    async def bm25(self, question: str, k: int) -> list[RetrievedChunk]:
        return await self._search({"size": k, "query": {"match": {"text": question}}})

    async def knn(self, vector: list[float], k: int) -> list[RetrievedChunk]:
        return await self._search({"size": k, "query": {"knn": {"embedding": {"vector": vector, "k": k}}}})

    async def hybrid(self, question: str, vector: list[float], k: int) -> list[RetrievedChunk]:
        query = {
            "hybrid": {
                "queries": [
                    {"match": {"text": question}},
                    {"knn": {"embedding": {"vector": vector, "k": k}}},
                ]
            }
        }
        return await self._search({"size": k, "query": query}, pipeline=True)

    async def rerank(self, question: str, chunks: list[RetrievedChunk], top_n: int) -> list[RetrievedChunk]:
        if not chunks:
            return []
        r = await self.http.post(
            f"{self.s.vllm_rerank_url}/v1/rerank",
            json={"model": self.s.rerank_model, "query": question, "documents": [c.text for c in chunks], "top_n": top_n},
        )
        r.raise_for_status()
        ranked = sorted(r.json()["results"], key=lambda x: x["relevance_score"], reverse=True)[:top_n]
        out = []
        for rank, res in enumerate(ranked, start=1):
            c = chunks[res["index"]]
            out.append(RetrievedChunk(**{**c.__dict__, "rerank_score": res["relevance_score"], "rank": rank}))
        return out

    async def retrieve(self, question: str) -> Retrieval:
        """The answering pipeline: hybrid top HYBRID_TOP_K, then rerank to RERANK_TOP_K.

        With RERANK_ENABLED off, or the reranker unreachable, the hybrid top RERANK_TOP_K is used."""
        start = time.perf_counter()
        vector = await self.embed_query(question)
        candidates = await self.hybrid(question, vector, self.s.hybrid_top_k)
        retrieval_ms = _ms(start)
        if self.s.rerank_enabled:
            start = time.perf_counter()
            try:
                return Retrieval(await self.rerank(question, candidates, self.s.rerank_top_k), retrieval_ms, _ms(start))
            except httpx.HTTPError as e:
                log.warning("reranker unreachable, using hybrid order: %s", e)
        return Retrieval(candidates[: self.s.rerank_top_k], retrieval_ms, 0)
