# Frontend notes

React 19 + Vite + TypeScript. Spanish UI. Talks to the backend only through the HTTP API in `docs/build-brief.md`.

## Run

- `npm install`
- `npm run dev:mock`: no backend needed. A Vite plugin (`mock/mockApi.ts`) fakes every endpoint, including the SSE stream.
- `npm run dev`: real backend. Vite proxies `/api` to `http://localhost:8000`.
- `npm test`, `npm run typecheck`, `npm run build`.
- Docker: `docker build -t frontend frontend/`. nginx serves the SPA on port 80 and proxies `/api` to `http://backend:8000` with buffering off.

Admin login in mock mode: `admin` / `admin`.

## Mock triggers

- A question containing "error" makes the stream send an `error` event.
- A question mentioning receta, cocin, clima, fútbol or pizza comes back Unanswerable.
- Asking the same single-mode question twice returns the cached answer (`cached: true`, 0 tokens).

## What is where

- `src/api/sse.ts`: incremental SSE parser for the fetch POST stream.
- `src/api/admin.ts`: filter-to-query mapping and the Basic-auth client. A 401 throws `AuthError`.
- `src/ask/`: chat and single-question modes, Citations, metrics line.
- `src/admin/`: login, KPIs, charts, Turns table with detail rows.
- Admin credentials live in `sessionStorage` (`admin-basic-auth`) only.

## Design

- Direction inferred without a user interview (see `PRODUCT.md`).
- Citations are call-number labels: section on top, page below, Chunk text expands under the title.
- KPIs are a hairline-ruled strip, not cards.
- Charts are hand-rolled, single axis, with hover tooltips and a "Ver tabla" table view.
- Light palette only.

## Screenshots

`.logs/screenshots/frontend/` in the main checkout, each at 1440 and 375 wide:
01 chat empty, 02 chat with cited answer, 03 Unanswerable, 04 single question, 05 error state, 06 admin login error, 07 admin dashboard, 08 Turn detail.

## Open questions for the backend

1. `GET /api/admin/turns` has no `from`/`to` in the contract. The frontend sends them anyway, so the table can follow the date filter.
2. Is `to` inclusive? The frontend sends the picked day as-is.
3. The backend returns `WWW-Authenticate` on 401. nginx hides it on `/api/admin/` so the browser does not show its own login box. Under `npm run dev` the Vite proxy does not hide it.
4. Answers render as plain text with line breaks, not Markdown.
5. Model names in the mock are guesses.
6. nginx resolves `backend` through Docker's DNS (`resolver 127.0.0.11`, 10 s cache) on each request, so a recreated backend with a new IP keeps working without restarting the frontend.

## Known limits

- On mobile the Turns table scrolls sideways.
- Not run against the real backend yet.
