---
title: RouteShield
emoji: 🗺️
colorFrom: blue
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# RouteShield — Weather-Aware Truck Routing

Spotter AI Full Stack Developer technical assessment.
A React + Django web app that helps a truck driver choose the
safest route based on **weather, load weight, and travel time**.

| Deliverable | Status |
|---|---|
| GitHub repository | https://github.com/cybershield00000/spotter-weather-routing (private) |
| Hosted frontend | Live — https://spotter-weather-routing-rho.vercel.app (Vercel Hobby, single deployment) |
| Hosted backend | Live — same Vercel deployment (Django serverless function, same origin) |
| Backend health check | Verified — https://spotter-weather-routing-rho.vercel.app/api/v1/health/ → `{"status":"ok"}` |
| Loom walkthrough (5–10 min) | Pending — script ready in `docs/LOOM_SCRIPT.md`; owner records |

## Why this app exists

The shortest route is not always the safest route. A truck driver
needs to reach the destination while minimizing exposure to
dangerous wind, rain, and snow — especially with a heavy load,
where high wind becomes a rollover risk. RouteShield generates
real route options, checks the forecast at checkpoints along each
route at the truck's estimated arrival time, scores the risk with
Spotter's official thresholds and load rules, and recommends the
safest route on an interactive map with a 0–48 hour weather
heatmap.

## Features

- Trip input: origin/destination with explicit place search
  (Enter or Search button only — no autocomplete, per Nominatim's
  public usage policy; abortable, city/state/country
  disambiguation), departure date/time + IANA timezone, load
  weight, checkpoint interval (10/25/50 mi).
- Up to 3 real route options from a routing provider (OSRM demo by
  default; OpenRouteService truck profile with a free key).
  Shortfalls are warned, never fabricated.
- Checkpoint sampling along actual route geometry with ETAs;
  Open-Meteo weather matched to each checkpoint's arrival time
  (wind interpolated; rain/snow as preceding-hour accumulations).
- Pure-function risk engine: official wind/rain/snow bands, strict
  load rules, max-of-factors, per-checkpoint reasons, risk miles,
  distance-weighted average risk. Missing weather = Unknown, never
  treated as safe.
- Lexicographic recommendation (Severe miles → High miles →
  average risk → travel time) with a data-derived explanation;
  No Travel / incomplete routes are ineligible.
- Interactive Leaflet/OpenStreetMap map: identity-colored routes,
  risk-colored checkpoints with detail popups, route comparison
  cards, canvas weather heatmap (wind/rain/snow/combined risk),
  0–48 h forecast slider (49 preloaded frames, zero API calls on
  move, recommendation unaffected).
- Honest states: loading (with cold-start explanation on free
  hosting), partial-data coverage reporting, structured errors,
  and stale-result labeling — after input edits or a failed
  replanning, the previous result is visibly marked "Previous
  result — not recalculated for current inputs" (banner, map chip,
  popups, badge). Responsive and keyboard-accessible; risk always
  labeled in text.
- Production-ready backend: env-driven settings, gunicorn +
  WhiteNoise, HTTPS/HSTS hardening, `check --deploy` clean,
  Deployed on Vercel Hobby (serverless Django + static frontend,
  same origin); Render/HF paths kept as documented alternatives.

## Architecture

```text
React form → Django REST API → Geocoding (Nominatim)
  → Routing (OSRM / OpenRouteService) → Checkpoint sampling
  → Weather at ETA (Open-Meteo) → Risk engine (pure functions)
  → Lexicographic recommendation → React map + heatmap + slider
```

All risk logic lives in the backend (`backend/planner/risk/`);
the frontend only renders results. Provider responses are
normalized at the boundary, so providers can be swapped without
touching risk logic. Details: `docs/ARCHITECTURE.md`,
`docs/ALGORITHMS.md`, `docs/DECISIONS.md` (D1–D21).

## Tech stack (pinned versions)

- Python 3.12.3, Django 5.2.20 (LTS), Django REST Framework 3.18.3,
  django-cors-headers 4.9.0, gunicorn 27.0.1, WhiteNoise 6.12.0
  (see `backend/requirements.txt`)
