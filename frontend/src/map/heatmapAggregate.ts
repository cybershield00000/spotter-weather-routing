// F14: heatmap sample aggregation with a stable intensity rule.
//
// Routes share corridors (common origin/destination segments), so the
// same location can appear once per route. Drawing every sample as an
// overlapping translucent blob made the color at a location depend on
// how many routes passed through it and on draw order. Samples are
// therefore aggregated per location BEFORE drawing:
//
// - Location key: coordinates rounded to 6 decimals (~0.1 m), which
//   groups the identical checkpoint coordinates shared routes carry.
// - Intensity rule: MAX of the known samples at that location — the
//   conservative worst case, consistent with the backend's
//   "highest risk of the segment endpoints" policy. A known sample
//   always beats Unknown at the same location+hour (the forecast is
//   the same data; Unknown only survives when every sample there has
//   no forecast).
// - Output is sorted by location, so reordering the input points or
//   duplicating a route cannot change the aggregated result.
//
// Pure module (no Leaflet), unit-tested in
// frontend/tests/heatmap-aggregate.test.mjs.

export type HeatmapMetric = 'risk' | 'wind' | 'rain' | 'snow'

export interface HeatmapSample {
  lat: number
  lon: number
  weather: {
    wind_mph: number
    rain_in_hr: number
    snow_in_hr: number
  } | null
  risk: { score: number | null }
}

export interface AggregatedHeatmapPoint {
  lat: number
  lon: number
  /** Normalized 0..1 intensity, or null for Unknown (no forecast). */
  value: number | null
}

/**
 * Normalized intensity for one sample, against the official risk
 * thresholds: wind 55 mph, rain 1.0 in/hr, snow 3.0 in/hr, risk
 * score 4 (No Travel). null = Unknown (no forecast for the hour).
 */
export function sampleIntensity(
  point: HeatmapSample,
  metric: HeatmapMetric,
): number | null {
  if (metric === 'risk') {
    return point.risk.score === null ? null : point.risk.score / 4
  }
  if (!point.weather) return null
  switch (metric) {
    case 'wind':
      return Math.min(point.weather.wind_mph / 55, 1)
    case 'rain':
      return Math.min(point.weather.rain_in_hr / 1.0, 1)
    case 'snow':
      return Math.min(point.weather.snow_in_hr / 3.0, 1)
  }
}

export function aggregateHeatmapPoints(
  points: HeatmapSample[],
  metric: HeatmapMetric,
): AggregatedHeatmapPoint[] {
  const byLocation = new Map<string, AggregatedHeatmapPoint>()
  for (const point of points) {
    const key = `${point.lat.toFixed(6)},${point.lon.toFixed(6)}`
    const value = sampleIntensity(point, metric)
    const existing = byLocation.get(key)
    if (!existing) {
      byLocation.set(key, { lat: point.lat, lon: point.lon, value })
    } else if (existing.value === null) {
      existing.value = value
    } else if (value !== null) {
      existing.value = Math.max(existing.value, value)
    }
  }
  return [...byLocation.values()].sort(
    (a, b) => a.lat - b.lat || a.lon - b.lon,
  )
}
