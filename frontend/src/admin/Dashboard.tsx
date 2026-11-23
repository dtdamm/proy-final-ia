import { Fragment, useEffect, useState } from 'react';
import { AlertTriangle, ChevronLeft, ChevronRight, ChevronDown, Database, RotateCcw, Search, X } from 'lucide-react';
import { AuthError, adminGet, emptyFilters, summaryQuery, turnsQuery, type AdminFilters } from '../api/admin';
import type { AdminSummary, AdminTurnDetail, AdminTurnPage, Mode } from '../api/types';
import { MODE_LABEL, fmtDateTime, fmtDay, fmtInt, fmtMs, fmtPct } from '../format';
import { BarList, DayChart } from './charts';

const PAGE_SIZE = 20;
const STAGE_LABEL = { retrieval: 'Recuperación', rerank: 'Rerank', generation: 'Generación' } as const;

type Load<T> = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ok'; data: T };

/** Fetch an admin endpoint whenever `path` changes; a 401 hands control back to the login form. */
function useAdmin<T>(path: string | null, token: string, onAuthLost: () => void, reloadKey = 0): Load<T> {
  const [state, setState] = useState<Load<T>>({ status: 'loading' });
  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    setState((s) => (s.status === 'ok' ? s : { status: 'loading' }));
    adminGet<T>(path, token, ctrl.signal)
      .then((data) => setState({ status: 'ok', data }))
      .catch((err) => {
        if (ctrl.signal.aborted) return;
        if (err instanceof AuthError) onAuthLost();
        else setState({ status: 'error', message: err instanceof Error ? err.message : 'Error desconocido.' });
      });
    return () => ctrl.abort();
    // onAuthLost is a fresh closure each render; the request only depends on path and token.
  }, [path, token, reloadKey]);
  return state;
}

function ErrorNotice({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="notice notice-error" role="alert">
      <AlertTriangle size={18} aria-hidden="true" />
      <div>
        <p className="notice-title">No se pudieron cargar los datos</p>
        <p>{message}</p>
        <button type="button" className="btn btn-quiet" onClick={onRetry}>
          <RotateCcw size={15} aria-hidden="true" /> Reintentar
        </button>
      </div>
    </div>
  );
}

function Filters({ value, onChange, models }: { value: AdminFilters; onChange: (f: AdminFilters) => void; models: string[] }) {
  const [q, setQ] = useState(value.q);
  // Search hits the turns endpoint, so wait for a pause in typing.
  useEffect(() => {
    if (q === value.q) return;
    const t = setTimeout(() => onChange({ ...value, q }), 300);
    return () => clearTimeout(t);
  }, [q, value, onChange]);
  useEffect(() => setQ(value.q), [value.q]);

  const set = (patch: Partial<AdminFilters>) => onChange({ ...value, ...patch });
  const active = Object.values(value).some(Boolean);
  return (
    <form className="filters" role="search" aria-label="Filtros" onSubmit={(e) => e.preventDefault()}>
      <label className="field">
        <span>Desde</span>
        <input type="date" value={value.from} max={value.to || undefined} onChange={(e) => set({ from: e.target.value })} />
      </label>
      <label className="field">
        <span>Hasta</span>
        <input type="date" value={value.to} min={value.from || undefined} onChange={(e) => set({ to: e.target.value })} />
      </label>
      <label className="field">
        <span>Modo</span>
        <select value={value.mode} onChange={(e) => set({ mode: e.target.value as AdminFilters['mode'] })}>
          <option value="">Todos</option>
          <option value="chat">{MODE_LABEL.chat}</option>
          <option value="single">{MODE_LABEL.single}</option>
        </select>
      </label>
      <label className="field">
        <span>Modelo</span>
        <select value={value.model} onChange={(e) => set({ model: e.target.value })}>
          <option value="">Todos</option>
          {models.map((m) => (
            <option key={m} value={m}>
              {m}
            </option>
          ))}
        </select>
      </label>
      <label className="field field-search">
        <span>Buscar en preguntas</span>
        <span className="search-box">
          <Search size={16} aria-hidden="true" />
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Texto de la pregunta" />
        </span>
      </label>
      {active && (
        <button type="button" className="btn btn-quiet filters-clear" onClick={() => onChange(emptyFilters)}>
          <X size={15} aria-hidden="true" /> Limpiar filtros
        </button>
      )}
    </form>
  );
}

