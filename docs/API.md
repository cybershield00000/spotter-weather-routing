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

## POST /api/v1/plan/

Plan a trip: generate 3 routes, sample weather at checkpoints, score
risk, and recommend the safest route.

### Request

| Field | Type | Required | Notes |
|---|---|---|---|
| `origin` | string | yes | Place name/address, geocoded by backend |
| `destination` | string | yes | Place name/address |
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
| 404 | `no_route_found` | Provider returned no route (Phase 3+) |
| 502 | `provider_error` | Routing/weather provider failure (Phase 3+) |
| 501 | `not_implemented` | **Current Phase 2 stub**: input is valid but planning is not built yet |

The Phase 2 stub validates the request shape and returns `501` for
valid input. It never returns fabricated route data.
