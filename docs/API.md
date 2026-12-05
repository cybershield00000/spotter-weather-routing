# API Contract — RouteShield

Base path: `/api/v1/`. All bodies are JSON. Errors are structured:
`{"error": {"code": "<code>", "message": "<text>"}}` or, for validation,
`{"error": {"code": "validation_error", "fields": {"<field>": "<msg>"}}}`.

Verified against the implementation on 2026-12-05 (Phase 9).
Local base URL: `http://localhost:8000`. Hosted base URL:
`https://spotter-weather-routing-rho.vercel.app` (Vercel, same
origin for frontend + API); locally the frontend reads the API
base from `VITE_API_BASE_URL` at build time. No authentication is required; no API keys appear in
requests or responses. Request bodies are capped at 1 MB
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

Candidate places for a text query (Nominatim/OpenStreetMap), so the
user can pick the right city when names collide. `q` is required
and capped at 200 characters.

F07 (Nominatim public policy): the frontend searches **explicitly**
(Enter / Search button) — never autocomplete-on-typing, which the
public endpoint prohibits. The backend caches results per process
and serializes upstream calls at ≥1 s intervals. Honest limit:
cache and rate control are per-instance; multiple warm serverless
instances do not share them, so a hard global 1 req/s guarantee
would need a shared store or a different geocoder.

Response `200`:

```json
{"query": "Dallas", "candidates": [{"name": "Dallas, Dallas County, Texas, United States", "city": "Dallas", "state": "Texas", "country": "United States", "lat": 32.7762719, "lon": -96.7968559}]}
```

Errors: `400 validation_error` (missing/overlong `q`); `502` with
code `provider_timeout`, `rate_limited`, or `geocoding_error` when
the geocoding provider fails.

## POST /api/v1/plan/

Plan a trip: generate 3 routes, sample weather at checkpoints, score
risk, and recommend the safest route.

### Request

| Field | Type | Required | Notes |
|---|---|---|---|
| `origin` | string or `{lat, lon}` | yes | Place name (geocoded by backend, max 200 chars) or explicit coordinates (lat −90…90, lon −180…180) |
| `destination` | string or `{lat, lon}` | yes | Place name (max 200 chars) or explicit coordinates |
| `departure_at` | string (ISO 8601) | yes | Departure date/time; offset-aware or naive (see `departure_timezone`) |
| `departure_timezone` | string (IANA name) | no | Interprets a naive `departure_at` and drives `*_local` display fields; invalid names → 400. Computation is always UTC |
| `load_lb` | number | yes | Load weight in pounds, finite and > 0 (`NaN`/`Infinity` rejected) |
| `sampling_interval_miles` | number | no (default 25) | One of 10, 25, 50 |

Unknown extra fields are ignored. The server never fetches
user-supplied URLs; outbound calls go only to the fixed provider
base URLs (see `docs/SECURITY.md`).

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

### Response `200` (final shape, implemented in Phases 3–6)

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
| `recommended_route_id` | string \| null | Null when no route is safe |
| `recommendation_reason` | string | Human-readable, data-derived |
| `forecast_reference_time` | string | Frame-0 time: departure floored to the hour (UTC ISO 8601) |
| `forecast_locations` | array | Checkpoint locations/metadata, sent **once** (F09): `{route_id, checkpoint_index, distance_miles, lat, lon}` in flattened route order |
| `forecast_value_fields` | array | Field legend for compact frame values: `["wind_mph","wind_gusts_mph","rain_in_hr","snow_in_hr","weather_code","risk_score"]` |
| `forecast_frames` | array | 49 hourly frames (0–48h from reference) for the heatmap slider (below) |
| `weather_coverage` | object | `{known, total, ratio}` across all checkpoints |
| `warnings` | array of string | e.g. fewer than 3 routes, partial coverage |
| `data_sources` | object | Provider names used; `routing` is an **array of every routing provider actually used** (F04), `geocoding`/`weather` are strings |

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
| `limitations` | array of string | Provider limitations |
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
to ≤ 4,000,000 bytes (`PLAN_MAX_RESPONSE_BYTES`), safely under
Vercel's 4.5 MB non-streaming limit. The audit scenarios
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
attempt also has a total transport deadline covering connect,
response headers and compressed body download (watchdog socket
shutdown + explicit decompression, T1/D23), and the plan
pipeline checks the budget
between stages and before serialization — exhaustion there
returns 504 `deadline_exceeded`. Weather batches are
partial-success (F10): a failed batch makes only its locations
Unknown, with an accurate warning.

Trimmed response excerpt (geometry/checkpoints/frames elided;
values from the verified Dallas→Denver live run shape):

