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
| `departure_at` | string (ISO 8601) | yes | Departure date/time |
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
| `departure_at` | string | Echoed departure (ISO 8601) |
| `load_lb` | number | Echoed load weight |
| `sampling_interval_miles` | number | Interval used |
| `routes` | array | Route objects (below) |
| `recommended_route_id` | string \| null | Null when no route is safe |
| `recommendation_reason` | string | Human-readable, data-derived |
| `forecast_reference_time` | string | Forecast issue/reference time |
| `forecast_frames` | array | 49 hourly frames (0–48h) for the heatmap slider |
| `warnings` | array of string | e.g. fewer than 3 routes, partial coverage |
| `data_sources` | object | Provider names used for routing/weather |

Each route object:

| Field | Type | Notes |
|---|---|---|
| `id` | string | Route id |
| `geometry` | array | `[lat, lon]` points along the route |
| `distance_miles` | number | Total distance |
| `duration_seconds` | number | Estimated travel time |
| `eta` | string | Estimated arrival (ISO 8601) |
| `checkpoints` | array | `{distance_miles, lat, lon, eta, wind_mph, rain_in_hr, snow_in_hr, risk_level, risk_reason}` |
| `risk_miles` | object | Miles per level: low/moderate/high/severe/no_travel/unknown |
| `average_risk` | number | Distance-weighted average risk score |
| `eligible` | boolean | False if any No Travel checkpoint or incomplete data |

Risk levels: `low`, `moderate`, `high`, `severe`, `no_travel`, `unknown`.

### Errors

| Status | Code | When |
|---|---|---|
| 400 | `validation_error` | Missing/invalid fields (per-field messages) |
| 404 | `no_route_found` / `place_not_found` | Provider returned no route, or a place name matched nothing |
| 502 | `provider_error` / `rate_limited` / `auth_failed` | Routing/geocoding provider failure |

Phase 3 status: `POST /api/v1/plan/` geocodes, fetches real routes
(OSRM demo by default; OpenRouteService `driving-hgv` when
`ROUTING_API_KEY` is set), dedupes near-identical routes, and returns
the actual route count with a warning when fewer than 3 distinct
routes exist. Routes are never fabricated. Weather checkpoints, risk
fields, and the recommendation are Phases 4–6 and are returned as
null/empty with an explicit warning until then. Per-point ETAs are
estimated proportionally to distance (`timing_is_estimate: true`).
