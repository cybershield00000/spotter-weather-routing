// T3 regression tests: selection changes must apply real Leaflet
// layer ordering (bringToFront), not just JSX sort order.
//
// The third review reproduced live: plan Dallas -> Fort Worth,
// click the shared destination (route A opens), select route B,
// click the same point — A's popup still opened, because sorted
// JSX does not reorder already-mounted Canvas layers.
//
// These tests mock react-leaflet with fake layers exposing
// bringToFront spies and assert the selection effect targets the
// currently selected route's polyline + checkpoint markers on
// every change (A -> B -> C -> A). They run in jsdom with mocked
// layers — they prove the component calls the Leaflet ordering
// API on selection change; they do NOT prove real Canvas
// hit-testing, which needs a real browser (see docs).
import { render } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import RouteMap from '../src/map/RouteMap'
import type { Checkpoint, PlanResponse, RouteOption } from '../src/types/api'

const registry = vi.hoisted(() => ({
  fitBounds: vi.fn(),
  markers: [] as {
    center: [number, number]
    bringToFront: ReturnType<typeof vi.fn>
  }[],
  polylines: [] as {
    positions: [number, number][]
    bringToFront: ReturnType<typeof vi.fn>
  }[],
}))

vi.mock('leaflet', () => ({
  default: {
    latLngBounds: () => ({ isValid: () => true }),
  },
}))

vi.mock('../src/map/HeatmapLayer', () => ({
  default: () => null,
}))

vi.mock('react-leaflet', async () => {
  const React = await import('react')
  const fakeMap = {
    getContainer: () => document.createElement('div'),
    invalidateSize: vi.fn(),
    fitBounds: registry.fitBounds,
  }
  const Polyline = React.forwardRef(
    (
      props: {
        positions: [number, number][]
        children?: React.ReactNode
      },
      ref: React.Ref<unknown>,
    ) => {
      // Fake layer is created once per mount, like a Leaflet layer.
      const layer = React.useMemo(() => {
        const created = { positions: props.positions, bringToFront: vi.fn() }
        registry.polylines.push(created)
        return created
        // eslint-disable-next-line react-hooks/exhaustive-deps
      }, [])
      React.useImperativeHandle(ref, () => layer)
      return <div>{props.children}</div>
    },
  )
  const CircleMarker = React.forwardRef(
    (
      props: { center: [number, number]; children?: React.ReactNode },
      ref: React.Ref<unknown>,
    ) => {
      const layer = React.useMemo(() => {
        const created = { center: props.center, bringToFront: vi.fn() }
        registry.markers.push(created)
        return created
        // eslint-disable-next-line react-hooks/exhaustive-deps
      }, [])
      React.useImperativeHandle(ref, () => layer)
      return <div>{props.children}</div>
    },
  )
  return {
    MapContainer: ({ children }: { children?: React.ReactNode }) => (
      <div>{children}</div>
    ),
    TileLayer: () => null,
    Popup: ({ children }: { children?: React.ReactNode }) => (
      <div>{children}</div>
    ),
    Polyline,
    CircleMarker,
    useMap: () => fakeMap,
  }
})

