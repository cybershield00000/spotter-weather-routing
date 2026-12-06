# API Contract — RouteShield

Base path: `/api/v1/`. All bodies are JSON. Errors are structured:
`{"error": {"code": "<code>", "message": "<text>"}}` or, for validation,
`{"error": {"code": "validation_error", "fields": {"<field>": "<msg>"}}}`.

Contract for the implementation in this revision. Dated live checks
are recorded separately in [test evidence](E2E_EVIDENCE.md).
Local base URL: `http://localhost:8000`. Hosted base URL:
`https://spotter-weather-routing-rho.vercel.app` (Vercel, same
origin for frontend + API); locally the frontend reads the API
base from `VITE_API_BASE_URL` in `frontend/.env.local` or the build
environment. No authentication is required; provider keys are
server-side and do not appear in browser API requests or responses.
Request bodies are capped at 1 MiB
(`DATA_UPLOAD_MAX_MEMORY_SIZE`).

Quick calls:

```bash
curl http://localhost:8000/api/v1/health/
curl "http://localhost:8000/api/v1/geocode/?q=Dallas"
curl -X POST http://localhost:8000/api/v1/plan/ \
  -H "Content-Type: application/json" \
  -d '{"origin":"Dallas, TX","destination":"Denver, CO","departure_at":"2026-12-06T08:00:00","departure_timezone":"America/Chicago","load_lb":20000,"sampling_interval_miles":50}'
```

## GET /api/v1/health/

Liveness probe.

Response `200`:

```json
{"status": "ok"}
```

## GET /api/v1/geocode/?q=Dallas

Candidate places for a text query, so the
user can pick the right city when names collide. `q` is required
and capped at 200 characters.

The frontend searches on Enter or the Search button. The local/module
default `GEOCODING_PROVIDER=auto` selects HeiGIT Pelias when
`GEOCODING_API_KEY` or `ROUTING_API_KEY` is set, otherwise Nominatim.
`GEOCODING_API_KEY` takes precedence. Explicit provider values are
`ors` and `nominatim`. The Vercel entry point defaults to `ors` unless
the project environment explicitly sets a provider; missing keys
therefore fail visibly instead of selecting public Nominatim. Provider
keys are sent in an upstream Authorization header. `ORS_GEOCODING_URL` defaults to
`https://api.heigit.org/pelias/v1/search`; `NOMINATIM_URL` configures
the optional Nominatim service. Only the server operator sets these
URLs, not API callers.

Public `nominatim.openstreetmap.org` is blocked when `VERCEL=1`:
configure a keyed provider or a separately hosted Nominatim service.
A Pelias failure does not silently fall back to public Nominatim.
Local single-process Nominatim remains supported. Caching and request
spacing are per process, not a distributed rate limiter.

Response `200`:

```json
{"query": "Dallas", "provider": "ors-pelias", "candidates": [{"name": "Dallas, TX, USA", "city": "Dallas", "state": "Texas", "country": "United States", "lat": 32.7763, "lon": -96.7969}]}
```

Errors: `400 validation_error` (missing/overlong `q`); `502` with
code `provider_timeout`, `rate_limited`, `auth_failed`, or `geocoding_error` when
the geocoding provider fails or its server configuration is invalid.
Candidate labels and coordinates vary by provider and search result;
the example illustrates the schema. `provider` is `ors-pelias` or
`nominatim`.

## POST /api/v1/plan/

Plan a trip: target three distinct provider-generated routes, sample
weather at checkpoints, score risk, and recommend an eligible route.
The actual count may be smaller and is reported in `warnings`.
Native alternatives are tried first; bounded via-point requests can
supplement them. See [algorithms](ALGORITHMS.md) for candidate limits.

### Request

