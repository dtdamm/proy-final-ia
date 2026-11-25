# Build brief

The single source of decisions for this class project. No spec or tickets: this file replaces them. Vocabulary: `GLOSSARY.md`. Grading rubric: `docs/rubric/rubrica-1.jpg`, `docs/rubric/rubrica-2.jpg`. Every rubric line at "Excelente" is a requirement, and so are the extra-point items listed below.

## What it is

An agent that answers Questions about one Article (`1-s2.0-S0164121226003754-main.pdf`, a Q1 survey; evidence in `docs/research/`). It has two UI modes, Chat mode and Single-question mode, in one React app. It also has a protected `/admin` page with Turn metrics read from PostgreSQL. Everything starts with one `docker compose up`, and the app is reachable publicly through ngrok.

## Hardware and models

- Hardware: Apple M4, 16 GB, no NVIDIA GPU.
- Model placement: `docs/adr/0001-model-serving-placement.md` and `docs/research/hardware-fit.md`.
- vLLM (CPU image, in Docker) serves only the reranker, `BAAI/bge-reranker-v2-m3`: cross-encoder scoring on every query.
- Ollama (native on the Mac, Metal) serves the generator `qwen3:4b-instruct` (thinking off, 512-token cap),
  `qwen2.5vl:3b` for Figure descriptions, and the embeddings, `qwen3-embedding:0.6b` (1024 dims).
- Why this split: two vLLM CPU servers plus Ollama and macOS pushed a 16 GB Mac into swap.
  Memory figures and model reasons: `docs/backend-notes.md`.

## Stack roles (every one must be visibly used; a missing one costs 5 points)

| Piece | Role |
|---|---|
| Docling | Parse the PDF with structure: sections, tables, figures with captions, references. Hierarchical chunking (HybridChunker) with section path + page metadata. |
| Hugging Face | Source of the rerank model and of the tokenizer that sizes Chunks (`Qwen/Qwen3-Embedding-0.6B`). |
| vLLM | OpenAI-compatible rerank server (`/v1/rerank`): scores the hybrid top 20 on every query. |
| Ollama | Generator for the agent; `qwen2.5vl:3b` writes Figure descriptions at ingest; embeddings for ingest and queries (`/v1/embeddings`). |
| OpenSearch | One index: BM25 text field and `knn_vector` (HNSW, cosine, dimension = embedding dim). Hybrid search through a search pipeline with a normalization processor. |
| Pydantic AI | The agent: tool `search_article`, typed output model, error handling. |
| PostgreSQL | Conversations, Turns, retrieved Chunks per Turn, Turn metrics. Normalized, documented schema (`docs/schema.md`). |
| Redis | (1) Answer cache for Single-question mode, keyed by the normalized Question. (2) Query-embedding cache. (3) Active Chat-mode history. Effect on latency must be measurable: store `cached` per Turn. |
| React | Chat mode, Single-question mode, `/admin`. |
| Docker | One `docker compose up` with healthchecks, named volumes, `.env` (commit `.env.example` only). |
| ngrok | `ngrok` service in Compose exposing the frontend; `NGROK_AUTHTOKEN` comes from `.env`. |

## Retrieval and answering

- Pipeline: hybrid search top 20, rerank to the top 5, then the agent answers. The reranker is on by
  default (`RERANK_ENABLED=true`). If it cannot be reached, the agent gets the hybrid top 5.
  See `docs/backend-notes.md`.
- Record the top-k and chunk size in the README, with the reason for each.
- Answer only from the Article. Cite section and page. When nothing supports an answer, set `unanswerable=true` and say so instead of inventing one.
- Reply in the Question's language. UI text is Spanish; code and docs are English.
- Chat mode sends earlier Turns of the Conversation to the agent. Single-question mode sends none.

## HTTP API contract (backend at `/api`, frontend proxies `/api`)

```
GET  /api/health -> {status, services:{postgres,redis,opensearch,vllm_rerank,ollama}}   (ollama covers generator, vision and embeddings)

POST /api/ask           body {question: str, mode: "chat"|"single", conversation_id?: uuid}
  -> AskResponse {conversation_id, turn_id, answer, unanswerable: bool, cached: bool,
                  citations: [{chunk_id, section, page, text}],
                  metrics: {model, tokens_in, tokens_out,
                            latency_ms: {retrieval, rerank, generation, total}}}
POST /api/ask/stream    same body; Server-Sent Events:
  event: token  data {"delta": str}
  event: done   data AskResponse
  event: error  data {"message": str}
GET  /api/conversations/{id} -> {id, mode, turns: [{turn_id, question, answer, citations, created_at}]}

Admin endpoints require HTTP Basic auth (user "admin", password ADMIN_PASSWORD from .env); 401 otherwise.
GET /api/admin/summary?from=&to=&mode=&model=
  -> {conversations, turns, tokens_in_total, tokens_out_total, tokens_in_avg, tokens_out_avg,
      latency_avg_ms, latency_p95_ms,
      stage_avg_ms: {retrieval, rerank, generation},
      cache: {hit_rate, latency_avg_hit_ms, latency_avg_miss_ms},
      by_model: [{model, turns, tokens_in, tokens_out, latency_avg_ms}],
      by_day: [{day, turns, latency_avg_ms}],
      by_mode: [{mode, turns}]}
GET /api/admin/turns?limit=&offset=&mode=&model=&q=
  -> {total, items: [{turn_id, conversation_id, mode, question, answer, unanswerable, cached, model,
                      tokens_in, tokens_out, latency_total_ms, created_at}]}
GET /api/admin/turns/{id} -> item above + latency_ms by stage + retrieved: [{chunk_id, section, page, rank, hybrid_score, rerank_score}]
```

## Evaluation (rubric criterion 4 plus extra points)

- `eval/questions.yaml`: about 20 Questions. 15 or more are answerable; some ask about tables and figures. 5 are Unanswerable. Each has `expected_answer`, `expected_pages`, `type`.
- Retrieval eval: BM25, kNN, hybrid, and hybrid+rerank (when the reranker answers its health check), scored with recall@5 and MRR against `expected_pages`. This is the evidence that hybrid search (and rerank, when on) help.
- Answer eval: run every Question through `/api/ask`. An LLM-as-judge scores faithfulness and answer relevance, and checks that Unanswerable questions are refused.
- Results go in `eval/results/` as Markdown and are summarised in the README.

## Extra points targeted

LLM-as-judge, streaming in the UI, Qwen-VL Figure descriptions, reranking.

## Out of scope

Multiple articles, PDF upload UI, user accounts, thumbs-up ratings.
