import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AskPage } from './AskPage';

let turn = 0;
const bodies: any[] = [];

function sse(question: string, conversationId: string) {
  turn++;
  const done = {
    conversation_id: conversationId,
    turn_id: `t${turn}`,
    answer: `Respuesta ${turn}`,
    unanswerable: false,
    cached: false,
    citations: [{ chunk_id: 'c', section: '4.2 Agent roles', page: 9, text: 'chunk text' }],
    metrics: { model: 'm', tokens_in: 10, tokens_out: 5, latency_ms: { retrieval: 1, rerank: 1, generation: 1, total: 3 } },
  };
  const text = `event: token\ndata: {"delta":"Respuesta ${turn}"}\n\nevent: done\ndata: ${JSON.stringify(done)}\n\n`;
  void question;
  return new Response(text, { status: 200 });
}

beforeEach(() => {
  turn = 0;
  bodies.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/ask/stream') {
        const body = JSON.parse(String(init!.body));
        bodies.push(body);
        return sse(body.question, body.mode === 'chat' ? body.conversation_id ?? `conv-${turn + 1}` : `single-${turn + 1}`);
      }
      return new Response('{}', { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

async function ask(user: ReturnType<typeof userEvent.setup>, question: string, answer: string) {
  await user.type(screen.getByRole('textbox', { name: 'Tu pregunta' }), question);
  await user.click(screen.getByRole('button', { name: 'Preguntar' }));
  await screen.findByText(answer);
}

describe('mode switching', () => {
  it('keeps Chat-mode history and context across Turns, and Single-question mode keeps none', async () => {
    const user = userEvent.setup();
    render(<AskPage />);

    await ask(user, 'Primera pregunta', 'Respuesta 1');
    await ask(user, 'Segunda pregunta', 'Respuesta 2');
    expect(screen.getByText('Primera pregunta')).toBeInTheDocument();
    expect(bodies[0]).toEqual({ question: 'Primera pregunta', mode: 'chat' });
    expect(bodies[1]).toEqual({ question: 'Segunda pregunta', mode: 'chat', conversation_id: 'conv-1' });
    expect(localStorage.getItem('chat-conversation-id')).toBe('conv-1');

    await user.click(screen.getByRole('tab', { name: /Pregunta única/ }));
    expect(screen.queryByText('Primera pregunta')).not.toBeInTheDocument();
    await ask(user, 'Pregunta suelta A', 'Respuesta 3');
    await ask(user, 'Pregunta suelta B', 'Respuesta 4');
    expect(screen.queryByText('Pregunta suelta A')).not.toBeInTheDocument();
    expect(screen.queryByText('Respuesta 3')).not.toBeInTheDocument();
    expect(bodies[2]).toEqual({ question: 'Pregunta suelta A', mode: 'single' });
    expect(bodies[3]).toEqual({ question: 'Pregunta suelta B', mode: 'single' });

    await user.click(screen.getByRole('tab', { name: /Conversación/ }));
    expect(screen.getByText('Primera pregunta')).toBeInTheDocument();
    expect(screen.getByText('Respuesta 2')).toBeInTheDocument();
  });

  it('starts a new Conversation without the old id', async () => {
    const user = userEvent.setup();
    render(<AskPage />);
    await ask(user, 'Primera pregunta', 'Respuesta 1');
    await user.click(screen.getByRole('button', { name: /Nueva conversación/ }));
    expect(screen.queryByText('Primera pregunta')).not.toBeInTheDocument();
    expect(localStorage.getItem('chat-conversation-id')).toBeNull();
    await ask(user, 'Otra', 'Respuesta 2');
    expect(bodies[1]).toEqual({ question: 'Otra', mode: 'chat' });
  });

  it('shows Citations with section and page, and the Chunk text on expand', async () => {
    const user = userEvent.setup();
    render(<AskPage />);
    await ask(user, 'Primera pregunta', 'Respuesta 1');
    const sources = screen.getByRole('list', { name: 'Fuentes en el artículo' });
    expect(within(sources).getByText('4.2 Agent roles')).toBeInTheDocument();
    expect(within(sources).getByText('p. 9')).toBeInTheDocument();
    await user.click(within(sources).getByText('4.2 Agent roles'));
    await waitFor(() => expect(within(sources).getByText('chunk text')).toBeVisible());
  });
});
