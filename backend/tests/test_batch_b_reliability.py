"""Batch B regressions: F07 Nominatim policy, F08 deadline wiring,
F10 partial weather batches. All provider HTTP is mocked.
"""

import itertools
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from rest_framework.test import APIClient

from planner.http_utils import Deadline
from planner.risk.engine import evaluate_checkpoint
from planner.risk.recommendation import summarize_route
from planner.routing import geocoding, providers
from planner.routing.models import Route
from planner.weather import open_meteo
from planner.weather.checkpoints import sample_checkpoints
from planner.weather.open_meteo import OpenMeteoClient, WeatherError
from planner.weather.service import attach_weather

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)

NOMINATIM_RESPONSE = [
    {
        'display_name': 'Dallas, Texas, United States',
        'lat': '32.7767',
        'lon': '-96.7970',
        'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
    }
]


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


# --- F07 cache + rate control ---
# R3: these tests mock the HTTP transport UNDER the real retry
# helper (planner.http_utils.requests.request), never the helper
# itself — mocking the helper hid the internal retries that used to
# bypass the rate limiter.

def test_f07_repeat_query_served_from_cache():
    with patch(
        'planner.http_utils.requests.request',
        return_value=_mock_response(NOMINATIM_RESPONSE),
    ) as mock_transport:
        first = geocoding.geocode('Dallas')
        second = geocoding.geocode('Dallas')
        third = geocoding.geocode('dallas')  # case-insensitive key
    assert mock_transport.call_count == 1  # repeats cause no upstream call
    assert first == second == third
    assert first[0]['city'] == 'Dallas'


class _FakeTime:
    def __init__(self, start=1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(float(seconds))
        self.now += float(seconds)


def _recording_transport(fake_time, responses):
    """Fake requests.request recording each attempt's start time."""
    starts = []
    queue = list(responses)

    def fake_request(method, url, **kwargs):
        starts.append(fake_time.monotonic())
        return queue.pop(0) if len(queue) > 1 else queue[0]

    return fake_request, starts


def test_f07_upstream_calls_are_spaced(monkeypatch):
    from planner import http_utils

    monkeypatch.setattr(geocoding, 'MIN_UPSTREAM_INTERVAL_SECONDS', 1.0)
    fake_time = _FakeTime()
    transport, starts = _recording_transport(
        fake_time, [_mock_response(NOMINATIM_RESPONSE)]
    )
    with (
        patch.object(geocoding, 'time', fake_time),
        patch.object(http_utils, 'time', fake_time),
        patch('planner.http_utils.requests.request', side_effect=transport),
    ):
        geocoding.geocode('Dallas')
        geocoding.geocode('Houston')  # different query: upstream again
    assert len(starts) == 2
    assert starts[1] - starts[0] >= 1.0  # second attempt waited 1 s


def test_f07_rate_wait_beyond_deadline_is_retryable_error(monkeypatch):
    from planner import http_utils

    monkeypatch.setattr(geocoding, 'MIN_UPSTREAM_INTERVAL_SECONDS', 1.0)
    fake_time = _FakeTime()
    deadline = Deadline(0.5, clock=fake_time.monotonic)
    transport, starts = _recording_transport(
        fake_time, [_mock_response(NOMINATIM_RESPONSE)]
    )
    with (
        patch.object(geocoding, 'time', fake_time),
        patch.object(http_utils, 'time', fake_time),
        patch('planner.http_utils.requests.request', side_effect=transport),
    ):
        geocoding.geocode('Dallas')
        with pytest.raises(geocoding.GeocodingError) as excinfo:
            geocoding.geocode('Houston', deadline=deadline)
    assert excinfo.value.code == 'rate_limited'
    assert excinfo.value.retry_after_seconds == pytest.approx(1.0)
    assert len(starts) == 1  # the blocked attempt never went upstream


# --- F10 partial weather batches ---

def _partial_weather_http(payload):
    """First batch succeeds (100 payloads); later batches get 429."""
    calls = {'count': 0}

    def fake_request(method, url, **kwargs):
        calls['count'] += 1
        if calls['count'] == 1:
            return _mock_response([payload] * 100)
        return _mock_response({}, status_code=429)

    return fake_request


def test_f10_fetch_detailed_keeps_successful_batch():
    client = OpenMeteoClient()
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0), hours=4)
    locations = [(i * 0.01, 0.0) for i in range(111)]
    with (
        patch(
            'planner.http_utils.requests.request',
            side_effect=_partial_weather_http(payload),
        ),
        patch('planner.http_utils.time.sleep', return_value=None),
    ):
        results, failures = client.fetch_detailed(
            locations, datetime(2026, 12, 6, tzinfo=UTC), datetime(2026, 12, 7, tzinfo=UTC)
        )
    assert len(results) == 100
    assert len(failures) == 1
    assert len(failures[0]['locations']) == 11
    assert failures[0]['code'] == 'rate_limited'


