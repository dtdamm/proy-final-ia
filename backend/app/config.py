from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Every model name and URL comes from the environment (`.env` via Compose)."""

    database_url: str = "postgresql://rag:rag@postgres:5432/rag"
    redis_url: str = "redis://redis:6379/0"
    opensearch_url: str = "http://opensearch:9200"
    opensearch_index: str = "article_chunks"
    opensearch_pipeline: str = "hybrid-pipeline"

    vllm_rerank_url: str = "http://vllm-rerank:8000"
    # Embeddings come from Ollama (same server as the generator), the reranker from vLLM.
    embed_model: str = "qwen3-embedding:0.6b"
    # Hugging Face tokenizer that sizes Chunks at ingest: the same Qwen3-Embedding-0.6B tokenizer.
    chunk_tokenizer: str = "Qwen/Qwen3-Embedding-0.6B"
    # Asymmetric embedding models want different prefixes for Questions and Chunks.
    embed_query_prefix: str = ""
    embed_passage_prefix: str = ""
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    # When the reranker cannot be reached, the hybrid top RERANK_TOP_K is used instead.
    rerank_enabled: bool = True

    ollama_base_url: str = "http://host.docker.internal:11434"
    # The instruct build: Ollama's plain qwen3:4b tag is the thinking-only 2507 model and ignores think=false.
    generator_model: str = "qwen3:4b-instruct"
    generator_max_tokens: int = 512
    vision_model: str = "qwen2.5vl:3b"

    admin_password: str = ""

    # Hybrid search returns HYBRID_TOP_K Chunks; the reranker (or, when off, hybrid order) keeps RERANK_TOP_K.
    hybrid_top_k: int = 20
    rerank_top_k: int = 5
    answer_cache_ttl_s: int = 7 * 24 * 3600
    chat_history_turns: int = 6


@lru_cache
def get_settings() -> Settings:
    return Settings()
