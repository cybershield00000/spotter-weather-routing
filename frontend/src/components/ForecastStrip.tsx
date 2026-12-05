import type { ForecastFrame } from '../types/api'
import type { HeatmapMetric } from '../map/HeatmapLayer'
import { formatLocalDateTime } from '../utils/format'

interface ForecastStripProps {
  frames: ForecastFrame[]
  frameIndex: number
  onFrameChange: (index: number) => void
  metric: HeatmapMetric
  onMetricChange: (metric: HeatmapMetric) => void
  showHeatmap: boolean
  onToggleHeatmap: (show: boolean) => void
  // F03: trip timezone (plan.departure_timezone) for all displayed times.
  timezone: string
}

const METRIC_LABELS: Record<HeatmapMetric, string> = {
  risk: 'Combined risk',
  wind: 'Wind',
  rain: 'Rain',
  snow: 'Snow',
}

const METRIC_LEGEND: Record<HeatmapMetric, { low: string; high: string }> = {
  risk: { low: 'Low risk', high: 'No Travel' },
  wind: { low: '0 mph', high: '55+ mph' },
  rain: { low: '0 in/hr', high: '1+ in/hr' },
  snow: { low: '0 in/hr', high: '3+ in/hr' },
}

/**
 * Forecast strip (tasks 069-070): metric selector, heatmap legend and
 * the 0-48h slider. The slider only re-renders preloaded forecast
 * frames locally; it never calls the API and never changes the
 * recommendation (which is based on arrival-time weather).
 */
export default function ForecastStrip({
  frames,
  frameIndex,
  onFrameChange,
  metric,
  onMetricChange,
  showHeatmap,
  onToggleHeatmap,
  timezone,
}: ForecastStripProps) {
  const frame = frames[frameIndex]
  const legend = METRIC_LEGEND[metric]
  // F11: coverage of the displayed hour, labeled separately from the
  // arrival-time (ETA) coverage shown with the route results.
  const frameCoverage = frame?.coverage
  const frameCoveragePercent =
    frameCoverage && frameCoverage.total > 0
      ? Math.round((frameCoverage.known / frameCoverage.total) * 100)
      : null
  const frameHasNoData = frameCoverage !== undefined && frameCoverage.known === 0
  const framePartial =
    frameCoverage !== undefined &&
    frameCoverage.known > 0 &&
    frameCoverage.known < frameCoverage.total
  return (
    <section className="forecast-strip" aria-label="Weather forecast heatmap controls">
      <div className="forecast-controls">
        <label className="heatmap-toggle">
          <input
            type="checkbox"
            checked={showHeatmap}
            onChange={(e) => onToggleHeatmap(e.target.checked)}
          />
          Weather heatmap
        </label>
        <div className="field inline-field">
          <label htmlFor="heatmap-metric">Heatmap metric</label>
          <select
            id="heatmap-metric"
            value={metric}
            disabled={!showHeatmap}
            onChange={(e) => onMetricChange(e.target.value as HeatmapMetric)}
          >
            {(Object.keys(METRIC_LABELS) as HeatmapMetric[]).map((key) => (
              <option key={key} value={key}>
                {METRIC_LABELS[key]}
              </option>
            ))}
          </select>
        </div>
        <div className="heatmap-legend" aria-label={`Heatmap legend: ${legend.low} to ${legend.high}; gray marker means Unknown (no forecast for the displayed hour)`}>
          <span>{legend.low}</span>
          <span className="legend-gradient" aria-hidden="true" />
          <span>{legend.high}</span>
          <span className="legend-unknown" aria-hidden="true">?</span>
          <span>Unknown</span>
        </div>
      </div>
      <div className="forecast-slider-row">
        <label htmlFor="forecast-slider">
          Forecast time:{' '}
          <strong>
            {frame
              ? `+${frame.hour_offset}h — ${formatLocalDateTime(frame.time_local, timezone)}`
              : '—'}
          </strong>
        </label>
        <input
          id="forecast-slider"
          type="range"
          min={0}
          max={Math.max(frames.length - 1, 0)}
          step={1}
          value={frameIndex}
          aria-valuetext={
            frame
              ? `${frame.hour_offset} hours after departure reference, ${formatLocalDateTime(frame.time_local, timezone)}`
              : undefined
          }
          onChange={(e) => onFrameChange(Number(e.target.value))}
        />
        <span className="slider-scale" aria-hidden="true">
          <span>0h</span>
          <span>24h</span>
          <span>48h</span>
        </span>
      </div>
      {frameCoverage && (
        <p className="frame-coverage" role="status">
          Displayed-hour forecast coverage: {frameCoverage.known} of{' '}
          {frameCoverage.total} checkpoints
          {frameCoveragePercent !== null ? ` (${frameCoveragePercent}%)` : ''}.
          This is separate from the arrival-time (ETA) coverage shown with
          the route results.
        </p>
      )}
      {frameHasNoData && (
        <p className="frame-no-data" role="alert">
          No forecast data for this hour — the heatmap has nothing to show
          and every checkpoint is Unknown at this time. This does not
          change the route recommendation, which is based on
          arrival-time weather.
        </p>
      )}
      {framePartial && (
        <p className="frame-no-data" role="status">
          Some checkpoints have no forecast for this hour; they appear as
          gray &quot;?&quot; markers (Unknown — not Low risk).
        </p>
      )}
      <p className="forecast-note">
        Heatmap shows approximated corridor samples: forecast weather at
        the selected hour at each checkpoint along the trip corridors
        (shared locations aggregated; the blend between neighboring
        checkpoints is a visual estimate, not a full-area forecast). The
        route recommendation is based on weather at each checkpoint&apos;s
        arrival time and does not change when this slider moves.
      </p>
    </section>
  )
}
