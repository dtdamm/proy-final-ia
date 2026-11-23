"""Health check and the HTTP Basic protected /api/admin endpoints, read from PostgreSQL."""

import asyncio
import secrets
from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from psycopg.rows import dict_row

basic = HTTPBasic()


def require_admin(request: Request, creds: HTTPBasicCredentials = Depends(basic)) -> None:
    expected = request.app.state.svc.settings.admin_password
    ok_user = secrets.compare_digest(creds.username.encode(), b"admin")
    ok_pass = secrets.compare_digest(creds.password.encode(), expected.encode())
    if not (expected and ok_user and ok_pass):
        raise HTTPException(401, "Invalid credentials", headers={"WWW-Authenticate": "Basic"})


router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_admin)])


async def health(svc) -> dict:
    s = svc.settings

    async def probe(name, check):
        try:
            await asyncio.wait_for(check(), timeout=3)
            return name, "ok"
        except Exception as e:
            return name, f"error: {type(e).__name__}"

    async def get_ok(url):
        (await svc.http.get(url)).raise_for_status()

    async def pg():
        async with svc.pool.connection() as conn:
            await conn.execute("SELECT 1")

    async def rerank():
        if s.rerank_enabled:
            await get_ok(f"{s.vllm_rerank_url}/health")

    results = dict(await asyncio.gather(
        probe("postgres", pg),
        probe("redis", svc.redis.ping),
        probe("opensearch", lambda: get_ok(f"{s.opensearch_url}/_cluster/health")),
        probe("vllm_embed", lambda: get_ok(f"{s.vllm_embed_url}/health")),
        probe("vllm_rerank", rerank),
        probe("ollama", lambda: get_ok(f"{s.ollama_base_url}/api/version")),
    ))
    if not s.rerank_enabled:
        results["vllm_rerank"] = "disabled"
    return {"status": "ok" if all(v in ("ok", "disabled") for v in results.values()) else "degraded", "services": results}


def _filters(frm: date | None, to: date | None, mode: str | None, model: str | None, q: str | None = None):
    """WHERE clause over turns t / conversations c / turn_metrics m. `to` is inclusive (whole day)."""
    where, args = ["TRUE"], []
    if frm:
        where.append("t.created_at >= %s"); args.append(frm)
    if to:
        where.append("t.created_at < %s"); args.append(to + timedelta(days=1))
    if mode:
        where.append("c.mode = %s"); args.append(mode)
    if model:
        where.append("m.model = %s"); args.append(model)
    if q:
        where.append("t.question ILIKE %s"); args.append(f"%{q}%")
    return " AND ".join(where), args


FROM = "FROM turns t JOIN conversations c ON c.id = t.conversation_id JOIN turn_metrics m ON m.turn_id = t.id"


async def _rows(svc, sql: str, args) -> list[dict]:
    async with svc.pool.connection() as conn:
        conn.row_factory = dict_row
        return await (await conn.execute(sql, args)).fetchall()


