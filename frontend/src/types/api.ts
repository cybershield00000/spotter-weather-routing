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

export interface ForecastPoint {
  route_id: string
  checkpoint_index: number
  distance_miles: number
  lat: number
  lon: number
  weather: Weather | null
  risk: Risk
}

export interface ForecastFrame {
  hour_offset: number
  time: string
  time_local: string
  // F11: coverage of THIS frame's hour, distinct from the plan-level
  // ETA coverage (PlanResponse.weather_coverage).
  coverage: WeatherCoverage
  points: ForecastPoint[]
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
  recommendation_reason: string
  forecast_reference_time: string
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
  candidates: GeocodeCandidate[]
}

export type PlaceInputValue = string | { lat: number; lon: number }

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
