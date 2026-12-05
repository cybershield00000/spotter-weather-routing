import type {
  ForecastPoint,
  PlanResponse,
  RiskLevel,
  Weather,
} from '../types/api'

// F09: decode one normalized forecast frame into heatmap points by
// joining the once-sent forecast_locations with the frame's compact
// values ([wind, gusts, rain, snow, code, risk_score], null =
// Unknown). Risk level is derived from the score; frame reasons are
// not sent (they live on the ETA checkpoints) so reasons stay empty.
const SCORE_LEVELS: RiskLevel[] = ['low', 'moderate', 'high', 'severe', 'no_travel']

export function framePoints(plan: PlanResponse, frameIndex: number): ForecastPoint[] {
  const frame = plan.forecast_frames[frameIndex]
  if (!frame) return []
  return plan.forecast_locations.map((location, index) => {
    const value = frame.values[index] ?? null
    let weather: Weather | null = null
    let level: RiskLevel = 'unknown'
    let score: number | null = null
    if (value !== null) {
      const [wind, gusts, rain, snow, code, riskScore] = value
      weather = {
        wind_mph: wind,
        wind_gusts_mph: gusts,
        rain_in_hr: rain,
        snow_in_hr: snow,
        weather_code: code,
      }
      score = riskScore
      level = riskScore === null ? 'unknown' : (SCORE_LEVELS[riskScore] ?? 'unknown')
    }
    return {
      route_id: location.route_id,
      checkpoint_index: location.checkpoint_index,
      distance_miles: location.distance_miles,
      lat: location.lat,
      lon: location.lon,
      weather,
      risk: { level, score, reasons: [] },
    }
  })
}
