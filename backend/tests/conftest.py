"""Test seam: the HTTP API. Postgres is real (pgserver), Redis is fakeredis, and the model
servers (vLLM embed/rerank, OpenSearch, the Ollama generator) are stubbed."""

import json
import os
import re
import tempfile
from pathlib import Path

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

import fakeredis
import httpx
import pgserver
import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from app.config import Settings
from app.main import create_app

INIT_SQL = Path(__file__).parents[1] / "db" / "init.sql"

CHUNKS = [
    {"chunk_id": f"c{i}", "section": f"{i} Section", "page": i, "kind": "text", "text": f"chunk text {i}"}
    for i in range(1, 8)
]


@pytest.fixture(scope="session")
def pg_uri():
    server = pgserver.get_server(tempfile.mkdtemp(), cleanup_mode="stop")
    uri = server.get_uri()
    with psycopg.connect(uri, autocommit=True) as conn:
        conn.execute(INIT_SQL.read_text())
    yield uri
    server.cleanup()


@pytest.fixture
def db(pg_uri):
    with psycopg.connect(pg_uri, autocommit=True) as conn:
        conn.execute("TRUNCATE conversations, turns, turn_metrics, chunks, turn_chunks CASCADE")
    return pg_uri


class ModelServers:
    """Stub for vLLM embed, vLLM rerank and OpenSearch, served through one httpx transport."""

    def __init__(self):
        self.calls: dict[str, int] = {"embed": 0, "rerank": 0, "search": 0}
        self.fail_search = False
        self.fail_rerank = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        if request.url.path == "/v1/embeddings":
            self.calls["embed"] += 1
            return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.1, 0.2, 0.3]} for i, _ in enumerate(body["input"])]})
        if request.url.path == "/v1/rerank":
            self.calls["rerank"] += 1
            if self.fail_rerank:
                raise httpx.ConnectError("reranker down")
            # Reverse the hybrid order so rerank visibly changes the ranking.
            n = len(body["documents"])
            results = [{"index": i, "relevance_score": (i + 1) / n} for i in range(n)]
            return httpx.Response(200, json={"results": results})
        if request.url.path.endswith("/_search"):
            self.calls["search"] += 1
            if self.fail_search:
                return httpx.Response(503, json={"error": "down"})
            hits = [{"_score": 1.0 - i / 10, "_source": c} for i, c in enumerate(CHUNKS[: body["size"]])]
            return httpx.Response(200, json={"hits": {"hits": hits}})
        return httpx.Response(200, json={"status": "green"})


def _tool_returns(messages):
    return [p for m in messages for p in getattr(m, "parts", []) if isinstance(p, ToolReturnPart)]


class Generator:
    """Stub generator: calls search_article once, then answers citing the top Chunk.

    `unanswerable` makes it refuse; `prompts` records the user prompts it saw (history check).
    """

    def __init__(self):
        self.unanswerable = False
        self.skip_search_once = False  # first reply is a refusal without calling search_article
        self.prompts: list[list[str]] = []

    def _skips_search(self) -> bool:
        if self.skip_search_once:
            self.skip_search_once = False
            return True
        return False

    _REFUSAL = {"unanswerable": True, "answer": "Not in the article.", "cited_chunk_ids": []}

    def _final_args(self, messages) -> dict:
        self.prompts.append([p.content for m in messages for p in getattr(m, "parts", []) if isinstance(p, UserPromptPart)])
        if self.unanswerable:
            return {"unanswerable": True, "answer": "El artículo no trata ese tema.", "cited_chunk_ids": []}
        top = _tool_returns(messages)[-1].content[0]
        return {
            "unanswerable": False,
            "answer": f"Answer from {top['section']}, page {top['page']}.",
            "cited_chunk_ids": [top["chunk_id"], "not-retrieved"],
        }

    def fn(self, messages, info: AgentInfo) -> ModelResponse:
        if self._skips_search():
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, self._REFUSAL)])
        if not _tool_returns(messages[-1:]) or _tool_returns(messages[-1:])[-1].tool_name != "search_article":
            return ModelResponse(parts=[ToolCallPart("search_article", {"query": "q"})])
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, self._final_args(messages))])

    async def stream_fn(self, messages, info: AgentInfo):
        if self._skips_search():
            yield {0: DeltaToolCall(name=info.output_tools[0].name, json_args=json.dumps(self._REFUSAL))}
            return
        if not _tool_returns(messages[-1:]) or _tool_returns(messages[-1:])[-1].tool_name != "search_article":
            yield {0: DeltaToolCall(name="search_article", json_args='{"query": "q"}')}
            return
        args = json.dumps(self._final_args(messages), ensure_ascii=False)
        for i in range(0, len(args), 8):
            yield {0: DeltaToolCall(name=info.output_tools[0].name if i == 0 else None, json_args=args[i : i + 8])}

    def model(self) -> FunctionModel:
        return FunctionModel(self.fn, stream_function=self.stream_fn)


@pytest.fixture
def servers():
    return ModelServers()


@pytest.fixture
def generator():
    return Generator()


@pytest.fixture
def settings(db):
    return Settings(database_url=db, admin_password="s3cret", generator_model="stub-gen", rerank_enabled=True)


@pytest.fixture
def client(settings, servers, generator):
    app = create_app(
        settings,
        model=generator.model(),
        http=httpx.AsyncClient(transport=httpx.MockTransport(servers.handler)),
        redis=fakeredis.FakeAsyncRedis(),
    )
    with TestClient(app) as c:
        yield c


ADMIN = ("admin", "s3cret")


def sse_events(text: str) -> list[tuple[str, dict]]:
    return [
        (m.group(1), json.loads(m.group(2)))
        for m in re.finditer(r"event: (\w+)\r?\ndata: (.*)\r?\n", text)
    ]
