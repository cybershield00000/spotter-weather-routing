import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ForecastStrip from './components/ForecastStrip'
import RouteCards from './components/RouteCards'
import TripForm from './components/TripForm'
import RouteMap from './map/RouteMap'
import type { HeatmapMetric } from './map/HeatmapLayer'
import { fetchHealth, fetchPlan } from './services/api'
import {
  ApiError,
  type PlanRequest,
  type PlanResponse,
} from './types/api'
import { RISK_COLORS, RISK_LABELS } from './utils/format'
import './App.css'

type AppState = 'initial' | 'loading' | 'success' | 'empty' | 'error'

function App() {
  const [state, setState] = useState<AppState>('initial')
  const [plan, setPlan] = useState<PlanResponse | null>(null)
  const [errorMessage, setErrorMessage] = useState('')
  const [serverFieldErrors, setServerFieldErrors] = useState<
    Record<string, string> | undefined
  >(undefined)
  const [selectedRouteId, setSelectedRouteId] = useState<string | null>(null)
  const [frameIndex, setFrameIndex] = useState(0)
  const [metric, setMetric] = useState<HeatmapMetric>('risk')
  const [showHeatmap, setShowHeatmap] = useState(true)
  const [backendStatus, setBackendStatus] = useState<'checking' | 'ok' | 'down'>(
    'checking',
  )
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchHealth()
      .then(() => !cancelled && setBackendStatus('ok'))
      .catch(() => !cancelled && setBackendStatus('down'))
    return () => {
      cancelled = true
      abortRef.current?.abort()
    }
  }, [])

  const handleSubmit = useCallback(async (request: PlanRequest) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setState('loading')
    setErrorMessage('')
    setServerFieldErrors(undefined)
    try {
      const result = await fetchPlan(request, controller.signal)
      setPlan(result)
      setSelectedRouteId(
        result.recommended_route_id ?? result.routes[0]?.id ?? null,
      )
      setFrameIndex(0)
      setState(result.routes.length === 0 ? 'empty' : 'success')
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return
      if (err instanceof ApiError) {
        setErrorMessage(err.message)
        setServerFieldErrors(err.fields)
      } else {
        setErrorMessage(
          'Could not reach the RouteShield server. Check that the backend is running and try again.',
        )
      }
      setState('error')
    }
  }, [])

  const handleSelectRoute = useCallback((routeId: string) => {
    setSelectedRouteId(routeId)
  }, [])

  const heatmapPoints = useMemo(() => {
    if (!plan) return []
    return plan.forecast_frames[frameIndex]?.points ?? []
  }, [plan, frameIndex])

  const partialData =
    plan !== null &&
    (plan.warnings.length > 0 || plan.weather_coverage.ratio < 1)

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true" />
          <span className="brand-name">RouteShield</span>
          <span className="brand-tagline">Weather-aware truck routing</span>
        </div>
        <span
          className={`backend-status status-${backendStatus}`}
          role="status"
        >
          {backendStatus === 'checking' && 'Backend: checking…'}
          {backendStatus === 'ok' && 'Backend: connected'}
          {backendStatus === 'down' && 'Backend: unreachable'}
        </span>
      </header>

      <div className="layout">
        <aside className="side-panel">
          <TripForm
            loading={state === 'loading'}
            serverFieldErrors={serverFieldErrors}
            onSubmit={handleSubmit}
          />
          {state === 'loading' && (
            <p className="status-message" role="status">
              Planning routes and analyzing weather along each route…
            </p>
          )}
          {state === 'error' && (
            <div className="status-message error-message" role="alert">
              <strong>Trip planning failed.</strong> {errorMessage}
            </div>
          )}
          {state === 'empty' && (
            <p className="status-message" role="status">
              No routes were returned for this trip. Try different places or
              a different departure time.
            </p>
          )}
          {plan && state === 'success' && (
            <>
              {partialData && (
                <div className="partial-data" role="status">
                  <strong>
                    {plan.weather_coverage.ratio < 1 ? 'Partial data:' : 'Data notes:'}
                  </strong>{' '}
                  weather coverage is{' '}
                  {Math.round(plan.weather_coverage.ratio * 100)}% (
                  {plan.weather_coverage.known} of {plan.weather_coverage.total}{' '}
                  checkpoints). Routes with missing weather are not eligible
                  for recommendation.
                  {plan.warnings.length > 0 && (
                    <ul>
                      {plan.warnings.map((warning) => (
                        <li key={warning}>{warning}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              <RouteCards
                plan={plan}
                selectedRouteId={selectedRouteId}
                onSelect={handleSelectRoute}
              />
              <div className="risk-legend" aria-label="Risk level legend">
                <h3>Checkpoint risk</h3>
                <ul>
                  {(Object.keys(RISK_LABELS) as (keyof typeof RISK_LABELS)[]).map(
                    (level) => (
                      <li key={level}>
                        <span
                          className="legend-dot"
                          style={{ background: RISK_COLORS[level] }}
                          aria-hidden="true"
                        />
                        {RISK_LABELS[level]}
                      </li>
                    ),
                  )}
                </ul>
                <p className="legend-note">
                  Click a checkpoint marker for ETA, weather, and the reason
                  for its risk level. Click a route line or card to select it.
                </p>
              </div>
            </>
          )}
        </aside>

        <main className="map-area">
          <RouteMap
            plan={plan}
            selectedRouteId={selectedRouteId}
            onSelectRoute={handleSelectRoute}
            heatmapPoints={heatmapPoints}
            heatmapMetric={metric}
            showHeatmap={showHeatmap}
          />
          {state === 'initial' && (
            <div className="map-empty-hint">
              <h2>Find the safest route for your load</h2>
              <p>
                Enter an origin, destination, departure time, and load weight.
                RouteShield compares real route options against the forecast
                at each checkpoint&apos;s arrival time.
              </p>
            </div>
          )}
          {plan && state === 'success' && (
            <ForecastStrip
              frames={plan.forecast_frames}
              frameIndex={frameIndex}
              onFrameChange={setFrameIndex}
              metric={metric}
              onMetricChange={setMetric}
              showHeatmap={showHeatmap}
              onToggleHeatmap={setShowHeatmap}
            />
          )}
        </main>
      </div>
    </div>
  )
}

export default App