| Field | Type | Required | Notes |
|---|---|---|---|
| `origin` | string or `{lat, lon, name?}` | yes | Place name (geocoded by backend, max 200 chars) or explicit coordinates (lat −90…90, lon −180…180); optional `name` is a display label, string of at most 200 chars |
| `destination` | string or `{lat, lon, name?}` | yes | Place name (max 200 chars) or explicit coordinates with the same optional-label rules |
| `departure_at` | string (ISO 8601) | yes | Departure date/time; offset-aware or naive (see `departure_timezone`) |
| `departure_timezone` | string (IANA name) | no | Interprets a naive `departure_at` and drives `*_local` display fields; invalid names → 400. Computation is always UTC |
| `load_lb` | number | yes | Load weight in pounds, finite and > 0 (`NaN`/`Infinity` rejected) |
| `sampling_interval_miles` | number | no (default 25) | One of 10, 25, 50 |

Selecting a place in the frontend sends its coordinates and provider
label, so the response and UI can retain the chosen location's name.
The coordinates determine routing; the optional label does not trigger
another geocoding lookup. If `name` is supplied, a non-string value
(including `null` or an object) or more than 200 characters returns
`400 validation_error` before any provider call.

Confirmed map points and browser-location readings use the same
`{lat, lon, name?}` contract; there is no separate location endpoint.
For example, a Dallas point is `{ "lat": 32.7767, "lon": -96.7970 }`:
latitude and longitude are named fields, not a GeoJSON coordinate array.
The frontend supplies a coordinate-based display label for these choices
and does not reverse geocode them. Unconfirmed draft pins do not change
the trip request. Browser permission and location failures are handled
in the frontend; the API only receives the confirmed coordinates when
the user requests a plan. Selecting a valid coordinate does not establish
that a provider can route to it; see the location-specific errors below.

Unknown extra fields are ignored. The server never fetches
user-supplied URLs; outbound calls go only to the fixed provider
base URLs configured by the server operator (see [security](SECURITY.md)).

Example:

```json
{
  "origin": "Dallas, TX",
  "destination": "Denver, CO",
  "departure_at": "2026-12-06T08:00:00Z",
  "load_lb": 20000,
  "sampling_interval_miles": 25
}
```

### Response `200`

| Field | Type | Notes |
|---|---|---|
| `request_id` | string | Unique id for this plan |
| `origin` | object | `{name, lat, lon}` after geocoding |
| `destination` | object | `{name, lat, lon}` after geocoding |
| `departure_at` | string | Departure instant in UTC (ISO 8601) |
| `departure_at_local` | string | Same instant in `departure_timezone` |
| `departure_timezone` | string | IANA name used for display (`UTC` default) |
| `load_lb` | number | Echoed load weight |
| `sampling_interval_miles` | number | Interval used |
| `routes` | array | Route objects (below) |
| `recommended_route_id` | string \| null | Null when no route meets the complete-weather and No Travel eligibility rules |
| `recommendation_summary` | string | Concise decision text: first differing ranking criterion, exact tie, single returned/eligible route, or no eligible route |
| `recommendation_reason` | string | Human-readable, data-derived |
| `forecast_reference_time` | string | Frame-0 time: departure floored to the hour (UTC ISO 8601) |
| `forecast_locations` | array | Checkpoint locations/metadata, sent **once** (F09): `{route_id, checkpoint_index, distance_miles, lat, lon}` in flattened route order |
| `forecast_value_fields` | array | Field legend for compact frame values: `["wind_mph","wind_gusts_mph","rain_in_hr","snow_in_hr","weather_code","risk_score"]` |
| `forecast_frames` | array | 49 hourly frames (0–48h from reference) for the heatmap slider (below) |
| `weather_coverage` | object | `{known, total, ratio}` across all checkpoints |
| `warnings` | array of string | e.g. fewer than 3 routes, partial coverage |
| `data_sources` | object | `routing` lists every routing provider represented in the result; `geocoding` is `ors-pelias`, `nominatim`, or `provided-coordinates` when both inputs supply coordinates; `weather` is `open-meteo` |

