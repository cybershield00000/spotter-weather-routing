import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../src/App'
import { ApiError } from '../src/types/api'
import { planFixture } from './fixtures/plan'

const api = vi.hoisted(() => ({
  fetchHealth: vi.fn(),
  fetchPlan: vi.fn(),
  fetchGeocode: vi.fn(),
}))
vi.mock('../src/services/api', () => api)
vi.mock('../src/map/RouteMap', () => ({ default: () => <div>Map fixture</div> }))

async function submitFirstTrip() {
  render(<App />)
  const origin = screen.getByRole('combobox', { name: 'Origin' }) as HTMLInputElement
  fireEvent.change(origin, { target: { value: 'Dallas' } })
  fireEvent.change(screen.getByRole('combobox', { name: 'Destination' }), {
    target: { value: 'Fort Worth' },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
  const heading = await screen.findByRole('heading', { name: '3 routes found' })
  return { origin, heading }
}

describe('planning result flow', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.fetchHealth.mockResolvedValue({ status: 'ok' })
    api.fetchPlan.mockResolvedValue(planFixture())
  })

  it('focuses results, preserves form fields when collapsed, and marks edits as previous results', async () => {
    const { origin, heading } = await submitFirstTrip()
    await waitFor(() => expect(document.activeElement).toBe(heading))
    expect(screen.queryByRole('combobox', { name: 'Origin' })).toBeNull()
    expect(origin.isConnected).toBe(true)
    expect(screen.getByText('Data sources and planning notes').closest('details')?.open).toBe(false)

    fireEvent.click(screen.getByRole('button', { name: 'Edit trip' }))
    expect(screen.getByRole('combobox', { name: 'Origin' })).toBe(origin)
    expect(origin.value).toBe('Dallas')
    fireEvent.change(origin, { target: { value: 'Austin' } })
    await screen.findByText('The trip inputs have changed since this result was calculated. Press “Find Safest Route” to recalculate.')
    expect(screen.getByRole('button', { name: /Hide trip inputs/ }).getAttribute('aria-expanded')).toBe('true')
  })

  it('keeps the editor and server validation visible when replanning fails', async () => {
    await submitFirstTrip()
    fireEvent.click(screen.getByRole('button', { name: 'Edit trip' }))
    api.fetchPlan.mockRejectedValueOnce(new ApiError('validation_error', 'Invalid trip input.', {
      origin: 'Choose a more specific origin.',
    }))
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    await screen.findByText('Choose a more specific origin.')
    expect(screen.getByRole('combobox', { name: 'Origin' }).getAttribute('aria-invalid')).toBe('true')
    expect(screen.getByRole('button', { name: 'Hide trip inputs' }).getAttribute('aria-expanded')).toBe('true')
    expect(screen.getByText(/latest planning attempt failed/)).toBeDefined()
  })

  it('keeps ongoing edits and focus when an earlier plan finishes', async () => {
    let finishPlan!: (plan: ReturnType<typeof planFixture>) => void
    api.fetchPlan.mockReturnValueOnce(new Promise((resolve) => { finishPlan = resolve }))
    render(<App />)
    const origin = screen.getByRole('combobox', { name: 'Origin' }) as HTMLInputElement
    fireEvent.change(origin, { target: { value: 'Dallas' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Destination' }), {
      target: { value: 'Fort Worth' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Find Safest Route' }))
    fireEvent.change(origin, { target: { value: 'Austin' } })
    origin.focus()
    await act(async () => { finishPlan(planFixture()) })

    expect(screen.getByRole('heading', { name: '3 routes found' })).toBeDefined()
    expect(screen.getByRole('combobox', { name: 'Origin' })).toBe(origin)
    expect(origin.value).toBe('Austin')
    expect(document.activeElement).toBe(origin)
    expect(screen.getByText(/trip inputs have changed since/)).toBeDefined()
  })
})
