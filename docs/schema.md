# PostgreSQL schema

Source of truth: `backend/db/init.sql`. Postgres runs it once, on an empty `pgdata` volume.
Postgres holds everything that must last; Redis only holds caches (see the end of this file).

```
conversations 1 ── n turns 1 ── 1 turn_metrics
                       │
                       └── n turn_chunks n ── 1 chunks
```

## Tables

| Table | One row per | Key columns |
|---|---|---|
| `conversations` | Conversation | `id`, `mode` (`chat` or `single`), `created_at` |
| `turns` | Turn (one Question and its Answer) | `conversation_id`, `position` (0, 1, 2… inside the Conversation, unique), `question`, `answer` (null when failed), `unanswerable`, `status` (`ok` or `failed`), `error` |
| `turn_metrics` | Turn | `model`, `tokens_in`, `tokens_out`, `latency_{retrieval,rerank,generation,total}_ms`, `cached` |
| `chunks` | Chunk the agent has retrieved at least once | `id` (the OpenSearch `chunk_id`), `section`, `page`, `kind` (`text`, `table`, `figure`), `text` |
| `turn_chunks` | Chunk retrieved in a Turn | `rank` after rerank (1 = best), `hybrid_score`, `rerank_score`, `cited` (the Answer cites it) |

## Why this shape

- Turn metrics sit in their own table so the admin summary aggregates one narrow table, and a
  failed Turn still has a row in `turns` with its error.
- `chunks` is a copy of the indexed Chunks the agent actually used, so the admin turn detail and
  the Conversation's Citations need no OpenSearch call. It is filled by upsert when a Turn is recorded.
- `turn_chunks.cited` separates "retrieved" (all reranked Chunks) from "cited" (the Citations).
- Indexes: `turns.created_at` for the date filters, `turn_metrics.model` for the per-model breakdown.

## Redis (cache only)

| Key | Value | TTL |
|---|---|---|
| `answer:{sha256(normalized Question)}` | Single-question mode AskResponse | 7 days |
| `emb:{model}:{sha256(prefixed Question)}` | query embedding | none (LRU eviction) |
| `chat:{conversation_id}` | last 6 Turns of a Chat (`question`, `answer`) | 24 h; rebuilt from Postgres on a miss |

Redis runs with `maxmemory 256mb` and `allkeys-lru`, which is safe because every key can be rebuilt.
