"""One Turn end to end: answer cache, Chat history, agent run, Turn metrics, persistence."""

import hashlib
import json
import time
import unicodedata
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from uuid import UUID

import httpx
from psycopg_pool import AsyncConnectionPool
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage

from . import store
from .agent import AgentDeps, agent
from .config import Settings
from .retrieval import RetrievedChunk, Retriever
from .schemas import AskRequest, AskResponse, Citation, Metrics, StageLatency


SEARCH_REMINDER = "\n\n(Call search_article before answering. Figures and tables are described in the article text.)"


@dataclass
class Services:
    settings: Settings
    pool: AsyncConnectionPool
    redis: object
    http: httpx.AsyncClient
    retriever: Retriever
    model: Model


class ConversationNotFound(Exception):
    pass


class TurnFailed(Exception):
    pass


def normalize_question(q: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", q).casefold().split()).strip(" ?¿!¡.")


def _answer_key(q: str) -> str:
    return "answer:" + hashlib.sha256(normalize_question(q).encode()).hexdigest()


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)


async def _chat_history(svc: Services, cid: UUID) -> list[dict]:
    n = svc.settings.chat_history_turns
    cached = await svc.redis.lrange(f"chat:{cid}", -n, -1)
    turns = [json.loads(x) for x in cached] if cached else await store.history(svc.pool, cid, n)
    messages = []
    for t in turns:
        messages += [ModelRequest(parts=[UserPromptPart(t["question"])]), ModelResponse(parts=[TextPart(t["answer"])])]
    return messages


async def _remember_chat_turn(svc: Services, cid: UUID, question: str, answer: str) -> None:
    key = f"chat:{cid}"
    await svc.redis.rpush(key, json.dumps({"question": question, "answer": answer}))
    await svc.redis.ltrim(key, -svc.settings.chat_history_turns, -1)
    await svc.redis.expire(key, 24 * 3600)


def _citations(chunks: list[RetrievedChunk], cited: set[str]) -> list[Citation]:
    return [Citation(chunk_id=c.chunk_id, section=c.section, page=c.page, text=c.text) for c in chunks if c.chunk_id in cited]


async def run_turn(svc: Services, req: AskRequest) -> AsyncIterator[str | AskResponse]:
    """Yield Answer text deltas, then the final AskResponse. Raises TurnFailed after recording a failed Turn."""
    start = time.perf_counter()
    s = svc.settings
    cid = req.conversation_id if req.mode == "chat" else None
    if cid is not None and await store.conversation_mode(svc.pool, cid) != "chat":
        raise ConversationNotFound(str(cid))

    if req.mode == "single" and (hit := await svc.redis.get(_answer_key(req.question))):
        payload = json.loads(hit)
        chunks = [RetrievedChunk(**c) for c in payload["retrieved"]]
        cited = set(payload["cited"])
        cid = await store.create_conversation(svc.pool, "single")
        total = _ms(start)
        tid = await store.record_turn(svc.pool, store.TurnRecord(
            conversation_id=cid, question=req.question, model=payload["model"], answer=payload["answer"],
            unanswerable=payload["unanswerable"], cached=True, total_ms=total, retrieved=chunks,
            cited_ids=frozenset(cited)))
        yield payload["answer"]
        yield AskResponse(
            conversation_id=cid, turn_id=tid, answer=payload["answer"], unanswerable=payload["unanswerable"],
            cached=True, citations=_citations(chunks, cited),
            metrics=Metrics(model=payload["model"], latency_ms=StageLatency(total=total)))
        return

    history = await _chat_history(svc, cid) if cid else []
    if cid is None:
        cid = await store.create_conversation(svc.pool, req.mode)

    deps = AgentDeps(retriever=svc.retriever)
    gen_start = time.perf_counter()
    usage = RunUsage()
    try:
        # The model sometimes answers before calling search_article (it refused "According to Fig. 2a ..."
        # without searching). run_stream() cannot retry once output has started, so drop that attempt
        # before any text reaches the client and run once more with a reminder to search.
        for prompt in (req.question, req.question + SEARCH_REMINDER):
            async with agent.run_stream(prompt, model=svc.model, deps=deps, message_history=history) as run:
                sent = ""
                skipped_search = False
                async for partial in run.stream_output(debounce_by=None):
                    if not deps.retrieved:
                        skipped_search = True
                        break
                    if partial.answer.startswith(sent) and len(partial.answer) > len(sent):
                        yield partial.answer[len(sent):]
                        sent = partial.answer
                usage += run.usage
                if skipped_search and prompt == req.question:
                    continue
                out = await run.get_output()
                break
    except Exception as e:  # tool, model or output-validation failure: keep the failed Turn for /admin
        await store.record_turn(svc.pool, store.TurnRecord(
            conversation_id=cid, question=req.question, model=s.generator_model, error=f"{type(e).__name__}: {e}",
            retrieval_ms=deps.retrieval_ms, rerank_ms=deps.rerank_ms, total_ms=_ms(start),
            retrieved=list(deps.retrieved.values())))
        raise TurnFailed(f"{type(e).__name__}: {e}") from e

    chunks = sorted(deps.retrieved.values(), key=lambda c: c.rank)
    cited = set() if out.unanswerable else {i for i in out.cited_chunk_ids if i in deps.retrieved}
    latency = StageLatency(
        retrieval=deps.retrieval_ms, rerank=deps.rerank_ms,
        generation=max(_ms(gen_start) - deps.retrieval_ms - deps.rerank_ms, 0), total=_ms(start))
    tid = await store.record_turn(svc.pool, store.TurnRecord(
        conversation_id=cid, question=req.question, model=s.generator_model, answer=out.answer,
        unanswerable=out.unanswerable, tokens_in=usage.input_tokens, tokens_out=usage.output_tokens,
        retrieval_ms=latency.retrieval, rerank_ms=latency.rerank, generation_ms=latency.generation,
        total_ms=latency.total, retrieved=chunks, cited_ids=frozenset(cited)))

    if req.mode == "single":
        payload = {"answer": out.answer, "unanswerable": out.unanswerable, "model": s.generator_model,
                   "retrieved": [asdict(c) for c in chunks], "cited": sorted(cited)}
        await svc.redis.set(_answer_key(req.question), json.dumps(payload), ex=s.answer_cache_ttl_s)
    else:
        await _remember_chat_turn(svc, cid, req.question, out.answer)

    yield AskResponse(
        conversation_id=cid, turn_id=tid, answer=out.answer, unanswerable=out.unanswerable, cached=False,
        citations=_citations(chunks, cited),
        metrics=Metrics(model=s.generator_model, tokens_in=usage.input_tokens, tokens_out=usage.output_tokens,
                        latency_ms=latency))
