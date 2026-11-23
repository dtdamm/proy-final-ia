// Shapes from the HTTP API contract in docs/build-brief.md.

export type Mode = 'chat' | 'single';

export interface Citation {
  chunk_id: string;
  section: string;
  page: number;
  text: string;
}

export interface StageLatency {
  retrieval: number;
  rerank: number;
  generation: number;
  total: number;
}

export interface TurnMetrics {
  model: string;
  tokens_in: number;
  tokens_out: number;
  latency_ms: StageLatency;
}

export interface AskResponse {
  conversation_id: string;
  turn_id: string;
  answer: string;
  unanswerable: boolean;
  cached: boolean;
  citations: Citation[];
  metrics: TurnMetrics;
}

export interface AskRequest {
  question: string;
  mode: Mode;
  conversation_id?: string;
}

export interface ConversationTurn {
  turn_id: string;
  question: string;
  answer: string;
  citations: Citation[];
  created_at: string;
}

export interface Conversation {
  id: string;
  mode: Mode;
  turns: ConversationTurn[];
}

export interface AdminSummary {
  conversations: number;
  turns: number;
  tokens_in_total: number;
  tokens_out_total: number;
  tokens_in_avg: number;
  tokens_out_avg: number;
  latency_avg_ms: number;
  latency_p95_ms: number;
  stage_avg_ms: { retrieval: number; rerank: number; generation: number };
  cache: { hit_rate: number; latency_avg_hit_ms: number; latency_avg_miss_ms: number };
  by_model: { model: string; turns: number; tokens_in: number; tokens_out: number; latency_avg_ms: number }[];
  by_day: { day: string; turns: number; latency_avg_ms: number }[];
  by_mode: { mode: Mode; turns: number }[];
}

export interface AdminTurn {
  turn_id: string;
  conversation_id: string;
  mode: Mode;
  question: string;
  answer: string;
  unanswerable: boolean;
  cached: boolean;
  model: string;
  tokens_in: number;
  tokens_out: number;
  latency_total_ms: number;
  created_at: string;
}

export interface AdminTurnPage {
  total: number;
  items: AdminTurn[];
}

export interface RetrievedChunk {
  chunk_id: string;
  section: string;
  page: number;
  rank: number;
  hybrid_score: number;
  /** null when the reranker is off (RERANK_ENABLED=false) or unreachable. */
  rerank_score: number | null;
}

export interface AdminTurnDetail extends AdminTurn {
  latency_ms: StageLatency;
  retrieved: RetrievedChunk[];
}
