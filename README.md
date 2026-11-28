# Article Q&A

A RAG agent that answers questions about one scientific article, with citations to section and
page. It says so when the article does not answer a question instead of making something up.
TC3002B final project.

- **Article:** Rasheed, Waseem, Kemell, Saari, Abrahamsson, *LLM-Based Multi-Agent Systems for Code
  Generation: A Multi-Vocal Literature Review*, Journal of Systems and Software (2026) 113142,
  doi:10.1016/j.jss.2026.113142 ([PDF](1-s2.0-S0164121226003754-main.pdf)).
- **Survey:** a multi-vocal literature review of 114 studies (arXiv 2604.16321).
- **Q1:** SCImago SJR 2025 = 0.950, **Q1**, #43 of 256 in Hardware and Architecture. Capture:
  [docs/research/scimago-jss-q1-2025.jpg](docs/research/scimago-jss-q1-2025.jpg); other sources:
  [docs/research/q1-evidence.md](docs/research/q1-evidence.md).

The UI has a Chat mode (keeps context between turns), a Single-question mode and a password-protected
`/admin` dashboard. Everything starts with one `docker compose up` and is public through ngrok.

## Architecture

```mermaid
flowchart LR
  user([Browser]) -->|HTTPS| ngrok
  ngrok --> fe
  user -->|localhost:8080| fe

  subgraph docker [Docker Compose]
    fe["frontend<br/>React + nginx"] -->|/api, SSE| be
    be["backend<br/>FastAPI + Pydantic AI agent"]
    be -->|BM25 + kNN hybrid| os[(OpenSearch)]
    be -->|top 20 to rerank| vllm["vLLM CPU<br/>bge-reranker-v2-m3"]
    be -->|conversations, turns, metrics| pg[(PostgreSQL)]
    be -->|answer, embedding and chat caches| redis[(Redis)]
    ingest["ingest (one-shot)<br/>Docling HybridChunker"] -->|chunks + vectors| os
    ngrok
  end

  subgraph host [Mac host, Metal GPU]
    ollama["Ollama<br/>qwen3:4b-instruct (generator)<br/>qwen3-embedding:0.6b (embeddings)<br/>qwen2.5vl:3b (figures)"]
  end

  be -->|generate, embed query| ollama
  ingest -->|embed chunks, describe figures| ollama
  hf[(Hugging Face Hub)] -.->|reranker weights, chunk tokenizer| vllm
  hf -.-> ingest
```

**Answering a question**

1. The backend embeds the question (Ollama, cached in Redis) and runs a hybrid query in OpenSearch:
   BM25 + kNN, min-max normalized and averaged by a search pipeline. That gives the top 20 chunks.
2. vLLM reranks those 20 with a cross-encoder and keeps the top 5.
3. The Pydantic AI agent gets the question (and the last 6 turns in Chat mode) and calls its tool
   `search_article`. The answer is validated as a typed `Answer` (text, cited chunk ids, `unanswerable`).
   It cites "(Section, p. N)" and replies in the question's language.
4. The turn, its tokens, per-stage latency and the retrieved chunks are stored in PostgreSQL. The
   answer streams to the UI over SSE.

**Ingest** (runs once on the first `up`): Docling converts the PDF keeping sections, tables, figures
with captions and references. `HybridChunker` splits by section and then by tokens. Each chunk keeps
its heading path, page and kind (`text`, `table`, `figure`). Each figure gets its own chunk with the
caption plus a `qwen2.5vl:3b` description. Chunks are embedded and indexed. Later runs skip if the
index is current.

## Stack: what each piece does

| Component | Role |
|---|---|
| Docling | PDF to structured document, hierarchical chunking with section + page metadata |
| Hugging Face | Reranker weights (`BAAI/bge-reranker-v2-m3`) and the tokenizer that sizes chunks (`Qwen/Qwen3-Embedding-0.6B`) |
| vLLM | Reranker server (`/v1/rerank`), scores the hybrid top 20 on every question |
| Ollama | Generator, query and chunk embeddings, figure descriptions at ingest |
| OpenSearch | One index: BM25 text field + `knn_vector` (HNSW, cosine similarity, 1024 dims), hybrid search pipeline |
| Pydantic AI | Agent with the `search_article` tool, typed `Answer` output, retries (1 for tools, 2 for output) |
| PostgreSQL | Conversations, turns, turn metrics, retrieved chunks per turn ([schema](docs/schema.md)) |
| Redis | Answer cache (Single-question mode), query-embedding cache, active chat history |
| React | Chat, Single-question and `/admin` pages, streaming answers, citations |
| Docker | One Compose file, healthchecks, named volumes, settings in `.env` |
| ngrok | Public URL for the frontend |

