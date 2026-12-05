# Architecture — RouteShield

## Request flow

The React form submits the selected places, departure time and time zone,
cargo weight, and checkpoint interval to `POST /api/v1/plan/`. Django
validates the input, resolves any place names and asks the routing
providers for distinct route geometries, distances and durations. The
target is three routes; the response reports the actual available count.

For each route, the backend samples checkpoints every 10, 25 or 50 miles,
estimates their arrival times, matches hourly weather, and calculates
risk. Eligible routes are compared by Severe miles, High miles, average
risk and travel time, in that order. The response contains the routes,
checkpoint details, recommendation and 49 hourly forecast frames.

React renders these results. Changing the forecast slider selects a
preloaded frame; it does not send another planning request or recalculate
the arrival-time recommendation.

## Module responsibilities

### Backend (`backend/`, Django + DRF)

- `config/` — project settings (env-based), root URLconf, WSGI/ASGI.
- `planner/api/` — HTTP layer only: request validation, JSON responses,
  structured errors. No business logic here.
- `planner/routing/` — geocoding, native/via-point provider requests,
  normalization into the internal route model, and geometry deduplication.
- `planner/weather/` — weather-provider client (Open-Meteo), unit
  conversion to imperial, ETA-matched forecast lookup (Phase 4).
- `planner/risk/` — pure risk functions: thresholds, load rules,
  segment miles, distance-weighted average risk (Phase 5), plus the
  lexicographic recommendation engine (Phase 6).
  **All risk logic lives here, in the backend only.**
- `planner/services/` — orchestration: validate → geocode → routes →
  checkpoints → ETAs → weather → risk → ranking → response (Phase 6).
- `planner/http_utils.py` — shared provider HTTP policy: a monotonic
  request budget, bounded transient retries, and `Retry-After` respected
  without shortening it. A watchdog cancels registered sockets during
  response-header/body reads. Connect/TLS phases have a separate socket
  timeout limitation; see `docs/LIMITATIONS.md`.
- `tests/` — pytest suite (API, risk boundaries, ranking scenarios).

### Frontend (`frontend/`, React + TypeScript + Vite)

- `src/services/` — API client (`api.ts`); base URL from
  `VITE_API_BASE_URL`. The frontend never computes risk.
- `src/components/` — presentational components (forms, cards, status).
- `src/App.tsx` — trip submission, health/loading state, selected route,
  stale-result detection and forecast-frame selection.
- `src/map/` — Leaflet map, route polylines, checkpoint markers,
  heatmap layer, forecast slider (Phase 7).
- `src/types/` — shared TypeScript types mirroring `docs/API.md`.
- `src/utils/` — display formatting, stale-plan/search guards and status
  text. These helpers do not classify weather risk.

## Deployment

`vercel.json` builds the static React application and forwards `/api/*`
to `api/index.py`, which exposes Django's WSGI application. An empty
`VITE_API_BASE_URL` at build time makes the frontend use the same origin.
The planning flow stores no user trips; local caches and any temporary
SQLite database are per instance. `render.yaml` and the Dockerfile are
alternative deployment configurations, not the active Vercel path.
Keyed Pelias is the normal deployed geocoder. Public Nominatim is
blocked on Vercel because a per-process request gate cannot coordinate
its application-wide traffic limit; see D24 in `docs/DECISIONS.md`.

## Key rules

- Risk classification is computed once, in the backend, and shipped to
  the frontend as data. The frontend only renders it.
- Provider responses are normalized at the backend boundary so the
  routing/weather providers can be swapped without touching risk logic.
- Missing weather data is `Unknown`, never treated as Low risk.
- Local secrets live in `.env` (gitignored); deployed secrets use the
  host's server environment. Only `.env.example` belongs in Git.
