import { useCallback, useEffect, useRef, useState } from 'react';
import { streamAsk } from '../api/sse';
import type { AskResponse, Citation, Conversation, Mode } from '../api/types';

export interface TurnState {
  key: string;
  question: string;
  answer: string;
  status: 'searching' | 'streaming' | 'done' | 'error';
  error?: string;
  citations: Citation[];
  response?: AskResponse;
}

const CONV_KEY = 'chat-conversation-id';
const storage = {
  get: () => {
    try {
      return localStorage.getItem(CONV_KEY);
    } catch {
      return null;
    }
  },
  set: (id: string | null) => {
    try {
      if (id) localStorage.setItem(CONV_KEY, id);
      else localStorage.removeItem(CONV_KEY);
    } catch {
      /* storage blocked: the Conversation still works for this tab */
    }
  },
};

let seq = 0;

/**
 * One asking session per mode. Chat mode appends Turns and sends the Conversation id;
 * Single-question mode keeps only the latest Turn and never sends an id.
 */
export function useAskSession(mode: Mode) {
  const [turns, setTurns] = useState<TurnState[]>([]);
  const [restoring, setRestoring] = useState(false);
  const conversationId = useRef<string | null>(mode === 'chat' ? storage.get() : null);
  const abort = useRef<AbortController | null>(null);

  // Chat mode: bring back the stored Conversation after a reload.
  useEffect(() => {
    const id = conversationId.current;
    if (mode !== 'chat' || !id) return;
    const ctrl = new AbortController();
    setRestoring(true);
    fetch(`/api/conversations/${encodeURIComponent(id)}`, { signal: ctrl.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        const conv: Conversation = await res.json();
        setTurns((now) =>
          now.length
            ? now
            : conv.turns.map((t) => ({ key: t.turn_id, question: t.question, answer: t.answer, citations: t.citations, status: 'done' })),
        );
      })
      .catch(() => {
        if (ctrl.signal.aborted) return;
        // Unknown or expired Conversation: start fresh rather than show a broken history.
        conversationId.current = null;
        storage.set(null);
      })
      .finally(() => !ctrl.signal.aborted && setRestoring(false));
    return () => ctrl.abort();
  }, [mode]);

  useEffect(() => () => abort.current?.abort(), []);

  const update = (key: string, patch: (t: TurnState) => Partial<TurnState>) =>
    setTurns((all) => all.map((t) => (t.key === key ? { ...t, ...patch(t) } : t)));

  const run = useCallback(
    (key: string, question: string) => {
      abort.current?.abort();
      const ctrl = new AbortController();
      abort.current = ctrl;
      const body = mode === 'chat' && conversationId.current ? { question, mode, conversation_id: conversationId.current } : { question, mode };
      return streamAsk(
        body,
        {
          onToken: (delta) => update(key, (t) => ({ status: 'streaming', answer: t.answer + delta })),
          onDone: (response) => {
            if (ctrl.signal.aborted) return; // reset() ran meanwhile: don't re-store the cleared conversation id
            if (mode === 'chat') {
              conversationId.current = response.conversation_id;
              storage.set(response.conversation_id);
            }
            update(key, () => ({ status: 'done', answer: response.answer, citations: response.citations, response }));
          },
          onError: (error) => update(key, () => ({ status: 'error', error })),
        },
        ctrl.signal,
      );
    },
    [mode],
  );

  const ask = useCallback(
    (question: string) => {
      const key = `turn-${++seq}`;
      const turn: TurnState = { key, question, answer: '', status: 'searching', citations: [] };
      setTurns((all) => (mode === 'chat' ? [...all, turn] : [turn]));
      return run(key, question);
    },
    [mode, run],
  );

  const retry = useCallback(
    (key: string) => {
      const turn = turns.find((t) => t.key === key);
      if (!turn) return;
      update(key, () => ({ status: 'searching', answer: '', error: undefined }));
      return run(key, turn.question);
    },
    [turns, run],
  );

  const reset = useCallback(() => {
    abort.current?.abort();
    conversationId.current = null;
    if (mode === 'chat') storage.set(null);
    setTurns([]);
  }, [mode]);

  const busy = turns.some((t) => t.status === 'searching' || t.status === 'streaming');
  return { turns, ask, retry, reset, busy, restoring };
}

export type AskSession = ReturnType<typeof useAskSession>;
