import type { AskRequest, AskResponse } from './types';

export interface SSEEvent {
  event: string;
  data: string;
}

/** Incremental Server-Sent Events parser: feed it decoded text chunks in arrival order. */
export function createSSEParser(onEvent: (e: SSEEvent) => void): (chunk: string) => void {
  let buffer = '';
  return (chunk) => {
    buffer += chunk.replace(/\r\n?/g, '\n');
    let end: number;
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      let event = 'message';
      const data: string[] = [];
      for (const line of block.split('\n')) {
        if (!line || line.startsWith(':')) continue;
        const colon = line.indexOf(':');
        const field = colon === -1 ? line : line.slice(0, colon);
        const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '');
        if (field === 'event') event = value;
        else if (field === 'data') data.push(value);
      }
      if (data.length) onEvent({ event, data: data.join('\n') });
    }
  };
}

export interface AskHandlers {
  onToken: (delta: string) => void;
  onDone: (response: AskResponse) => void;
  onError: (message: string) => void;
}

/** POST /api/ask/stream and dispatch its events. EventSource cannot POST, so this reads the fetch body. */
export async function streamAsk(req: AskRequest, handlers: AskHandlers, signal?: AbortSignal): Promise<void> {
  let finished = false;
  try {
    const res = await fetch('/api/ask/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(req),
      signal,
    });
    if (!res.ok || !res.body) {
      handlers.onError(`El servidor respondió con un error (HTTP ${res.status}).`);
      return;
    }
    const push = createSSEParser(({ event, data }) => {
      if (finished) return;
      const payload = JSON.parse(data);
      if (event === 'token') handlers.onToken(payload.delta);
      else if (event === 'done') {
        finished = true;
        handlers.onDone(payload);
      } else if (event === 'error') {
        finished = true;
        handlers.onError(payload.message || 'Error desconocido del servidor.');
      }
    });
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      push(value);
    }
    if (!finished) handlers.onError('La respuesta se interrumpió antes de terminar.');
  } catch (err) {
    if (signal?.aborted) return;
    if (!finished) handlers.onError(err instanceof SyntaxError ? 'El servidor envió datos ilegibles.' : 'No se pudo conectar con el servidor.');
  }
}