## Hardware and model choices

Developed and demoed on an **Apple M4 MacBook, 16 GB unified memory, no NVIDIA GPU**. Docker Desktop
has 10 CPUs and 7.75 GiB RAM.

| Role | Model | Served by | Why |
|---|---|---|---|
| Generator | `qwen3:4b-instruct` (thinking off, 512-token cap) | Ollama, native (Metal) | Smallest model tried that reliably calls `search_article` and cites pages (4/4, vs. 0/4 citations for `qwen3:1.7b` and `qwen2.5:3b`). The 30B Nemotron-3-Nano needs at least 18 GB. |
| Embeddings | `qwen3-embedding:0.6b`, 1024 dims | Ollama, native (Metal) | Small and multilingual, so Spanish questions match English chunks. Fast on Metal. |
| Figures | `qwen2.5vl:3b` | Ollama, native (Metal) | Qwen2.5-VL reads diagrams and chart labels. The 7B BF16 model (16.6 GB) does not fit. |
| Reranker | `BAAI/bge-reranker-v2-m3` | vLLM CPU image, Docker | Small multilingual cross-encoder that vLLM serves natively. Recall@5 goes from 0.47 to 0.77 (see Evaluation). |

**Why this split.** Docker Desktop on a Mac cannot use the GPU, and vLLM on Apple Silicon is
CPU-only. The large, latency-critical model (the generator), plus the embedder and the vision model,
go to native Ollama on Metal. vLLM gets the job where a small model on CPU is enough: the reranker.
An earlier setup ran embeddings on a second vLLM server, which pushed the 16 GB Mac into swap.
Measurements: [docs/backend-notes.md](docs/backend-notes.md); research:
[docs/research/hardware-fit.md](docs/research/hardware-fit.md),
[docs/adr/0001-model-serving-placement.md](docs/adr/0001-model-serving-placement.md).

**Reranker cost on this machine.** On CPU the reranker takes about 45-53 s for 20 chunks; vLLM peaks
at 6.1 GiB while loading. If it is unhealthy or `RERANK_ENABLED=false`, the agent falls back to the
hybrid top 5. `/api/health` and the admin's rerank latency show which path a turn took. On a machine
with an NVIDIA GPU, use the x86_64/CUDA vLLM image and the reranker drops to well under a second.

### Retrieval parameters

| Setting | Value | Reason |
|---|---|---|
| Chunk size (`CHUNK_MAX_TOKENS`) | 512 tokens of the embedding tokenizer | Usually one paragraph group under a single heading. The heading path is prepended to each chunk. |
| First-stage top-k (`HYBRID_TOP_K`) | 20 | Gives the reranker enough recall headroom for a ~20-page article: hybrid recall@20 is 0.89. |
| Final top-k (`RERANK_TOP_K`) | 5 | Keeps the prompt short for a 4B generator on a laptop. |
| Hybrid weights | 0.5 BM25 / 0.5 kNN after min-max normalization | Simple default; see the eval below. |

## Evaluation

20 questions in [eval/questions.yaml](eval/questions.yaml): 15 answerable (factual, table, figure,
English and Spanish) and 5 unanswerable. Each has `expected_answer` and `expected_pages`.

### Retrieval ([eval/results/retrieval.md](eval/results/retrieval.md))

Run on 2026-11-28 with the reranker on. A hit is a retrieved chunk whose page is in `expected_pages`.