def test_f10_fetch_wrapper_returns_partial_without_raising():
    client = OpenMeteoClient()
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0), hours=4)
    locations = [(i * 0.01, 0.0) for i in range(111)]
    with (
        patch(
            'planner.http_utils.requests.request',
            side_effect=_partial_weather_http(payload),
        ),
        patch('planner.http_utils.time.sleep', return_value=None),
    ):
        results = client.fetch(
            locations, datetime(2026, 12, 6, tzinfo=UTC), datetime(2026, 12, 7, tzinfo=UTC)
        )
    assert len(results) == 100


def test_f10_total_failure_still_raises_via_fetch():
    client = OpenMeteoClient()
    with (
        patch(
            'planner.http_utils.requests.request',
            return_value=_mock_response({}, status_code=429),
        ),
        patch('planner.http_utils.time.sleep', return_value=None),
        pytest.raises(WeatherError),
    ):
        client.fetch(
            [(0.0, 0.0)], datetime(2026, 12, 6, tzinfo=UTC),
            datetime(2026, 12, 7, tzinfo=UTC),
        )


def test_f10_attach_weather_known_100_of_111_and_route_ineligible():
    route = Route(
        id='route-1',
        geometry=[(0.0, 0.0), (0.0, 8.0), (0.0, 15.92)],
        distance_miles=1100.0,
        duration_seconds=36000.0,
        provider='test',
    )
    checkpoints = sample_checkpoints(route, 10, DEPARTURE)
    assert len(checkpoints) == 111
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0), hours=120)
    client = OpenMeteoClient()
    with (
        patch(
            'planner.http_utils.requests.request',
            side_effect=_partial_weather_http(payload),
        ),
        patch('planner.http_utils.time.sleep', return_value=None),
    ):
        _frames, _ref, coverage, warnings = attach_weather(
            [(route, checkpoints)], DEPARTURE, UTC, client=client
        )
    assert coverage['known'] == 100
    assert coverage['total'] == 111
    assert any('failed for 11 of 111 locations' in w for w in warnings)
    # Incomplete ETA data stays ineligible (never treated as safe).
    risks = [
        (cp.distance_miles, evaluate_checkpoint(cp.weather, 20000)) for cp in checkpoints
    ]
    summary = summarize_route(route.id, route.distance_miles, route.duration_seconds, risks)
    assert summary.eligible is False


# --- F08 deadline wiring ---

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


def _no_weather(routes_checkpoints, departure_at, display_tz, client=None, deadline=None):
    total = sum(len(cps) for _r, cps in routes_checkpoints)
    return [], departure_at.isoformat(), {'known': 0, 'total': total, 'ratio': 0.0}, []


def test_f08_plan_propagates_deadline_to_providers(client):
    route = Route(
        id='route-1', geometry=[(0.0, 0.0), (0.0, 1.59)],
        distance_miles=110.0, duration_seconds=7200.0, provider='test',
    )
    captured = {}

    def fake_get_routes(origin, destination, max_routes=3, deadline=None):
        captured['deadline'] = deadline
        return [route], []

    with (
        patch('planner.services.planning.get_routes', side_effect=fake_get_routes),
        patch('planner.services.planning.attach_weather', side_effect=_no_weather),
    ):
        response = client.post('/api/v1/plan/', PAYLOAD, format='json')
    assert response.status_code == 200
    assert isinstance(captured['deadline'], Deadline)
    assert 0 < captured['deadline'].remaining() <= 50.0


def test_f08_retry_after_surfaces_in_structured_error(client):
    error = providers.ProviderError(
        'slow down', code='rate_limited', retry_after_seconds=60.0
    )
    with patch('planner.services.planning.get_routes', side_effect=error):
        response = client.post('/api/v1/plan/', PAYLOAD, format='json')
    assert response.status_code == 502
    body = response.json()
    assert body['error']['code'] == 'rate_limited'
    assert body['error']['retry_after_seconds'] == 60.0


def test_f08_geocode_endpoint_uses_deadline(client):
    captured = {}

    def fake_geocode(query, limit=5, deadline=None):
        captured['deadline'] = deadline
        return []

    with patch('planner.api.views.geocode', side_effect=fake_geocode):
        response = client.get('/api/v1/geocode/', {'q': 'Dallas'})
    assert response.status_code == 200
    assert isinstance(captured['deadline'], Deadline)
