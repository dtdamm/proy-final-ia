import { describe, expect, it, vi } from 'vitest';
import { createSSEParser, streamAsk } from './sse';

function collect(chunks: string[]) {
  const events: { event: string; data: string }[] = [];
  const push = createSSEParser((e) => events.push(e));
  chunks.forEach(push);
  return events;
}

function streamResponse(chunks: string[], status = 200) {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      const enc = new TextEncoder();
      chunks.forEach((c) => controller.enqueue(enc.encode(c)));
      controller.close();
    },
  });
  return new Response(body, { status, headers: { 'Content-Type': 'text/event-stream' } });
}

describe('createSSEParser', () => {
  it('emits one event per blank-line-terminated block', () => {
    expect(collect(['event: token\ndata: {"delta":"Hola"}\n\nevent: token\ndata: {"delta":" mundo"}\n\n'])).toEqual([
      { event: 'token', data: '{"delta":"Hola"}' },
      { event: 'token', data: '{"delta":" mundo"}' },
    ]);
  });

  it('reassembles an event split across network chunks, even mid-line', () => {
    expect(collect(['event: tok', 'en\ndata: {"del', 'ta":"x"}\n', '\n'])).toEqual([{ event: 'token', data: '{"delta":"x"}' }]);
  });

  it('accepts CRLF line endings, joins multi-line data and ignores comments', () => {
    expect(collect([': keep-alive\r\n\r\nevent: done\r\ndata: a\r\ndata: b\r\n\r\n'])).toEqual([{ event: 'done', data: 'a\nb' }]);
  });

  it('defaults the event name to "message" and holds an unterminated block', () => {
    expect(collect(['data: x\n\ndata: pending'])).toEqual([{ event: 'message', data: 'x' }]);
  });
});

describe('streamAsk', () => {
  it('posts the body and routes token, done and error events to handlers', async () => {
    const done = { conversation_id: 'c1', turn_id: 't1', answer: 'Hola mundo' };
    const fetchMock = vi.fn().mockResolvedValue(
      streamResponse([
        'event: token\ndata: {"delta":"Hola"}\n\n',
        'event: token\ndata: {"delta":" mundo"}\n\n',
        `event: done\ndata: ${JSON.stringify(done)}\n\n`,
      ]),
    );
    vi.stubGlobal('fetch', fetchMock);
    const onToken = vi.fn();
    const onDone = vi.fn();
    const onError = vi.fn();

    await streamAsk({ question: '¿Qué?', mode: 'chat', conversation_id: 'c1' }, { onToken, onDone, onError });

    expect(fetchMock).toHaveBeenCalledWith('/api/ask/stream', expect.objectContaining({ method: 'POST' }));
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ question: '¿Qué?', mode: 'chat', conversation_id: 'c1' });
    expect(onToken.mock.calls.map((c) => c[0])).toEqual(['Hola', ' mundo']);
    expect(onDone).toHaveBeenCalledWith(done);
    expect(onError).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it('reports a server error event as an error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse(['event: error\ndata: {"message":"Ollama no responde"}\n\n'])));
    const onError = vi.fn();
    await streamAsk({ question: 'x', mode: 'single' }, { onToken: vi.fn(), onDone: vi.fn(), onError });
    expect(onError).toHaveBeenCalledWith('Ollama no responde');
    vi.unstubAllGlobals();
  });

  it('reports an HTTP failure and a stream that ends without done', async () => {
    const onError = vi.fn();
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('boom', { status: 502 })));
    await streamAsk({ question: 'x', mode: 'single' }, { onToken: vi.fn(), onDone: vi.fn(), onError });
    expect(onError).toHaveBeenLastCalledWith(expect.stringContaining('502'));

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(streamResponse(['event: token\ndata: {"delta":"a"}\n\n'])));
    await streamAsk({ question: 'x', mode: 'single' }, { onToken: vi.fn(), onDone: vi.fn(), onError });
    expect(onError).toHaveBeenLastCalledWith(expect.stringContaining('interrump'));
    vi.unstubAllGlobals();
  });
});
