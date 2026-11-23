# Hardware fit: M4 16 GB unified RAM (arm64, macOS, Docker Desktop, no NVIDIA)

Date: 2026-11-23. Sizes come from the Hugging Face API (`safetensors` metadata and file sizes) and ollama.com tag pages unless marked. Items marked (unverified) are my estimates or not from a primary page.

Budget assumption (unverified): macOS ~3 GB + Docker VM with Postgres, Redis, OpenSearch ~3-4 GB leaves roughly 8-9 GB for model weights plus KV cache. The task brief gave the 3-4 GB figure.

## Per-model table

| | 1. Nemotron-3-Embed-1B-BF16 | 2. nemotron-3-nano | 3. Qwen2.5-VL-7B-Instruct | 4. llama-nemotron-rerank-1b-v2 |
|---|---|---|---|---|
| Role | embedding | generation LLM | vision-language | reranker (cross-encoder) |
| Params | 1,140,918,272 (~1.14B) | 30B total, 3.5B active (MoE, hybrid Mamba-2); also a 4B variant | 8,292,166,656 (~8.3B, name says 7B) | 1,235,816,448 (~1.24B) |
| Native dtype / size | BF16, 2.28 GB | see tag list below | BF16, 16.58 GB | BF16, 2.47 GB |
| License | OpenMDW-1.1 (+ Apache-2.0 info) | NVIDIA Open Model License Agreement (Ollama page) | Apache-2.0 | OpenMDW-1.1 (also cites Llama 3.2 Community License, "Built with Llama") |
| Context | 32,768 tokens, 2048-dim output (sliceable) | 256K (4B), 1M (30B gguf) | n/a on card; Ollama shows 125K | 8,192 tokens |
| vLLM | Yes, task `embed`. Card: vLLM 0.25.0 for `/v2/embed`; validated on `vllm/vllm-openai` 0.20-0.24. NVIDIA-validated hardware: Ampere/Hopper/Blackwell on Linux. | Text `NemotronHForCausalLM` ("Nemotron-H") is in vLLM supported models; Nemotron Nano 3 Omni listed as multimodal. Exact 30B-A3B text checkpoint not named on that page. Task `generate`. | Yes, `Qwen2_5_VLForConditionalGeneration`, task `generate` (multimodal). Card gives `vllm serve` example. | Yes, task `score` / `/rerank`. Needs vllm>=0.14.0, `--trust-remote-code`, and a score chat template via `--chat-template`, else wrong results. |
| Ollama | Not in the library (not found in the library pages checked). Substitute: `embeddinggemma`, `qwen3-embedding`. | Yes, tags below | Yes, `qwen2.5vl`, tags below | No. Ollama has no rerank endpoint (unverified; no library page found) |
| Realistic min RAM | ~3 GB for BF16 weights plus activations (estimate, unverified). Card gives no figure; its examples call CUDA "required for practical BF16 inference", so on Mac expect CPU or MPS via PyTorch (unverified). | 4B q4_K_M: ~4 GB total. 30B: 18-24 GB download, does not fit. | q4_K_M 6.0 GB download, ~8 GB with image tokens and KV (estimate). BF16 does not fit. | ~3.5 GB on CPU in BF16/FP32 (estimate, unverified). Card gives no figure. |
| **Verdict** | **Fits** (CPU/MPS in PyTorch, not vLLM-CUDA) | 30B: **does not fit**. 4B: **fits quantized** | BF16: **does not fit**. 7B q4_K_M: **fits quantized, tight** | **Fits** (CPU/MPS via transformers) |

## nemotron-3-nano: every Ollama tag (download size, context)

Source: https://ollama.com/library/nemotron-3-nano/tags