- Node v24.22.1, React 19.3.1, TypeScript 7.0.2, Vite 8.4.1,
  Leaflet 1.9.4, react-leaflet 5.0.0 (see `frontend/package.json`)
- Tests/quality: pytest (267 tests), Ruff, oxlint, frontend node test scripts + vitest component tests (`npm test`), GitHub Actions CI (green)

## Run locally

Prerequisites: Python 3.12, Node 24. Copy `.env.example` to `.env`
and set `DJANGO_SECRET_KEY` (any long random string for local dev).
Never commit `.env`.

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

Demo trips to try: `docs/DEMO.md` (Dallas→Denver, Dallas→Houston,
LA→SF).

## Environment variables

Backend (repo-root `.env` locally; host env — Vercel Production — in production):

| Variable | Required | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | Yes (prod) | Django secret. Production refuses to start with the dev fallback. Set in the host's env vars (Vercel Production). |
| `DJANGO_DEBUG` | No (default `true`) | Set `false` in production. |
| `DJANGO_ALLOWED_HOSTS` | No | Comma-separated hosts. Default `localhost,127.0.0.1`; Vercel Production uses `.vercel.app`. |
| `CORS_ALLOWED_ORIGINS` | Prod | Comma-separated frontend origins allowed to call the API. Default: Vite dev origins. |
| `CSRF_TRUSTED_ORIGINS` | Prod | Comma-separated trusted origins (backend's own public URL). |
| `ROUTING_API_KEY` | No | Free OpenRouteService key; enables truck-profile routing. Empty = OSRM demo fallback. Lives only in `.env` / host env — never in git. |
| `DJANGO_SECURE_SSL_REDIRECT` | No | Override HTTPS redirect (default: on when `DEBUG=false`). |
| `MAX_CHECKPOINTS_PER_ROUTE` | No (default 500) | Work bound per route. |
| `OPEN_METEO_CACHE_TTL_SECONDS` | No (default 900) | Weather cache lifetime. |
| `PYTHON_VERSION` | Render alternative only | Pins Python on Render (`3.12.3` in `render.yaml`). Not used on Vercel. |

Frontend (build-time; `frontend/.env` locally, host env in prod):

| Variable | Required | Purpose |
|---|---|---|
| `VITE_API_BASE_URL` | Prod | Backend base URL baked into the bundle (default `http://localhost:8000`). Changing it requires a rebuild. |
| `NODE_VERSION` | Render alternative only | Pins Node on Render (`24.22.1` in `render.yaml`). Not used on Vercel. |

## APIs used

- **Routing:** OSRM public demo by default (no key; car profile —
  truck restrictions not enforced, alternatives best-effort).
  OpenRouteService `driving-hgv` becomes primary when
  `ROUTING_API_KEY` is set. See `docs/DECISIONS.md` D7.
- **Geocoding:** Nominatim / OpenStreetMap (free, no key).
- **Weather:** Open-Meteo (free for non-commercial use, no key;
  batched, deduplicated, 15-min cached; ETA-matched per checkpoint,
  missing forecasts shown as Unknown — never faked). See D8.
- **Map tiles:** OpenStreetMap standard tiles with attribution.

### OpenRouteService (task 022 — done in production 2026-12-05; local setup below)

1. Sign up free at https://account.heigit.org/signup (no payment needed).
2. Create an API key in the HeiGIT dashboard (API Key page). Note: the
   API itself now lives at https://api.heigit.org/openrouteservice
   (the old api.openrouteservice.org host was shut down 2026-11-24).
3. Put it in the project `.env` file as `ROUTING_API_KEY=<your key>`.
   Never paste the key in chat, commits, or screenshots; `.env` is
   gitignored. (In production the key is already set as the
   Vercel Production env var `ROUTING_API_KEY`; on Render it would
   go in the backend service's Environment settings.)
4. Restart the backend. Responses will then show
   `"provider": "openrouteservice"` and truck-profile routes.

## Risk logic summary

Official Spotter thresholds (boundary interpretation in
`docs/DECISIONS.md` D1; full detail in `docs/ALGORITHMS.md`):

| Factor | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–<35 | 35–<45 | 45–<55 | ≥55 |
| Rain | <0.10 in/hr | 0.10–<0.25 | 0.25–<0.50 | 0.50–≤1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–<1.0 | 1.0–<2.0 | 2.0–≤3.0 | >3.0 |

Load rules (strict `>`): ≥55 mph wind → No Travel for any load;
45–<55 mph + load >30,000 lb → No Travel; 35–<45 mph + load
>40,000 lb → Severe. Checkpoint risk = max(wind, rain, snow, load).
Segment risk = higher endpoint; average risk is distance-weighted
over known miles. Recommendation order: fewest Severe miles →
fewest High miles → lowest average risk → shortest travel time.
Routes with any No Travel checkpoint or incomplete weather are
ineligible (D3/D4).

## Deployment

**Live since 2026-12-05 on Vercel Hobby:**
https://spotter-weather-routing-rho.vercel.app (health endpoint
verified; live Dallas→Houston plan returns ORS truck + OSRM routes).
Paths considered (history):

- **Vercel Hobby (live — free, no credit card):** one
  deployment from this repo — React frontend as static output,
  Django as a Python serverless function (`api/index.py`,
  `vercel.json`), same origin. Exact steps:
  `docs/VERCEL_DEPLOY.md`.
- **Hugging Face Spaces (now requires paid PRO for Docker):** the
  repo root `Dockerfile` runs frontend + backend in one container
  on port 7860. Steps kept in `docs/HF_DEPLOY.md`. The YAML block
  at the very top of this README is the Space metadata HF requires
  (it renders as a small table on GitHub — harmless).
- **Render free tier (credit card required):** `render.yaml`
  declares both services. Note: as of 2026-12-05 Render requires a
  credit card for identity verification (temporary $1
  authorization, no charge) before creating any service, even on
  the free tier. Free-tier terms verified 2026-12-05 against
  Render's docs (D13): backend spins down after 15 idle minutes
  (~1 min wake); static frontend is CDN-served and always on;
  750 free instance hours/month.

### Render steps (alternative path — blocked by card requirement; kept for reference)

Step by step:

1. Create a free Render account at https://render.com (sign up
   with GitHub; no payment method needed for free services).
