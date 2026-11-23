import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { ArrowUp, BarChart3, MessagesSquare, Plus, SquareStack } from 'lucide-react';
import type { Mode } from '../api/types';
import { ARTICLE_TITLE } from '../format';
import { TurnView } from './TurnView';
import { useAskSession, type AskSession } from './useAskSession';

const EXAMPLES = [
  '¿Qué roles suelen tener los agentes en estos sistemas?',
  '¿Con qué benchmarks se evalúa la generación de código?',
  '¿Qué limitaciones reconocen los autores de la revisión?',
];

export function AppHeader({ children }: { children?: React.ReactNode }) {
  return (
    <header className="app-header">
      <div className="app-header-inner">
        <a className="brand" href="/">
          <span className="brand-name">Consulta al artículo</span>
          <span className="brand-article">{ARTICLE_TITLE}</span>
        </a>
        <nav className="header-actions" aria-label="Principal">
          {children}
        </nav>
      </div>
    </header>
  );
}

function Composer({ onAsk, busy, autoFocus }: { onAsk: (q: string) => void; busy: boolean; autoFocus?: boolean }) {
  const [text, setText] = useState('');
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const q = text.trim();
    if (!q || busy) return;
    onAsk(q);
    setText('');
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e);
  };
  return (
    <form className="composer" onSubmit={submit}>
      <label htmlFor="question" className="sr-only">
        Tu pregunta
      </label>
      <textarea
        id="question"
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Escribe tu pregunta sobre el artículo"
        autoFocus={autoFocus}
        maxLength={2000}
      />
      <button type="submit" className="btn btn-primary composer-send" aria-label="Preguntar" disabled={busy || !text.trim()}>
        <ArrowUp size={18} aria-hidden="true" />
        <span>Preguntar</span>
      </button>
    </form>
  );
}

function EmptyState({ mode, onAsk }: { mode: Mode; onAsk: (q: string) => void }) {
  return (
    <section className="empty">
      <h2>{mode === 'chat' ? 'Conversa con el artículo' : 'Haz una pregunta suelta'}</h2>
      <p>
        {mode === 'chat'
          ? 'Cada respuesta se basa solo en el artículo y cita la sección y la página. Puedes hacer preguntas de seguimiento: el agente recuerda los turnos anteriores.'
          : 'Cada pregunta se responde por separado, sin memoria de las anteriores. Las preguntas repetidas pueden salir de la caché.'}
      </p>
      <ul className="examples" aria-label="Preguntas de ejemplo">
        {EXAMPLES.map((q) => (
          <li key={q}>
            <button type="button" className="example" onClick={() => onAsk(q)}>
              {q}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function ChatPanel({ session }: { session: AskSession }) {
  const end = useRef<HTMLDivElement>(null);
  const last = session.turns[session.turns.length - 1];
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' });
  }, [session.turns.length, last?.status]);

  return (
    <>
      <div className="transcript">
        {session.restoring && !session.turns.length ? (
          <div className="answer-pending" role="status">
            <span className="pending-label">Recuperando la conversación…</span>
            <span className="skeleton-line" />
          </div>
        ) : session.turns.length ? (
          session.turns.map((t) => <TurnView key={t.key} turn={t} onRetry={() => session.retry(t.key)} />)
        ) : (
          <EmptyState mode="chat" onAsk={session.ask} />
        )}
        <div ref={end} />
      </div>
      <div className="composer-dock">
        <Composer onAsk={session.ask} busy={session.busy} autoFocus />
      </div>
    </>
  );
}

function SinglePanel({ session }: { session: AskSession }) {
  const turn = session.turns[0];
  return (
    <div className="single">
      <Composer onAsk={session.ask} busy={session.busy} autoFocus />
      {turn ? (
        <>
          <h2 className="single-question">{turn.question}</h2>
          <TurnView turn={turn} onRetry={() => session.retry(turn.key)} showQuestion={false} />
        </>
      ) : (
        <EmptyState mode="single" onAsk={session.ask} />
      )}
    </div>
  );
}

export function AskPage() {
  const [mode, setMode] = useState<Mode>('chat');
  const chat = useAskSession('chat');
  const single = useAskSession('single');
  const tabs: { id: Mode; label: string; Icon: typeof MessagesSquare }[] = [
    { id: 'chat', label: 'Conversación', Icon: MessagesSquare },
    { id: 'single', label: 'Pregunta única', Icon: SquareStack },
  ];

  return (
    <div className="page page-ask">
      <AppHeader>
        <a className="header-link" href="/admin">
          <BarChart3 size={16} aria-hidden="true" /> Panel admin
        </a>
      </AppHeader>
      <main className="ask-main">
        <div className="mode-bar">
          <div className="tabs" role="tablist" aria-label="Modo">
            {tabs.map(({ id, label, Icon }) => (
              <button
                key={id}
                type="button"
                role="tab"
                id={`tab-${id}`}
                aria-selected={mode === id}
                aria-controls="mode-panel"
                className="tab"
                onClick={() => setMode(id)}
              >
                <Icon size={16} aria-hidden="true" /> {label}
              </button>
            ))}
          </div>
          {mode === 'chat' && chat.turns.length > 0 && (
            <button type="button" className="btn btn-quiet" onClick={chat.reset}>
              <Plus size={16} aria-hidden="true" /> Nueva conversación
            </button>
          )}
        </div>
        <div id="mode-panel" role="tabpanel" aria-labelledby={`tab-${mode}`} className="mode-panel">
          {mode === 'chat' ? <ChatPanel session={chat} /> : <SinglePanel session={single} />}
        </div>
      </main>
    </div>
  );
}
