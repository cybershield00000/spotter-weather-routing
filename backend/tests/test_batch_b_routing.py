"""Batch B regressions: F04 provenance, F05 ORS fallback, F06 dedupe,
F08 deadline + Retry-After. All provider HTTP is mocked; no live
quota is used. Each test fails on the audited revision (a330a5e /
feae3c3) and passes after the fix.
"""

import itertools
import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock, patch

import pytest
import requests as requests_lib
from rest_framework.test import APIClient

from planner.http_utils import (
    Deadline,
    DeadlineExceededError,
    parse_retry_after,
    request_with_retries,
)
from planner.routing import providers
from planner.routing.models import (
    Route,
    cumulative_distances_miles,
    dedupe_routes,
    route_to_dict,
    routes_are_duplicates,
)
from planner.weather import open_meteo

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)

ORS_RESPONSE = {
    'features': [
        {
            'properties': {'summary': {'distance': 362000.0, 'duration': 12600.0}},
            'geometry': {
                'type': 'LineString',
                'coordinates': [[-96.7970, 32.7767], [-96.0, 31.5], [-95.3698, 29.7604]],
            },
        }
    ]
}


def _mock_response(payload, status_code=200, headers=None):
    response = Mock()
    response.status_code = status_code
    response.headers = headers or {}
    response.json.return_value = payload
    # R2: the transport reads streamed chunks under a total
    # deadline; expose the encoded body the same way.
    body = json.dumps(payload).encode('utf-8')
    response.content = body
    response.iter_content = lambda chunk_size=8192: iter([body])
    reads = itertools.cycle([body, b''])
    response.raw.read1 = lambda amt=None, decode_content=None: next(reads)
    response.close = Mock()
    return response


def _route(route_id, geometry, distance_miles=None, provider='test', profile='car'):
    if distance_miles is None:
        distance_miles = cumulative_distances_miles(geometry)[-1]
    return Route(
        id=route_id,
        geometry=geometry,
        distance_miles=distance_miles,
        duration_seconds=7200.0,
        provider=provider,
        vehicle_profile=profile,
    )


# --- F06 geometry deduplication ---

def test_f06_same_path_different_vertex_density_dedupes():
    sparse = _route('a', [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)])
    dense = _route(
        'b',
        [(0.0, 0.0), (0.0, 0.25), (0.0, 0.5), (0.0, 1.0), (0.0, 1.5), (0.0, 2.0)],
    )
    assert routes_are_duplicates(sparse, dense)
    assert len(dedupe_routes([sparse, dense])) == 1


def test_f06_different_paths_sharing_old_signature_are_kept():
    # Both share start, middle *array element* and end (the old
    # signature) and have equal distances, but trace different
    # corridors between those picks. Old code dropped one.
    north = _route('n', [(0.0, 0.0), (0.5, 0.5), (0.0, 1.0), (0.5, 1.5), (0.0, 2.0)])
    south = _route('s', [(0.0, 0.0), (-0.5, 0.5), (0.0, 1.0), (-0.5, 1.5), (0.0, 2.0)])
    assert north.distance_miles == pytest.approx(south.distance_miles)
    assert not routes_are_duplicates(north, south)
    assert len(dedupe_routes([north, south])) == 2


def test_f06_shared_terminals_different_corridors_preserved():
    via_north = _route('n', [(0.0, 0.0), (1.0, 1.0), (0.0, 2.0)])
    via_south = _route('s', [(0.0, 0.0), (-1.0, 1.0), (0.0, 2.0)])
    assert len(dedupe_routes([via_north, via_south])) == 2


def test_f06_identical_routes_still_dedupe():
    first = _route('a', [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)])
    twin = _route('b', [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)])
    assert len(dedupe_routes([first, twin])) == 1


# --- F05 ORS structured errors + single-HGV retry ---

def test_f05_ors_error_code_2004_preserved_from_http_body():
    body = {'error': {'code': 2004, 'message': 'alternatives too long'}}
    with patch(
        'planner.http_utils.requests.request',
        return_value=_mock_response(body, status_code=400),
    ), pytest.raises(providers.ProviderError) as excinfo:
        providers._post_json('https://example.invalid', {})
    assert excinfo.value.provider_code == 2004
    assert excinfo.value.code == 'ors_alternatives_rejected'
    assert excinfo.value.status_code == 400


def test_f05_alternatives_rejected_retries_single_hgv_route():
    rejected = providers.ProviderError(
        'alternatives too long', code='ors_alternatives_rejected', provider_code=2004
    )
    with patch(
        'planner.routing.providers._post_json',
        side_effect=[rejected, ORS_RESPONSE],
    ) as mock_post:
        routes = providers.OpenRouteServiceProvider('test-key-not-real').get_routes(
            (32.7767, -96.7970), (32.9, -96.7)  # short: alternatives requested
        )
    assert len(routes) == 1
    assert routes[0].vehicle_profile == 'truck (driving-hgv)'
    assert mock_post.call_count == 2
    first_payload = mock_post.call_args_list[0].args[1]
    second_payload = mock_post.call_args_list[1].args[1]
    assert 'alternative_routes' in first_payload
    assert 'alternative_routes' not in second_payload


