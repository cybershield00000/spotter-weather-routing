# Deploying RouteShield on Vercel

The configured app is [spotter-weather-routing-rho.vercel.app](https://spotter-weather-routing-rho.vercel.app).
One Vercel project serves the static React frontend and the Django
API. Deployment evidence is revision-specific; a successful earlier
deployment does not establish that the current commit is deployed.
See [delivery](DELIVERY.md) and [test evidence](E2E_EVIDENCE.md).

`vercel.json` builds `frontend/dist`, sets `VITE_API_BASE_URL=""`
during the build, and rewrites `/api/*` to the WSGI entry point in
`api/index.py`. Browser requests use the same origin. Render and
Docker deployment files are alternatives, not the active setup.
Account eligibility, pricing and quotas must be checked in the
hosting account; this guide does not guarantee free operation.

## Project configuration

For the existing project, deploy the intended GitHub revision and
verify that revision in Vercel. For a new project, import
`cybershield00000/spotter-weather-routing`, select **Other** as the
framework preset, and keep the repository-root build configuration.
Keep the Vercel project's Git integration connected to this repository.

Set these environment variables for Production and, when needed,
Preview. Store keys in Vercel's server environment, never in a
`VITE_` variable or Git:

| Variable | Value / purpose |
| --- | --- |
| `DJANGO_SECRET_KEY` | A long random secret; production startup requires it. |
| `DJANGO_DEBUG` | `false` |
| `DJANGO_ALLOWED_HOSTS` | The assigned deployment hostname(s), comma separated. Add custom domains when used. |
| `CSRF_TRUSTED_ORIGINS` | The HTTPS deployment origin(s). |
| `ROUTING_API_KEY` | OpenRouteService key for `driving-hgv` routing; also used for Pelias place search unless overridden below. |
| `GEOCODING_API_KEY` | Optional separate Pelias key; takes precedence over `ROUTING_API_KEY` for geocoding. |
| `GEOCODING_PROVIDER` | The Vercel entry point defaults to `ors`, which requires a key. An explicit project setting overrides that default. |

For example, generate a secret locally with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

### Place search on serverless

At least one valid Pelias key is needed for the normal Vercel setup.
`api/index.py` sets `GEOCODING_PROVIDER=ors` only when the project
environment has not already selected a provider. Local development
uses `auto`: Pelias with a key, otherwise Nominatim.
`ORS_GEOCODING_URL` defaults to
`https://api.heigit.org/pelias/v1/search`; the key is sent in a
server-side Authorization header. A separately hosted Nominatim
service is an alternative: set `GEOCODING_PROVIDER=nominatim` and
its `NOMINATIM_URL`, and follow that service's usage limits.

Public `nominatim.openstreetmap.org` is blocked when `VERCEL=1`,
even if explicitly selected. Cache and rate gates are per process,
so they cannot enforce the public service's aggregate application
limit across serverless instances. Pelias errors do not trigger a
fallback to that public service. Missing provider configuration
returns a structured geocoding error; health can still be healthy.

Without `ROUTING_API_KEY`, routing uses OSRM's car profile and marks
that limitation. A separate geocoding key can still provide place
search. Neither provider configuration guarantees three distinct
routes; the app tries bounded via-point candidates when native
alternatives are insufficient and reports the actual count.

## Build and verify

The root `requirements.txt` mirrors `backend/requirements.txt` for
the Python deployment. Keep the pinned package lists in sync.
The frontend build reads its environment at build time; changing a
`VITE_` value requires a new build. The root `.env` used for local
Django development is not Vite's environment directory.

After deployment:

1. Check the Vercel deployment's source commit and build status.
2. Open the app in a private window and check the connection status.
3. Call `/api/v1/health/`, then `/api/v1/geocode/?q=Dallas`; the
   latter should identify `ors-pelias` in the normal keyed setup.
4. Run the [demo](DEMO.md) with a future departure. Check the actual
   route count, provider/profile labels, coverage, recommendation,
   checkpoint popups and slider. Health alone does not test providers.
5. Record the commit, URL, inputs and observed result in the delivery
   evidence. Confirm the submitted GitHub revision opens without signing in.

## Runtime limits

The planning flow is stateless. On Vercel, default SQLite storage is
in `/tmp` and is ephemeral; the app does not use it to store trips.
Provider caches are local to each function instance. There are no
background jobs or shared global traffic throttle.

`vercel.json` sets `maxDuration: 60` for this project's API function.
The application has a 50-second planning budget with a two-second
reserve and a 4,000,000-byte response cap. These are application and
project settings, not promises about every Vercel plan. Transport
setup has the residual limits documented in [limitations](LIMITATIONS.md).
The frontend reports observable waiting time; it does not infer that
a particular delay is a cold start.

The React app and JSON API do not require Django admin static assets.
This Vercel setup has no `collectstatic` step for an admin interface.
