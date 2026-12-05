"""Optional route exploration uses provider roads and a separate bounded budget."""

from dataclasses import replace
from unittest.mock import patch

import pytest
import requests

from planner.http_utils import Deadline
from planner.routing import providers
from planner.routing.candidates import acceptable_candidate, corridor_waypoints
from planner.routing.models import Route, cumulative_distances_miles, routes_are_duplicates

ORIGIN = (0.0, 0.0)
DESTINATION = (0.0, 3.5)


def route(latitude=0.0, *, provider='openrouteservice'):
    return Route(
        id='provider-id',
        geometry=[ORIGIN, (latitude, 1.2), (latitude, 2.3), DESTINATION],
        distance_miles=250.0 if latitude == 0 else 265.0,
        duration_seconds=15_000.0 if latitude == 0 else 16_200.0,
        provider=provider,
        vehicle_profile='truck (driving-hgv)' if provider == 'openrouteservice' else 'car',
    )


def test_native_single_route_can_gain_two_real_provider_options(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'unit-test-only')
    original, north, south = route(), route(0.3), route(-0.3)
    with (
        patch.object(providers.OpenRouteServiceProvider, 'get_routes', return_value=[original]),
        patch.object(providers.OSRMProvider, 'get_routes', return_value=[route(provider='osrm')]),
        patch.object(
            providers.OpenRouteServiceProvider, 'get_via_routes',
            side_effect=[[north], [south]],
        ) as via,
        patch.object(providers.OSRMProvider, 'get_via_routes') as car_via,
    ):
        routes, warnings = providers.get_routes(
            ORIGIN, DESTINATION, deadline=Deadline(50, reserve_seconds=2),
        )
    assert routes == [original, north, south]
    assert [item.id for item in routes] == ['route-1', 'route-2', 'route-3']
    assert [item.geometry for item in routes] == [original.geometry, north.geometry, south.geometry]
    assert all(item.vehicle_profile == 'truck (driving-hgv)' for item in routes)
    assert not original.limitations
    assert all(providers.VIA_LIMITATION in item.limitations for item in (north, south))
    assert via.call_count == 2
    car_via.assert_not_called()
    assert any('Added 2 provider-calculated' in warning for warning in warnings)
    assert not any('returned 1 distinct' in warning for warning in warnings)


def test_unavailable_truck_corridors_can_use_disclosed_osrm_routes():
    original = route()
    north, south = route(0.3, provider='osrm'), route(-0.3, provider='osrm')
    warnings = []
    with (
        patch.object(
            providers.OpenRouteServiceProvider, 'get_via_routes',
            side_effect=providers.NoRouteError('No connecting truck road near via point'),
        ) as truck,
        patch.object(
            providers.OSRMProvider, 'get_via_routes', side_effect=[[north], [south]],
        ) as car,
    ):
        routes = providers._supplement_with_via_routes(
            [original], ORIGIN, DESTINATION, 3, warnings,
            api_key='unit-test-only', deadline=Deadline(50),
        )
    assert routes == [original, north, south]
    assert truck.call_count + car.call_count == 4
    assert [item.vehicle_profile for item in routes] == ['truck (driving-hgv)', 'car', 'car']
    assert all(providers.VIA_LIMITATION in item.limitations for item in (north, south))


def test_duplicate_responses_do_not_fill_missing_route_slots(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'unit-test-only')
    with (
        patch.object(providers.OpenRouteServiceProvider, 'get_routes', return_value=[route()]),
        patch.object(providers.OSRMProvider, 'get_routes', return_value=[route(provider='osrm')]),
        patch.object(providers.OpenRouteServiceProvider, 'get_via_routes',
                     side_effect=lambda *args, **kwargs: [route()]) as truck,
        patch.object(providers.OSRMProvider, 'get_via_routes',
                     side_effect=lambda *args, **kwargs: [route(provider='osrm')]) as car,
    ):
        routes, warnings = providers.get_routes(ORIGIN, DESTINATION, deadline=Deadline(50))
    assert len(routes) == 1
    assert truck.call_count + car.call_count == 4
    assert any('returned 1 distinct' in warning for warning in warnings)


