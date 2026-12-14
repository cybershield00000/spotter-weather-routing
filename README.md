# RouteShield

Weather-based route comparison for the Spotter Full Stack Developer assessment. A React map and Django API compare routes using forecast conditions at estimated checkpoint arrival times, cargo weight and the assessment's risk rules.

**[Open the app](https://spotter-weather-routing-rho.vercel.app)** · **[API health](https://spotter-weather-routing-rho.vercel.app/api/v1/health/)** · **[Repository](https://github.com/cybershield00000/spotter-weather-routing)**

**Walkthrough:** [Watch the walkthrough video](https://youtu.be/nKDcZV4uDAg). The repository is public. See [delivery notes](docs/DELIVERY.md) for the submission checklist and recorded verification evidence.

## What the app does

Choose an origin and destination, departure time and timezone, cargo weight in pounds, and a checkpoint interval of 10, 25 or 50 miles. For either endpoint, search for a place, select **Choose on map**, or select **Use my location**. Place search runs when Search or Enter is pressed.

Map selection opens an Origin/Destination panel on the main map. Click or tap to stage a pin, or focus the map, pan with the arrow keys and select **Use map center**. Review the coordinates, then **Confirm origin** or **Confirm destination**. **Cancel** or Escape closes the selection without changing the saved endpoint. A confirmed change marks existing results as previous results until you plan again.

**Use my location** requests one browser location reading after you press it; it does not run automatically or track movement continuously. Review and confirm its draft pin just as with a map selection. Permission, availability and timeout errors leave search and map selection available. No reverse geocoding is performed: map/device selections keep coordinate labels. When you request a plan, the selected coordinates go to the Django API and the routing/weather providers.

The backend targets three distinct route options, samples checkpoints along each route and matches forecasts to estimated arrival times. If native alternatives are insufficient, it can request bounded detours through intermediate coordinates; every accepted route still comes from a routing provider. It returns route geometry, weather, risk, coverage, route summaries and a recommendation. Available alternatives depend on the providers, trip and request budget; the app shows the actual number returned.

The map shows routes and checkpoint details. A 0–48 hour slider displays forecast layers already included in the response, without another planning request. Moving the slider changes the displayed forecast hour; the recommendation still uses arrival-time weather. Missing forecasts are labeled Unknown, with coverage shown for the displayed hour.

## Risk and recommendation

Wind, rain and snow are classified using the assessment thresholds. The highest risk controls each checkpoint, followed by the cargo-weight rules. Each segment takes the higher risk of its endpoints; the average is weighted by segment distance. Values retain their precision through classification and ranking.

Routes with missing checkpoint weather or a No Travel checkpoint are excluded from recommendation. Among eligible routes, the ordering is:

1. Fewest Severe miles.
2. Fewest High miles.
3. Lowest average risk.
4. Shortest travel time.

When no route qualifies, the app returns no recommendation. Boundary handling and the incomplete-data/No Travel policy are documented interpretations of the assessment; see [algorithms](docs/ALGORITHMS.md) and [decisions](docs/DECISIONS.md).

## Structure

- `backend/planner/routing/`: geocoding, routing providers, route normalization and geometry deduplication.
- `backend/planner/weather/`: checkpoint sampling, forecast retrieval and time matching.
- `backend/planner/risk/`: pure risk and recommendation functions.
- `backend/planner/services/`: planning orchestration and response assembly.
- `frontend/src/`: React form, route comparison, Leaflet map and forecast display.
- `api/index.py` and `vercel.json`: the deployed Django entry point and frontend/API routing.

The project uses Python 3.12, Django 5.2, Django REST Framework, Node 24, React 19, TypeScript, Vite and Leaflet. Python dependencies are pinned in `backend/requirements.txt`; frontend dependencies are resolved by `frontend/package-lock.json`.

## Run locally

Install Python 3.12 and Node 24. From the repository root:

```bash
cp .env.example .env
```

Set `DJANGO_SECRET_KEY` in `.env` to a locally generated random value. Keep this file out of Git. An OpenRouteService `ROUTING_API_KEY` enables truck-profile routing and, by default, HeiGIT Pelias place search. A separate `GEOCODING_API_KEY` overrides that key for place search. With neither key, local single-process development uses Nominatim and OSRM's demo car profile. Open-Meteo weather requires no key in this configuration.

**Terminal 1 — backend, starting from the repository root:**

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

**Terminal 2 — frontend, starting from the repository root:**

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. The frontend defaults to `http://localhost:8000` for the API. To use a different local backend, set `VITE_API_BASE_URL` in `frontend/.env.local` or export it in the frontend terminal before starting Vite. The root `.env` is loaded by Django; it is not the frontend's Vite environment directory. A different frontend port/origin also needs the corresponding backend `CORS_ALLOWED_ORIGINS` setting.

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/health/` | Application liveness. |
| `GET /api/v1/geocode/?q=Dallas` | Place candidates for an explicit search. |
| `POST /api/v1/plan/` | Route, weather, risk, recommendation and forecast-frame data. |

```bash
curl http://localhost:8000/api/v1/health/
```

Request/response examples, units and error codes are in the [API contract](docs/API.md). Use a departure within the available forecast window when trying a live plan; historical example dates will not have the same forecast coverage.

## Checks

After installing dependencies, run these from the repository root. The subshells preserve the working directory between commands:

```bash
(cd backend && .venv/bin/python manage.py check && .venv/bin/ruff check . && .venv/bin/python -m pytest -q)
(cd frontend && npm run lint && npm test && npm run build)
```

GitHub Actions is configured to run backend checks/tests and frontend lint/tests/build on pushes and pull requests. Backend tests cover risk boundaries, sampling, ranking and provider/error handling. Frontend tests include pure utility checks and mounted component tests for place-search states and map-layer ordering. The map tests mock Leaflet layers; they do not establish real browser Canvas hit-testing or device behavior.

Recorded live checks and their scope are in [test evidence](docs/E2E_EVIDENCE.md). These are dated observations; provider responses and forecasts can change.

## Deployment

The configured deployment serves the frontend and Django API from the same Vercel origin. `vercel.json` builds `frontend/dist`, sets an empty `VITE_API_BASE_URL` and forwards `/api/*` to `api/index.py`.

Production requires `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false` and the correct `DJANGO_ALLOWED_HOSTS`. Place search on Vercel also needs a server-side `ROUTING_API_KEY` or `GEOCODING_API_KEY` for Pelias, or a separately hosted Nominatim service. Public Nominatim is blocked when `VERCEL=1`, including after a keyed-provider failure. See [Vercel configuration](docs/VERCEL_DEPLOY.md) for the complete environment and deployment steps. Alternative deployment files remain in the repository; they are not the active Vercel configuration.

## Limitations

- **Routing suitability:** ORS truck-profile routes can be supplemented by OSRM car-profile routes. Each route identifies its provider/profile. Cargo weight affects weather risk, not vehicle gross-weight constraints; vehicle dimensions and axle restrictions are not modeled.
- **Alternative count:** three distinct routes are not guaranteed. Via-point candidates must pass geometry, endpoint and detour checks and fit within the request budget. A route through intermediate coordinates is labeled and includes no stop time. Shortfalls remain a limitation against the assessment's three-route target.
- **Timing and forecast resolution:** checkpoint ETAs are proportional estimates from route duration and distance. Traffic, stops and local speed variation are not modeled. Weather is hourly and sampled at checkpoints, so conditions between them can be missed.
- **Heatmap scope:** the layer visualizes approximated samples around the route corridors. It is not a full-area weather grid. Missing weather remains Unknown and makes the affected route ineligible for recommendation.
- **Service limits:** provider failures, quotas and missing forecast hours can prevent a recommendation. Geocoder caches and request spacing are per process; keyed-provider quotas still apply. Public Nominatim is reserved for local single-process use, not the Vercel deployment.
- **Verification scope:** component and backend tests do not replace a full browser/device check. See the dated evidence and [known limitations](docs/LIMITATIONS.md) for what has and has not been verified.

This is an assessment decision-support application, not a guarantee of safe travel. Follow official weather warnings, road restrictions and driver judgment.

## Further documentation

- [Assessment requirements](docs/REQUIREMENTS.md) and [requirement traceability](docs/TRACEABILITY.md).
- [Algorithms](docs/ALGORITHMS.md), [design decisions](docs/DECISIONS.md) and [architecture](docs/ARCHITECTURE.md).
- [API contract](docs/API.md), [security notes](docs/SECURITY.md) and [known limitations](docs/LIMITATIONS.md).
- [Live evidence](docs/E2E_EVIDENCE.md), [delivery notes](docs/DELIVERY.md) and [task history](TASKS.md).

## Data attribution

Routing uses OpenStreetMap data through OSRM and OpenRouteService. Place search uses the configured HeiGIT Pelias or Nominatim service; the API identifies which provider answered. Map tiles are © OpenStreetMap contributors. Weather data is provided by Open-Meteo (CC BY 4.0).
