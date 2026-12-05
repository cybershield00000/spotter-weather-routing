"""Phase 6 tests: orchestrator, final response shape, errors, retries.

Covers tasks 056-059 end-to-end through POST /api/v1/plan/ with all
provider HTTP mocked. Live verification is task 060 (docs/E2E_EVIDENCE.md).
"""

import itertools
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import pytest
import requests as requests_lib
from rest_framework.test import APIClient

from planner.routing import providers
from planner.routing.models import Route
from planner.services import planning
from planner.weather import open_meteo

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)


@pytest.fixture
def client():
    open_meteo.default_client.clear_cache()
    return APIClient()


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


def _straight_route(route_id='route-1', total_miles=110.0, duration=7200.0, lat=0.0):
    lon_span = total_miles / 69.0934
    return Route(
        id=route_id,
        geometry=[(lat, 0.0), (lat, lon_span / 2), (lat, lon_span)],
        distance_miles=total_miles,
        duration_seconds=duration,
        provider='test',
    )


def _hourly_payload(start, hours=120, wind_kmh=16.09344):
    times, wind, gusts, rain, showers, snow, codes = [], [], [], [], [], [], []
    for h in range(hours):
        moment = start + timedelta(hours=h)
        times.append(moment.strftime('%Y-%m-%dT%H:%M'))
        wind.append(wind_kmh)
        gusts.append(wind_kmh * 2)
        rain.append(0.0)
        showers.append(0.0)
        snow.append(0.0)
        codes.append(0)
    return {
        'latitude': 0.0,
        'longitude': 0.0,
        'hourly_units': {
            'time': 'iso8601',
            'wind_speed_10m': 'km/h',
            'wind_gusts_10m': 'km/h',
            'rain': 'mm',
            'showers': 'mm',
            'snowfall': 'cm',
            'weather_code': 'wmo code',
        },
        'hourly': {
            'time': times,
            'wind_speed_10m': wind,
            'wind_gusts_10m': gusts,
            'rain': rain,
            'showers': showers,
            'snowfall': snow,
            'weather_code': codes,
        },
    }