def test_f05_other_400_is_not_retried():
    bad = providers.ProviderError('bad request', provider_code=2001, status_code=400)
    with patch(
        'planner.routing.providers._post_json', side_effect=bad
    ) as mock_post, pytest.raises(providers.ProviderError):
        providers.OpenRouteServiceProvider('test-key-not-real').get_routes(
            (32.7767, -96.7970), (32.9, -96.7)
        )
    assert mock_post.call_count == 1


def test_f05_three_distinct_alternatives_parse():
    def osrm_route(mid_lat, mid_lon, distance):
        return {
            'distance': distance,
            'duration': 7200.0,
            'geometry': {
                'type': 'LineString',
                'coordinates': [[0.0, 0.0], [mid_lon, mid_lat], [2.0, 0.0]],
            },
        }

    response = {
        'code': 'Ok',
        'routes': [
            osrm_route(0.0, 1.0, 222000.0),
            osrm_route(1.0, 1.0, 260000.0),
            osrm_route(-1.0, 1.0, 260000.0),
        ],
    }
    routes = providers.OSRMProvider.parse_response(response)
    assert len(routes) == 3
    assert all(route.vehicle_profile == 'car' for route in routes)


# --- F04 provenance ---

def test_f04_route_dict_carries_vehicle_profile():
    route = _route('r', [(0.0, 0.0), (0.0, 1.0)], provider='openrouteservice',
                   profile='truck (driving-hgv)')
    data = route_to_dict(route, DEPARTURE)
    assert data['provider'] == 'openrouteservice'
    assert data['vehicle_profile'] == 'truck (driving-hgv)'
    assert data['timing_is_estimate'] is True
    assert 'limitations' in data