class ResizeObserverStub {
  observe() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', ResizeObserverStub)

const DESTINATION: [number, number] = [32.75, -96.33]

function checkpoint(lat: number, lon: number): Checkpoint {
  return {
    distance_miles: 0,
    lat,
    lon,
    eta: '2026-12-05T23:39:00Z',
    eta_local: '2026-12-05T17:39:00-06:00',
    weather: null,
    weather_unknown: true,
    risk: { level: 'low', score: 0, reasons: [] },
  }
}

function route(id: string, firstLat: number): RouteOption {
  return {
    id,
    geometry: [
      [firstLat, -96.79],
      DESTINATION,
    ],
    distance_miles: 32,
    duration_seconds: 2400,
    eta: '2026-12-05T23:39:00Z',
    eta_local: '2026-12-05T17:39:00-06:00',
    provider: 'openrouteservice',
    vehicle_profile: 'truck (driving-hgv)',
    timing_is_estimate: true,
    limitations: [],
    checkpoints: [
      checkpoint(firstLat, -96.79),
      checkpoint(DESTINATION[0], DESTINATION[1]),
    ],
    weather_coverage: { known: 2, total: 2, ratio: 1 },
    risk_miles: { low: 32, moderate: 0, high: 0, severe: 0, no_travel: 0 },
    average_risk: 0,
    average_risk_known_miles: 32,
    average_risk_coverage_ratio: 1,
    eligible: true,
    eligibility_reasons: [],
  }
}

const PLAN: PlanResponse = {
  request_id: 'test',
  origin: { name: 'Dallas', lat: 32.7767, lon: -96.797 },
  destination: { name: 'Fort Worth', lat: DESTINATION[0], lon: DESTINATION[1] },
  departure_at: '2026-12-05T22:59:00Z',
  departure_at_local: '2026-12-05T16:59:00-06:00',
  departure_timezone: 'America/Chicago',
  load_lb: 20000,
  sampling_interval_miles: 25,
  routes: [route('A', 32.7767), route('B', 32.8), route('C', 32.7)],
  recommended_route_id: 'A',
  recommendation_reason: 'test',
  forecast_reference_time: '2026-12-05T22:59:00Z',
  forecast_locations: [],
  forecast_value_fields: [],
  forecast_frames: [],
  weather_coverage: { known: 6, total: 6, ratio: 1 },
  warnings: [],
  data_sources: { routing: ['openrouteservice'], geocoding: 'nominatim', weather: 'open-meteo' },
}

function renderMap(selectedRouteId: string) {
  return render(
    <RouteMap
      plan={PLAN}
      selectedRouteId={selectedRouteId}
      onSelectRoute={() => {}}
      heatmapPoints={[]}
      heatmapMetric="wind"
      showHeatmap={false}
    />,
  )
}

function markerAt(lat: number, lon: number) {
  return registry.markers.find(
    (m) => m.center[0] === lat && m.center[1] === lon,
  )
}

function clearSpies() {
  registry.markers.forEach((m) => m.bringToFront.mockClear())
  registry.polylines.forEach((p) => p.bringToFront.mockClear())
}

describe('RouteMap selection ordering (T3)', () => {
  beforeEach(() => {
    registry.fitBounds.mockClear()
    registry.markers.length = 0
    registry.polylines.length = 0
  })

  it('brings the initially selected route to front on mount', () => {
    renderMap('A')
    expect(markerAt(32.7767, -96.79)?.bringToFront).toHaveBeenCalled()
    expect(markerAt(32.8, -96.79)?.bringToFront).not.toHaveBeenCalled()
    expect(markerAt(32.7, -96.79)?.bringToFront).not.toHaveBeenCalled()
  })

  it('re-orders on every selection change A -> B -> C -> A', () => {
    const { rerender } = renderMap('A')
    const rerenderWith = (selectedRouteId: string) =>
      rerender(
        <RouteMap
          plan={PLAN}
          selectedRouteId={selectedRouteId}
          onSelectRoute={() => {}}
          heatmapPoints={[]}
          heatmapMetric="wind"
          showHeatmap={false}
        />,
      )

    clearSpies()
    rerenderWith('B')
    expect(markerAt(32.8, -96.79)?.bringToFront).toHaveBeenCalled()
    expect(markerAt(32.7767, -96.79)?.bringToFront).not.toHaveBeenCalled()
    expect(markerAt(32.7, -96.79)?.bringToFront).not.toHaveBeenCalled()
    // Exactly B's two checkpoint markers (distinct + shared
    // destination) were brought to front.
    const markerCalls = registry.markers.reduce(
      (sum, m) => sum + m.bringToFront.mock.calls.length,
      0,
    )
    expect(markerCalls).toBe(2)
    const polylineCalls = registry.polylines.reduce(
      (sum, p) => sum + p.bringToFront.mock.calls.length,
      0,
    )
    expect(polylineCalls).toBe(1)

    clearSpies()
    rerenderWith('C')
    expect(markerAt(32.7, -96.79)?.bringToFront).toHaveBeenCalled()
    expect(markerAt(32.8, -96.79)?.bringToFront).not.toHaveBeenCalled()

    clearSpies()
    rerenderWith('A')
    expect(markerAt(32.7767, -96.79)?.bringToFront).toHaveBeenCalled()
    expect(markerAt(32.7, -96.79)?.bringToFront).not.toHaveBeenCalled()
  })

  it('does not recenter a location picker when an earlier plan arrives or after confirmation', () => {
    const tree = (plan: PlanResponse | null, pickingTarget: 'origin' | null) => (
      <RouteMap plan={plan} selectedRouteId="A" onSelectRoute={() => {}}
        heatmapPoints={[]} heatmapMetric="wind" showHeatmap={false} pickingTarget={pickingTarget} />
    )
    const { rerender } = render(tree(null, null))
    rerender(tree(null, 'origin'))
    rerender(tree(PLAN, 'origin'))
    expect(registry.fitBounds).not.toHaveBeenCalled()
    rerender(tree(PLAN, null))
    expect(registry.fitBounds).not.toHaveBeenCalled()
    rerender(tree({ ...PLAN, request_id: 'new-plan' }, null))
    expect(registry.fitBounds).toHaveBeenCalledTimes(1)
  })
})