@pytest.mark.parametrize('turnaround', [(0.0, 0.95), (0.05, 1.0)])
def test_via_retracing_or_spur_cannot_count_as_a_new_corridor(turnaround):
    # Both variants add about 5% mileage: the normal distance-aware deduper
    # keeps them, but neither substitutes a different route for the old road.
    geometry = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
    original = replace(
        route(provider='osrm'), geometry=geometry,
        distance_miles=cumulative_distances_miles(geometry)[-1],
    )
    repeated_geometry = [geometry[0], geometry[1], turnaround, geometry[1], geometry[2]]
    repeated = replace(
        original, geometry=repeated_geometry,
        distance_miles=cumulative_distances_miles(repeated_geometry)[-1],
        duration_seconds=original.duration_seconds * 1.05,
    )
    assert acceptable_candidate(repeated, original)
    assert not routes_are_duplicates(original, repeated)
    with patch.object(providers.OSRMProvider, 'get_via_routes', return_value=[repeated]):
        actual = providers._supplement_with_via_routes(
            [original], geometry[0], geometry[-1], 3, [], deadline=Deadline(50),
        )
    assert actual == [original]
    assert providers.VIA_LIMITATION not in repeated.limitations


def test_via_genuinely_diverging_corridor_survives_retracing_filter():
    original = route(provider='osrm')
    alternative = route(0.3, provider='osrm')
    with patch.object(providers.OSRMProvider, 'get_via_routes', return_value=[alternative]):
        actual = providers._supplement_with_via_routes(
            [original], ORIGIN, DESTINATION, 3, [], deadline=Deadline(50),
        )
    # The second identical provider response also compares against the newly
    # accepted alternative, so it cannot add a third option.
    assert actual == [original, alternative]
    assert providers.VIA_LIMITATION in alternative.limitations


def test_no_optional_calls_when_three_routes_already_exist():
    originals = [route(), route(0.3), route(-0.3)]
    with patch.object(providers.OSRMProvider, 'get_via_routes') as via:
        actual = providers._supplement_with_via_routes(
            originals, ORIGIN, DESTINATION, 3, [], deadline=Deadline(50),
        )
    assert actual is originals
    via.assert_not_called()


def test_optional_failure_preserves_weather_time_and_the_primary_route():
    now = [1000.0]
    parent = Deadline(24, clock=lambda: now[0])
    original = route()
    calls = []

    def slow(*args, deadline, **kwargs):
        budget = deadline.usable()
        calls.append(budget)
        assert 0 < budget <= 4
        now[0] += budget
        raise providers.ProviderError('timed out', code='provider_timeout')

    warnings = []
    with (
        patch.object(providers.OpenRouteServiceProvider, 'get_via_routes', side_effect=slow),
        patch.object(providers.OSRMProvider, 'get_via_routes', side_effect=slow),
    ):
        actual = providers._supplement_with_via_routes(
            [original], ORIGIN, DESTINATION, 3, warnings,
            api_key='unit-test-only', deadline=parent,
        )
    assert actual == [original]
    assert len(calls) == 3
    assert now[0] - 1000 <= 12
    assert parent.usable() >= 12
    assert any('time budget' in warning for warning in warnings)


def test_optional_search_skips_if_only_weather_reserve_remains():
    original = route()
    warnings = []
    with patch.object(providers.OSRMProvider, 'get_via_routes') as via:
        actual = providers._supplement_with_via_routes(
            [original], ORIGIN, DESTINATION, 3, warnings, deadline=Deadline(12),
        )
    assert actual == [original]
    via.assert_not_called()
    assert any('leave time for weather' in warning for warning in warnings)


def test_native_supplement_also_keeps_weather_budget():
    now = [1000.0]
    parent = Deadline(18, clock=lambda: now[0])
    original = route()

    def slow(*args, deadline, **kwargs):
        assert deadline.usable() == pytest.approx(6)
        now[0] += deadline.usable()
        raise providers.ProviderError('slow optional provider', code='provider_timeout')

    with patch.object(providers.OSRMProvider, 'get_routes', side_effect=slow):
        result = providers._supplement_with_osrm(
            [original], ORIGIN, DESTINATION, 3, [], deadline=parent,
        )
    assert result == [original]
    assert parent.usable() == pytest.approx(12)