PAYLOAD = {
    'origin': {'lat': 0.0, 'lon': 0.0},
    'destination': {'lat': 0.0, 'lon': 1.59},
    'departure_at': '2026-12-06T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


def _plan_with_weather(client, routes, payload_by_location_count, payload=None):
    """POST /plan/ with mocked routing + mocked Open-Meteo HTTP."""
    payload = payload or PAYLOAD
    with (
        patch(
            'planner.services.planning.get_routes',
            return_value=(routes, []),
        ),
        patch(
            'planner.http_utils.requests.request',
            return_value=_mock_response(payload_by_location_count),
        ),
    ):
        return client.post('/api/v1/plan/', payload, format='json')


# --- 056/057 full pipeline + final shape ---

def test_plan_full_shape_and_recommendation(client):
    route_a = _straight_route('route-1', duration=7200.0, lat=0.0)
    route_b = _straight_route('route-2', duration=5400.0, lat=1.0)
    # 12 checkpoints total (6 per route), all calm 10 mph wind.
    payloads = [_hourly_payload(datetime(2026, 12, 5, 0, 0))] * 12
    payload = dict(PAYLOAD, origin={**PAYLOAD['origin'], 'name': 'Selected origin'})
    response = _plan_with_weather(client, [route_a, route_b], payloads, payload=payload)
    assert response.status_code == 200
    body = response.json()

    for key in (
        'request_id', 'origin', 'destination', 'departure_at', 'load_lb',
        'sampling_interval_miles', 'routes', 'recommended_route_id',
        'recommendation_reason', 'recommendation_summary',
        'forecast_reference_time', 'forecast_frames',
        'warnings', 'data_sources',
    ):
        assert key in body, key
    assert len(body['routes']) == 2
    # Equal risk -> shortest travel time wins (lexicographic step 4).
    assert body['recommended_route_id'] == 'route-2'
    assert 'Route B is recommended' in body['recommendation_reason']
    assert 'Route B wins on shortest travel time' in body['recommendation_summary']
    assert body['data_sources']['geocoding'] == 'provided-coordinates'
    assert body['origin']['name'] == 'Selected origin'

    route = body['routes'][0]
    assert route['risk_miles']['low'] == pytest.approx(110.0)
    assert route['average_risk'] == pytest.approx(0.0)
    assert route['average_risk_coverage_ratio'] == 1.0
    assert route['eligible'] is True
    assert route['eligibility_reasons'] == []
    checkpoint = route['checkpoints'][0]
    assert checkpoint['risk'] == {
        'level': 'low',
        'score': 0,
        'reasons': checkpoint['risk']['reasons'],
    }
    assert any('Wind' in r for r in checkpoint['risk']['reasons'])
    assert len(body['forecast_frames']) == 49
    # F09: compact frame values; last element is the risk score (0 = Low).
    assert body['forecast_frames'][0]['values'][0][5] == 0
    assert body['forecast_value_fields'][-1] == 'risk_score'


@pytest.mark.parametrize('name', [None, {'invalid': 'label'}, 'x' * 201])
def test_invalid_coordinate_label_is_rejected_before_provider_calls(client, name):
    payload = dict(PAYLOAD, origin={**PAYLOAD['origin'], 'name': name})
    with patch('planner.services.planning.get_routes') as routing:
        response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 400
    assert 'name must be a string' in response.json()['error']['fields']['origin']
    routing.assert_not_called()


def test_plan_load_rule_flows_through_api(client):
    # 40 mph wind (64.37376 km/h) + load 40,001 -> Severe via load rule.
    route = _straight_route('route-1')
    payloads = [_hourly_payload(datetime(2026, 12, 5, 0, 0), wind_kmh=64.37376)] * 6
    payload = dict(PAYLOAD, load_lb=40001)
    response = _plan_with_weather(client, [route], payloads, payload=payload)
    assert response.status_code == 200
    body = response.json()
    checkpoint = body['routes'][0]['checkpoints'][0]
    assert checkpoint['weather']['wind_mph'] == pytest.approx(40.0)
    assert checkpoint['risk']['level'] == 'severe'
    assert any('load rules' in r for r in checkpoint['risk']['reasons'])
    assert body['routes'][0]['risk_miles']['severe'] == pytest.approx(110.0)
    # Severe is still eligible (only No Travel / Unknown disqualify).
    assert body['recommended_route_id'] == 'route-1'


def test_plan_no_travel_wind_blocks_recommendation(client):
    # 60 mph wind (96.56064 km/h) -> No Travel everywhere.
    route = _straight_route('route-1')
    payloads = [_hourly_payload(datetime(2026, 12, 5, 0, 0), wind_kmh=96.56064)] * 6
    response = _plan_with_weather(client, [route], payloads)
    body = response.json()
    assert body['routes'][0]['checkpoints'][0]['risk']['level'] == 'no_travel'
    assert body['routes'][0]['eligible'] is False
    assert body['recommended_route_id'] is None
    assert 'Postpone' in body['recommendation_reason']
    assert any('No route is eligible' in w for w in body['warnings'])


# --- 058 structured errors ---

def test_plan_provider_timeout_error_code(client):
    with patch(
        'planner.services.planning.get_routes',
        side_effect=providers.ProviderError('timed out', code='provider_timeout'),
    ):
        response = client.post('/api/v1/plan/', PAYLOAD, format='json')
    assert response.status_code == 502
    assert response.json()['error']['code'] == 'provider_timeout'
    assert 'Traceback' not in response.content.decode()


def test_plan_rate_limit_and_auth_error_codes(client):
    for code in ('rate_limited', 'auth_failed'):
        with patch(
            'planner.services.planning.get_routes',
            side_effect=providers.ProviderError('x', code=code),
        ):
            response = client.post('/api/v1/plan/', PAYLOAD, format='json')
        assert response.status_code == 502
        assert response.json()['error']['code'] == code


def test_routing_timeout_maps_to_provider_timeout_code():
    with (
        patch(
            'planner.http_utils.requests.request',
            side_effect=requests_lib.Timeout('slow'),
        ),
        patch('planner.http_utils.time.sleep', return_value=None),
        pytest.raises(providers.ProviderError) as excinfo,
    ):
        providers.OSRMProvider().get_routes((0.0, 0.0), (1.0, 1.0))
    assert excinfo.value.code == 'provider_timeout'


def test_unexpected_error_is_structured_without_traceback(client):
    with patch(
        'planner.services.planning.get_routes', side_effect=RuntimeError('boom')
    ):
        response = client.post('/api/v1/plan/', PAYLOAD, format='json')
    assert response.status_code == 500
    assert response.json()['error']['code'] == 'internal_error'
    assert 'Traceback' not in response.content.decode()
    assert 'boom' not in response.content.decode()


# --- 059 retries + checkpoint limit ---

def test_transient_503_is_retried_then_succeeds():
    ok = _mock_response({'code': 'Ok', 'routes': []})
    busy = _mock_response({}, status_code=503)
    with (
        patch(
            'planner.http_utils.requests.request', side_effect=[busy, ok]
        ) as mock_req,
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
    ):
        from planner.http_utils import request_with_retries

        response = request_with_retries('GET', 'https://example.invalid', timeout=5)
    assert response.status_code == 200
    assert mock_req.call_count == 2
    assert mock_sleep.called


def test_retry_after_header_is_respected_not_shortened():
    # F08: Retry-After must never be shortened (the old 2 s cap
    # retried earlier than the provider allowed). Without a
    # deadline the full 30 s delay is used (sleep is mocked).
    busy = _mock_response({}, status_code=429, headers={'Retry-After': '30'})
    ok = _mock_response({})
    with (
        patch(
            'planner.http_utils.requests.request', side_effect=[busy, ok]
        ),
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
    ):
        from planner.http_utils import request_with_retries

        request_with_retries('GET', 'https://example.invalid', timeout=5)
    assert mock_sleep.call_args.args[0] == 30.0


def test_non_transient_400_is_not_retried():
    bad = _mock_response({}, status_code=400)
    with (
        patch('planner.http_utils.requests.request', return_value=bad) as mock_req,
        patch('planner.http_utils.time.sleep', return_value=None) as mock_sleep,
    ):
        from planner.http_utils import request_with_retries

        response = request_with_retries('GET', 'https://example.invalid', timeout=5)
    assert response.status_code == 400
    assert mock_req.call_count == 1
    assert not mock_sleep.called


def test_checkpoint_limit_fails_loudly(client, monkeypatch):
    monkeypatch.setattr(planning, 'MAX_CHECKPOINTS_PER_ROUTE', 3)
    route = _straight_route('route-1')  # 110 mi @ 25 mi -> 6 checkpoints
    with patch(
        'planner.services.planning.get_routes', return_value=([route], [])
    ):
        response = client.post('/api/v1/plan/', PAYLOAD, format='json')
    assert response.status_code == 400
    error = response.json()['error']
    assert error['code'] == 'too_many_checkpoints'
    assert 'sampling_interval_miles' in error['fields']


def test_orchestrator_direct_call():
    """plan_trip is callable without HTTP (task 056 single service call)."""
    route = _straight_route('route-1')
    payloads = [_hourly_payload(datetime(2026, 12, 5, 0, 0))] * 6
    open_meteo.default_client.clear_cache()
    with (
        patch('planner.services.planning.get_routes', return_value=([route], [])),
        patch(
            'planner.http_utils.requests.request',
            return_value=_mock_response(payloads),
        ),
    ):
        result = planning.plan_trip(PAYLOAD)
    assert result['recommended_route_id'] == 'route-1'
    assert result['routes'][0]['checkpoints'][0]['risk']['level'] == 'low'


def test_plan_error_validation_shape():
    with pytest.raises(planning.PlanError) as excinfo:
        planning.plan_trip({'origin': 'A'})
    assert excinfo.value.code == 'validation_error'
    body = excinfo.value.to_dict()
    assert 'destination' in body['error']['fields']
    assert 'message' not in body['error']  # field errors use fields, per API.md
