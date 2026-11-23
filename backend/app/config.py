from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Every model name and URL comes from the environment (`.env` via Compose)."""

    database_url: str = "postgresql://rag:rag@postgres:5432/rag"
    redis_url: str = "redis://redis:6379/0"
    opensearch_url: str = "http://opensearch:9200"
    opensearch_index: str = "article_chunks"
    opensearch_pipeline: str = "hybrid-pipeline"

    vllm_embed_url: str = "http://vllm-embed:8000"
    vllm_rerank_url: str = "http://vllm-rerank:8000"
    embed_model: str = "nvidia/Nemotron-3-Embed-1B-BF16"
    # Asymmetric embedding models want different prefixes for Questions and Chunks.
    embed_query_prefix: str = ""
    embed_passage_prefix: str = ""
    rerank_model: str = "nvidia/llama-nemotron-rerank-1b-v2"

    ollama_base_url: str = "http://host.docker.internal:11434"
    generator_model: str = "nemotron-3-nano:4b"
    vision_model: str = "qwen2.5vl:3b"

    admin_password: str = ""

    # Hybrid search returns HYBRID_TOP_K Chunks; the reranker keeps RERANK_TOP_K for the agent.
    hybrid_top_k: int = 20
    rerank_top_k: int = 5
    answer_cache_ttl_s: int = 7 * 24 * 3600
    chat_history_turns: int = 6


@lru_cache
def get_settings() -> Settings:
    return Settings()
