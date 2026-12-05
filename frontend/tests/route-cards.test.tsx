import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import RouteCards from '../src/components/RouteCards'
import { planFixture, routeFixture } from './fixtures/plan'

describe('route comparison presentation', () => {
  it('shows the backend criterion and persistent limitations before collapsed details', () => {
    const onSelect = vi.fn()
    const plan = planFixture({
      routes: [routeFixture('best'), routeFixture('car', {
        provider: 'osrm',
        vehicle_profile: 'car',
        weather_coverage: { known: 1, total: 2, ratio: 0.5 },
        eligible: false,
        eligibility_reasons: ['Missing forecast at one checkpoint.'],
      })],
      recommended_route_id: 'best',
      recommendation_summary: 'Route A is the only eligible option for this departure.',
      weather_coverage: { known: 3, total: 4, ratio: 0.75 },
    })
    render(<RouteCards plan={plan} selectedRouteId="best" onSelect={onSelect} />)
    expect(screen.getByText(plan.recommendation_summary!).closest('details')).toBeNull()
    expect(screen.getByText(/three-route comparison is incomplete/).closest('details')).toBeNull()
    expect(screen.getByText(/Includes car-profile/).closest('details')).toBeNull()
    expect(screen.getByText(/Some routes have missing/).closest('details')).toBeNull()
    expect(screen.getByText(/3 of 4 checkpoints/).textContent).toContain('75%')
    expect(screen.getByText('Decision details').closest('details')?.open).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: /^Route B/ }))
    expect(onSelect).toHaveBeenCalledWith('car')
  })

  it('supports an older response and identifies a lone route without inventing a comparison', () => {
    const plan = planFixture({
      routes: [routeFixture('route-1')],
      recommendation_summary: undefined,
      weather_coverage: { known: 2, total: 2, ratio: 1 },
    })
    render(<RouteCards plan={plan} selectedRouteId="route-1" onSelect={() => {}} stale />)
    expect(screen.getByText(/no alternative route is available to compare/)).toBeDefined()
    expect(screen.getByText(/recommended \(previous result\)/)).toBeDefined()
    expect(screen.getByRole('button', { name: /^Route A/ }).getAttribute('aria-pressed')).toBe('true')
  })

  it('keeps a blocked comparison clear while retaining its full explanation', () => {
    const plan = planFixture({
      routes: [routeFixture('blocked', {
        eligible: false,
        eligibility_reasons: ['Contains a No Travel checkpoint.'],
      })],
      recommended_route_id: null,
      recommendation_summary: 'No route meets the recommendation criteria.',
      recommendation_reason: 'Route A is ineligible: Contains a No Travel checkpoint.',
    })
    render(<RouteCards plan={plan} selectedRouteId="blocked" onSelect={() => {}} />)
    expect(screen.getByRole('alert').textContent).toContain(plan.recommendation_summary)
    expect(screen.getByRole('alert').textContent).not.toContain(plan.recommendation_reason)
    expect(screen.getByText(plan.recommendation_reason).closest('details')?.open).toBe(false)
    expect(screen.queryByText(/recommended \(previous result\)/)).toBeNull()
  })
})
