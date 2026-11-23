import { describe, expect, it, vi, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AdminPage } from './AdminPage';
import { basicToken } from '../api/admin';

const GOOD = `Basic ${basicToken('admin', 'secreto')}`;

const summary = {
  conversations: 3,
  turns: 7,
  tokens_in_total: 700,
  tokens_out_total: 140,
  tokens_in_avg: 100,
  tokens_out_avg: 20,
  latency_avg_ms: 2000,
  latency_p95_ms: 4000,
  stage_avg_ms: { retrieval: 100, rerank: 300, generation: 1600 },
  cache: { hit_rate: 0.25, latency_avg_hit_ms: 20, latency_avg_miss_ms: 2600 },
  by_model: [{ model: 'm', turns: 7, tokens_in: 700, tokens_out: 140, latency_avg_ms: 2000 }],
  by_day: [{ day: '2026-11-20', turns: 7, latency_avg_ms: 2000 }],
  by_mode: [{ mode: 'chat', turns: 7 }],
};

/** A backend that accepts admin:secreto until `expire()` is called, then answers 401 to everything. */
function backend() {
  let expired = false;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const auth = new Headers(init?.headers).get('Authorization');
    if (expired || auth !== GOOD) return new Response('{"detail":"Unauthorized"}', { status: 401 });
    if (url.startsWith('/api/admin/summary')) return Response.json(summary);
    if (url.startsWith('/api/admin/turns')) return Response.json({ total: 0, items: [] });
    return new Response('{}', { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return { expire: () => (expired = true) };
}

afterEach(() => vi.unstubAllGlobals());

async function logIn(user: ReturnType<typeof userEvent.setup>, password: string) {
  await user.type(screen.getByLabelText('Usuario'), 'admin');
  await user.type(screen.getByLabelText('Contraseña'), password);
  await user.click(screen.getByRole('button', { name: 'Entrar' }));
}

describe('admin auth', () => {
  it('rejects wrong credentials, shows why, and stores nothing', async () => {
    backend();
    const user = userEvent.setup();
    render(<AdminPage />);
    await logIn(user, 'mala');
    expect(await screen.findByRole('alert')).toHaveTextContent('Usuario o contraseña incorrectos.');
    expect(sessionStorage.length).toBe(0);
    expect(screen.getByLabelText('Contraseña')).toBeInTheDocument();
  });

  it('keeps the credentials in sessionStorage only, and drops them when the server later answers 401', async () => {
    const api = backend();
    const user = userEvent.setup();
    const { unmount } = render(<AdminPage />);
    await logIn(user, 'secreto');
    expect(await screen.findByRole('heading', { name: 'Panel de administración' })).toBeInTheDocument();
    expect(sessionStorage.getItem('admin-basic-auth')).toBe(GOOD.slice('Basic '.length));
    expect(localStorage.length).toBe(0);

    // A reload with the stored token goes straight to the dashboard; a 401 there sends the admin back to log in.
    unmount();
    api.expire();
    render(<AdminPage />);
    expect(await screen.findByRole('alert')).toHaveTextContent(/sesión/i);
    expect(screen.getByLabelText('Contraseña')).toBeInTheDocument();
    expect(sessionStorage.getItem('admin-basic-auth')).toBeNull();
  });
});
