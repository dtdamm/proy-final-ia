const num = new Intl.NumberFormat('es-MX');
const dec = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const pct = new Intl.NumberFormat('es-MX', { style: 'percent', maximumFractionDigits: 0 });

export const fmtInt = (n: number) => num.format(Math.round(n));
export const fmtPct = (ratio: number) => pct.format(ratio);
/** 310 → "310 ms", 2940 → "2.9 s" */
export const fmtMs = (ms: number) => (ms < 1000 ? `${fmtInt(ms)} ms` : `${dec.format(ms / 1000)} s`);

const dateTime = new Intl.DateTimeFormat('es-MX', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const dayFmt = new Intl.DateTimeFormat('es-MX', { day: 'numeric', month: 'short', timeZone: 'UTC' });
export const fmtDateTime = (iso: string) => dateTime.format(new Date(iso));
/** "2026-11-14" → "14 nov" (the day is a calendar date, so it is read as UTC) */
export const fmtDay = (day: string) => dayFmt.format(new Date(`${day}T00:00:00Z`));

export const MODE_LABEL = { chat: 'Conversación', single: 'Pregunta única' } as const;
export const ARTICLE_TITLE = 'LLM-based multi-agent systems for code generation: A multi-vocal literature review';