```json
{
  "request_id": "9f2c…",
  "origin": {"name": "Dallas, Dallas County, Texas, United States", "lat": 32.7762719, "lon": -96.7968559},
  "destination": {"name": "Denver, Colorado, United States", "lat": 39.7392364, "lon": -104.984862},
  "departure_at": "2026-12-06T14:00:00+00:00",
  "departure_at_local": "2026-12-06T08:00:00-06:00",
  "departure_timezone": "America/Chicago",
  "load_lb": 20000,
  "sampling_interval_miles": 50,
  "routes": [{
    "id": "route-1",
    "geometry": [[32.7767, -96.797], "…"],
    "distance_miles": 795.12,
    "duration_seconds": 51480.0,
    "eta": "2026-12-07T04:18:00+00:00",
    "eta_local": "2026-12-06T22:18:00-06:00",
    "provider": "osrm",
    "vehicle_profile": "car",
    "timing_is_estimate": true,
    "limitations": ["OSRM public demo: car profile only; …"],
    "checkpoints": [{
      "distance_miles": 0.0, "lat": 32.7767, "lon": -96.797,
      "eta": "2026-12-06T14:00:00+00:00", "eta_local": "2026-12-06T08:00:00-06:00",
      "weather": {"wind_mph": 12.05, "wind_gusts_mph": 23.4, "rain_in_hr": 0.0, "snow_in_hr": 0.0, "weather_code": 2},
      "weather_unknown": false,
      "risk": {"level": "low", "score": 0, "reasons": ["Wind 12.05 mph is Low.", "…"]}
    }],
    "weather_coverage": {"known": 17, "total": 17, "ratio": 1.0},
    "risk_miles": {"low": 795.12, "moderate": 0.0, "high": 0.0, "severe": 0.0, "no_travel": 0.0, "unknown": 0.0},
    "average_risk": 0.19,
    "average_risk_known_miles": 795.12,
    "average_risk_coverage_ratio": 1.0,
    "eligible": true,
    "eligibility_reasons": []
  }],
  "recommended_route_id": "route-2",
  "recommendation_reason": "Route route-2 is recommended: 0.00 severe miles, …",
  "forecast_reference_time": "2026-12-06T14:00:00+00:00",
  "forecast_locations": [{"route_id": "route-1", "checkpoint_index": 0, "distance_miles": 0.0, "lat": 32.7767, "lon": -96.797}],
  "forecast_value_fields": ["wind_mph", "wind_gusts_mph", "rain_in_hr", "snow_in_hr", "weather_code", "risk_score"],
  "forecast_frames": [{"hour_offset": 0, "time": "…", "time_local": "…", "coverage": {"known": 36, "total": 36, "ratio": 1.0}, "values": [[12.05, 23.4, 0.0, 0.0, 2, 0]]}],
  "weather_coverage": {"known": 36, "total": 36, "ratio": 1.0},
  "warnings": ["Routing provider returned 2 distinct route(s); 3 requested. …"],
  "data_sources": {"routing": ["osrm"], "geocoding": "nominatim", "weather": "open-meteo"}
}
```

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
| 404 | `no_route_found` / `place_not_found` | Provider returned no route, or a place name matched nothing |
| 502 | `provider_timeout` | Routing/geocoding provider timed out, or the 50 s request deadline was exhausted during a provider call (F08) |
| 504 | `deadline_exceeded` | The 50 s request budget was exhausted between pipeline stages / before serialization (R2) |
| 502 | `rate_limited` | Provider rate limit; includes `retry_after_seconds` when the provider's `Retry-After` exceeded the remaining budget (never retried early, F08) |
| 502 | `auth_failed` | Routing provider rejected the API key (401/403) |
| 502 | `provider_error` | Other routing provider failure (bad response, unreachable) |
| 502 | `geocoding_error` | Other geocoding provider failure (bad response, unreachable) |
| 500 | `internal_error` | Unexpected server error (includes `request_id` for log correlation; no details or payload leaked) |

Incomplete forecast is deliberately NOT an HTTP error: the plan
request succeeds with Unknown checkpoints, coverage reporting, and
the affected routes marked ineligible (D4).

Status (verified Phase 9, 2026-12-05): `POST /api/v1/plan/` runs
the full pipeline — geocode, real routes (OSRM demo by default;
OpenRouteService `driving-hgv` when `ROUTING_API_KEY` is set),
checkpoint sampling every 10/25/50 miles with ETAs, ETA-matched
Open-Meteo weather plus 49 forecast frames, pure-function risk
scoring (official thresholds + load rules), and lexicographic
recommendation. Routes and weather are never fabricated: provider
shortfalls and missing forecasts surface as warnings and Unknown
checkpoints. Per-point ETAs are estimated proportionally to
distance (`timing_is_estimate: true`). Live end-to-end evidence:
docs/E2E_EVIDENCE.md. Algorithms: docs/ALGORITHMS.md. Production
behavior (CORS, HTTPS, cold starts): docs/SECURITY.md, README
"Deployment".
