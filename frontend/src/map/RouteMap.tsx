import { memo, useEffect, useMemo, useRef } from 'react'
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
import LocationSelectionLayer, { type LocationSelectionLayerProps } from './LocationSelectionLayer'

interface RouteMapProps extends Partial<LocationSelectionLayerProps> {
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
function FitBounds({ plan, picking }: { plan: PlanResponse | null; picking: boolean }) {
  const map = useMap()
  const seenPlanRef = useRef<PlanResponse | null>(null)
  useEffect(() => {
    if (seenPlanRef.current === plan) return
    seenPlanRef.current = plan
    // A pending result must not move a map being used for a newer location.
    // Mark it seen so closing the picker does not replay that old fit.
    if (picking || !plan || plan.routes.length === 0) return
    const bounds = L.latLngBounds(
      plan.routes.flatMap((route) => route.geometry),
    )
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [32, 32] })
    }
  }, [map, plan, picking])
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
  chosenPoints,
  pickingTarget = null,
  draftPoint = null,
  focusPoint = null,
  onChoosePoint,
  onCenterChange,
}: RouteMapProps) {
  const selectedIndex = useMemo(() => {
    if (!plan) return -1
    return plan.routes.findIndex((route) => route.id === selectedRouteId)
  }, [plan, selectedRouteId])

  // T3: JSX order does not reorder already-mounted Leaflet Canvas
  // layers — keyed react-leaflet layers stay mounted across
  // selection changes, so sorting the marker array only ever
  // ordered the first render. Keep layer refs and apply real
  // Leaflet ordering whenever the selection changes: selected
  // route's polyline first, then its checkpoint markers, so the
  // selected route's markers win clicks at shared endpoints.
  const polylineRefs = useRef(new Map<string, L.Polyline>())
  const markerRefs = useRef(new Map<string, L.CircleMarker>())
  useEffect(() => {
    if (!plan || selectedIndex < 0) return
    const route = plan.routes[selectedIndex]
    polylineRefs.current.get(route.id)?.bringToFront()
    route.checkpoints.forEach((_checkpoint, cpIndex) => {
      markerRefs.current.get(`${route.id}-${cpIndex}`)?.bringToFront()
    })
  }, [plan, selectedIndex])

  return (
    <MapContainer
      center={US_CENTER}
      zoom={4}
      preferCanvas
      id="trip-map"
      className="route-map"
      aria-label="Interactive route map"
    >
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        maxZoom={19}
      />
      <MapResizeWatcher />
      <FitBounds plan={plan} picking={pickingTarget !== null} />
      {chosenPoints && onChoosePoint && onCenterChange && (
        <LocationSelectionLayer
          chosenPoints={chosenPoints}
          pickingTarget={pickingTarget}
          draftPoint={draftPoint}
          focusPoint={focusPoint}
          onChoosePoint={onChoosePoint}
          onCenterChange={onCenterChange}
        />
      )}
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
            ref={(layer) => {
              if (layer) polylineRefs.current.set(route.id, layer)
              else polylineRefs.current.delete(route.id)
            }}
            positions={route.geometry}
            pathOptions={{
              color: routeColor(index),
              weight: selected ? 6 : 4,
              opacity: selected ? 1 : 0.65,
              dashArray: recommended && !selected ? '10 6' : undefined,
            }}
            eventHandlers={{ click: () => {
              if (!pickingTarget) onSelectRoute(route.id)
            } }}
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
      {/* Selected route's markers render last (initial mount order)
          and are brought to front on selection change (T3 effect
          above), so they win clicks at shared endpoints. */}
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
              ref={(layer) => {
                const key = `${route.id}-${cpIndex}`
                if (layer) markerRefs.current.set(key, layer)
                else markerRefs.current.delete(key)
              }}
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
