// Development-only fake of the /api contract (docs/build-brief.md). All data here is synthetic.
// Triggers: a Question containing "error" streams an error event; one about cooking, weather or
// football comes back Unanswerable; the same Single-question Question twice comes back cached.
// Admin login: user "admin", password "admin".
import type { Plugin } from 'vite';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { randomUUID } from 'node:crypto';
import type { AdminTurnDetail, AskResponse, Citation, Conversation, Mode } from '../src/api/types';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const CITATIONS: Citation[] = [
  {
    chunk_id: 'ch-041',
    section: '4.2 Agent roles and collaboration patterns',
    page: 9,
    text: 'Synthetic mock text. Most studies assign agents to software-engineering roles such as analyst, coder, tester and reviewer, and coordinate them through a sequential pipeline or a hierarchical manager agent that delegates subtasks and merges their results.',
  },
  {
    chunk_id: 'ch-057',
    section: '5.1 Benchmarks and evaluation metrics',
    page: 14,
    text: 'Synthetic mock text. HumanEval and MBPP remain the dominant benchmarks, with pass@1 as the most reported metric; grey-literature sources rely more often on qualitative case studies than on standard benchmarks.',
  },
  {
    chunk_id: 'ch-088',
    section: '6.3 Threats to validity',
    page: 21,
    text: 'Synthetic mock text. The review combines peer-reviewed and grey literature, so selection bias and the fast pace of the field are acknowledged as the main threats to validity.',
  },
];

const ANSWER =
  'Según la revisión, los sistemas multiagente para generación de código suelen repartir el trabajo en roles inspirados en un equipo de software: un agente analiza requisitos, otro escribe el código, otro lo prueba y otro lo revisa (sección 4.2, p. 9).\n\nLa coordinación más común es un flujo secuencial o un agente gestor que delega subtareas. Para evaluarlos, la mayoría de los estudios usa HumanEval y MBPP con pass@1 (sección 5.1, p. 14).';

const UNANSWERABLE =
  'El artículo no trata ese tema, así que no puedo responderlo con base en él. Puedo ayudarte con preguntas sobre sistemas multiagente basados en LLM para generar código.';

const conversations = new Map<string, Conversation>();
const singleCache = new Set<string>();

function readBody(req: IncomingMessage): Promise<any> {
  return new Promise((resolve) => {
    let raw = '';
    req.on('data', (c) => (raw += c));
    req.on('end', () => resolve(raw ? JSON.parse(raw) : {}));
  });
}

function json(res: ServerResponse, status: number, body: unknown) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json');
  res.end(JSON.stringify(body));
}

function answerFor(question: string, mode: Mode, conversationId?: string): AskResponse {
  const unanswerable = /receta|cocin|clima|fútbol|futbol|pizza/i.test(question);
  const key = question.trim().toLowerCase().replace(/\s+/g, ' ');
  const cached = mode === 'single' && singleCache.has(key);
  if (mode === 'single') singleCache.add(key);
  const id = mode === 'chat' && conversationId && conversations.has(conversationId) ? conversationId : randomUUID();
  const turnId = randomUUID();
  const answer = unanswerable ? UNANSWERABLE : ANSWER;
  const citations = unanswerable ? [] : CITATIONS;
  const conv = conversations.get(id) ?? { id, mode, turns: [] };
  conv.turns.push({ turn_id: turnId, question, answer, citations, created_at: new Date().toISOString() });
  conversations.set(id, conv);
  const generation = cached ? 0 : 2400 + Math.round(Math.random() * 900);
  const retrieval = cached ? 0 : 140;
  const rerank = cached ? 0 : 310;
  return {
    conversation_id: id,
    turn_id: turnId,
    answer,
    unanswerable,
    cached,
    citations,
    metrics: {
      model: 'nemotron-3-nano',
      tokens_in: cached ? 0 : 1830 + conv.turns.length * 240,
      tokens_out: cached ? 0 : unanswerable ? 41 : 118,
      latency_ms: { retrieval, rerank, generation, total: cached ? 12 : retrieval + rerank + generation + 35 },
    },
  };
}

