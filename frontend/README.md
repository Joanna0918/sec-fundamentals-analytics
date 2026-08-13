# SEC Fundamentals Analytics frontend

This React + TypeScript research desk is a thin consumer of the read-only FastAPI contract.
Financial selection, fiscal-period semantics, derivations, and quality classification belong
to dbt and the API; the frontend formats returned values and exposes their evidence.

Routes:

- `/` — five-company peer overview and positioning;
- `/companies/:ticker` — annual/quarterly history, metric evidence, and filings; and
- `/data-health` — the complete five-company × eight-metric quality matrix.

During development, Vite proxies `/api` and `/health` to `http://127.0.0.1:8000`. Pages use
explicit loading, empty, partial-data, unavailable, and retry states. Missing observations
stay missing; they are never converted to zero.

Use Node.js 24.15.0 and npm 11.12.1 (or versions satisfying `package.json`), then run from
the repository root:

```bash
npm --prefix frontend ci
make demo
```

For frontend-only work, start the API with `make api`, then use:

```bash
npm --prefix frontend run dev
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
```

Vitest mocks the API boundary for deterministic component tests. The production build is a
static client and requires a compatible API deployment at runtime.
