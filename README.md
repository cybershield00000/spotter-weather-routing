# RouteShield — Weather-Aware Truck Routing

Spotter AI Full Stack Developer technical assessment.
React + Django web app that helps a truck driver choose the safest route
based on weather, load weight, and travel time.

## Why this app exists

The shortest route is not always the safest route. A truck driver needs
to reach the destination while minimizing exposure to dangerous wind,
rain, and snow — especially with a heavy load, where high wind becomes
a rollover risk. RouteShield generates three real route options, checks
the forecast at checkpoints along each route at the truck's estimated
arrival time, scores the risk with Spotter's official thresholds and
load rules, and recommends the safest route on an interactive map with
a 0–48 hour weather heatmap.

## Scope (MVP)

In scope: trip input (origin, destination, departure, load), 3 route
options, checkpoint weather sampling (10/25/50 mi), risk engine,
recommendation, interactive map, heatmap + forecast slider.
Out of scope: user accounts, payments, fleet management.

## Definition of Done

- Code in a GitHub repository owned by the project owner
- Application hosted and working from a public URL
- Real routing/weather data in Live Mode
- Core requirements implemented (see docs/TRACEABILITY.md)
- Core tests passing
- Documentation sufficient to run the project from scratch
- Owner can explain and demo the project (Loom walkthrough)

## Tech stack (pinned versions)

- Python 3.12.3, Django 5.2.20 (LTS), Django REST Framework 3.18.3,
  django-cors-headers 4.9.0, gunicorn 27.0.1 (see `backend/requirements.txt`)
- Node v24.22.1, React 19.3.1, TypeScript 7.0.2, Vite 8.4.1,
  Leaflet 1.9.4, react-leaflet 5.0.0 (see `frontend/package.json`)

## Run locally

Prerequisites: Python 3.12, Node 24. Copy `.env.example` to `.env` and
set `DJANGO_SECRET_KEY` (any long random string for local dev).

Backend (http://localhost:8000):

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
# health check: curl http://localhost:8000/api/v1/health/
```

Frontend (http://localhost:5173):

```bash
cd frontend
npm install
npm run dev
```

Tests & lint:

```bash
cd backend && .venv/bin/python -m pytest -q && .venv/bin/ruff check .
cd frontend && npm run lint && npm run build
```

## Frontend (Phase 7-8)

The React app (`frontend/src/`) is the full RouteShield UI: trip form
with geocode autocomplete (debounced, abortable), an interactive
Leaflet/OpenStreetMap map with real route polylines and risk-colored
checkpoint markers, route comparison cards with the data-derived
recommendation, a canvas weather heatmap (wind/rain/snow/combined
risk) built only from the API's 49 forecast frames, and a 0-48h
forecast slider that re-renders locally without new API calls and
never changes the recommendation. Layout is responsive (side panel
stacks on mobile) and keyboard-accessible; risk is always labeled in
text, not color alone. The frontend never computes risk — it renders
backend results. Set `VITE_API_BASE_URL` at build time to point at a
non-local backend (default `http://localhost:8000`).

## APIs used

- Routing: OSRM public demo by default (no key; car profile only —
  truck restrictions not enforced, alternatives best-effort).
  OpenRouteService `driving-hgv` becomes primary when `ROUTING_API_KEY`
  is set (see below). Decision and limitations: `docs/DECISIONS.md` D7.
- Geocoding: Nominatim / OpenStreetMap (free, no key)
- Weather: Open-Meteo (free for non-commercial use, no key; batched,
  deduplicated, 15-min cached requests; ETA-matched per checkpoint,
  missing forecasts shown as Unknown — never faked). See
  `docs/DECISIONS.md` D8.

### Optional: enable OpenRouteService (task 022 — owner action)

1. Sign up free at https://openrouteservice.org/ (no payment needed).
2. Create an API key in the ORS dashboard.
3. Put it in the project `.env` file as `ROUTING_API_KEY=<your key>`.
   Never paste the key in chat, commits, or screenshots; `.env` is
   gitignored.
4. Restart the backend. Responses will then show
   `"provider": "openrouteservice"` and truck-profile routes.

## Docs

- `docs/REQUIREMENTS.md` — official requirements
- `docs/TRACEABILITY.md` — requirement → code → test matrix
- `docs/DECISIONS.md` — engineering decisions log
- `docs/ARCHITECTURE.md` — data flow and module responsibilities
- `docs/API.md` — REST API contract
- `TASKS.md` — 100-step tracker and time log
