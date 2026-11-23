import { useState, type ReactNode } from 'react';

/** Round a maximum up to a readable axis top and split it into `count` even ticks. */
export function niceTicks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)!;
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

function ChartFrame({ title, summary, table, children }: { title: string; summary: string; table: ReactNode; children: ReactNode }) {
  return (
    <figure className="chart">
      <figcaption className="chart-title">{title}</figcaption>
      <div role="img" aria-label={summary}>
        {children}
      </div>
      <details className="chart-table">
        <summary>Ver tabla</summary>
        {table}
      </details>
    </figure>
  );
}

export interface BarRow {
  label: string;
  value: number;
  /** Direct label printed at the end of the bar. */
  display: string;
  /** Optional second line under the label, e.g. tokens for a model. */
  note?: string;
}

/** Horizontal single-series bars with direct value labels. No legend: the title names the series. */
export function BarList({ title, rows, columns }: { title: string; rows: BarRow[]; columns: [string, string] }) {
  const max = Math.max(...rows.map((r) => r.value), 0);
  return (
    <ChartFrame
      title={title}
      summary={`${title}: ${rows.map((r) => `${r.label} ${r.display}`).join('; ')}`}
      table={
        <table>
          <thead>
            <tr>
              <th scope="col">{columns[0]}</th>
              <th scope="col">{columns[1]}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                <td className="num">{r.display}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <ul className="bar-list" aria-hidden="true">
        {rows.map((r) => (
          <li key={r.label}>
            <span className="bar-label">
              {r.label}
              {r.note && <span className="bar-note">{r.note}</span>}
            </span>
            <span className="bar-track">
              <span className="bar-fill" style={{ width: `${max ? (r.value / max) * 100 : 0}%` }} />
              <span className="bar-value">{r.display}</span>
            </span>
          </li>
        ))}
      </ul>
    </ChartFrame>
  );
}

export interface DayPoint {
  day: string;
  label: string;
  value: number;
  display: string;
}

/** Per-day chart: columns for a count, a 2px line for an average. One axis, hover tooltip, table view. */
export function DayChart({ title, kind, points, unit }: { title: string; kind: 'columns' | 'line'; points: DayPoint[]; unit: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const ticks = niceTicks(Math.max(...points.map((p) => p.value), 0));
  const top = ticks[ticks.length - 1];
  const y = (v: number) => (top ? (v / top) * 100 : 0);
  const n = points.length;
  const x = (i: number) => ((i + 0.5) / n) * 100;
  const xLabels = n <= 3 ? points.map((_, i) => i) : [0, Math.floor((n - 1) / 2), n - 1];
  const fmtTick = (v: number) => (unit === 'ms' ? (top >= 2000 ? `${v / 1000} s` : `${v} ms`) : String(v));
  const h = hover === null ? null : points[hover];

  return (
    <ChartFrame
      title={title}
      summary={`${title}, ${n} días. Máximo ${points.reduce((a, p) => (p.value > a.value ? p : a), points[0])?.display ?? '0'}.`}
      table={
        <table>
          <thead>
            <tr>
              <th scope="col">Día</th>
              <th scope="col">{title}</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.day}>
                <th scope="row">{p.label}</th>
                <td className="num">{p.display}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    >
      <div className="day-chart" aria-hidden="true">
        <div className="y-axis">
          {ticks.map((t) => (
            <span key={t} style={{ bottom: `${y(t)}%` }}>
              {fmtTick(t)}
            </span>
          ))}
        </div>
        <div className="plot" onMouseLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <span key={t} className={`grid-line${t === 0 ? ' baseline' : ''}`} style={{ bottom: `${y(t)}%` }} />
          ))}

          {kind === 'line' && (
            <svg className="line" viewBox="0 0 100 100" preserveAspectRatio="none">
              <polyline points={points.map((p, i) => `${x(i)},${100 - y(p.value)}`).join(' ')} vectorEffect="non-scaling-stroke" />
            </svg>
          )}

          <div className="hit-row">
            {points.map((p, i) => (
              <span key={p.day} className={`hit${hover === i ? ' is-hover' : ''}`} onMouseEnter={() => setHover(i)}>
                {kind === 'columns' && <span className="column" style={{ height: `${y(p.value)}%` }} />}
              </span>
            ))}
          </div>

          {h && hover !== null && (
            <>
              {kind === 'line' && (
                <>
                  <span className="crosshair" style={{ left: `${x(hover)}%` }} />
                  <span className="dot" style={{ left: `${x(hover)}%`, bottom: `${y(h.value)}%` }} />
                </>
              )}
              <span className={`tooltip${x(hover) > 60 ? ' flip' : ''}`} style={{ left: `${x(hover)}%` }}>
                <strong>{h.display}</strong>
                <span>{h.label}</span>
              </span>
            </>
          )}
        </div>
        <div className="x-axis">
          {xLabels.map((i) => (
            <span key={i} style={{ left: `${x(i)}%` }}>
              {points[i].label}
            </span>
          ))}
        </div>
      </div>
    </ChartFrame>
  );
}