| Tag | Size | Context |
|---|---|---|
| latest, 30b, 30b-a3b | 18-24 GB | 1M |
| 4b, 4b-q4_K_M | 2.8 GB | 256K |
| 4b-mlx, 4b-nvfp4 | 2.9 GB | 256K |
| 4b-mxfp8 | 4.1 GB | 256K |
| 4b-q8_0 | 4.2 GB | 256K |
| 4b-bf16, 4b-mlx-bf16 | 8.0 GB | 256K |
| 30b-a3b-q4_K_M | 24 GB | 1M |
| 30b-a3b-q8_0 | 34 GB | 1M |
| 30b-a3b-fp16 | 63 GB | 1M |
| 30b-mlx, 30b-a3b-mlx, 30b-a3b-nvfp4 | 18 GB | 256K |
| 30b-a3b-mxfp8 | 33 GB | 256K |
| 30b-a3b-mlx-bf16 | 63 GB | 256K |
| 30b-cloud | hosted on Ollama cloud, not local | n/a |

Smallest 30B is 18 GB, above 16 GB total RAM. Only the 4B tags are viable. `4b-q4_K_M` (2.8 GB) or `4b-q8_0` (4.2 GB) are the sensible picks.

## qwen2.5vl on Ollama (https://ollama.com/library/qwen2.5vl/tags)

All tags show 125K context.

| Tag | Size |
|---|---|
| 3b / 3b-q4_K_M | 3.2 GB |
| 3b-q8_0 | 4.6 GB |
| 3b-fp16 | 7.5 GB |
| latest / 7b / 7b-q4_K_M | 6.0 GB |
| 7b-q8_0 | 9.4 GB |
| 7b-fp16 | 17 GB |
| 32b-q4_K_M | 21 GB |
| 72b-q4_K_M | 49 GB |

Yes, `qwen2.5vl:7b` exists, 6.0 GB (Q4_K_M). BF16 source is 16.58 GB, over total RAM. `7b-q8_0` (9.4 GB) is too big next to the Docker stack. `qwen2.5vl:3b` (3.2 GB) is the safe fallback.

## vLLM on macOS Apple Silicon

Source: https://docs.vllm.ai/en/latest/getting_started/installation/cpu/