@router.get("/summary")
async def summary(request: Request, frm: date | None = Query(None, alias="from"), to: date | None = None,
                  mode: str | None = None, model: str | None = None):
    svc = request.app.state.svc
    where, args = _filters(frm, to, mode, model)
    where += " AND t.status = 'ok'"
    [totals] = await _rows(svc, f"""
        SELECT count(DISTINCT t.conversation_id) AS conversations, count(*) AS turns,
          coalesce(sum(m.tokens_in), 0) AS tokens_in_total, coalesce(sum(m.tokens_out), 0) AS tokens_out_total,
          coalesce(avg(m.tokens_in), 0)::float AS tokens_in_avg, coalesce(avg(m.tokens_out), 0)::float AS tokens_out_avg,
          coalesce(avg(m.latency_total_ms), 0)::float AS latency_avg_ms,
          coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY m.latency_total_ms), 0)::float AS latency_p95_ms,
          coalesce(avg(m.latency_retrieval_ms) FILTER (WHERE NOT m.cached), 0)::float AS retrieval,
          coalesce(avg(m.latency_rerank_ms) FILTER (WHERE NOT m.cached), 0)::float AS rerank,
          coalesce(avg(m.latency_generation_ms) FILTER (WHERE NOT m.cached), 0)::float AS generation,
          coalesce(avg(m.cached::int), 0)::float AS hit_rate,
          coalesce(avg(m.latency_total_ms) FILTER (WHERE m.cached), 0)::float AS latency_avg_hit_ms,
          coalesce(avg(m.latency_total_ms) FILTER (WHERE NOT m.cached), 0)::float AS latency_avg_miss_ms
        {FROM} WHERE {where}""", args)
    by_model = await _rows(svc, f"""
        SELECT m.model, count(*) AS turns, sum(m.tokens_in) AS tokens_in, sum(m.tokens_out) AS tokens_out,
          avg(m.latency_total_ms)::float AS latency_avg_ms
        {FROM} WHERE {where} GROUP BY m.model ORDER BY turns DESC""", args)
    by_day = await _rows(svc, f"""
        SELECT to_char(date_trunc('day', t.created_at), 'YYYY-MM-DD') AS day, count(*) AS turns,
          avg(m.latency_total_ms)::float AS latency_avg_ms
        {FROM} WHERE {where} GROUP BY 1 ORDER BY 1""", args)
    by_mode = await _rows(svc, f"SELECT c.mode, count(*) AS turns {FROM} WHERE {where} GROUP BY c.mode ORDER BY c.mode", args)
    return {
        **{k: totals[k] for k in ("conversations", "turns", "tokens_in_total", "tokens_out_total", "tokens_in_avg",
                                   "tokens_out_avg", "latency_avg_ms", "latency_p95_ms")},
        "stage_avg_ms": {k: totals[k] for k in ("retrieval", "rerank", "generation")},
        "cache": {k: totals[k] for k in ("hit_rate", "latency_avg_hit_ms", "latency_avg_miss_ms")},
        "by_model": by_model,
        "by_day": by_day,
        "by_mode": by_mode,
    }


TURN_ITEM = """t.id AS turn_id, t.conversation_id, c.mode, t.question, t.answer, t.unanswerable, m.cached, m.model,
  m.tokens_in, m.tokens_out, m.latency_total_ms, t.created_at"""


@router.get("/turns")
async def turns(request: Request, limit: int = 50, offset: int = 0, frm: date | None = Query(None, alias="from"),
                to: date | None = None, mode: str | None = None, model: str | None = None, q: str | None = None):
    svc = request.app.state.svc
    where, args = _filters(frm, to, mode, model, q)
    [count] = await _rows(svc, f"SELECT count(*) AS total {FROM} WHERE {where}", args)
    items = await _rows(svc, f"""SELECT {TURN_ITEM} {FROM} WHERE {where}
        ORDER BY t.created_at DESC LIMIT %s OFFSET %s""", [*args, min(max(limit, 1), 500), max(offset, 0)])
    return {"total": count["total"], "items": items}


@router.get("/turns/{tid}")
async def turn_detail(tid: UUID, request: Request):
    svc = request.app.state.svc
    rows = await _rows(svc, f"""SELECT {TURN_ITEM}, m.latency_retrieval_ms, m.latency_rerank_ms,
          m.latency_generation_ms {FROM} WHERE t.id = %s""", [tid])
    if not rows:
        raise HTTPException(404, "Turn not found")
    item = rows[0]
    item["latency_ms"] = {
        "retrieval": item.pop("latency_retrieval_ms"), "rerank": item.pop("latency_rerank_ms"),
        "generation": item.pop("latency_generation_ms"), "total": item["latency_total_ms"],
    }
    item["retrieved"] = await _rows(svc, """
        SELECT tc.chunk_id, c.section, c.page, tc.rank, tc.hybrid_score, tc.rerank_score
        FROM turn_chunks tc JOIN chunks c ON c.id = tc.chunk_id WHERE tc.turn_id = %s ORDER BY tc.rank""", [tid])
    return item
