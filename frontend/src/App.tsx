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
import { framePoints } from './utils/forecast'
import { isPlanStale } from './utils/stalePlan'
import './App.css'

type AppState = 'initial' | 'loading' | 'success' | 'empty' | 'error'
type BackendStatus = 'checking' | 'waking' | 'ok' | 'down'

// Free-tier hosting (Render) spins the backend down after 15 idle
// minutes; waking takes about a minute (docs/DECISIONS.md D13). The
// health check therefore retries for a while before declaring the
// backend down, and a long plan request gets an honest timeout
// instead of spinning forever (task 089).
const HEALTH_RETRY_DELAY_MS = 6000
const HEALTH_MAX_ATTEMPTS = 6
const PLAN_TIMEOUT_MS = 120000
const COLD_START_HINT_SECONDS = 8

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
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [loadingSeconds, setLoadingSeconds] = useState(0)
  // F12: snapshot of the inputs that produced the current plan, and
  // the form's live inputs. When they diverge (or a replanning is
  // pending/failed), the displayed result is labeled as previous.
  const [submittedInputs, setSubmittedInputs] = useState<PlanRequest | null>(null)
  const [currentInputs, setCurrentInputs] = useState<PlanRequest | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const timedOutRef = useRef(false)

  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let attempts = 0
    const tryHealth = () => {
      attempts += 1
      fetchHealth()
        .then(() => !cancelled && setBackendStatus('ok'))
        .catch(() => {
          if (cancelled) return
          if (attempts < HEALTH_MAX_ATTEMPTS) {
            setBackendStatus('waking')
            timer = setTimeout(tryHealth, HEALTH_RETRY_DELAY_MS)
          } else {
            setBackendStatus('down')
          }
        })
    }
    tryHealth()
    return () => {
      cancelled = true
      if (timer) clearTimeout(timer)
      abortRef.current?.abort()
    }
  }, [])

  // Elapsed-time counter while a plan request is in flight, so the
  // waiting message can explain a likely cold start (task 089).
  useEffect(() => {
    if (state !== 'loading') return
    const startedAt = Date.now()
    const interval = setInterval(
      () => setLoadingSeconds(Math.floor((Date.now() - startedAt) / 1000)),
      1000,
    )
    return () => clearInterval(interval)
  }, [state])

  const handleSubmit = useCallback(async (request: PlanRequest) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    timedOutRef.current = false
    const timeout = setTimeout(() => {
      timedOutRef.current = true
      controller.abort()
    }, PLAN_TIMEOUT_MS)
    setState('loading')
    setSubmittedInputs(request)
    setLoadingSeconds(0)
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
      if (err instanceof DOMException && err.name === 'AbortError') {
        if (!timedOutRef.current) return // superseded by a newer submit
        setErrorMessage(
          'The request timed out after 2 minutes. On free hosting the ' +
            'server may still be waking up — wait a moment and try again.',
        )
        setState('error')
        return
      }
      if (err instanceof ApiError) {
        setErrorMessage(err.message)
        setServerFieldErrors(err.fields)
      } else {
        setErrorMessage(
          'Could not reach the RouteShield server. Check that the backend is running and try again.',
        )
      }
      setState('error')
    } finally {
      clearTimeout(timeout)
    }
  }, [])

  const handleSelectRoute = useCallback((routeId: string) => {
    setSelectedRouteId(routeId)
  }, [])

  const handleInputsChange = useCallback((request: PlanRequest) => {
    setCurrentInputs(request)
  }, [])

  const heatmapPoints = useMemo(() => {
    if (!plan) return []
    // F09: join once-sent locations with the frame's compact values.
    return framePoints(plan, frameIndex)
  }, [plan, frameIndex])

  const partialData =
    plan !== null &&
    (plan.warnings.length > 0 || plan.weather_coverage.ratio < 1)

  // F12: the visible result is stale when the form inputs no longer
  // match the submitted snapshot, while a replanning is in flight, or
  // after a failed replanning. It stays visible but clearly labeled
  // as a previous result (banner + map chip + popup/badge wording).
  const stale =
    plan !== null &&
    (state === 'loading' ||
      state === 'error' ||
      isPlanStale(submittedInputs, currentInputs))
  const showResult = plan !== null && plan.routes.length > 0 && state !== 'initial'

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
          {backendStatus === 'waking' &&
            'Backend: waking up (free hosting can take ~1 min)…'}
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
            onInputsChange={handleInputsChange}
          />
          {state === 'loading' && (
            <p className="status-message" role="status">
              Planning routes and analyzing weather along each route…
              {loadingSeconds >= COLD_START_HINT_SECONDS && (
                <>
                  {' '}
                  Still working ({loadingSeconds}s) — on free hosting the
                  server may need up to about a minute to wake up after
                  being idle.
                </>
              )}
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
          {showResult && plan && (
            <>
              {stale && (
                <div className="stale-banner" role="status">
                  <strong>
                    Previous result — not recalculated for current inputs.
                  </strong>{' '}
                  {state === 'loading'
                    ? 'A new plan is being calculated; the routes below are from the previous request.'
                    : state === 'error'
                      ? 'The latest planning attempt failed; the routes below are from the previous successful request.'
                      : 'The trip inputs have changed since this result was calculated. Press “Find Safest Route” to recalculate.'}
                </div>
              )}
              {partialData && (
                <div className="partial-data" role="status">
                  <strong>
                    {plan.weather_coverage.ratio < 1 ? 'Partial data:' : 'Data notes:'}
                  </strong>{' '}
                  arrival-time (ETA) weather coverage is{' '}
                  {Math.round(plan.weather_coverage.ratio * 100)}% (
                  {plan.weather_coverage.known} of {plan.weather_coverage.total}{' '}
                  checkpoints). Routes with missing weather are not eligible
                  for recommendation. Coverage for the hour shown on the
                  heatmap slider is reported separately under the map.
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
                stale={stale}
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
            stale={stale}
          />
          {stale && (
            <div className="map-stale-chip" role="status">
              Previous result — not recalculated for current inputs
            </div>
          )}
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
          {showResult && plan && (
            <ForecastStrip
              frames={plan.forecast_frames}
              frameIndex={frameIndex}
              onFrameChange={setFrameIndex}
              metric={metric}
              onMetricChange={setMetric}
              showHeatmap={showHeatmap}
              onToggleHeatmap={setShowHeatmap}
              timezone={plan.departure_timezone}
            />
          )}
        </main>
      </div>
    </div>
  )
}

export default App
