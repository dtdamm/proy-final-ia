import { AlertTriangle, BookX, Database, RotateCcw } from 'lucide-react';
import type { Citation } from '../api/types';
import { fmtInt, fmtMs } from '../format';
import type { TurnState } from './useAskSession';

/** The call number of a section: "4.2 Agent roles" gives "4.2"; an unnumbered section gives "§". */
function sectionNumber(section: string) {
  return section.match(/^\s*((?:\d+|[A-Z])(?:\.\d+)*)\.?\s/)?.[1] ?? '§';
}

export function Citations({ citations }: { citations: Citation[] }) {
  if (!citations.length) return null;
  return (
    <div className="citations">
      <h3 className="citations-heading">Fuentes en el artículo</h3>
      <ul aria-label="Fuentes en el artículo">
        {citations.map((c) => {
          return (
            <li key={c.chunk_id}>
              <details className="citation">
                <summary>
                  <span className="call-number" aria-hidden="true">
                    <span className="call-section">{sectionNumber(c.section)}</span>
                    <span className="call-page" data-page={`p. ${c.page}`} />
                  </span>
                  <span className="citation-title">
                    <span>{c.section}</span>
                    <span className="sr-only">, </span>
                    <span className="sr-only">p. {c.page}</span>
                  </span>
                </summary>
                <blockquote className="chunk-text">{c.text}</blockquote>
              </details>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function MetricsLine({ turn }: { turn: TurnState }) {
  const r = turn.response;
  if (!r) return null;
  const m = r.metrics;
  return (
    <p className="metrics-line">
      <span>{fmtInt(m.tokens_in)} tokens de entrada</span>
      <span>{fmtInt(m.tokens_out)} de salida</span>
      <span title={`Recuperación ${fmtMs(m.latency_ms.retrieval)} · rerank ${fmtMs(m.latency_ms.rerank)} · generación ${fmtMs(m.latency_ms.generation)}`}>
        {fmtMs(m.latency_ms.total)}
      </span>
      {r.cached ? (
        <span className="cached-tag">
          <Database size={13} aria-hidden="true" /> desde caché
        </span>
      ) : (
        <span>sin caché</span>
      )}
      <span className="metrics-model">{m.model}</span>
    </p>
  );
}

export function TurnView({ turn, onRetry, showQuestion = true }: { turn: TurnState; onRetry: () => void; showQuestion?: boolean }) {
  const unanswerable = turn.response?.unanswerable;
  return (
    <article className="turn" aria-busy={turn.status === 'searching' || turn.status === 'streaming'}>
      {showQuestion && <p className="turn-question">{turn.question}</p>}

      {turn.status === 'searching' && (
        <div className="answer-pending" role="status">
          <span className="pending-label">Buscando en el artículo…</span>
          <span className="skeleton-line" />
          <span className="skeleton-line short" />
        </div>
      )}

      {turn.status === 'error' && (
        <div className="notice notice-error" role="alert">
          <AlertTriangle size={18} aria-hidden="true" />
          <div>
            <p className="notice-title">No se pudo obtener la respuesta</p>
            <p>{turn.error}</p>
            <button type="button" className="btn btn-quiet" onClick={onRetry}>
              <RotateCcw size={15} aria-hidden="true" /> Reintentar
            </button>
          </div>
        </div>
      )}

      {unanswerable && (
        <p className="notice notice-unanswerable">
          <BookX size={18} aria-hidden="true" />
          <span>
            <span className="notice-title">Sin respaldo en el artículo.</span> El agente no encontró pasajes que respondan esta pregunta, así que no
            inventa una respuesta.
          </span>
        </p>
      )}

      {(turn.status === 'streaming' || turn.status === 'done') && (
        <div className={`answer${turn.status === 'streaming' ? ' is-streaming' : ''}`} aria-live={turn.status === 'streaming' ? 'off' : undefined}>
          {turn.answer}
        </div>
      )}

      {turn.status === 'done' && (
        <>
          <Citations citations={turn.citations} />
          <MetricsLine turn={turn} />
        </>
      )}
    </article>
  );
}