| Method | Recall@5 | MRR@5 | Recall@20 (reranker's candidate pool) |
|---|---|---|---|
| BM25 | 0.456 | 0.369 | 0.778 |
| kNN | 0.533 | 0.506 | 0.800 |
| Hybrid | 0.467 | 0.447 | **0.889** |
| Hybrid + rerank | **0.767** | **0.694** | n/a |

- **Hybrid improves the candidate pool:** at 20 chunks, hybrid finds 0.889 of the expected pages,
  vs. 0.800 for kNN and 0.778 for BM25. BM25 catches exact terms (table numbers, benchmark names);
  kNN catches paraphrases and Spanish questions. Together they miss less.
- **Hybrid alone does not win at 5:** kNN is slightly better (0.533 vs. 0.467). Equal-weight score
  averaging lets weak BM25 matches push good vector matches out of the top 5. That is why hybrid
  is used to fetch 20 candidates, not to pick the final 5.
- **The reranker is what makes the top 5 good:** reranking the hybrid top 20 raises recall@5 from
  0.467 to 0.767 (+64%) and MRR from 0.447 to 0.694. This is the evidence for the vLLM reranker.

### Answers, LLM as judge ([eval/results/answers.md](eval/results/answers.md))

Judge: `qwen3:4b-instruct` through Pydantic AI, scoring faithfulness (to the cited chunks) and
relevance (to the reference answer) from 1 to 5. Every question goes through `POST /api/ask`.

| Metric | Value |
|---|---|
| Faithfulness (avg, 1-5) | 5.00 (15 answerable) |
| Relevance (avg, 1-5) | 5.00 (15 answerable) |
| Unanswerable questions refused | 5/5 |
| Errors | 0 |

Reading the results by hand:

- All 15 answerable questions are correct and cite the right section and page, in the
  question's language (6 are in Spanish). That includes all 4 table questions and both figure
  questions. All 5 unanswerable questions are refused: **20/20**.
- **A miss the judge did not catch, now fixed:** on the first run, question 9 (Fig. 2a) was
  refused even though the answer is on p. 10. Retrieval was not the problem: with the reranker,
  the right chunk (Section 5.1.1) ranks first. The real cause was that the 4B model sometimes
  answered "not in the article" **without calling `search_article` at all** (those turns logged
  0 retrieved Chunks and took about 2 s). The judge still gave that refusal 5/5. `run_stream()` cannot
  retry a bad output once streaming starts, so the service now watches the stream. If text
  starts before any search has run, it drops that attempt before anything reaches the client
  and runs once more with a reminder to search ([backend/app/service.py](backend/app/service.py)).
- The judge is lenient because it is the same 4B model as the generator (self-preference bias).
  Use a different, larger judge with `JUDGE_MODEL=<ollama model>` for a stricter score.

Re-run with the stack up:

```bash
docker compose --profile eval run --rm eval eval.retrieval_eval
```

```bash
docker compose --profile eval run --rm eval eval.answer_eval
```

## Install and run

Requirements: Docker Desktop (8 GB RAM for the VM recommended), [Ollama](https://ollama.com) running
natively, about 15 GB of disk for images and models, and an ngrok auth token for the public URL.

1. Copy the settings and fill in the secrets (`POSTGRES_PASSWORD`, `ADMIN_PASSWORD`,
   `NGROK_AUTHTOKEN`). `.env` is git-ignored.

   ```bash
   cp .env.example .env
   ```

2. Start Ollama on the host:

   ```bash
   ollama serve
   ```

3. Start the stack. The first run pulls the Ollama models and the reranker from Hugging Face, then
   runs ingest. This can take a while.

   ```bash
   docker compose up -d --build
   ```

4. Open:
   - App: http://localhost:8080
   - Admin: http://localhost:8080/admin (user `admin`, password `ADMIN_PASSWORD`)
   - Public URL: `curl -s localhost:4040/api/tunnels`, or the ngrok dashboard at http://localhost:4040
   - Health: `curl localhost:8000/api/health`

`.claude/services.sh up|down|status|logs` wraps steps 2 and 3. Options:

- **Ollama inside Compose (no host install, CPU only, slower):** set `COMPOSE_PROFILES=ollama` and
  `OLLAMA_BASE_URL=http://ollama:11434` in `.env`.
- **Intel/AMD Linux:** set `VLLM_CPU_IMAGE=vllm/vllm-openai-cpu:latest-x86_64`.
- **Faster answers, no reranker:** `RERANK_ENABLED=false`.

Tests:

```bash
docker compose --profile eval run --rm -w /srv -e PYTHONPATH=/srv --entrypoint sh eval -c "pip install -q pytest && python -m pytest -q -c eval/pytest.ini --rootdir eval eval/tests"
```

Backend and ingest tests: see [docs/backend-notes.md](docs/backend-notes.md#tests). Frontend: `npm test` in `frontend/`.

## Admin dashboard

`/admin` is behind HTTP Basic auth. It reads from PostgreSQL and shows tokens in/out (total and
average), questions and answers, average and p95 latency, latency per stage (retrieval, rerank,
generation), number of conversations, usage per model, and cache hit rate with cached vs. uncached
latency (the measured effect of Redis). It has filters by date, mode and model, charts by day, and a
turn detail view with the retrieved chunks and their hybrid and rerank scores.

## Repository map

| Path | Contents |
|---|---|
| `backend/` | FastAPI app, agent, retrieval, admin API, DB schema (`db/init.sql`) |
| `ingest/` | Docling pipeline |
| `frontend/` | React app and nginx config |
| `eval/` | Questions, eval scripts, results |
| `docs/` | Build brief, schema, backend notes, ADR, hardware and Q1 research, rubric |
| `GLOSSARY.md` | Project vocabulary |
