"""What the backend sends to Ollama (embeddings, generator with thinking off) and how it reads text replies."""

import asyncio
import json

import httpx
from pydantic_ai import Agent

from app.agent import Answer, answer_from_text
from app.config import Settings
from app.main import _ollama_model
from app.retrieval import Retriever

S = Settings(ollama_base_url="http://ollama:11434", embed_model="qwen3-embedding:0.6b", generator_model="qwen3:4b-instruct")


def test_embeddings_come_from_ollama_in_input_order():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"data": [{"index": 1, "embedding": [2.0]}, {"index": 0, "embedding": [1.0]}]})

    vectors = asyncio.run(Retriever(httpx.AsyncClient(transport=httpx.MockTransport(handler)), S).embed(["a", "b"]))

    assert vectors == [[1.0], [2.0]]
    assert seen == [("http://ollama:11434/v1/embeddings", {"model": "qwen3-embedding:0.6b", "input": ["a", "b"]})]


def test_generator_requests_turn_thinking_off_and_cap_output():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 0, "model": "qwen3:4b-instruct",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    model = _ollama_model(S, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    asyncio.run(Agent(model).run("hi"))

    assert seen[0]["model"] == "qwen3:4b-instruct"
    assert seen[0]["reasoning_effort"] == "none"
    assert seen[0]["max_tokens"] == 512


def test_plain_text_replies_become_answers():
    text = "Grey literature matters (Section 1, p. 2).\nChunks: 2466871588ead7f1, not-an-id"

    assert answer_from_text(text) == Answer(
        unanswerable=False, answer="Grey literature matters (Section 1, p. 2).", cited_chunk_ids=["2466871588ead7f1"])
    assert answer_from_text("UNANSWERABLE: The article does not cover it.") == Answer(
        unanswerable=True, answer="The article does not cover it.")
    assert answer_from_text("The au").answer == "The au"  # partial text while streaming
