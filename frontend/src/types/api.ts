// Shared types mirroring docs/API.md (final response shape, Phases 3-6).
// The frontend never computes risk; it only renders backend results.

export type RiskLevel =
  | 'low'
  | 'moderate'
  | 'high'
  | 'severe'
  | 'no_travel'
  | 'unknown'

export interface Weather {
  wind_mph: number
  wind_gusts_mph: number | null
  rain_in_hr: number
  snow_in_hr: number
  weather_code: number | null
}

export interface Risk {
  level: RiskLevel
  score: number | null
  reasons: string[]
}

export interface Checkpoint {
  distance_miles: number
  lat: number
  lon: number
  eta: string
  eta_local: string
  weather: Weather | null
  weather_unknown: boolean
  risk: Risk
}

export interface WeatherCoverage {
  known: number
  total: number
  ratio: number
}

export interface RiskMiles {
  low: number
  moderate: number
  high: number
  severe: number
  no_travel: number
  unknown: number
}

export interface RouteOption {
  id: string
  geometry: [number, number][]
  distance_miles: number
  duration_seconds: number
  eta: string
  eta_local: string
  provider: string
  // F04: vehicle model that produced this route, e.g.
  // 'truck (driving-hgv)' (OpenRouteService) or 'car' (OSRM demo).
  vehicle_profile: string
  timing_is_estimate: boolean
  limitations: string[]
  checkpoints: Checkpoint[]
  weather_coverage: WeatherCoverage
  risk_miles: RiskMiles
  average_risk: number | null
  average_risk_known_miles: number
  average_risk_coverage_ratio: number | null
  eligible: boolean
  eligibility_reasons: string[]
}

// Decoded forecast point (locations joined with frame values in
// utils/forecast.ts) — the shape the heatmap consumes.
export interface ForecastPoint {
  route_id: string
  checkpoint_index: number
  distance_miles: number
  lat: number
  lon: number
  weather: Weather | null
  risk: Risk
}

// F09: checkpoint locations are sent once; frames carry compact
// values aligned by index with forecast_locations.
export interface ForecastLocation {
  route_id: string
  checkpoint_index: number
  distance_miles: number
  lat: number
  lon: number
}

// [wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code,
//  risk_score] — see PlanResponse.forecast_value_fields. null entry
// = Unknown (no forecast for that hour).
export type ForecastValue =
  | [number, number | null, number, number, number | null, number | null]
  | null

export interface ForecastFrame {
  hour_offset: number
  time: string
  time_local: string
  // F11: coverage of THIS frame's hour, distinct from the plan-level
  // ETA coverage (PlanResponse.weather_coverage).
  coverage: WeatherCoverage
  values: ForecastValue[]
}

export interface Place {
  name: string
  lat: number
  lon: number
}

export interface PlanResponse {
  request_id: string
  origin: Place
  destination: Place
  departure_at: string
  departure_at_local: string
  departure_timezone: string
  load_lb: number
  sampling_interval_miles: number
  routes: RouteOption[]
  recommended_route_id: string | null
  // Optional during rolling deployments; the backend owns ranking and its explanation.
  recommendation_summary?: string
  recommendation_reason: string
  forecast_reference_time: string
  // F09: locations once + field legend for the compact frame values.
  forecast_locations: ForecastLocation[]
  forecast_value_fields: string[]
  forecast_frames: ForecastFrame[]
  weather_coverage: WeatherCoverage
  warnings: string[]
  // F04: routing lists every provider actually used.
  data_sources: { routing: string[]; geocoding: string; weather: string }
}

export interface GeocodeCandidate {
  name: string
  city: string | null
  state: string | null
  country: string | null
  lat: number
  lon: number
}

export interface GeocodeResponse {
  query: string
  provider?: string
  candidates: GeocodeCandidate[]
}

export type PlaceInputValue = string | { lat: number; lon: number; name?: string }

export interface PlanRequest {
  origin: PlaceInputValue
  destination: PlaceInputValue
  departure_at: string
  departure_timezone?: string
  load_lb: number
  sampling_interval_miles: number
}

export class ApiError extends Error {
  code: string
  fields?: Record<string, string>

  constructor(code: string, message: string, fields?: Record<string, string>) {
    super(message)
    this.code = code
    this.fields = fields
  }
}
