# API Contract — RouteShield

Base path: `/api/v1/`. All bodies are JSON. Errors are structured:
`{"error": {"code": "<code>", "message": "<text>"}}` or, for validation,
`{"error": {"code": "validation_error", "fields": {"<field>": "<msg>"}}}`.

## GET /api/v1/health/

Liveness probe.

Response `200`:

```json
{"status": "ok"}
```

## GET /api/v1/geocode/?q=Dallas

Candidate places for a text query (Nominatim/OpenStreetMap), so the
user can pick the right city when names collide.

Response `200`:

```json
{"query": "Dallas", "candidates": [{"name": "Dallas, Dallas County, Texas, United States", "city": "Dallas", "state": "Texas", "country": "United States", "lat": 32.7762719, "lon": -96.7968559}]}
```

## POST /api/v1/plan/

Plan a trip: generate 3 routes, sample weather at checkpoints, score
risk, and recommend the safest route.

### Request

| Field | Type | Required | Notes |
|---|---|---|---|
| `origin` | string or `{lat, lon}` | yes | Place name (geocoded by backend) or explicit coordinates |
| `destination` | string or `{lat, lon}` | yes | Place name or explicit coordinates |
| `departure_at` | string (ISO 8601) | yes | Departure date/time; offset-aware or naive (see `departure_timezone`) |
| `departure_timezone` | string (IANA name) | no | Interprets a naive `departure_at` and drives `*_local` display fields; invalid names → 400. Computation is always UTC |
| `load_lb` | number | yes | Load weight in pounds, > 0 |
| `sampling_interval_miles` | number | no (default 25) | One of 10, 25, 50 |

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

### Response `200` (target shape, implemented in Phases 3–6)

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
| `forecast_frames` | array | 49 hourly frames (0–48h from reference) for the heatmap slider (below) |
| `weather_coverage` | object | `{known, total, ratio}` across all checkpoints |
| `warnings` | array of string | e.g. fewer than 3 routes, partial coverage |
| `data_sources` | object | Provider names used for routing/weather |

Each route object:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Route id |
| `geometry` | array | `[lat, lon]` points along the route |
| `distance_miles` | number | Total distance |
| `duration_seconds` | number | Estimated travel time |
| `eta` | string | Estimated arrival, UTC (ISO 8601) |
| `eta_local` | string | Estimated arrival in `departure_timezone` |
| `provider` | string | Routing provider used |
| `timing_is_estimate` | boolean | True when per-point ETAs are proportional estimates |
| `limitations` | array of string | Provider limitations |
| `checkpoints` | array | Checkpoint objects (below) |
| `weather_coverage` | object | `{known, total, ratio}` for this route |
| `risk_miles` | object \| null | Miles per level: low/moderate/high/severe/no_travel/unknown (Phase 5) |
| `average_risk` | number \| null | Distance-weighted average risk score (Phase 5) |
| `eligible` | boolean \| null | False if any No Travel checkpoint or incomplete data (Phase 5/6) |

Each checkpoint object:

| Field | Type | Notes |
|---|---|---|
| `distance_miles` | number | Distance along the route (provider scale) |
| `lat`, `lon` | number | Interpolated on the route geometry |
| `eta` | string | Estimated arrival at this checkpoint, UTC |
| `eta_local` | string | Same instant in `departure_timezone` |
| `weather` | object \| null | `{wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code}` matched to the ETA; null = Unknown (never 0) |
| `weather_unknown` | boolean | True when `weather` is null |

Each forecast frame: `{hour_offset (0–48), time (UTC), time_local,
points: [{route_id, checkpoint_index, distance_miles, lat, lon,
weather|null}]}` — every checkpoint's weather at that hour, so the
Phase 7 slider/heatmap needs no further API calls. Recommendation
(Phase 6) always uses ETA-matched weather, never slider-hour weather.

Weather matching (Open-Meteo): wind/gusts are instantaneous and
linearly interpolated between hours; rain/snowfall are preceding-hour
accumulations matched to the first stamp at/after the ETA; rain rate
= rain + showers (disjoint components). See docs/DECISIONS.md D8.

Risk levels: `low`, `moderate`, `high`, `severe`, `no_travel`, `unknown`.

### Errors

| Status | Code | When |
|---|---|---|
| 400 | `validation_error` | Missing/invalid fields (per-field messages) |
| 404 | `no_route_found` / `place_not_found` | Provider returned no route, or a place name matched nothing |
| 502 | `provider_error` / `rate_limited` / `auth_failed` | Routing/geocoding provider failure |

Phase 4 status: `POST /api/v1/plan/` geocodes, fetches real routes
(OSRM demo by default; OpenRouteService `driving-hgv` when
`ROUTING_API_KEY` is set), dedupes near-identical routes, samples
checkpoints every 10/25/50 miles along each route with ETAs, and
attaches ETA-matched Open-Meteo weather plus 49 forecast frames.
Routes and weather are never fabricated: provider shortfalls and
missing forecasts surface as warnings and Unknown checkpoints. Risk
fields and the recommendation are Phases 5–6 and are returned as null
with an explicit warning until then. Per-point ETAs are estimated
proportionally to distance (`timing_is_estimate: true`).
