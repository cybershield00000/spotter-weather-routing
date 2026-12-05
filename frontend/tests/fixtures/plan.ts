import type { PlanResponse, RouteOption } from '../../src/types/api'

export function routeFixture(id: string, overrides: Partial<RouteOption> = {}): RouteOption {
  return {
    id,
    geometry: [[32.777, -96.797], [32.75, -97.33]],
    distance_miles: 32,
    duration_seconds: 2400,
    eta: '2026-12-06T14:40:00Z',
    eta_local: '2026-12-06T08:40:00-06:00',
    provider: 'openrouteservice',
    vehicle_profile: 'truck (driving-hgv)',
    timing_is_estimate: true,
    limitations: ['Arrival times are estimates.'],
    checkpoints: [],
    weather_coverage: { known: 2, total: 2, ratio: 1 },
    risk_miles: { low: 32, moderate: 0, high: 0, severe: 0, no_travel: 0, unknown: 0 },
    average_risk: 0,
    average_risk_known_miles: 32,
    average_risk_coverage_ratio: 1,
    eligible: true,
    eligibility_reasons: [],
    ...overrides,
  }
}

export function planFixture(overrides: Partial<PlanResponse> = {}): PlanResponse {
  return {
    request_id: 'result-flow-fixture',
    origin: { name: 'Dallas', lat: 32.777, lon: -96.797 },
    destination: { name: 'Fort Worth', lat: 32.75, lon: -97.33 },
    departure_at: '2026-12-06T14:00:00Z',
    departure_at_local: '2026-12-06T08:00:00-06:00',
    departure_timezone: 'America/Chicago',
    load_lb: 20000,
    sampling_interval_miles: 25,
    routes: [routeFixture('route-1'), routeFixture('route-2'), routeFixture('route-3')],
    recommended_route_id: 'route-1',
    recommendation_summary: 'Route A wins on shortest travel time.',
    recommendation_reason: 'The complete comparison is supplied by the backend.',
    forecast_reference_time: '2026-12-06T14:00:00Z',
    forecast_locations: [],
    forecast_value_fields: [],
    forecast_frames: [],
    weather_coverage: { known: 6, total: 6, ratio: 1 },
    warnings: ['Checkpoint arrival times are estimates.'],
    data_sources: { routing: ['openrouteservice'], geocoding: 'nominatim', weather: 'open-meteo' },
    ...overrides,
  }
}