2. In the Dashboard: **New → Blueprint**, connect the GitHub repo
   `cybershield00000/spotter-weather-routing`, branch `main`.
   Render reads `render.yaml` (backend web service `routshield-api`
   + static site `routshield`).
3. When prompted for the `sync: false` variables, enter the
   expected URLs (fix them in step 5 if Render suffixes a taken
   name):
   - `CORS_ALLOWED_ORIGINS` = `https://routshield.onrender.com`
   - `CSRF_TRUSTED_ORIGINS` = `https://routshield-api.onrender.com`
   - `ROUTING_API_KEY` = your free ORS key, or leave empty (OSRM)
   - `VITE_API_BASE_URL` = `https://routshield-api.onrender.com`
   (`DJANGO_SECRET_KEY` is generated by Render automatically.)
4. Click **Apply** and wait for both deploys to finish. Note the
   actual URLs Render assigned (names may gain a suffix if taken).
5. If the actual URLs differ from step 3: update the backend's
   `CORS_ALLOWED_ORIGINS` to the real frontend origin and
   `CSRF_TRUSTED_ORIGINS` to the real backend origin; update the
   frontend's `VITE_API_BASE_URL` to the real backend URL. Render
   redeploys on env changes (the frontend rebuilds, which is
   required because Vite bakes the URL in at build time). Origins
   must have **no trailing slash**.
6. Tighten `DJANGO_ALLOWED_HOSTS` from `.onrender.com` to the exact
   backend hostname (e.g. `routshield-api.onrender.com`).
7. Verify (task 090 checklist):
   - `curl https://<backend-url>/api/v1/health/` → `{"status":"ok"}`
   - Open the frontend URL in a private/incognito window; header
     shows "Backend: connected" (allow ~1 min for cold start).
   - Run the Dallas→Denver demo (`docs/DEMO.md`): routes, cards,
     checkpoint popups, heatmap, and slider all work from the
     public URL, not just localhost.
   - Confirm no CORS errors in the browser console.
