"""Batch B regression: F09 normalized response payload + byte budget.

The two audit scenarios are reproduced with synthetic routes and a
mocked Open-Meteo HTTP layer (no live provider calls):
- 3 routes x 1000 mi @ 10 mi = 303 checkpoints (was 5,689,010 bytes)
- 1 route  x 2500 mi @ 10 mi = 251 checkpoints (was 4,733,450 bytes)
Both must serialize (compact production JSON) to <= 4,000,000 bytes.
"""

import itertools
import json
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest

from planner.routing.models import Route
from planner.services import planning
from planner.weather import open_meteo

BUDGET = 4_000_000


def _mock_response(payload, status_code=200):
    response = Mock()
    response.status_code = status_code
    response.headers = {}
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


def _hourly_payload(start, hours=160):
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


def _weather_http(payload):
    """Return one payload per requested latitude (batched chunks)."""

    def fake_request(method, url, params=None, **kwargs):
        count = len((params or {}).get('latitude', '').split(','))
        return _mock_response([payload] * count)

    return fake_request


def _long_route(route_id, miles, lat, duration_hours):
    return Route(
        id=route_id,
        geometry=[(lat, 0.0), (lat, 10.0), (lat, 20.0)],
        distance_miles=float(miles),
        duration_seconds=duration_hours * 3600.0,
        provider='test',
    )


PAYLOAD = {
    'origin': {'lat': 0.0, 'lon': 0.0},
    'destination': {'lat': 0.0, 'lon': 20.0},
    'departure_at': '2026-12-06T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 10,
}


def _plan(routes):
    open_meteo.default_client.clear_cache()
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0))
    with (
        patch('planner.services.planning.get_routes', return_value=(routes, [])),
        patch(
            'planner.http_utils.requests.request', side_effect=_weather_http(payload)
        ),
    ):
        return planning.plan_trip(dict(PAYLOAD))


def _serialized_size(body):
    return len(json.dumps(body, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))


def test_f09_three_1000mi_routes_within_budget():
    routes = [
        _long_route('route-1', 1000, 0.0, 20),
        _long_route('route-2', 1000, 1.0, 21),
        _long_route('route-3', 1000, 2.0, 22),
    ]
    body = _plan(routes)
    total_checkpoints = sum(len(r['checkpoints']) for r in body['routes'])
    assert total_checkpoints == 303
    assert len(body['forecast_locations']) == 303
    assert _serialized_size(body) <= BUDGET


def test_f09_one_2500mi_route_within_budget():
    body = _plan([_long_route('route-1', 2500, 0.0, 50)])
    assert len(body['routes'][0]['checkpoints']) == 251
    assert len(body['forecast_locations']) == 251
    assert _serialized_size(body) <= BUDGET


def test_f09_locations_sent_once_and_values_compact():
    body = _plan([_long_route('route-1', 110, 0.0, 2)])
    locations = body['forecast_locations']
    assert locations[0] == {
        'route_id': 'route-1', 'checkpoint_index': 0,
        'distance_miles': 0.0, 'lat': 0.0, 'lon': 0.0,
    }
    assert body['forecast_value_fields'] == [
        'wind_mph', 'wind_gusts_mph', 'rain_in_hr', 'snow_in_hr',
        'weather_code', 'risk_score',
    ]
    frame = body['forecast_frames'][0]
    assert 'points' not in frame  # old repeated shape is gone
    assert len(frame['values']) == len(locations)
    # 10 mph wind, no rain/snow -> Low (score 0), values rounded.
    assert frame['values'][0] == [10.0, 20.0, 0.0, 0.0, 0, 0]
    # No coordinates or reason strings repeated inside frames.
    assert 'lat' not in json.dumps(frame)
    assert 'reasons' not in json.dumps(frame)


def test_f09_over_budget_is_explicit_error_not_silent_drop(monkeypatch):
    monkeypatch.setattr(planning, 'MAX_RESPONSE_BYTES', 1000)
    with pytest.raises(planning.PlanError) as excinfo:
        _plan([_long_route('route-1', 110, 0.0, 2)])
    assert excinfo.value.code == 'response_too_large'
    assert excinfo.value.http_status == 400
    assert 'sampling_interval_miles' in excinfo.value.fields
