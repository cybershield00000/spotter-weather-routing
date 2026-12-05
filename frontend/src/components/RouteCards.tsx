import type { PlanResponse, RouteOption } from '../types/api'
import {
  RISK_LABELS,
  formatDuration,
  formatLocalDateTime,
  formatMiles,
  providerLabel,
  routeColor,
  routeLabel,
} from '../utils/format'

interface RouteCardsProps {
  plan: PlanResponse
  selectedRouteId: string | null
  onSelect: (routeId: string) => void
  // F12: result belongs to earlier inputs (see App stale banner).
  stale?: boolean
}

function RouteCard({
  route,
  index,
  recommended,
  selected,
  timezone,
  stale,
  onSelect,
}: {
  route: RouteOption
  index: number
  recommended: boolean
  selected: boolean
  timezone: string
  stale: boolean
  onSelect: () => void
}) {
  const color = routeColor(index)
  const coveragePercent = Math.round(route.weather_coverage.ratio * 100)
  return (
    <button
      type="button"
      className={`route-card${selected ? ' selected' : ''}${recommended ? ' recommended' : ''}`}
      onClick={onSelect}
      aria-pressed={selected}
    >
      <span className="route-card-header">
        <span className="route-swatch" style={{ background: color }} aria-hidden="true" />
        <span className="route-name">{routeLabel(index)}</span>
        {recommended && (
          <span className="badge badge-recommended">
            {stale ? 'Recommended (previous result)' : 'Recommended'}
          </span>
        )}
        {!route.eligible && <span className="badge badge-ineligible">Not eligible</span>}
      </span>
      <span className="route-stats">
        <span>
          Distance <strong>{formatMiles(route.distance_miles)}</strong>
        </span>
        <span>
          Duration <strong>{formatDuration(route.duration_seconds)}</strong>
        </span>
        <span>
          Arrival <strong>{formatLocalDateTime(route.eta_local, timezone)}</strong>
        </span>
      </span>
      <span className="route-risk-miles">
        <span>
          {RISK_LABELS.high}: {formatMiles(route.risk_miles.high)}
        </span>
        <span>
          {RISK_LABELS.severe}: {formatMiles(route.risk_miles.severe)}
        </span>
        <span>
          {RISK_LABELS.no_travel}: {formatMiles(route.risk_miles.no_travel)}
        </span>
        <span>
          Unknown: {formatMiles(route.risk_miles.unknown)}
        </span>
      </span>
      <span className="route-meta">
        <span>
          Average risk:{' '}
          <strong>
            {route.average_risk === null
              ? 'Unknown'
              : route.average_risk.toFixed(2)}
          </strong>
        </span>
        <span>
          ETA weather coverage: <strong>{coveragePercent}%</strong>
        </span>
      </span>
      {/* F04: per-route provenance — provider, vehicle profile,
          timing model and limitations on every card. */}
      <span className="route-provenance">
        <span>
          Provider: <strong>{providerLabel(route.provider)}</strong>
        </span>
        <span>
          Vehicle profile: <strong>{route.vehicle_profile}</strong>
        </span>
        <span>
          Timing: <strong>{route.timing_is_estimate ? 'estimated' : 'provider'}</strong>
        </span>
      </span>
      {route.limitations.length > 0 && (
        <span className="route-limitations">{route.limitations.join(' ')}</span>
      )}
      {!route.eligible && route.eligibility_reasons.length > 0 && (
        <span className="route-ineligible-reasons">
          {route.eligibility_reasons.join(' ')}
        </span>
      )}
    </button>
  )
}

export default function RouteCards({ plan, selectedRouteId, onSelect, stale = false }: RouteCardsProps) {
  const recommendedIndex = plan.routes.findIndex(
    (route) => route.id === plan.recommended_route_id,
  )
  const hasCarProfileRoute = plan.routes.some(
    (route) => route.vehicle_profile === 'car',
  )
  const hasMissingWeather = plan.routes.some(
    (route) => route.weather_coverage.ratio < 1,
  )
  return (
    <section className="route-cards" aria-label="Route comparison">
      <h2>
        {plan.routes.length} route{plan.routes.length === 1 ? '' : 's'} found
      </h2>
      <p className="timezone-label">
        All times shown in {plan.departure_timezone}
      </p>
      {plan.recommended_route_id && recommendedIndex >= 0 ? (
        <p className="recommendation-summary">
          <strong>{routeLabel(recommendedIndex)}</strong> is recommended
          {stale ? ' (previous result)' : ''}. See its card for distance,
          duration, risk miles and coverage.
        </p>
      ) : (
        <p className="recommendation-reason no-safe-route" role="alert">
          No route is safe to recommend. {plan.recommendation_reason}
        </p>
      )}
      {hasCarProfileRoute && (
        <p className="route-disclosure" role="status">
          Includes car-profile route(s) (OSRM demo): truck restrictions
          were not verified for those routes.
        </p>
      )}
      {hasMissingWeather && (
        <p className="route-disclosure" role="status">
          Some routes have missing checkpoint weather (Unknown) and are
          not eligible for recommendation.
        </p>
      )}
      {plan.recommended_route_id && (
        <details className="recommendation-details">
          <summary>Why this recommendation?</summary>
          <p className="recommendation-reason">{plan.recommendation_reason}</p>
        </details>
      )}
      <div className="route-card-list">
        {plan.routes.map((route, index) => (
          <RouteCard
            key={route.id}
            route={route}
            index={index}
            recommended={route.id === plan.recommended_route_id}
            selected={route.id === selectedRouteId}
            timezone={plan.departure_timezone}
            stale={stale}
            onSelect={() => onSelect(route.id)}
          />
        ))}
      </div>
    </section>
  )
}
