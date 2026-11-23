import type { Mode } from './types';

export interface AdminFilters {
  from: string; // YYYY-MM-DD, inclusive
  to: string; // YYYY-MM-DD, inclusive
  mode: '' | Mode;
  model: string;
  q: string;
}

export const emptyFilters: AdminFilters = { from: '', to: '', mode: '', model: '', q: '' };

function setIfPresent(params: URLSearchParams, entries: [string, string][]) {
  for (const [k, v] of entries) if (v.trim()) params.set(k, v.trim());
  return params;
}

/** Query for GET /api/admin/summary. The contract takes no text search there. */
export function summaryQuery(f: AdminFilters): string {
  return setIfPresent(new URLSearchParams(), [
    ['from', f.from],
    ['to', f.to],
    ['mode', f.mode],
    ['model', f.model],
  ]).toString();
}

/** Query for GET /api/admin/turns. from/to go beyond the written contract; a backend that ignores them still works. */
export function turnsQuery(f: AdminFilters, page: number, pageSize: number): string {
  const params = new URLSearchParams({ limit: String(pageSize), offset: String(page * pageSize) });
  return setIfPresent(params, [
    ['from', f.from],
    ['to', f.to],
    ['mode', f.mode],
    ['model', f.model],
    ['q', f.q],
  ]).toString();
}

export class AuthError extends Error {}

const AUTH_KEY = 'admin-basic-auth';

export const loadAuth = () => sessionStorage.getItem(AUTH_KEY);
export const saveAuth = (token: string) => sessionStorage.setItem(AUTH_KEY, token);
export const clearAuth = () => sessionStorage.removeItem(AUTH_KEY);
export const basicToken = (user: string, password: string) =>
  btoa(String.fromCharCode(...new TextEncoder().encode(`${user}:${password}`)));

/** GET an admin endpoint with HTTP Basic auth. Throws AuthError on 401. */
export async function adminGet<T>(path: string, token: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { headers: { Authorization: `Basic ${token}` }, signal });
  if (res.status === 401) throw new AuthError('Usuario o contraseña incorrectos.');
  if (!res.ok) throw new Error(`El servidor respondió con un error (HTTP ${res.status}).`);
  return res.json();
}