- Official docs: "vLLM has experimental support for macOS with Apple Silicon." CPU backend only, built from source (no prebuilt Apple Silicon wheels). Needs macOS Sonoma+, Xcode 15.4+. Dtypes on macOS: FP32 and FP16 only (no BF16). 
- GPU (Metal): not in core vLLM. A separate community plugin, `vllm-project/vllm-metal` (https://github.com/vllm-project/vllm-metal), uses MLX for Metal. It needs macOS 15+. Its README does not mention embedding/pooling models, so embed and rerank support there is unknown.
- Docker on arm64 Mac: the CPU page lists official ARM AArch64 images `vllm/vllm-openai-cpu:latest-arm64` and `vllm/vllm-openai-cpu:v<VERSION>-arm64`. A Linux arm64 container runs on Docker Desktop for Apple Silicon, CPU only, no Metal. The same page's Apple silicon section says there are no prebuilt Apple Silicon images, which contradicts it; I did not run it to resolve this.
- Answer: vLLM on Mac = CPU (experimental) or community Metal plugin. The NVIDIA card claims (FP8, CUDA, FlashAttention-2) do not apply.

## Ollama in Docker on Mac

- Ollama's Docker docs (https://docs.ollama.com/docker) cover only NVIDIA, AMD ROCm and Vulkan. They say nothing about Mac.
- Ollama's Docker blog (https://ollama.com/blog/ollama-is-now-available-as-an-official-docker-image): "Docker Desktop does not support GPUs", and on Mac run Ollama as a standalone app, where it uses GPU acceleration. (Blog is old; the Docker Desktop GPU page https://docs.docker.com/desktop/features/gpu/ says `--gpus` passthrough is only on Windows with WSL 2.)
- Answer: no Metal inside Docker. Run native Ollama on the host and point containers at `host.docker.internal:11434`.

## Docling on Apple Silicon

- Install docs (https://docling-project.github.io/docling/getting_started/installation/): works on macOS, Linux, Windows, x86_64 and arm64. No RAM requirement listed.
- Docling paper (https://arxiv.org/html/2408.09869v5), MacBook Pro M3 Max, 225 pages, OCR off, 4 threads: Docling-native backend 1.27 pages/s, peak 6.20 GB resident; pypdfium backend 2.18 pages/s, peak 2.56 GB (lower table quality). M4 numbers not published.
- Planning: 3-6 GB peak per conversion. Do not run it at the same time as a 4B LLM plus the Docker stack without checking memory (estimate).

## Smaller fallbacks

| Need | Option | Size / limits | Source |
|---|---|---|---|
| Generation | `llama3.2:3b` | 2.0 GB, 128K | ollama.com/library/llama3.2/tags |
| Generation | `qwen3:4b` | 2.5 GB, 256K tag | ollama.com/library/qwen3/tags |
| Generation | `qwen3:8b` | 5.2 GB, 40K (tight) | same |
| Generation | `nemotron-3-nano:4b-q4_K_M` | 2.8 GB, 256K | tags page above |
| Embedding | `embeddinggemma:300m` | 622 MB, 2K ctx, 300M params | ollama.com/library/embeddinggemma |
| Embedding | `qwen3-embedding:0.6b` | 639 MB, 32K ctx | ollama.com/library/qwen3-embedding |
| Embedding | `qwen3-embedding:4b` | 2.5 GB, 40K ctx | same |
| Rerank | `BAAI/bge-reranker-v2-m3` | 567.8M params, F32, 2.27 GB, Apache-2.0 | HF API huggingface.co/api/models/BAAI/bge-reranker-v2-m3 |
| Vision | `qwen2.5vl:3b` | 3.2 GB | qwen2.5vl tags page |

## Recommended placement on M4 16 GB

1. Run Ollama natively on macOS (Metal), not in Docker. Containers reach it via `host.docker.internal`.
2. Generation: `nemotron-3-nano:4b-q4_K_M` (2.8 GB) or `qwen3:4b`. Skip the 30B tags.
3. Vision: `qwen2.5vl:7b` (6.0 GB) only if loaded alone. Ollama unloads idle models, but do not keep it resident with the LLM, Docling and Docker. Otherwise use `qwen2.5vl:3b`.
4. Embedding: Nemotron-3-Embed-1B on CPU/MPS via sentence-transformers (2.3 GB BF16 on disk), or `qwen3-embedding:0.6b`/`embeddinggemma` through Ollama for simplicity. Not through vLLM on Mac for this model (NVIDIA-validated on Linux NVIDIA only).
5. Rerank: Nemotron rerank 1B via transformers on CPU/MPS (not via Ollama), or `bge-reranker-v2-m3`. Both small enough to keep resident.
6. Skip vLLM on this machine. Its Mac CPU path is experimental, FP32/FP16 only, and slow. If vLLM is wanted for parity with a CUDA deployment, use the arm64 CPU Docker image for the 1B embed/rerank models only.
7. Run Docling as a batch step, not concurrently with the vision model.

Memory totals and the macOS GPU-wired limit are my estimates (unverified); measure with Activity Monitor on the real machine.

## Sources

- https://huggingface.co/nvidia/Nemotron-3-Embed-1B-BF16
- https://huggingface.co/nvidia/llama-nemotron-rerank-1b-v2
- https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct
- https://huggingface.co/api/models/nvidia/Nemotron-3-Embed-1B-BF16?blobs=true (and the same API for the other three models)
- https://ollama.com/library/nemotron-3-nano and /tags
- https://ollama.com/library/qwen2.5vl/tags
- https://ollama.com/library/embeddinggemma
- https://ollama.com/library/qwen3-embedding
- https://ollama.com/library/llama3.2/tags
- https://ollama.com/library/qwen3/tags
- https://docs.vllm.ai/en/latest/getting_started/installation/cpu/
- https://docs.vllm.ai/en/latest/models/supported_models/
- https://docs.vllm.ai/en/latest/models/pooling_models/
- https://github.com/vllm-project/vllm-metal
- https://docs.ollama.com/docker
- https://ollama.com/blog/ollama-is-now-available-as-an-official-docker-image
- https://docs.docker.com/desktop/features/gpu/
- https://docling-project.github.io/docling/getting_started/installation/
- https://docling-project.github.io/docling/usage/gpu/
- https://arxiv.org/html/2408.09869v5