Each route object:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Route id |
| `geometry` | array | `[lat, lon]` points along the route |
| `distance_miles` | number | Total distance |
| `duration_seconds` | number | Estimated travel time |
| `eta` | string | Estimated arrival, UTC (ISO 8601) |
| `eta_local` | string | Estimated arrival in `departure_timezone` |
| `provider` | string | Routing provider used (`osrm` / `openrouteservice`) |
| `vehicle_profile` | string | Vehicle model that produced this route (F04): `truck (driving-hgv)` or `car`. Car-profile routes have **no verified truck restrictions** |
| `timing_is_estimate` | boolean | True when per-point ETAs are proportional estimates |
| `limitations` | array of string | Provider/profile limits; via-point routes disclose use of intermediate routing points and absence of stop time |
| `checkpoints` | array | Checkpoint objects (below) |
| `weather_coverage` | object | `{known, total, ratio}` for this route |
| `risk_miles` | object | Miles per level: low/moderate/high/severe/no_travel/unknown; segment = higher endpoint (D5); sums to `distance_miles` |
| `average_risk` | number \| null | Distance-weighted average score over KNOWN miles (D11); null when no miles are known |
| `average_risk_known_miles` | number | Miles the average covers |
| `average_risk_coverage_ratio` | number \| null | known / total miles; < 1.0 means the average is partial |
| `eligible` | boolean | True only with no No Travel checkpoint AND complete weather coverage (D3/D4) |
| `eligibility_reasons` | array of string | Why the route is ineligible (empty when eligible) |

Each checkpoint object:

| Field | Type | Notes |
|---|---|---|
| `distance_miles` | number | Distance along the route (provider scale) |
| `lat`, `lon` | number | Interpolated on the route geometry |
| `eta` | string | Estimated arrival at this checkpoint, UTC |
| `eta_local` | string | Same instant in `departure_timezone` |
| `weather` | object \| null | `{wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code}` matched to the ETA; null = Unknown (never 0) |
| `weather_unknown` | boolean | True when `weather` is null |
| `risk` | object | `{level, score, reasons}` — level is `low`/`moderate`/`high`/`severe`/`no_travel`/`unknown`, score 0–4 (null for unknown), reasons cite the values and rules that fired |

Each forecast frame: `{hour_offset (0–48), time (UTC), time_local,
coverage: {known, total, ratio}, values: [...]}` — `values[i]`
aligns by index with `forecast_locations[i]` (F09 normalized
payload: locations once, compact numbers per frame instead of
repeating coordinates/reasons 49×). Each value is either `null`
(Unknown — no forecast for that hour) or
`[wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code,
risk_score]` (see `forecast_value_fields`); risk score 0–4 maps to
low/moderate/high/severe/no_travel. Frame weather numbers are
rounded for display; the score is computed from full precision.
Every checkpoint's weather and risk at that hour is included, so
the Phase 7 slider/heatmap needs no further API calls. Frame
`coverage` counts known points at that frame's hour and is
distinct from the top-level `weather_coverage`, which counts
ETA-matched weather (F11). Frame risk is display data only; the
recommendation always uses ETA-matched checkpoint risk, never
slider-hour risk.

Response byte budget (F09): the compact-JSON response is enforced
to ≤ 4,000,000 bytes (`PLAN_MAX_RESPONSE_BYTES`). The earlier audit scenarios
(3×1000 mi @10 mi = 303 checkpoints; 1×2500 mi @10 mi = 251)
serialize to ~0.52 MB / ~0.43 MB after normalization (previously
5.69 MB / 4.73 MB). Exceeding the budget returns an explicit
`response_too_large` error — checkpoints are never silently
dropped.

Recommendation wording (F04): when any compared route is a
car-profile route, `recommendation_reason` states that the
recommendation is a weather-based preference only and truck
restrictions were not verified for car-profile routes. Mixed
ORS-truck + OSRM supplementation is kept but labeled per route.

Deadline (F08): one 50 s monotonic budget (`PLAN_DEADLINE_SECONDS`,
2 s reserve) bounds geocoding, routing/fallback and weather.
`Retry-After` (seconds or HTTP-date) is never shortened; when it
exceeds the remaining budget the error carries
`retry_after_seconds` instead of retrying early. Each provider
attempt has a watchdog deadline for registered sockets, including
response headers and compressed body download, plus explicit
decompression (T1/D23). DNS and connect/TLS setup before socket
registration are not fully controlled by that watchdog; see
[limitations](LIMITATIONS.md). The plan pipeline checks the budget
between stages and before serialization — exhaustion there
returns 504 `deadline_exceeded`. Weather batches are
partial-success (F10): a failed batch makes only its locations
Unknown, with an accurate warning.