@pytest.mark.parametrize('changes', [
    {'distance_miles': 337.51},
    {'duration_seconds': 22_501},
    {'distance_miles': float('nan')},
    {'geometry': [(0.1, 0), (0.3, 1.2), (0.3, 2.3), DESTINATION]},
    {'geometry': [ORIGIN, (float('nan'), 1.2), DESTINATION]},
])
def test_candidate_quality_rejects_excess_detours_and_bad_geometry(changes):
    assert not acceptable_candidate(replace(route(0.3), **changes), route())


def test_malformed_optional_provider_data_preserves_valid_route():
    original = route()
    with patch.object(
        providers.OSRMProvider, 'get_via_routes', side_effect=ValueError('bad distance'),
    ):
        actual = providers._supplement_with_via_routes(
            [original], ORIGIN, DESTINATION, 3, [], deadline=Deadline(50),
        )
    assert actual == [original]


def test_quota_failure_is_not_repeated_for_the_second_corridor():
    with (
        patch.object(
            providers.OpenRouteServiceProvider, 'get_via_routes',
            side_effect=providers.ProviderError('quota', code='rate_limited', status_code=429),
        ) as truck,
        patch.object(providers.OSRMProvider, 'get_via_routes',
                     side_effect=lambda *args, **kwargs: [route(provider='osrm')]),
    ):
        result = providers._supplement_with_via_routes(
            [route()], ORIGIN, DESTINATION, 3, [],
            api_key='unit-test-only', deadline=Deadline(50),
        )
    assert len(result) == 1
    assert truck.call_count == 1


def test_via_osrm_request_uses_real_waypoints_and_never_retries_quota():
    response = requests.Response()
    response.status_code = 429
    response._content = b'{}'
    with patch('planner.http_utils._request_once', return_value=response) as request:
        with pytest.raises(providers.ProviderError) as exc:
            providers.OSRMProvider().get_via_routes(
                ORIGIN, DESTINATION, [(0.3, 1.2), (0.3, 2.3)], deadline=Deadline(4),
            )
    assert exc.value.code == 'rate_limited'
    assert request.call_count == 1
    assert '/0.0,0.0;1.2,0.3;2.3,0.3;3.5,0.0' in request.call_args.args[1]
    params = request.call_args.kwargs['params']
    assert params['alternatives'] == 'false'
    assert params['continue_straight'] == 'true'
    assert params['radiuses'] == '5000;5000;5000;5000'


def test_via_ors_payload_omits_native_alternatives_and_keeps_hgv():
    candidate = route(0.3)
    data = {'features': [{
        'properties': {'summary': {'distance': 426000, 'duration': 16200}},
        'geometry': {'coordinates': [[lon, lat] for lat, lon in candidate.geometry]},
    }]}
    with patch('planner.routing.providers._post_json', return_value=data) as request:
        result = providers.OpenRouteServiceProvider('unit-test-only').get_via_routes(
            ORIGIN, DESTINATION, [(0.3, 1.2), (0.3, 2.3)], deadline=Deadline(4),
        )
    payload = request.call_args.args[1]
    assert payload['coordinates'] == [[0.0, 0.0], [1.2, 0.3], [2.3, 0.3], [3.5, 0.0]]
    assert payload['radiuses'] == [350] * 4
    assert payload['optimized'] is False
    assert 'alternative_routes' not in payload
    assert request.call_args.kwargs['max_retries'] == 0
    assert result[0].geometry == candidate.geometry
    assert result[0].vehicle_profile == 'truck (driving-hgv)'


def test_corridors_follow_road_progress_and_use_opposite_sides():
    candidates = corridor_waypoints(route())
    assert len(candidates) == 2
    north, south = candidates
    assert len(north) == len(south) == 2
    assert all(point[0] > 0 for point in north)
    assert all(point[0] < 0 for point in south)
    assert north[0][1] < north[1][1]
    assert south[0][1] < south[1][1]
    assert corridor_waypoints(replace(route(), geometry=[(0, 0), (0, 0.01)])) == []