async function streamAnswer(req: IncomingMessage, res: ServerResponse) {
  const body = await readBody(req);
  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache');
  const send = (event: string, data: unknown) => res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
  await sleep(700); // retrieval + rerank
  if (/error/i.test(body.question)) {
    send('error', { message: 'El generador (Ollama) no respondió a tiempo.' });
    return res.end();
  }
  const response = answerFor(body.question, body.mode, body.conversation_id);
  const words = response.answer.split(/(?<=\s)/);
  for (const w of words) {
    send('token', { delta: w });
    if (!response.cached) await sleep(35);
  }
  send('done', response);
  res.end();
}

// ---- Admin fixtures: 160 synthetic Turns over the last 14 days ----
const MODELS = ['nemotron-3-nano', 'qwen2.5:3b'];
const QUESTIONS = [
  '¿Qué roles de agentes identifica la revisión?',
  'What benchmarks are used to evaluate multi-agent code generation?',
  '¿Cuántas fuentes de literatura gris se incluyeron?',
  '¿Qué limitaciones reconocen los autores?',
  '¿Cuál es la receta de la paella?',
  '¿Qué patrones de coordinación entre agentes son más comunes?',
  'Explain the taxonomy in Figure 3.',
  '¿Qué dice la tabla 4 sobre los frameworks?',
];

function rng(seed: number) {
  return () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
}

const ADMIN_TURNS: AdminTurnDetail[] = (() => {
  const rand = rng(42);
  const now = Date.now();
  const out: AdminTurnDetail[] = [];
  let conv = randomUUID();
  for (let i = 0; i < 160; i++) {
    const mode: Mode = rand() < 0.62 ? 'chat' : 'single';
    if (mode === 'single' || rand() < 0.35) conv = randomUUID();
    const q = QUESTIONS[Math.floor(rand() * QUESTIONS.length)];
    const unanswerable = q.includes('paella');
    const cached = mode === 'single' && rand() < 0.4;
    const model = rand() < 0.85 ? MODELS[0] : MODELS[1];
    const retrieval = cached ? 0 : Math.round(90 + rand() * 120);
    const rerank = cached ? 0 : Math.round(220 + rand() * 260);
    const generation = cached ? 0 : Math.round(1800 + rand() * 2600 + (model === MODELS[1] ? 900 : 0));
    const total = cached ? Math.round(8 + rand() * 20) : retrieval + rerank + generation + 30;
    const created = new Date(now - (159 - i) * (14 * 86400000) / 160 - rand() * 3600000);
    out.push({
      turn_id: randomUUID(),
      conversation_id: conv,
      mode,
      question: q,
      answer: unanswerable ? UNANSWERABLE : ANSWER,
      unanswerable,
      cached,
      model,
      tokens_in: cached ? 0 : Math.round(1500 + rand() * 1600),
      tokens_out: cached ? 0 : Math.round(60 + rand() * 180),
      latency_total_ms: total,
      created_at: created.toISOString(),
      latency_ms: { retrieval, rerank, generation, total },
      retrieved: CITATIONS.concat(CITATIONS)
        .slice(0, 5)
        .map((c, r) => ({
          chunk_id: `${c.chunk_id}-${r}`,
          section: c.section,
          page: c.page + r,
          rank: r + 1,
          hybrid_score: +(0.92 - r * 0.07 - rand() * 0.03).toFixed(3),
          rerank_score: +(0.97 - r * 0.15 - rand() * 0.05).toFixed(3),
        })),
    });
  }
  return out.reverse();
})();

function filterTurns(p: URLSearchParams) {
  const from = p.get('from');
  const to = p.get('to');
  const q = p.get('q')?.toLowerCase();
  return ADMIN_TURNS.filter(
    (t) =>
      (!from || t.created_at.slice(0, 10) >= from) &&
      (!to || t.created_at.slice(0, 10) <= to) &&
      (!p.get('mode') || t.mode === p.get('mode')) &&
      (!p.get('model') || t.model === p.get('model')) &&
      (!q || t.question.toLowerCase().includes(q) || t.answer.toLowerCase().includes(q)),
  );
}

const avg = (xs: number[]) => (xs.length ? Math.round(xs.reduce((a, b) => a + b, 0) / xs.length) : 0);
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