function Kpis({ s }: { s: AdminSummary }) {
  const items: { label: string; value: string; note?: string }[] = [
    { label: 'Conversaciones', value: fmtInt(s.conversations) },
    { label: 'Turnos', value: fmtInt(s.turns) },
    { label: 'Latencia promedio', value: fmtMs(s.latency_avg_ms) },
    { label: 'Latencia p95', value: fmtMs(s.latency_p95_ms) },
    { label: 'Tokens de entrada', value: fmtInt(s.tokens_in_total), note: `${fmtInt(s.tokens_in_avg)} por turno` },
    { label: 'Tokens de salida', value: fmtInt(s.tokens_out_total), note: `${fmtInt(s.tokens_out_avg)} por turno` },
    {
      label: 'Aciertos de caché',
      value: fmtPct(s.cache.hit_rate),
      note: `${fmtMs(s.cache.latency_avg_hit_ms)} con caché\n${fmtMs(s.cache.latency_avg_miss_ms)} sin caché`,
    },
  ];
  return (
    <dl className="kpis">
      {items.map((k) => (
        <div key={k.label} className="kpi">
          <dt>{k.label}</dt>
          <dd>
            <span className="kpi-value">{k.value}</span>
            {k.note && <span className="kpi-note">{k.note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function KpiSkeleton() {
  return (
    <div className="kpis" aria-hidden="true">
      {Array.from({ length: 7 }, (_, i) => (
        <div key={i} className="kpi">
          <span className="skeleton-line short" />
          <span className="skeleton-line" style={{ height: 24 }} />
        </div>
      ))}
    </div>
  );
}

function Charts({ s }: { s: AdminSummary }) {
  if (!s.turns) return <p className="empty-note">Sin turnos para estos filtros. Ajusta las fechas o quita filtros.</p>;
  const stages = (Object.keys(STAGE_LABEL) as (keyof typeof STAGE_LABEL)[]).map((k) => ({
    label: STAGE_LABEL[k],
    value: s.stage_avg_ms[k],
    display: fmtMs(s.stage_avg_ms[k]),
  }));
  const days = s.by_day.map((d) => ({ day: d.day, label: fmtDay(d.day), turns: d.turns, latency: d.latency_avg_ms }));
  return (
    <div className="charts">
      <BarList title="Latencia promedio por etapa" rows={stages} columns={['Etapa', 'Promedio']} />
      <DayChart
        title="Turnos por día"
        kind="columns"
        unit="turnos"
        points={days.map((d) => ({ day: d.day, label: d.label, value: d.turns, display: `${fmtInt(d.turns)} turnos` }))}
      />
      <DayChart
        title="Latencia promedio por día"
        kind="line"
        unit="ms"
        points={days.map((d) => ({ day: d.day, label: d.label, value: d.latency, display: fmtMs(d.latency) }))}
      />
      <BarList
        title="Turnos por modelo"
        columns={['Modelo', 'Turnos']}
        rows={s.by_model.map((m) => ({
          label: m.model,
          value: m.turns,
          display: fmtInt(m.turns),
          note: `${fmtInt(m.tokens_in + m.tokens_out)} tokens · ${fmtMs(m.latency_avg_ms)} promedio`,
        }))}
      />
      <BarList
        title="Turnos por modo"
        columns={['Modo', 'Turnos']}
        rows={s.by_mode.map((m) => ({ label: MODE_LABEL[m.mode], value: m.turns, display: fmtInt(m.turns) }))}
      />
    </div>
  );
}

function TurnDetail({ id, token, onAuthLost }: { id: string; token: string; onAuthLost: () => void }) {
  const [reload, setReload] = useState(0);
  const state = useAdmin<AdminTurnDetail>(`/api/admin/turns/${encodeURIComponent(id)}`, token, onAuthLost, reload);
  if (state.status === 'loading')
    return (
      <div className="answer-pending" role="status">
        <span className="pending-label">Cargando el turno…</span>
        <span className="skeleton-line" />
      </div>
    );
  if (state.status === 'error') return <ErrorNotice message={state.message} onRetry={() => setReload((n) => n + 1)} />;
  const t = state.data;
  return (
    <div className="turn-detail">
      <section>
        <h3>Pregunta</h3>
        <p className="detail-question">{t.question}</p>
        <h3>Respuesta</h3>
        {t.unanswerable && <p className="tag tag-warn">Sin respaldo en el artículo</p>}
        <p className="detail-answer">{t.answer}</p>
      </section>
      <section>
        <h3>Latencia por etapa</h3>
        <dl className="stage-list">
          {(Object.keys(STAGE_LABEL) as (keyof typeof STAGE_LABEL)[]).map((k) => (
            <div key={k}>
              <dt>{STAGE_LABEL[k]}</dt>
              <dd>{fmtMs(t.latency_ms[k])}</dd>
            </div>
          ))}
          <div className="stage-total">
            <dt>Total</dt>
            <dd>{fmtMs(t.latency_ms.total)}</dd>
          </div>
        </dl>
        <h3>Fragmentos recuperados</h3>
        {t.retrieved.length ? (
          <div className="table-scroll">
            <table className="chunks">
              <thead>
                <tr>
                  <th scope="col">#</th>
                  <th scope="col">Sección</th>
                  <th scope="col" className="num">
                    Pág.
                  </th>
                  <th scope="col" className="num">
                    Híbrido
                  </th>
                  <th scope="col" className="num">
                    Rerank
                  </th>
                </tr>
              </thead>
              <tbody>
                {t.retrieved.map((c) => (
                  <tr key={c.chunk_id}>
                    <td className="num">{c.rank}</td>
                    <td>{c.section}</td>
                    <td className="num">{c.page}</td>
                    <td className="num">{c.hybrid_score.toFixed(3)}</td>
                    <td className="num">{c.rerank_score?.toFixed(3) ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty-note">Este turno salió de la caché: no hubo recuperación.</p>
        )}
      </section>
    </div>
  );
}

function TurnsTable({ filters, token, onAuthLost }: { filters: AdminFilters; token: string; onAuthLost: () => void }) {
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const key = JSON.stringify(filters);
  const [lastKey, setLastKey] = useState(key);
  if (key !== lastKey) {
    // New filters start from the first page.
    setLastKey(key);
    setPage(0);
    setOpen(null);
  }
  const state = useAdmin<AdminTurnPage>(`/api/admin/turns?${turnsQuery(filters, page, PAGE_SIZE)}`, token, onAuthLost, reload);

  let body;
  if (state.status === 'error') body = <ErrorNotice message={state.message} onRetry={() => setReload((n) => n + 1)} />;
  else if (state.status === 'loading')
    body = (
      <div className="answer-pending" role="status">
        <span className="pending-label">Cargando turnos…</span>
        <span className="skeleton-line" />
        <span className="skeleton-line" />
        <span className="skeleton-line short" />
      </div>
    );
  else if (!state.data.items.length) body = <p className="empty-note">Ningún turno coincide con estos filtros.</p>;
  else {
    const { items, total } = state.data;
    const first = page * PAGE_SIZE + 1;
    const last = Math.min(total, first + items.length - 1);
    body = (
      <>
        <div className="table-scroll">
          <table className="turns">
            <thead>
              <tr>
                <th scope="col">Fecha</th>
                <th scope="col">Pregunta</th>
                <th scope="col">Modo</th>
                <th scope="col">Modelo</th>
                <th scope="col" className="num">
                  Tokens
                </th>
                <th scope="col" className="num">
                  Latencia
                </th>
                <th scope="col">Caché</th>
              </tr>
            </thead>
            <tbody>
              {items.map((t) => {
                const isOpen = open === t.turn_id;
                return (
                  <Fragment key={t.turn_id}>
                    <tr className={`turn-row${isOpen ? ' is-open' : ''}`} onClick={() => setOpen(isOpen ? null : t.turn_id)}>
                      <td className="nowrap num">{fmtDateTime(t.created_at)}</td>
                      <td className="question-cell">
                        <button
                          type="button"
                          className="row-toggle"
                          aria-expanded={isOpen}
                          aria-controls={`detail-${t.turn_id}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setOpen(isOpen ? null : t.turn_id);
                          }}
                        >
                          <ChevronDown size={16} aria-hidden="true" className="row-chevron" />
                          <span>{t.question}</span>
                        </button>
                        {t.unanswerable && <span className="tag tag-warn">Sin respaldo</span>}
                      </td>
                      <td className="nowrap">{MODE_LABEL[t.mode as Mode]}</td>
                      <td className="nowrap mono">{t.model}</td>
                      <td className="num nowrap">
                        {fmtInt(t.tokens_in)} / {fmtInt(t.tokens_out)}
                      </td>
                      <td className="num nowrap">{fmtMs(t.latency_total_ms)}</td>
                      <td className="nowrap">
                        {t.cached ? (
                          <span className="cached-tag">
                            <Database size={13} aria-hidden="true" /> Sí
                          </span>
                        ) : (
                          'No'
                        )}
                      </td>
                    </tr>
                    {isOpen && (
                      <tr className="detail-row" id={`detail-${t.turn_id}`}>
                        <td colSpan={7}>
                          <TurnDetail id={t.turn_id} token={token} onAuthLost={onAuthLost} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <nav className="pager" aria-label="Páginas de turnos">
          <span className="pager-count">
            {fmtInt(first)}–{fmtInt(last)} de {fmtInt(total)}
          </span>
          <button type="button" className="btn btn-quiet" disabled={page === 0} onClick={() => setPage(page - 1)}>
            <ChevronLeft size={16} aria-hidden="true" /> Anterior
          </button>
          <button type="button" className="btn btn-quiet" disabled={last >= total} onClick={() => setPage(page + 1)}>
            Siguiente <ChevronRight size={16} aria-hidden="true" />
          </button>
        </nav>
      </>
    );
  }

  return (
    <section className="panel" aria-labelledby="turns-heading">
      <h2 id="turns-heading">Turnos</h2>
      {body}
    </section>
  );
}

export function Dashboard({ token, onAuthLost }: { token: string; onAuthLost: () => void }) {
  const [filters, setFilters] = useState<AdminFilters>(emptyFilters);
  const [models, setModels] = useState<string[]>([]);
  const [reload, setReload] = useState(0);
  const summary = useAdmin<AdminSummary>(`/api/admin/summary?${summaryQuery(filters)}`, token, onAuthLost, reload);

  // Keep every model seen so far in the dropdown, so filtering by one does not hide the others.
  const seen = summary.status === 'ok' ? summary.data.by_model.map((m) => m.model) : [];
  if (seen.some((m) => !models.includes(m))) setModels([...new Set([...models, ...seen])].sort());

  return (
    <main className="admin-main">
      <h1>Panel de administración</h1>
      <Filters value={filters} onChange={setFilters} models={models} />
      <section className="panel" aria-labelledby="summary-heading" aria-busy={summary.status === 'loading'}>
        <h2 id="summary-heading" className="sr-only">
          Resumen
        </h2>
        {summary.status === 'error' ? (
          <ErrorNotice message={summary.message} onRetry={() => setReload((n) => n + 1)} />
        ) : summary.status === 'loading' ? (
          <KpiSkeleton />
        ) : (
          <>
            <Kpis s={summary.data} />
            <Charts s={summary.data} />
          </>
        )}
      </section>
      <TurnsTable filters={filters} token={token} onAuthLost={onAuthLost} />
    </main>
  );
}
