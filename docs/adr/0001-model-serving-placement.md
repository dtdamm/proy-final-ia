---
status: proposed
---

# Model serving placement on an M4 16 GB without NVIDIA GPU

The project runs on an Apple M4 with 16 GB unified memory and no NVIDIA GPU, and the course requires both vLLM and Ollama with a clear role each. vLLM on Apple Silicon is CPU-only, so it serves the two small encoders (Nemotron-3-Embed-1B for embeddings, llama-nemotron-rerank-1b-v2 for reranking), where CPU latency is acceptable. Ollama serves the generator (`nemotron-3-nano` 4B; the 30B variant needs at least 18 GB) and `qwen2.5vl:3b` for Figure descriptions at ingest (Qwen2.5-VL-7B in BF16 needs 16.6 GB). Evidence: `docs/research/hardware-fit.md`.

Open: whether Ollama runs inside Docker Compose (CPU only, meets "one `docker compose up`") or natively on the Mac (Metal GPU, faster, one manual prerequisite). Decided by the feasibility spike: inside Compose if CPU generation reaches about 10 tokens/s, otherwise native. Status moves to accepted with the spike result.

## Considered Options

- Skip vLLM: rejected, the rubric penalises a missing stack component.
- vLLM on a remote GPU (Colab) behind ngrok: rejected, the demo would depend on a session that can expire.