function summary(p: URLSearchParams) {
  const p2 = new URLSearchParams(p);
  p2.delete('q');
  const ts = filterTurns(p2);
  const lat = ts.map((t) => t.latency_total_ms).sort((a, b) => a - b);
  const hits = ts.filter((t) => t.cached);
  const misses = ts.filter((t) => !t.cached);
  const group = <K extends string>(key: (t: AdminTurnDetail) => K) => {
    const m = new Map<K, AdminTurnDetail[]>();
    ts.forEach((t) => m.set(key(t), [...(m.get(key(t)) ?? []), t]));
    return [...m.entries()];
  };
  return {
    conversations: new Set(ts.map((t) => t.conversation_id)).size,
    turns: ts.length,
    tokens_in_total: sum(ts.map((t) => t.tokens_in)),
    tokens_out_total: sum(ts.map((t) => t.tokens_out)),
    tokens_in_avg: avg(ts.map((t) => t.tokens_in)),
    tokens_out_avg: avg(ts.map((t) => t.tokens_out)),
    latency_avg_ms: avg(lat),
    latency_p95_ms: lat.length ? lat[Math.min(lat.length - 1, Math.floor(lat.length * 0.95))] : 0,
    stage_avg_ms: {
      retrieval: avg(misses.map((t) => t.latency_ms.retrieval)),
      rerank: avg(misses.map((t) => t.latency_ms.rerank)),
      generation: avg(misses.map((t) => t.latency_ms.generation)),
    },
    cache: {
      hit_rate: ts.length ? +(hits.length / ts.length).toFixed(3) : 0,
      latency_avg_hit_ms: avg(hits.map((t) => t.latency_total_ms)),
      latency_avg_miss_ms: avg(misses.map((t) => t.latency_total_ms)),
    },
    by_model: group((t) => t.model).map(([model, g]) => ({
      model,
      turns: g.length,
      tokens_in: sum(g.map((t) => t.tokens_in)),
      tokens_out: sum(g.map((t) => t.tokens_out)),
      latency_avg_ms: avg(g.map((t) => t.latency_total_ms)),
    })),
    by_day: group((t) => t.created_at.slice(0, 10))
      .map(([day, g]) => ({ day, turns: g.length, latency_avg_ms: avg(g.map((t) => t.latency_total_ms)) }))
      .sort((a, b) => a.day.localeCompare(b.day)),
    by_mode: group((t) => t.mode).map(([mode, g]) => ({ mode, turns: g.length })),
  };
}

const ADMIN_TOKEN = `Basic ${Buffer.from('admin:admin').toString('base64')}`;

export function mockApi(): Plugin {
  return {
    name: 'mock-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://mock');
        const path = url.pathname;
        if (!path.startsWith('/api/')) return next();

        if (path === '/api/health') {
          const up = 'ok';
          return json(res, 200, { status: up, services: { postgres: up, redis: up, opensearch: up, vllm_embed: up, vllm_rerank: up, ollama: up } });
        }
        if (path === '/api/ask/stream' && req.method === 'POST') return streamAnswer(req, res);
        if (path === '/api/ask' && req.method === 'POST') {
          const body = await readBody(req);
          return json(res, 200, answerFor(body.question, body.mode, body.conversation_id));
        }
        const conv = path.match(/^\/api\/conversations\/([^/]+)$/);
        if (conv) {
          const c = conversations.get(conv[1]);
          return c ? json(res, 200, c) : json(res, 404, { detail: 'Conversation not found' });
        }

        if (path.startsWith('/api/admin/')) {
          await sleep(250);
          if (req.headers.authorization !== ADMIN_TOKEN) return json(res, 401, { detail: 'Unauthorized' });
          if (path === '/api/admin/summary') return json(res, 200, summary(url.searchParams));
          if (path === '/api/admin/turns') {
            const items = filterTurns(url.searchParams);
            const limit = Number(url.searchParams.get('limit') ?? 20);
            const offset = Number(url.searchParams.get('offset') ?? 0);
            return json(res, 200, {
              total: items.length,
              items: items.slice(offset, offset + limit).map(({ latency_ms: _l, retrieved: _r, ...t }) => t),
            });
          }
          const one = path.match(/^\/api\/admin\/turns\/([^/]+)$/);
          if (one) {
            const t = ADMIN_TURNS.find((x) => x.turn_id === one[1]);
            return t ? json(res, 200, t) : json(res, 404, { detail: 'Turn not found' });
          }
        }
        json(res, 404, { detail: 'Not found in mock' });
      });
    },
  };
}
