"""PostgreSQL access: Conversations, Turns, Turn metrics and retrieved Chunks (docs/schema.md)."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .retrieval import RetrievedChunk


@dataclass
class TurnRecord:
    conversation_id: UUID
    question: str
    model: str
    answer: str | None = None
    unanswerable: bool = False
    error: str | None = None
    cached: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    retrieval_ms: int = 0
    rerank_ms: int = 0
    generation_ms: int = 0
    total_ms: int = 0
    retrieved: list[RetrievedChunk] | None = None
    cited_ids: frozenset[str] = frozenset()


async def create_conversation(pool: AsyncConnectionPool, mode: str) -> UUID:
    cid = uuid4()
    async with pool.connection() as conn:
        await conn.execute("INSERT INTO conversations (id, mode) VALUES (%s, %s)", (cid, mode))
    return cid


async def conversation_mode(pool: AsyncConnectionPool, cid: UUID) -> str | None:
    async with pool.connection() as conn:
        row = await (await conn.execute("SELECT mode FROM conversations WHERE id = %s", (cid,))).fetchone()
    return row[0] if row else None


async def record_turn(pool: AsyncConnectionPool, t: TurnRecord) -> UUID:
    """Write a Turn, its metrics and its retrieved Chunks in one transaction."""
    tid = uuid4()
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(
            """INSERT INTO turns (id, conversation_id, position, question, answer, unanswerable, status, error)
               VALUES (%s, %s, (SELECT count(*) FROM turns WHERE conversation_id = %s), %s, %s, %s, %s, %s)""",
            (tid, t.conversation_id, t.conversation_id, t.question, t.answer, t.unanswerable,
             "failed" if t.error else "ok", t.error),
        )
        await conn.execute(
            """INSERT INTO turn_metrics (turn_id, model, tokens_in, tokens_out, latency_retrieval_ms,
                 latency_rerank_ms, latency_generation_ms, latency_total_ms, cached)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (tid, t.model, t.tokens_in, t.tokens_out, t.retrieval_ms, t.rerank_ms, t.generation_ms, t.total_ms, t.cached),
        )
        for c in t.retrieved or []:
            await conn.execute(
                """INSERT INTO chunks (id, section, page, kind, text) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (id) DO UPDATE SET section = EXCLUDED.section, page = EXCLUDED.page,
                     kind = EXCLUDED.kind, text = EXCLUDED.text""",
                (c.chunk_id, c.section, c.page, c.kind, c.text),
            )
            await conn.execute(
                """INSERT INTO turn_chunks (turn_id, chunk_id, rank, hybrid_score, rerank_score, cited)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (tid, c.chunk_id, c.rank, c.hybrid_score, c.rerank_score, c.chunk_id in t.cited_ids),
            )
    return tid


async def history(pool: AsyncConnectionPool, cid: UUID, limit: int) -> list[dict]:
    """Answered Turns of a Conversation, oldest first (fallback when Redis lost the Chat history)."""
    async with pool.connection() as conn:
        conn.row_factory = dict_row
        rows = await (await conn.execute(
            """SELECT question, answer FROM turns WHERE conversation_id = %s AND status = 'ok'
               ORDER BY position DESC LIMIT %s""",
            (cid, limit),
        )).fetchall()
    return rows[::-1]


async def conversation(pool: AsyncConnectionPool, cid: UUID) -> dict | None:
    async with pool.connection() as conn:
        conn.row_factory = dict_row
        conv = await (await conn.execute("SELECT id, mode FROM conversations WHERE id = %s", (cid,))).fetchone()
        if conv is None:
            return None
        turns = await (await conn.execute(
            """SELECT t.id AS turn_id, t.question, t.answer, t.created_at,
                 coalesce(json_agg(json_build_object('chunk_id', c.id, 'section', c.section, 'page', c.page,
                   'text', c.text) ORDER BY tc.rank) FILTER (WHERE tc.cited), '[]') AS citations
               FROM turns t
               LEFT JOIN turn_chunks tc ON tc.turn_id = t.id
               LEFT JOIN chunks c ON c.id = tc.chunk_id
               WHERE t.conversation_id = %s
               GROUP BY t.id ORDER BY t.position""",
            (cid,),
        )).fetchall()
    return {**conv, "turns": turns}
