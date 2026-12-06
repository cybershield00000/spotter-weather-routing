# Known limitations — RouteShield

RouteShield compares sampled forecast risk for a journey. It does not
certify safe travel or replace official warnings, road restrictions or
driver judgment.

## Active deployment and request bounds

The active deployment is Vercel: React static files and the Django API
share an origin. The trip-planning flow is stateless. Instance-local
caches and temporary SQLite storage are not shared or durable.

`vercel.json` configures a 60-second function duration. This is a
project setting, not a universal limit for every Vercel plan or runtime.
The application uses a 50-second plan budget with a two-second response
reserve. Provider calls, retries and plan stages check the remaining
budget; the response also has a 4,000,000-byte size limit. Requests that
exceed the checkpoint or response cap return structured errors rather
than silently reducing the chosen sampling density.

Transport cancellation has been verified for slow response headers
and bodies over HTTP and HTTPS after normal connection establishment.
The watchdog shuts down sockets registered by the attempt. DNS,
connect and TLS-handshake behavior before registration is not a
universal hard wall-clock guarantee; socket timeouts apply there.
See D17, D22 and D23 in [DECISIONS.md](DECISIONS.md).

The frontend has a 120-second request timeout and reports observable
connection/calculation states. It cannot infer from elapsed time alone
whether a delay is a cold start, routing request or weather request.

The endpoint has no global application-level request throttle.
Per-request budgets and provider quotas do not establish a production
traffic capacity or service-level guarantee. No distributed load test
is claimed.

The Render and Docker/Hugging Face configurations are alternatives.
Historical hosting evaluations are retained in D13; their account
requirements, prices and resource allowances are not current guarantees
for this Vercel deployment.

## Routing and suitability

- **Alternative count varies.** The target is three distinct routes.
  Provider coverage, available roads, deduplication, detour limits and
  the remaining request budget can leave fewer. The response reports
  the actual count and any shortfall. Dated native/supplemental route
  counts are in [E2E_EVIDENCE.md](E2E_EVIDENCE.md).
- **Vehicle profiles are explicit.** ORS uses `driving-hgv` when a
  routing key is configured. OSRM's public demo uses a car profile;
  truck height, weight and legal restrictions are not verified for
  those routes. Each card and popup identifies the source/profile.
- **Cargo is not gross vehicle weight.** Load affects weather risk
  only. Vehicle height, axle limits and hazardous-material constraints
  are not modeled or sent as truck restrictions.
- **ETAs are estimates.** The consumed provider responses do not
  include per-geometry-point times, so checkpoint arrival times are
  proportional to distance. Traffic, rests and local speed changes
  are not modeled. The API flags `timing_is_estimate`.
- **Distance has two roles.** Haversine distance along the geometry
  locates checkpoints, while the provider's road distance remains
  authoritative for route totals. Sampling scales between them.
- **Dedupe has a projected bound.** Original vertices are preserved,
  segments are densified to at most 0.1-mile gaps, and samples are
  compared to the other original polyline with a 0.45-mile threshold
  in both directions. The half-gap margin gives a 0.5-mile bound in
  the equirectangular projection used by the code. It does not prove
  the same bound for geodesic distances everywhere on Earth.
- **Provider availability is external.** OSRM public infrastructure
  is a demonstration service. API credentials, quotas and provider
  outages can affect a plan; a successful test is a dated observation.

## Weather and risk

- Open-Meteo supplies the forecasts. The tests verify parsing, units,
  time matching and risk decisions, not meteorological accuracy.
- Risk between checkpoints uses the higher risk of the two endpoints.
  A localized storm between samples can be missed or overextended.
  Finer intervals trade additional data for more frequent sampling;
  the cap is 500 checkpoints per route.
- Forecast matching is hourly: wind is interpolated and precipitation
  uses preceding-hour accumulation intervals. Sub-hourly extremes
  are not modeled.
- Missing or invalid required weather makes a checkpoint Unknown.
  Partial provider failures preserve usable data from other locations.
  A route with any Unknown checkpoint is ineligible for recommendation.
  Unknown describes missing information, not measured low risk.
- The interpretation of overlapping rain/snow boundaries, the segment
  rule, and excluding No Travel/incomplete routes are documented
  implementation decisions (D1, D3–D5), not additional instructions
  from Spotter.

## Heatmap

The heatmap visualizes sampled forecast values around trip corridors.
It is not a full-area forecast grid. Shared locations are aggregated
with a maximum before drawing; neighboring samples blend visually.
This blend is a rendering estimate, not an additional measurement.

A slider frame describes one displayed hour. The recommendation uses
weather at each checkpoint's arrival time and does not change with
the slider. Each frame has separate coverage; missing values render
as gray question-mark markers.

## Geocoding

The local `auto` configuration uses HeiGIT Pelias when a server-side
`GEOCODING_API_KEY` or `ROUTING_API_KEY` is present. Otherwise it
selects Nominatim for local development. The Vercel entry point defaults
to `ors` unless explicitly overridden by project settings; a missing
key produces a geocoding error. Public Nominatim is blocked
when `VERCEL=1`, including after a Pelias failure; deployed place
search needs a keyed provider or separately hosted Nominatim endpoint.
See [API.md](API.md) and [VERCEL_DEPLOY.md](VERCEL_DEPLOY.md).
Provider quotas still apply, and keyed service use is not a global
application traffic limit.

For the Nominatim option, the in-process cache and per-attempt rate
gate do not coordinate separate instances. The
[public usage policy](https://operations.osmfoundation.org/policies/nominatim/)
limits the application-wide sum of traffic, not each worker
independently. Small expected assessment traffic is not evidence of
a global rate guarantee. The Vercel guard avoids that public endpoint;
other multi-process deployments must also choose an appropriate
provider or coordinate their traffic.

## Verification scope

Backend and frontend utility tests use deterministic fixtures. Mounted
component tests exercise search and selection behavior; their Leaflet
mocks do not establish real Canvas hit-testing.

Independent desktop reviews on 2026-12-05 exercised real plans,
the +48-hour slider and selected-route endpoint clicks in the hosted
browser. Each observation belongs to its recorded revision and
viewport; use [E2E_EVIDENCE.md](E2E_EVIDENCE.md) for exact results.

On 2026-12-06 the owner reported a successful Android phone check.
Supplied screenshots show a current-location origin, map-selected
destination, route results and a heatmap at +21 hours. This is
owner-provided device evidence; the independent reviewer did not
operate the phone. Exact device/browser versions and native
permission-denial, timeout and date/time-picker behavior were not
established by those screenshots. See [E2E_EVIDENCE.md](E2E_EVIDENCE.md).

The earlier fresh-clone test at 1467e40 is historical evidence for
that revision. Reusing an existing dependency environment for a newer
revision is not a fresh installation. Tests, deployment checks and
secret scans have separate scopes; one does not establish the others.

The work-session log has no recorded durations, so total work time
against the 16-hour limit is unknown.

## Product scope

There are no saved trips, fleet accounts, payments or notifications.
The user chooses one origin and destination. Route candidates may
use intermediate routing points internally; these are not a multi-stop
delivery planner. The slider explores forecast hours and does not
search automatically for a better departure time.