The response tables describe the current schema. Complete pipeline
fixtures live in `backend/tests/test_planning.py`; live response
observations belong in [test evidence](E2E_EVIDENCE.md) with their
revision and inputs, because forecasts and route counts change.

Recommendation (Phase 6): eligible routes are ranked
lexicographically — fewest Severe miles, then fewest High miles,
then lowest average risk, then shortest travel time.
`recommended_route_id` is null (with a postpone/replan
`recommendation_reason`) when every route is ineligible. The reason
is generated from the actual per-route numbers, never static text.

Weather matching (Open-Meteo): wind/gusts are instantaneous and
linearly interpolated between hours; rain/snowfall are preceding-hour
accumulations matched to the first stamp at/after the ETA; rain rate
= rain + showers (disjoint components). See docs/DECISIONS.md D8.

Risk levels: `low`, `moderate`, `high`, `severe`, `no_travel`, `unknown`.

### Errors

All errors are structured (`code` + `message`, or `code` + `fields`
for validation). Stack traces are never returned.

| Status | Code | When |
|---|---|---|
| 400 | `validation_error` | Missing/invalid fields (per-field messages) |
| 400 | `parse_error` | Malformed JSON body (F15; DRF status preserved, planning never runs) |
| 413 | `request_too_large` | Request body over the 1 MiB limit (F15; planning never runs) |
| 415 | `unsupported_media_type` | Non-JSON/form content type, e.g. XML (F15; planning never runs) |
| 400 | `too_many_checkpoints` | Route would exceed the per-route checkpoint cap (500); use a larger interval — checkpoints are never silently reduced |
| 400 | `response_too_large` | Response would exceed the 4,000,000-byte budget (F09); use a larger interval — checkpoints are never silently dropped |
| 404 | `no_route_found` | Provider found no road route between the selected locations; check the endpoints and try connected roads |
| 404 | `point_not_routable` | Provider could not match a selected point to a drivable road; move it nearer a road or choose a nearby address |
| 404 | `place_not_found` | A text place name matched nothing |
| 502 | `provider_timeout` | Routing/geocoding provider timed out, or the 50 s request deadline was exhausted during a provider call (F08) |
| 504 | `deadline_exceeded` | The 50 s request budget was exhausted between pipeline stages / before serialization (R2) |
| 502 | `rate_limited` | Provider rate limit; includes `retry_after_seconds` when the provider's `Retry-After` exceeded the remaining budget (never retried early, F08) |
| 502 | `auth_failed` | Routing or geocoding provider rejected the API key (401/403) |
| 502 | `provider_error` | Other routing provider failure (bad response, unreachable) |
| 502 | `geocoding_error` | Other geocoding provider failure or invalid/missing geocoding configuration |
| 500 | `internal_error` | Unexpected server error (includes `request_id` for log correlation; no details or payload leaked) |

Incomplete forecast is deliberately NOT an HTTP error: the plan
request succeeds with Unknown checkpoints, coverage reporting, and
the affected routes marked ineligible (D4).

The location-specific errors above describe recognized provider
responses. Unknown/malformed responses and service failures keep their
provider-error classification. An ORS failure can still fall back to
OSRM; if that succeeds, the returned route retains its car-profile
disclosure instead of becoming an HTTP error.

The planning pipeline uses real routing and weather services. Provider
shortfalls and missing forecast hours appear as warnings and Unknown
checkpoints. Per-point ETAs are proportional estimates from route
distance and duration (`timing_is_estimate: true`). See
[algorithms](ALGORITHMS.md), [live evidence](E2E_EVIDENCE.md) and
[deployment configuration](VERCEL_DEPLOY.md) for their respective scope.
