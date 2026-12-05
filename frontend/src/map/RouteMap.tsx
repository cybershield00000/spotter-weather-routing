import { memo, useEffect, useMemo } from 'react'
import L from 'leaflet'
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from 'react-leaflet'
import type { Checkpoint, ForecastPoint, PlanResponse, RouteOption } from '../types/api'
import {
  RISK_COLORS,
  RISK_LABELS,
  formatLocalDateTime,
  formatMiles,
  formatNumber,
  providerLabel,
  routeColor,
  routeLabel,
} from '../utils/format'
import HeatmapLayer, { type HeatmapMetric } from './HeatmapLayer'

interface RouteMapProps {
  plan: PlanResponse | null
  selectedRouteId: string | null
  onSelectRoute: (routeId: string) => void
  heatmapPoints: ForecastPoint[]
  heatmapMetric: HeatmapMetric
  showHeatmap: boolean
  // F12: plan belongs to earlier inputs; popups must say so.
  stale?: boolean
}

const US_CENTER: [number, number] = [39.5, -98.35]

// F13: Leaflet must recompute its size when the layout bounds the
// map container (desktop viewport-height app area, window resizes,
// sidebar content changes). Without this the tile grid and heatmap
// canvas keep stale dimensions.
function MapResizeWatcher() {
  const map = useMap()
  useEffect(() => {
    const container = map.getContainer()
    const observer = new ResizeObserver(() => map.invalidateSize())
    observer.observe(container)
    return () => observer.disconnect()
  }, [map])
  return null
}

// Keeps the map fitted to the current routes without recreating it.
function FitBounds({ plan }: { plan: PlanResponse | null }) {
  const map = useMap()
  useEffect(() => {
    if (!plan || plan.routes.length === 0) return
    const bounds = L.latLngBounds(
      plan.routes.flatMap((route) => route.geometry),
    )
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [32, 32] })
    }
  }, [map, plan])
  return null
}

function CheckpointPopup({
  checkpoint,
  loadLb,
  timezone,
  route,
  routeIndex,
  stale,
}: {
  checkpoint: Checkpoint
  loadLb: number
  timezone: string
  route: RouteOption
  routeIndex: number
  stale: boolean
}) {
  const weather = checkpoint.weather
  return (
    <div className="checkpoint-popup">
      <strong>
        {routeLabel(routeIndex)} checkpoint at {formatMiles(checkpoint.distance_miles)}
      </strong>
      {stale && (
        <p className="popup-stale">
          Previous result — not recalculated for current inputs.
        </p>
      )}
      <dl>
        <div>
          <dt>Route</dt>
          <dd>
            {providerLabel(route.provider)} · {route.vehicle_profile}
            {route.timing_is_estimate ? ' · timing estimated' : ''}
          </dd>
        </div>
        <div>
          <dt>ETA</dt>
          <dd>{formatLocalDateTime(checkpoint.eta_local, timezone)}</dd>
        </div>
        <div>
          <dt>Risk</dt>
          <dd>{RISK_LABELS[checkpoint.risk.level]}</dd>
        </div>
        <div>
          <dt>Wind</dt>
          <dd>{weather ? `${formatNumber(weather.wind_mph)} mph` : 'Unknown'}</dd>
        </div>
        <div>
          <dt>Rain</dt>
          <dd>{weather ? `${formatNumber(weather.rain_in_hr, 2)} in/hr` : 'Unknown'}</dd>
        </div>
        <div>
          <dt>Snow</dt>
          <dd>{weather ? `${formatNumber(weather.snow_in_hr, 2)} in/hr` : 'Unknown'}</dd>
        </div>
        <div>
          <dt>Load</dt>
          <dd>{loadLb.toLocaleString()} lb</dd>
        </div>
      </dl>
      {checkpoint.risk.reasons.length > 0 && (
        <p className="popup-reasons">{checkpoint.risk.reasons.join(' ')}</p>
      )}
    </div>
  )
}

/**
 * Interactive Leaflet map (tasks 065-067): OSM standard tiles with
 * attribution, zoom controls, real route polylines (identity colors),
 * risk-colored checkpoint markers with detail popups, and the canvas
 * weather heatmap. Memoized so slider moves only update the heatmap
 * layer, not the whole map (task 074).
 */
function RouteMap({
  plan,
  selectedRouteId,
  onSelectRoute,
  heatmapPoints,
  heatmapMetric,
  showHeatmap,
  stale = false,
}: RouteMapProps) {
  const selectedIndex = useMemo(() => {
    if (!plan) return -1
    return plan.routes.findIndex((route) => route.id === selectedRouteId)
  }, [plan, selectedRouteId])

  return (
    <MapContainer
      center={US_CENTER}
      zoom={4}
      preferCanvas
      className="route-map"
      aria-label="Interactive route map"
    >
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        maxZoom={19}
      />
      <MapResizeWatcher />
      <FitBounds plan={plan} />
      {plan && (
        <HeatmapLayer
          points={heatmapPoints}
          metric={heatmapMetric}
          visible={showHeatmap}
        />
      )}
      {plan?.routes.map((route, index) => {
        const selected = index === selectedIndex
        const recommended = route.id === plan.recommended_route_id
        return (
          <Polyline
            key={route.id}
            positions={route.geometry}
            pathOptions={{
              color: routeColor(index),
              weight: selected ? 6 : 4,
              opacity: selected ? 1 : 0.65,
              dashArray: recommended && !selected ? '10 6' : undefined,
            }}
            eventHandlers={{ click: () => onSelectRoute(route.id) }}
          >
            <Popup>
              {routeLabel(index)} — {formatMiles(route.distance_miles)}
              {recommended
                ? stale
                  ? ' (Recommended — previous result)'
                  : ' (Recommended)'
                : ''}
              <br />
              {providerLabel(route.provider)} · {route.vehicle_profile}
              {stale && (
                <>
                  <br />
                  Previous result — not recalculated for current inputs.
                </>
              )}
            </Popup>
          </Polyline>
        )
      })}
      {/* Selected route's markers render last so they win clicks at
          shared endpoints (re-audit secondary usability note). */}
      {plan?.routes
        .map((route, index) => ({ route, index }))
        .sort(
          (a, b) =>
            Number(a.index === selectedIndex) - Number(b.index === selectedIndex),
        )
        .flatMap(({ route, index }) =>
        route.checkpoints.map((checkpoint, cpIndex) => {
          const selected = index === selectedIndex
          return (
            <CircleMarker
              key={`${route.id}-${cpIndex}`}
              center={[checkpoint.lat, checkpoint.lon]}
              radius={selected ? 7 : 5}
              pathOptions={{
                color: '#ffffff',
                weight: 1.5,
                fillColor: RISK_COLORS[checkpoint.risk.level],
                fillOpacity: selected ? 0.95 : 0.6,
              }}
            >
              <Popup>
                <CheckpointPopup
                  checkpoint={checkpoint}
                  loadLb={plan.load_lb}
                  timezone={plan.departure_timezone}
                  route={route}
                  routeIndex={index}
                  stale={stale}
                />
              </Popup>
            </CircleMarker>
          )
        }),
      )}
    </MapContainer>
  )
}

export default memo(RouteMap)
