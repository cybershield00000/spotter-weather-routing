import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/App'
import { planFixture } from './fixtures/plan'
import type { Coordinates } from '../src/utils/locations'

const api = vi.hoisted(() => ({ fetchHealth: vi.fn(), fetchPlan: vi.fn(), fetchGeocode: vi.fn() }))
vi.mock('../src/services/api', () => api)
vi.mock('../src/map/RouteMap', () => ({
  default: ({ onChoosePoint, onCenterChange }: {
    onChoosePoint: (point: Coordinates) => void
    onCenterChange: (point: Coordinates) => void
  }) => <div>
    <button onClick={() => onChoosePoint({ lat: 0, lon: 181 })}>Tap test map point</button>
    <button onClick={() => onChoosePoint({ lat: -33.865, lon: 151.209 })}>Tap other map point</button>
    <button onClick={() => onCenterChange({ lat: 12, lon: -181 })}>Pan test map</button>
  </div>,
}))

let locationSuccess: PositionCallback
const locate = vi.fn((success: PositionCallback) => { locationSuccess = success })

beforeEach(() => {
  vi.clearAllMocks()
  api.fetchHealth.mockResolvedValue({ status: 'ok' })
  api.fetchPlan.mockResolvedValue(planFixture())
  Object.defineProperty(navigator, 'geolocation', { configurable: true, value: { getCurrentPosition: locate } })
  Object.defineProperty(window, 'isSecureContext', { configurable: true, value: true })
})

function field(label: 'Origin' | 'Destination') {
  return screen.getByLabelText(label) as HTMLInputElement
}

function typedTrip() {
  fireEvent.change(field('Origin'), { target: { value: 'Dallas' } })
  fireEvent.change(field('Destination'), { target: { value: 'Denver' } })
}

describe('map and current location trip inputs', () => {
  it('requires selection mode and confirmation, then submits canonical lat/lon directly', async () => {
    render(<App />)
    fireEvent.click(screen.getByText('Tap test map point'))
    expect(field('Origin').value).toBe('')
    expect(locate).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Choose origin on map' }))
    expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Choose origin' }))
    fireEvent.click(screen.getByText('Tap test map point'))
    expect(field('Origin').value).toBe('')
    expect(screen.getByText('0.00000, -179.00000')).toBeDefined()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm origin' }))
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Choose origin on map' }))
    fireEvent.click(screen.getByRole('button', { name: 'Choose destination on map' }))
    fireEvent.click(screen.getByText('Tap other map point'))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm destination' }))
    fireEvent.keyDown(field('Origin'), { key: 'Enter' })
    expect(api.fetchGeocode).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    await waitFor(() => expect(api.fetchPlan).toHaveBeenCalledTimes(1))
    expect(api.fetchPlan.mock.calls[0][0]).toMatchObject({
      origin: { lat: 0, lon: -179 },
      destination: { lat: -33.865, lon: 151.209 },
    })
  })

  it.each(['Cancel', 'Escape'])('keeps the existing place when the draft is canceled with %s', (action) => {
    render(<App />)
    fireEvent.change(field('Origin'), { target: { value: 'Dallas' } })
    fireEvent.click(screen.getByRole('button', { name: 'Choose origin on map' }))
    fireEvent.click(screen.getByText('Tap test map point'))
    if (action === 'Cancel') fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    else fireEvent.keyDown(screen.getByRole('heading', { name: 'Choose origin' }), { key: 'Escape' })
    expect(field('Origin').value).toBe('Dallas')
    expect(screen.queryByRole('heading', { name: 'Choose origin' })).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Choose origin on map' }))
  })

  it('lets keyboard users choose the panned map center', () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Choose destination on map' }))
    fireEvent.click(screen.getByText('Pan test map'))
    fireEvent.click(screen.getByRole('button', { name: 'Use map center' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm destination' }))
    expect(field('Destination').value).toContain('12.00000, 179.00000')
  })

  it('clears previously selected coordinates when their text is edited', () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Choose origin on map' }))
    fireEvent.click(screen.getByText('Tap test map point'))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm origin' }))
    fireEvent.change(field('Origin'), { target: { value: 'Austin' } })
    fireEvent.change(field('Destination'), { target: { value: 'Denver' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    expect(api.fetchPlan.mock.calls[0][0].origin).toBe('Austin')
  })

  it('marks previous results stale only after a coordinate edit is confirmed', async () => {
    render(<App />)
    typedTrip()
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    await screen.findByRole('heading', { name: '3 routes found' })
    fireEvent.click(screen.getByRole('button', { name: 'Edit trip' }))
    fireEvent.click(screen.getByRole('button', { name: 'Choose origin on map' }))
    fireEvent.click(screen.getByText('Tap test map point'))
    expect(screen.queryByText(/trip inputs have changed since/)).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm origin' }))
    expect(await screen.findByText(/trip inputs have changed since/)).toBeDefined()
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    expect(api.fetchPlan.mock.calls[1][0].origin).toMatchObject({ lat: 0, lon: -179 })
  })

  it('shows device accuracy and requires confirmation before changing the field', () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Use my location for origin' }))
    act(() => locationSuccess({ coords: { latitude: 31.03, longitude: -98.326, accuracy: 24 } } as GeolocationPosition))
    expect(field('Origin').value).toBe('')
    expect(screen.getByText(/accuracy about 24 m/)).toBeDefined()
    fireEvent.click(screen.getByRole('button', { name: 'Confirm origin' }))
    expect(field('Origin').value).toBe('Current location (31.03000, -98.32600)')
    expect(locate).toHaveBeenCalledTimes(1)
    expect(api.fetchGeocode).not.toHaveBeenCalled()
  })

  it.each(['text edit', 'submit'])('invalidates a pending GPS callback after a newer %s', async (action) => {
    const view = render(<App />)
    typedTrip()
    const origin = field('Origin')
    fireEvent.click(screen.getByRole('button', { name: 'Use my location for origin' }))
    if (action === 'text edit') fireEvent.change(origin, { target: { value: 'Austin' } })
    else fireEvent.submit(view.container.querySelector('form')!)
    await act(async () => locationSuccess({ coords: { latitude: 10, longitude: 20, accuracy: 15 } } as GeolocationPosition))
    expect(origin.value).toBe(action === 'text edit' ? 'Austin' : 'Dallas')
    expect(screen.queryByRole('heading', { name: 'Choose origin' })).toBeNull()
    expect(screen.queryByText('10.00000, 20.00000')).toBeNull()
  })

  it('switches target without applying the previous target’s device request', () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Use my location for origin' }))
    fireEvent.click(within(screen.getByRole('group', { name: 'Location to choose' })).getByRole('button', { name: 'Destination' }))
    act(() => locationSuccess({ coords: { latitude: 10, longitude: 20, accuracy: 15 } } as GeolocationPosition))
    expect(screen.getByRole('heading', { name: 'Choose destination' })).toBeDefined()
    expect((screen.getByRole('button', { name: 'Confirm destination' }) as HTMLButtonElement).disabled).toBe(true)
    expect(field('Origin').value).toBe('')
    expect(field('Destination').value).toBe('')
  })
})
