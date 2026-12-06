// R5 regression tests: mounted PlaceInput component with deferred
// geocode responses (vitest + jsdom + Testing Library).
//
// Covers the three re-audit failures:
//  1. selecting a valid result showed "No places found" (searched
//     stayed true after selection),
//  2. a provider failure rendered as an empty-result message,
//  3. Escape closed the menu without invalidating the in-flight
//     request, so its late success reopened the menu.
// Plus the preserved F07/F13 behavior: typing sends no request,
// and a late response after blur-outside never reopens the list.
import { act, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import PlaceInput from '../src/components/PlaceInput'
import { fetchGeocode } from '../src/services/api'
import type { GeocodeCandidate, PlaceInputValue } from '../src/types/api'

vi.mock('../src/services/api', () => ({
  fetchGeocode: vi.fn(),
}))

const fetchGeocodeMock = vi.mocked(fetchGeocode)

const DALLAS: GeocodeCandidate = {
  name: 'Dallas, Texas, United States',
  city: 'Dallas',
  state: 'Texas',
  country: 'United States',
  lat: 32.7767,
  lon: -96.797,
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function Harness({
  onChange,
}: {
  onChange: (text: string, resolved: PlaceInputValue) => void
}) {
  const [value, setValue] = useState('')
  return (
    <div>
      <PlaceInput
        label="Origin"
        placeholder="City"
        value={value}
        onChange={(text, resolved) => {
          setValue(text)
          onChange(text, resolved)
        }}
      />
      <button type="button">outside</button>
    </div>
  )
}

function setup() {
  const onChange = vi.fn()
  render(<Harness onChange={onChange} />)
  const input = screen.getByLabelText('Origin')
  return { onChange, input }
}

function typeAndSearch(input: HTMLElement, text: string) {
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value: text } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
}

beforeEach(() => {
  fetchGeocodeMock.mockReset()
})

describe('PlaceInput search states (R5)', () => {
  it('typing alone sends no request (F07 preserved)', () => {
    const { input } = setup()
    fireEvent.focus(input)
    fireEvent.change(input, { target: { value: 'Dallas' } })
    expect(fetchGeocodeMock).not.toHaveBeenCalled()
  })

  it('selecting a result keeps name+coords and shows no empty message', async () => {
    const { onChange, input } = setup()
    fetchGeocodeMock.mockResolvedValue({ query: 'Dallas', candidates: [DALLAS] })
    typeAndSearch(input, 'Dallas')

    const option = await screen.findByRole('option')
    fireEvent.click(option)

    expect(onChange).toHaveBeenLastCalledWith(DALLAS.name, {
      lat: DALLAS.lat,
      lon: DALLAS.lon,
      name: DALLAS.name,
    })
    expect(screen.queryByText('No places found for that search.')).toBeNull()
    expect(screen.queryByText(/Place search failed/)).toBeNull()
    expect(screen.queryByRole('option')).toBeNull()
  })

  it('provider failure shows an error, not the empty message', async () => {
    const { input } = setup()
    fetchGeocodeMock.mockRejectedValue(new Error('502'))
    typeAndSearch(input, 'Dallas')

    expect(await screen.findByText(/Place search failed/)).toBeTruthy()
    expect(screen.queryByText('No places found for that search.')).toBeNull()
  })

  it('empty success shows the empty message, not an error', async () => {
    const { input } = setup()
    fetchGeocodeMock.mockResolvedValue({ query: 'Nowhere', candidates: [] })
    typeAndSearch(input, 'Nowhere')

    expect(
      await screen.findByText('No places found for that search.'),
    ).toBeTruthy()
    expect(screen.queryByText(/Place search failed/)).toBeNull()
  })

  it('Escape during a pending search invalidates the late response', async () => {
    const { input } = setup()
    const pending = deferred<{ query: string; candidates: GeocodeCandidate[] }>()
    fetchGeocodeMock.mockReturnValue(pending.promise)
    typeAndSearch(input, 'Dallas')

    fireEvent.keyDown(input, { key: 'Escape' })
    await act(async () => {
      pending.resolve({ query: 'Dallas', candidates: [DALLAS] })
    })

    // The late success must not reopen the menu or claim empty.
    expect(screen.queryByRole('option')).toBeNull()
    expect(screen.queryByText('No places found for that search.')).toBeNull()
  })

  it('blur-outside during a pending search keeps the list closed (F13)', async () => {
    const { input } = setup()
    const pending = deferred<{ query: string; candidates: GeocodeCandidate[] }>()
    fetchGeocodeMock.mockReturnValue(pending.promise)
    typeAndSearch(input, 'Dallas')

    const outside = screen.getByRole('button', { name: 'outside' })
    fireEvent.blur(input, { relatedTarget: outside })
    await act(async () => {
      pending.resolve({ query: 'Dallas', candidates: [DALLAS] })
    })

    expect(screen.queryByRole('option')).toBeNull()
    expect(screen.queryByText('No places found for that search.')).toBeNull()
  })

  it('external map coordinates invalidate old results and Enter cannot geocode their display label', async () => {
    const pending = deferred<{ query: string; candidates: GeocodeCandidate[] }>()
    fetchGeocodeMock.mockReturnValue(pending.promise)
    const onChange = vi.fn()
    const { rerender } = render(<PlaceInput label="Origin" placeholder="City" value="Dallas"
      resolvedValue="Dallas" onChange={onChange} />)
    fireEvent.focus(screen.getByLabelText('Origin'))
    fireEvent.click(screen.getByRole('button', { name: 'Search' }))
    const name = 'Map point (0.00000, -179.00000)'
    rerender(<PlaceInput label="Origin" placeholder="City" value={name}
      resolvedValue={{ lat: 0, lon: -179, name }} onChange={onChange} />)
    await act(async () => pending.resolve({ query: 'Dallas', candidates: [DALLAS] }))
    expect(screen.queryByRole('option')).toBeNull()
    fireEvent.keyDown(screen.getByLabelText('Origin'), { key: 'Enter' })
    expect(fetchGeocodeMock).toHaveBeenCalledTimes(1)
    expect(onChange).not.toHaveBeenCalled()
  })
})
