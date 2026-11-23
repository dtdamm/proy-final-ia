# Backend notes

Details behind the backend, ingest and eval. The API contract lives in `docs/build-brief.md`;
the database in `docs/schema.md`.

## Models

| Role | Model | Served by | Why |
|---|---|---|---|
| Embeddings | `Qwen/Qwen3-Embedding-0.6B` (1024 dims) | vLLM CPU | Small, multilingual, so Spanish Questions match English Chunks. |
| Reranker (optional, off by default) | `BAAI/bge-reranker-v2-m3` | vLLM CPU (`/v1/rerank`) | Small multilingual cross-encoder that vLLM serves natively. |
| Generator | `qwen3:4b` | Ollama, native on the Mac | Reliable tool calling at 4B, and Metal makes it fast enough. |
| Figure descriptions | `qwen2.5vl:3b` | Ollama, native on the Mac | Small vision model that reads diagrams and chart labels. |

- The vLLM image is `vllm/vllm-openai-cpu:latest-arm64`. The model servers run in bf16 with
  `--max-model-len 1024` to keep memory down; fp32 did not fit the original 4 GB Docker VM.
- Qwen3-Embedding is asymmetric: Questions get the instruction prefix in `EMBED_QUERY_PREFIX`,
  Chunks get none. The index dimension comes from the first embedding, so switching models only
  needs a re-ingest (`docker compose down`, `docker volume rm article-qa_osdata`, `up`).
- All model names, URLs and vLLM args are `.env` settings (`.env.example`).

## Docker memory: 8 GB, reranker off

Docker Desktop needs 8 GB of RAM with the reranker off (the default). Measured with `docker stats`
(10 s samples, 2026-11-23):

| Container | Peak | Steady |
|---|---|---|
| vllm-embed | about 4.2-4.9 GiB (model load) | about 3.0 GiB |
| vllm-rerank | about 4.3 GiB or more (still loading when killed) | about 3.2 GiB |
| ingest (Docling) | about 2.5 GiB | exits when done |
| opensearch | about 0.7 GiB | about 0.55 GiB |
| postgres, redis | under 60 MiB each | |

- The reranker is optional because both vLLM CPU servers together do not fit in 8 GB: on a 7.75 GiB
  VM, vllm-embed was OOM-killed while vllm-rerank loaded, on 6.3 GiB too.
- To use it anyway: give Docker more than 10 GB, then `docker compose --profile rerank up` (or
  `COMPOSE_PROFILES=rerank` in `.env`) with `RERANK_ENABLED=true`.
- With `RERANK_ENABLED=false`, or when the reranker cannot be reached, the agent gets the hybrid
  top `RERANK_TOP_K`. The Turn stores `latency_rerank_ms = 0` and `rerank_score = NULL`, and
  `/api/health` reports `vllm_rerank: "disabled"`.
- The retrieval eval runs hybrid+rerank only when the reranker answers its health check;
  otherwise it reports BM25, kNN and hybrid.

## Fitting a 4 GB Docker VM (history)

Docker Desktop here has 3.83 GiB RAM, 4 CPUs and a 51 GB disk. Docker settings were not changed.

- `shm_size: 512m` on both vLLM services: the engine exchanges tensors through `/dev/shm`, and
  Docker's 64 MB default made startup fail.
- `--enforce-eager`: torch.compile warm-up got the worker killed (`exit code: -9`) with ~1 GB free.
  Eager mode with an explicit KV size also skips the warm-up pass.
- `--kv-cache-memory-bytes 134217728` (128 MiB, room for ~1,150 tokens, enough for one 1,024-token
  request). The vLLM CPU worker refuses to start when the requested KV cache exceeds free memory,
  and the 1 GiB default (`VLLM_CPU_KVCACHE_SPACE`) never fit.
- `vllm-rerank` starts after `ingest` finishes, so Docling and two model servers never share the VM.

### Stack-up status (2026-11-23): blocked

- The Docker VM disk is full (`df /` in a container: 51.0G size, 0 available). Postgres crash-looped
  with `No space left on device`. `docker system df` shows 22.9 GB of build cache (13.8 GB
  reclaimable) and 26.6 GB of images, most from other projects. Freeing space is the user's call.
- With 128 MiB KV the embed worker passed the memory check, then was killed (`exit code: -9`)
  during its first forward pass. This run happened while the disk was full, so it needs a retry
  after space is freed. If it is still killed, the VM needs more RAM (a Docker setting, the
  user's call) or OpenSearch's heap must shrink below 512m.

### Retry on a 4 GB VM after freeing disk (2026-11-23): OOM

- OpenSearch heap is now 256m. Docling runs one page at a time on 2 threads at image scale 1.5.
- vllm-embed became healthy, then its worker was killed (`exit code: -9`) twice: at 20:12:30 and at
  20:17:06 UTC. Both kills happened while ingest ran Docling. Ingest itself exited with 137.
- Peak memory per container from `docker stats` (5 s samples): vllm-embed 2942 MiB, ingest 2755 MiB,
  opensearch 625 MiB, postgres 55 MiB, redis 21 MiB. The vLLM peak is at model load; it is
  about 1.2 GiB steady.
- Docling and the embedding server do not fit in 3.8 GiB together. Raise the Docker VM to 8 GB,
  or run ingest on the host, outside Docker.

## Retrieval settings and why

- Chunk size 512 tokens of the embedding tokenizer (`CHUNK_MAX_TOKENS`). Docling's HybridChunker
  splits by section first, then by tokens, and merges small peers, so most Chunks are one
  paragraph group under one heading path. The heading path is prepended to each Chunk's text.
- Hybrid search returns 20 Chunks (`HYBRID_TOP_K`); the top 5 (`RERANK_TOP_K`) go to the agent,
  reordered by the reranker when it is on.
  20 is enough recall headroom for a 20-page article; 5 keeps the generator prompt short
  for a 4B model on a laptop.
- The hybrid pipeline min-max normalizes BM25 and kNN scores and averages them with equal weights.
  The retrieval eval is where a different split would have to earn its place.
- A Chunk is `table` when it contains a Docling table, serialized as Markdown. Each figure gets
  its own `figure` Chunk: caption plus the vision model's description.

## Running the eval

`eval/questions.yaml` is written separately. With the stack up:

```
docker compose --profile eval run --rm eval eval.retrieval_eval   # -> eval/results/retrieval.md
docker compose --profile eval run --rm eval eval.answer_eval      # -> eval/results/answers.md
```

`JUDGE_MODEL` picks the judge (default: the generator). A judge from the same family as the
generator is a known bias; set `JUDGE_MODEL` to another Ollama model to reduce it.

## Shortcuts and risks

- Answer streaming diffs the partial structured output. If Ollama sends the whole tool call in one
  chunk, the client gets one big token event instead of many small ones.
- A client that disconnects from `/api/ask/stream` cancels the Turn; no failed Turn is recorded.
- Docling merges a table with neighbouring text under the same heading into one Chunk; that Chunk
  is tagged `table`.
- Without `NGROK_AUTHTOKEN` in `.env` the `ngrok` container restarts in a loop; the rest of the
  stack is unaffected.
- Tests: the backend API tests run against a real Postgres (pgserver) with stubbed model servers.
  The admin and eval tests were written alongside or after the code, not test-first.

## Tests

```
.venv/bin/python -m pytest -c backend/pytest.ini --rootdir backend backend/tests
.venv/bin/python -m pytest -c ingest/pytest.ini --rootdir ingest ingest/tests
.venv/bin/python -m pytest -c eval/pytest.ini --rootdir eval eval/tests
```
