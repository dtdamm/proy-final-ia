import json
import os
from contextlib import asynccontextmanager
from uuid import UUID

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.models import Model
from redis.asyncio import Redis

from . import admin, store
from .config import Settings, get_settings
from .retrieval import Retriever
from .schemas import AskRequest, AskResponse, ConversationOut
from .service import ConversationNotFound, Services, TurnFailed, run_turn


def _ollama_model(s: Settings, http_client: httpx.AsyncClient | None = None) -> Model:
    from pydantic_ai.models.ollama import OllamaModel
    from pydantic_ai.models.openai import OpenAIChatModelSettings
    from pydantic_ai.providers.ollama import OllamaProvider

    # Thinking off and a short cap: qwen3 thinking produced ~4,800 tokens for a one-sentence answer.
    settings = OpenAIChatModelSettings(openai_reasoning_effort="none", max_tokens=s.generator_max_tokens)
    provider = OllamaProvider(base_url=f"{s.ollama_base_url}/v1", http_client=http_client)
    return OllamaModel(s.generator_model, provider=provider, settings=settings)


def create_app(settings: Settings | None = None, *, model: Model | None = None,
               http: httpx.AsyncClient | None = None, redis=None) -> FastAPI:
    s = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = AsyncConnectionPool(s.database_url, open=False, min_size=1, max_size=10)
        await pool.open()
        client = http or httpx.AsyncClient(timeout=httpx.Timeout(300, connect=5))
        r = redis or Redis.from_url(s.redis_url)
        app.state.svc = Services(s, pool, r, client, Retriever(client, s, r), model or _ollama_model(s))
        yield
        await pool.close()
        await client.aclose()

    app = FastAPI(title="Article Q&A", lifespan=lifespan)
    app.include_router(admin.router)

    @app.get("/api/health")
    async def health(request: Request):
        return await admin.health(request.app.state.svc)

    @app.post("/api/ask", response_model=AskResponse)
    async def ask(req: AskRequest, request: Request):
        try:
            async for item in run_turn(request.app.state.svc, req):
                last = item
        except ConversationNotFound:
            raise HTTPException(404, "Conversation not found")
        except TurnFailed as e:
            raise HTTPException(502, f"The agent could not answer: {e}")
        return last

    @app.post("/api/ask/stream")
    async def ask_stream(req: AskRequest, request: Request):
        svc = request.app.state.svc
        if req.conversation_id and req.mode == "chat" and await store.conversation_mode(svc.pool, req.conversation_id) != "chat":
            raise HTTPException(404, "Conversation not found")

        async def events():
            # shortcut: a client that disconnects mid-stream cancels the Turn, so it is not recorded.
            try:
                async for item in run_turn(svc, req):
                    if isinstance(item, str):
                        yield f"event: token\ndata: {json.dumps({'delta': item})}\n\n"
                    else:
                        yield f"event: done\ndata: {item.model_dump_json()}\n\n"
            except (TurnFailed, ConversationNotFound) as e:
                yield f"event: error\ndata: {json.dumps({'message': str(e)})}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/conversations/{cid}", response_model=ConversationOut)
    async def get_conversation(cid: UUID, request: Request):
        conv = await store.conversation(request.app.state.svc.pool, cid)
        if conv is None:
            raise HTTPException(404, "Conversation not found")
        return conv

    return app
