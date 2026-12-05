# Architecture — RouteShield

## Data flow

```text
User Input (React form)
    ↓
Django REST API  (POST /api/v1/plan/)
    ↓
Geocoding Service        (place name → coordinates)
    ↓
Routing Provider         (3 route options: geometry, distance, duration)
    ↓
Checkpoint Sampling      (every 10/25/50 miles along each route)
    ↓
Weather Forecast Service (forecast at each checkpoint's ETA)
    ↓
Risk Engine              (official thresholds + load rules)
    ↓
Recommendation Engine    (Severe miles → High miles → avg risk → time)
    ↓
React Map & Dashboard    (routes, checkpoints, heatmap, 0–48h slider)
```

## Module responsibilities

### Backend (`backend/`, Django + DRF)

- `config/` — project settings (env-based), root URLconf, WSGI/ASGI.
- `planner/api/` — HTTP layer only: request validation, JSON responses,
  structured errors. No business logic here.
- `planner/routing/` — routing-provider client and normalization of
  provider responses into the internal route model (Phase 3).
- `planner/weather/` — weather-provider client (Open-Meteo), unit
  conversion to imperial, ETA-matched forecast lookup (Phase 4).
- `planner/risk/` — pure risk functions: thresholds, load rules,
  segment miles, distance-weighted average risk (Phase 5), plus the
  lexicographic recommendation engine (Phase 6).
  **All risk logic lives here, in the backend only.**
- `planner/services/` — orchestration: validate → geocode → routes →
  checkpoints → ETAs → weather → risk → ranking → response (Phase 6).
- `planner/http_utils.py` — shared provider HTTP policy: timeouts,
  limited transient-only retries, capped `Retry-After` (task 059).
- `tests/` — pytest suite (API, risk boundaries, ranking scenarios).

### Frontend (`frontend/`, React + TypeScript + Vite)

- `src/services/` — API client (`api.ts`); base URL from
  `VITE_API_BASE_URL`. The frontend never computes risk.
- `src/components/` — presentational components (forms, cards, status).
- `src/features/` — feature-level containers (trip planning flow).
- `src/map/` — Leaflet map, route polylines, checkpoint markers,
  heatmap layer, forecast slider (Phase 7).
- `src/types/` — shared TypeScript types mirroring `docs/API.md`.
- `src/utils/` — formatting helpers (units, dates) for display only.

## Key rules

- Risk classification is computed once, in the backend, and shipped to
  the frontend as data. The frontend only renders it.
- Provider responses are normalized at the backend boundary so the
  routing/weather providers can be swapped without touching risk logic.
- Missing weather data is `Unknown`, never treated as Low risk.
- Secrets live in `.env` (gitignored); only `.env.example` is committed.