8. Record the final URLs in `docs/DELIVERY.md` and use them for
   the Loom recording and Spotter submission.

Troubleshooting: build failures → check deploy logs (Python/Node
versions are pinned in `render.yaml`); `DisallowedHost` → fix
`DJANGO_ALLOWED_HOSTS`; CORS errors → origins must match exactly
(scheme + host, no trailing slash); first request slow → free-tier
cold start, wait ~1 min. The frontend has no client-side router,
so no SPA rewrite rules are needed; if routing is added later,
add a `/* → /index.html` rewrite under the static site's
Redirects/Rewrites settings.

Manual alternative (without Blueprint): create a Python web
service with root directory `backend`, build command
`pip install -r requirements.txt && python manage.py collectstatic
--noinput && python manage.py migrate --noinput`, start command
`gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2
--timeout 120`, health check path `/api/v1/health/`, and the env
vars above; plus a static site with root directory `frontend`,
build command `npm ci && npm run build`, publish directory `dist`,
and `VITE_API_BASE_URL`.

## Testing

- Backend: 267 pytest tests (risk boundaries, sampling/ETA/timezones,
  ranking, provider failures, security hardening, audit regressions
  F01–F16, re-audit regressions R1–R4, third-review regressions
  T1–T3) + Ruff.
  `cd backend && .venv/bin/python -m pytest -q`
- Frontend: strict TypeScript build + oxlint + node test scripts
  (timezone formatting, stale-plan detection, search-result guard,
  heatmap aggregation) + vitest component tests (mounted
  `PlaceInput` with deferred responses; mounted `RouteMap`
  selection-ordering tests with mocked Leaflet layers).
  `cd frontend && npm run lint && npm test && npm run build`
- CI: GitHub Actions runs both suites on every push/PR.
- Live evidence: `docs/E2E_EVIDENCE.md`. Browser E2E gap is
  documented honestly there and in `docs/LIMITATIONS.md`.

## Scope (MVP)

In scope: trip input (origin, destination, departure, load), 3
route options, checkpoint weather sampling (10/25/50 mi), risk
engine, recommendation, interactive map, heatmap + forecast
slider. Out of scope: user accounts, payments, fleet management.

## Definition of Done

- Code in a GitHub repository owned by the project owner
- Application hosted and working from a public URL
- Real routing/weather data in Live Mode
- Core requirements implemented (see `docs/TRACEABILITY.md`)
- Core tests passing
- Documentation sufficient to run the project from scratch
- Owner can explain and demo the project (Loom walkthrough)

## Documentation

- `docs/REQUIREMENTS.md` — official requirements
- `docs/TRACEABILITY.md` — requirement → code → test matrix
- `docs/DECISIONS.md` — engineering decisions D1–D21
- `docs/ARCHITECTURE.md` — data flow and module responsibilities
- `docs/API.md` — REST API contract with examples
- `docs/ALGORITHMS.md` — sampling, ETA, risk, ranking, heatmap
- `docs/SECURITY.md` — security review + repo secret scan
- `docs/LIMITATIONS.md` — known limitations (read before demoing)
- `docs/DEMO.md` — repeatable demo scenarios
- `docs/LOOM_SCRIPT.md` — 5–10 min walkthrough script
- `docs/INTERVIEW.md` — interview Q&A grounded in the code
- `docs/DELIVERY.md` — final delivery report + submission steps
- `docs/E2E_EVIDENCE.md`, `docs/QA_REVIEW.md` — test evidence
- `TASKS.md` — 100-step tracker and time log

## Data attribution

Routing © OpenStreetMap contributors via OSRM / OpenRouteService;
geocoding © OpenStreetMap contributors via Nominatim; weather by
Open-Meteo (CC BY 4.0); map tiles © OpenStreetMap contributors.
RouteShield is a decision-support tool, not a safety guarantee —
always follow official warnings and road-condition reports.
