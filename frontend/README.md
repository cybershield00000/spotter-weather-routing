# RouteShield Frontend

React 19 + TypeScript + Vite + Leaflet UI for RouteShield
(weather-aware truck routing). The frontend renders backend
results only — it never computes risk.

See the repository root `README.md` for setup, environment
variables (`VITE_API_BASE_URL`), deployment, and the full
documentation index (`docs/`).

Quick start:

```bash
npm install
npm run dev     # http://localhost:5173 (expects backend on :8000)
npm run lint    # oxlint
npm run build   # tsc + Vite production build -> dist/
```

Layout: `src/components/` (form, cards, forecast strip),
`src/map/` (Leaflet map + canvas heatmap), `src/services/api.ts`
(API client), `src/types/api.ts` (types mirroring `docs/API.md`),
`src/utils/format.ts` (display formatting, risk colors/labels).
