import { describe, expect, it } from 'vitest';
import { emptyFilters, summaryQuery, turnsQuery } from './admin';

describe('filter-to-query mapping', () => {
  it('sends nothing for empty filters', () => {
    expect(summaryQuery(emptyFilters)).toBe('');
    expect(turnsQuery(emptyFilters, 0, 20)).toBe('limit=20&offset=0');
  });

  it('maps every set filter to the contract parameter names', () => {
    const f = { from: '2026-11-01', to: '2026-11-14', mode: 'chat' as const, model: 'nemotron-3-nano', q: '  agentes  ' };
    expect(summaryQuery(f)).toBe('from=2026-11-01&to=2026-11-14&mode=chat&model=nemotron-3-nano');
    expect(turnsQuery(f, 2, 20)).toBe('limit=20&offset=40&from=2026-11-01&to=2026-11-14&mode=chat&model=nemotron-3-nano&q=agentes');
  });

  it('keeps text search out of the summary and encodes special characters', () => {
    const f = { ...emptyFilters, q: '¿qué es RAG?' };
    expect(summaryQuery(f)).toBe('');
    expect(turnsQuery(f, 0, 10)).toBe('limit=10&offset=0&q=%C2%BFqu%C3%A9+es+RAG%3F');
  });
});