def _hourly_payload(start, hours=120):
    times = [(start + timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M') for h in range(hours)]
    return {
        'hourly_units': {
            'time': 'iso8601', 'wind_speed_10m': 'km/h', 'wind_gusts_10m': 'km/h',
            'rain': 'mm', 'showers': 'mm', 'snowfall': 'cm', 'weather_code': 'wmo code',
        },
        'hourly': {
            'time': times,
            'wind_speed_10m': [16.09344] * hours,
            'wind_gusts_10m': [32.18688] * hours,
            'rain': [0.0] * hours,
            'showers': [0.0] * hours,
            'snowfall': [0.0] * hours,
            'weather_code': [0] * hours,
        },
    }


def _straight(route_id, lat, provider, profile, duration=7200.0):
    return Route(
        id=route_id,
        geometry=[(lat, 0.0), (lat, 0.8), (lat, 1.59)],
        distance_miles=110.0,
        duration_seconds=duration,
        provider=provider,
        vehicle_profile=profile,
        limitations=['test limitation'],
    )


PAYLOAD = {
    'origin': {'lat': 0.0, 'lon': 0.0},
    'destination': {'lat': 0.0, 'lon': 1.59},
    'departure_at': '2026-12-06T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


@pytest.fixture
def client():
    open_meteo.default_client.clear_cache()
    return APIClient()


def _plan(client, routes, checkpoint_count):
    payloads = [_hourly_payload(datetime(2026, 12, 5, 0, 0))] * checkpoint_count
    with (
        patch('planner.services.planning.get_routes', return_value=(routes, [])),
        patch(
            'planner.http_utils.requests.request',
            return_value=_mock_response(payloads),
        ),
    ):
        return client.post('/api/v1/plan/', PAYLOAD, format='json')


def test_f04_mixed_provider_provenance_and_wording(client):
    truck = _straight('route-1', 0.0, 'openrouteservice', 'truck (driving-hgv)')
    car = _straight('route-2', 1.0, 'osrm', 'car', duration=5400.0)
    response = _plan(client, [truck, car], 12)
    assert response.status_code == 200
    body = response.json()
    assert body['routes'][0]['vehicle_profile'] == 'truck (driving-hgv)'
    assert body['routes'][1]['vehicle_profile'] == 'car'
    assert body['routes'][0]['provider'] == 'openrouteservice'
    assert body['routes'][1]['provider'] == 'osrm'
    assert body['data_sources']['routing'] == ['openrouteservice', 'osrm']
    reason = body['recommendation_reason']
    assert 'weather-based preference' in reason
    assert 'truck restrictions were not verified' in reason
    assert 'car-profile' in reason


def test_f04_truck_only_wording_has_no_car_caveat(client):
    truck = _straight('route-1', 0.0, 'openrouteservice', 'truck (driving-hgv)')
    response = _plan(client, [truck], 6)
    body = response.json()
    assert body['data_sources']['routing'] == ['openrouteservice']
    assert 'car-profile' not in body['recommendation_reason']


def test_f05_three_alternatives_end_to_end(client):
    # Mocked-fixture evidence (no live provider call): three
    # genuinely distinct corridors flow through the full pipeline.
    routes = [
        _straight('route-1', 0.0, 'osrm', 'car'),
        _straight('route-2', 1.0, 'osrm', 'car', duration=5400.0),
        _straight('route-3', 2.0, 'osrm', 'car', duration=6000.0),
    ]
    response = _plan(client, routes, 18)
    assert response.status_code == 200
    body = response.json()
    assert len(body['routes']) == 3
    assert body['recommended_route_id'] == 'route-2'  # equal risk, fastest


# --- F08 Retry-After parsing ---

@pytest.mark.parametrize(
    'header,expected',
    [
        ('60', 60.0),
        ('0', 0.0),
        ('-5', None),       # negative rejected
        ('inf', None),      # non-finite rejected
        ('nan', None),      # non-finite rejected
        ('garbage', None),  # invalid rejected
        ('', None),
        (None, None),
    ],
)
def test_f08_parse_retry_after_seconds(header, expected):
    assert parse_retry_after(header) == expected


def test_f08_parse_retry_after_http_date():
    now = datetime(2026, 12, 6, 8, 0, 0, tzinfo=UTC)
    header = format_datetime(now + timedelta(seconds=45))
    assert parse_retry_after(header, now=now) == pytest.approx(45.0, abs=1.0)
    past = format_datetime(now - timedelta(seconds=10))
    assert parse_retry_after(past, now=now) == 0.0


def test_f08_retry_after_60_never_becomes_2s_retry():
    busy = _mock_response({}, status_code=429, headers={'Retry-After': '60'})
    deadline = Deadline(50.0, reserve_seconds=2.0)
    with (
        patch('planner.http_utils.requests.request', return_value=busy),
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
        pytest.raises(DeadlineExceededError) as excinfo,
    ):
        request_with_retries('GET', 'https://example.invalid', timeout=5, deadline=deadline)
    assert excinfo.value.retry_after_seconds == 60.0
    mock_sleep.assert_not_called()  # never slept 2 s and retried early


def test_f08_retry_after_http_date_used_in_flow():
    future = format_datetime(datetime.now(UTC) + timedelta(seconds=30))
    busy = _mock_response({}, status_code=503, headers={'Retry-After': future})
    ok = _mock_response({})
    with (
        patch('planner.http_utils.requests.request', side_effect=[busy, ok]),
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
    ):
        request_with_retries('GET', 'https://example.invalid', timeout=5)
    delay = mock_sleep.call_args.args[0]
    assert 25.0 < delay <= 30.0


def test_f08_invalid_retry_after_falls_back_to_backoff():
    busy = _mock_response({}, status_code=429, headers={'Retry-After': '-5'})
    ok = _mock_response({})
    with (
        patch('planner.http_utils.requests.request', side_effect=[busy, ok]),
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
    ):
        request_with_retries('GET', 'https://example.invalid', timeout=5)
    assert mock_sleep.call_args.args[0] == 0.5  # backoff, never negative


def test_f08_attempt_timeout_bounded_by_deadline():
    ok = _mock_response({})
    deadline = Deadline(5.0, reserve_seconds=1.0)
    with patch(
        'planner.http_utils.requests.request', return_value=ok
    ) as mock_req:
        request_with_retries('GET', 'https://example.invalid', timeout=20, deadline=deadline)
    assert mock_req.call_args.kwargs['timeout'] == pytest.approx(4.0, abs=0.5)


class _FakeClock:
    def __init__(self):
        self.now_value = 1000.0

    def now(self):
        return self.now_value

    def advance(self, seconds):
        self.now_value += float(seconds)


def test_f08_failure_chain_terminates_within_budget(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key-not-real')
    clock = _FakeClock()
    calls = {'count': 0}

    def fake_request(method, url, timeout=None, **kwargs):
        calls['count'] += 1
        if calls['count'] <= 3:  # ORS attempts fail fast
            clock.advance(0.1)
            raise requests_lib.ConnectionError('down')
        clock.advance(timeout or 0)  # OSRM attempt burns its timeout
        raise requests_lib.Timeout('slow')

    deadline = Deadline(10.0, reserve_seconds=1.0, clock=clock.now)
    started = clock.now()
    with (
        patch('planner.http_utils.requests.request', side_effect=fake_request),
        patch('planner.http_utils.time.sleep', side_effect=clock.advance),
        pytest.raises(providers.ProviderError),
    ):
        providers.get_routes((0.0, 0.0), (1.0, 1.0), deadline=deadline)
    elapsed = clock.now() - started
    assert calls['count'] >= 4  # ORS tried, then OSRM fallback tried
    assert elapsed <= 10.0  # whole chain inside the budget
