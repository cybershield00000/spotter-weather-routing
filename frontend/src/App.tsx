import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ForecastStrip from './components/ForecastStrip'
import MapLocationPicker from './components/MapLocationPicker'
import PlanNotes from './components/PlanNotes'
import RouteCards from './components/RouteCards'
import TripEditor from './components/TripEditor'
import TripForm from './components/TripForm'
import useLocationPicker from './hooks/useLocationPicker'
import RouteMap from './map/RouteMap'
import type { HeatmapMetric } from './map/HeatmapLayer'
import { fetchHealth, fetchPlan } from './services/api'
import {
  ApiError,
  type PlanRequest,
  type PlanResponse,
  type PlaceInputValue,
} from './types/api'
import { RISK_COLORS, RISK_LABELS } from './utils/format'
import { framePoints } from './utils/forecast'
import { isPlanStale } from './utils/stalePlan'
import { placeCoordinates, type Coordinates, type PlaceTarget, type TripPlaces } from './utils/locations'
import {
  PLAN_TIMEOUT_MESSAGE,
  backendStatusText,
  planLoadingText,
  type BackendStatus,
} from './utils/statusText'
import './App.css'

type AppState = 'initial' | 'loading' | 'success' | 'empty' | 'error'

// The health check retries for a while before declaring the backend
// down (a first request after idle can be slow), and a long plan
// request gets an honest timeout instead of spinning forever
// (task 089). Waiting text reports only observable state — see
// utils/statusText.ts.
const HEALTH_RETRY_DELAY_MS = 6000
const HEALTH_MAX_ATTEMPTS = 6
const PLAN_TIMEOUT_MS = 120000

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
  const [tripExpanded, setTripExpanded] = useState(true)
  const [places, setPlaces] = useState<TripPlaces>({
    origin: { text: '', value: '' },
    destination: { text: '', value: '' },
  })
  const { selection, selectionRef, open: openPicker, close: closePicker, choosePoint, locate } = useLocationPicker()
  const originMapButtonRef = useRef<HTMLButtonElement>(null)
  const destinationMapButtonRef = useRef<HTMLButtonElement>(null)
  const pickerHeadingRef = useRef<HTMLHeadingElement>(null)
  const returnFocusRef = useRef<PlaceTarget | null>(null)
  const mapCenterRef = useRef<Coordinates>({ lat: 39.5, lon: -98.35 })
  const selectionTarget = selection?.target
  // F12: snapshot of the inputs that produced the current plan, and
  // the form's live inputs. When they diverge (or a replanning is
  // pending/failed), the displayed result is labeled as previous.
  const [submittedInputs, setSubmittedInputs] = useState<PlanRequest | null>(null)
  const [currentInputs, setCurrentInputs] = useState<PlanRequest | null>(null)
  const currentInputsRef = useRef<PlanRequest | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const timedOutRef = useRef(false)
  const resultsHeadingRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (state === 'success' && plan?.routes.length && !tripExpanded && !selectionTarget) {
      // The submit button is now in the collapsed editor. Move keyboard
      // focus to the results instead of leaving it inside hidden content.
      resultsHeadingRef.current?.focus({ preventScroll: true })
    }
  }, [state, plan, tripExpanded, selectionTarget])

  useEffect(() => {
    if (selectionTarget) {
      pickerHeadingRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
      pickerHeadingRef.current?.focus({ preventScroll: true })
    } else if (returnFocusRef.current) {
      const field = returnFocusRef.current === 'origin' ? originMapButtonRef : destinationMapButtonRef
      returnFocusRef.current = null
      field.current?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
      field.current?.focus({ preventScroll: true })
    }
  }, [selectionTarget])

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
            setBackendStatus('retrying')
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
  // waiting message can show observable progress (task 089).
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
    returnFocusRef.current = null
    closePicker()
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
      setTripExpanded(
        result.routes.length === 0 || selectionRef.current !== null || isPlanStale(request, currentInputsRef.current),
      )
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        if (!timedOutRef.current) return // superseded by a newer submit
        setErrorMessage(PLAN_TIMEOUT_MESSAGE)
        setState('error')
        setTripExpanded(true)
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
      setTripExpanded(true)
    } finally {
      clearTimeout(timeout)
    }
  }, [closePicker, selectionRef])

  const handleSelectRoute = useCallback((routeId: string) => {
    setSelectedRouteId(routeId)
  }, [])

  const handleInputsChange = useCallback((request: PlanRequest) => {
    currentInputsRef.current = request
    setCurrentInputs(request)
  }, [])

  const handlePlaceChange = useCallback((target: PlaceTarget, text: string, value: PlaceInputValue) => {
    // A later text edit or search selection always outranks an unfinished GPS request.
    returnFocusRef.current = null
    closePicker()
    setPlaces((current) => ({ ...current, [target]: { text, value } }))
  }, [closePicker])

  const beginLocationSelection = useCallback((target: PlaceTarget, useDevice = false) => {
    returnFocusRef.current = null
    setTripExpanded(true)
    const value = places[target].value
    openPicker(target, typeof value === 'string' ? null : value)
    if (useDevice) locate()
  }, [places, openPicker, locate])

  const cancelLocationSelection = useCallback(() => {
    returnFocusRef.current = selectionRef.current?.target ?? null
    closePicker()
  }, [closePicker, selectionRef])

  const confirmLocationSelection = useCallback(() => {
    const current = selectionRef.current
    if (!current?.draft || current.locating) return
    const { lat, lon, name } = current.draft
    setPlaces((previous) => ({
      ...previous,
      [current.target]: { text: name, value: { lat, lon, name } },
    }))
    returnFocusRef.current = current.target
    closePicker()
  }, [closePicker, selectionRef])

  const handleMapCenterChange = useCallback((point: Coordinates) => {
    mapCenterRef.current = point
  }, [])

  const chosenPoints = useMemo(() => ({
    origin: placeCoordinates(places.origin.value),
    destination: placeCoordinates(places.destination.value),
  }), [places])

  const heatmapPoints = useMemo(() => {
    if (!plan) return []
    // F09: join once-sent locations with the frame's compact values.
    return framePoints(plan, frameIndex)
  }, [plan, frameIndex])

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
          {backendStatusText(backendStatus)}
        </span>
      </header>

      <div className="layout">
        <aside className="side-panel">
          <TripEditor
            plan={plan}
            expanded={tripExpanded}
            onToggle={() => setTripExpanded((expanded) => !expanded)}
          >
            <TripForm
              loading={state === 'loading'}
              serverFieldErrors={serverFieldErrors}
              onSubmit={handleSubmit}
              onInputsChange={handleInputsChange}
              places={places}
              onPlaceChange={handlePlaceChange}
              onChooseLocation={beginLocationSelection}
              pickingTarget={selection?.target ?? null}
              placeActionRefs={{ origin: originMapButtonRef, destination: destinationMapButtonRef }}
            />
          </TripEditor>
          {state === 'loading' && (
            <p className="status-message" role="status">
              {planLoadingText(loadingSeconds)}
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
              <RouteCards
                plan={plan}
                selectedRouteId={selectedRouteId}
                onSelect={handleSelectRoute}
                stale={stale}
                headingRef={resultsHeadingRef}
              />
              <PlanNotes plan={plan} />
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

        <main className="map-area" onKeyDown={(event) => {
          if (selection && event.key === 'Escape') {
            event.preventDefault()
            cancelLocationSelection()
          }
        }}>
          {selection && (
            <MapLocationPicker
              selection={selection}
              headingRef={pickerHeadingRef}
              onTargetChange={beginLocationSelection}
              onUseCenter={() => choosePoint(mapCenterRef.current)}
              onLocate={locate}
              onConfirm={confirmLocationSelection}
              onCancel={cancelLocationSelection}
            />
          )}
          <RouteMap
            plan={plan}
            selectedRouteId={selectedRouteId}
            onSelectRoute={handleSelectRoute}
            heatmapPoints={heatmapPoints}
            heatmapMetric={metric}
            showHeatmap={showHeatmap}
            stale={stale}
            chosenPoints={chosenPoints}
            pickingTarget={selection?.target ?? null}
            draftPoint={selection?.draft ?? null}
            focusPoint={selection?.focusPoint ?? null}
            onChoosePoint={choosePoint}
            onCenterChange={handleMapCenterChange}
          />
          {stale && !selection && (
            <div className="map-stale-chip" role="status">
              Previous result — not recalculated for current inputs
            </div>
          )}
          {state === 'initial' && !selection && !chosenPoints.origin && !chosenPoints.destination && (
            <div className="map-empty-hint">
              <h2>Find the safest route for your load</h2>
              <p>
                Search for an origin and destination, choose them on the map,
                or use your current location. Add a departure time and load weight.
                RouteShield compares real route options against the forecast
                at each checkpoint&apos;s arrival time.
              </p>
            </div>
          )}
          {showResult && plan && !selection && (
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
