"""Phase 4 tests: checkpoints, ETAs, timezones, Open-Meteo (tasks 031-040).

All weather HTTP is mocked with recorded-style fixtures; no live
network calls are made in tests.
"""

import itertools
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
from rest_framework.test import APIClient

from planner.routing.models import Route, haversine_miles
from planner.weather import open_meteo
from planner.weather.checkpoints import (
    checkpoint_distances,
    interpolate_point,
    sample_checkpoints,
)
from planner.weather.open_meteo import (
    HourlySeries,
    OpenMeteoClient,
    WeatherError,
    parse_hourly,
    weather_at,
)
from planner.weather.service import attach_weather
from planner.weather.times import (
    TimezoneError,
    parse_departure_with_timezone,
    resolve_timezone,
)

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)


def _straight_route(total_miles=110.0, duration=7200.0):
    """Due-east route along the equator-ish latitude 0 for easy math."""
    # 1 degree of longitude at lat 0 is ~69.09 mi; build geometry whose
    # haversine length is close to total_miles via 3 points.
    lon_span = total_miles / 69.0934
    return Route(
        id='route-1',
        geometry=[(0.0, 0.0), (0.0, lon_span / 2), (0.0, lon_span)],
        distance_miles=total_miles,
        duration_seconds=duration,
        provider='test',
    )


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


def _hourly_payload(start, hours=72, wind_kmh=16.09344, rain_mm=0.0,
                    showers_mm=0.0, snowfall_cm=0.0, code=0, wind_by_hour=None,
                    rain_by_hour=None):
    times, wind, gusts, rain, showers, snow, codes = [], [], [], [], [], [], []
    for h in range(hours):
        moment = start + timedelta(hours=h)
        times.append(moment.strftime('%Y-%m-%dT%H:%M'))
        wind.append(wind_by_hour[h] if wind_by_hour else wind_kmh)
        gusts.append(32.18688)
        rain.append(rain_by_hour[h] if rain_by_hour else rain_mm)
        showers.append(showers_mm)
        snow.append(snowfall_cm)
        codes.append(code)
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


# --- 031/032 sampling distances ---

def test_checkpoint_distances_110mi_25mi_interval():
    assert checkpoint_distances(110, 25) == [0, 25, 50, 75, 100, 110]


def test_checkpoint_distances_exact_multiple_no_duplicate_destination():
    assert checkpoint_distances(100, 25) == [0, 25, 50, 75, 100]
    assert checkpoint_distances(50, 50) == [0, 50]


def test_checkpoint_distances_short_route_and_intervals():
    assert checkpoint_distances(12, 25) == [0, 12]
    assert checkpoint_distances(110, 10) == [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110]
    assert checkpoint_distances(110, 50) == [0, 50, 100, 110]


def test_checkpoint_distances_rejects_bad_interval():
    with pytest.raises(ValueError):
        checkpoint_distances(110, 30)


# --- 033 interpolation on geometry ---

def test_interpolate_point_within_segment():
    points = [(0.0, 0.0), (0.0, 2.0), (1.0, 2.0)]
    from planner.routing.models import cumulative_distances_miles

    cumulative = cumulative_distances_miles(points)
    lat, lon = interpolate_point(points, cumulative, cumulative[1] / 2)
    assert lat == pytest.approx(0.0)
    assert lon == pytest.approx(1.0)
    assert interpolate_point(points, cumulative, 0) == (0.0, 0.0)
    assert interpolate_point(points, cumulative, cumulative[-1] + 5) == (1.0, 2.0)


def test_checkpoints_lie_on_geometry():
    route = _straight_route(110.0)
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    assert [cp.distance_miles for cp in checkpoints] == [0, 25, 50, 75, 100, 110]
    for cp in checkpoints:
        # On the due-east line lat == 0, lon between endpoints.
        assert cp.lat == pytest.approx(0.0, abs=1e-9)
        assert 0.0 <= cp.lon <= route.geometry[-1][1] + 1e-9
    # Haversine distance from origin grows with checkpoint distance.
    dists = [haversine_miles(0, 0, cp.lat, cp.lon) for cp in checkpoints]
    assert dists == sorted(dists)
    assert checkpoints[0].lat == 0.0 and checkpoints[0].lon == 0.0
    assert checkpoints[-1].lon == pytest.approx(route.geometry[-1][1])


# --- 034 ETAs ---

def test_checkpoint_etas_monotonic_and_consistent():
    route = _straight_route(110.0, duration=7200.0)
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    etas = [cp.eta for cp in checkpoints]
    assert etas == sorted(etas)
    assert etas[0] == DEPARTURE
    assert etas[-1] == route.arrival_at(DEPARTURE)
    # 25/110 of the way through a 2 h trip.
    assert (etas[1] - DEPARTURE).total_seconds() == pytest.approx(7200 * 25 / 110, abs=2)


def test_checkpoint_eta_uses_provider_times():
    route = Route(
        id='r', geometry=[(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)],
        distance_miles=138.19, duration_seconds=3600, provider='test',
        point_elapsed_seconds=[0, 600, 3600],
    )
    checkpoints = sample_checkpoints(route, 50, DEPARTURE)
    # First interior checkpoint is before the midpoint, so < 600 s in.
    assert (checkpoints[1].eta - DEPARTURE).total_seconds() < 600
    assert checkpoints[-1].eta == DEPARTURE + timedelta(seconds=3600)


# --- 035 timezones ---

def test_naive_departure_interpreted_in_user_timezone_winter_and_summer():
    utc_winter, _, name = parse_departure_with_timezone(
        '2026-12-06T08:00:00', 'America/Chicago'
    )
    assert name == 'America/Chicago'
    assert utc_winter == datetime(2026, 12, 6, 14, 0, tzinfo=UTC)  # CST = UTC-6
    utc_summer, _, _ = parse_departure_with_timezone(
        '2026-07-06T08:00:00', 'America/Chicago'
    )
    assert utc_summer == datetime(2026, 7, 6, 13, 0, tzinfo=UTC)  # CDT = UTC-5 (DST)


def test_aware_departure_same_instant_any_timezone():
    a, _, _ = parse_departure_with_timezone('2026-12-06T08:00:00-06:00')
    b, _, _ = parse_departure_with_timezone('2026-12-06T14:00:00Z', 'America/Chicago')
    assert a == b == datetime(2026, 12, 6, 14, 0, tzinfo=UTC)


def test_naive_departure_without_timezone_is_utc():
    utc, _, name = parse_departure_with_timezone('2026-12-06T08:00:00')
    assert utc == datetime(2026, 12, 6, 8, 0, tzinfo=UTC)
    assert name == 'UTC'


def test_unknown_timezone_rejected():
    with pytest.raises(TimezoneError):
        resolve_timezone('Not/AZone')


def test_eta_crossing_midnight_local_display():
    departure_utc, display_tz, _ = parse_departure_with_timezone(
        '2026-12-06T23:00:00', 'America/Chicago'
    )
    route = _straight_route(110.0, duration=3 * 3600.0)
    checkpoints = sample_checkpoints(route, 50, departure_utc)
    last_local = checkpoints[-1].eta.astimezone(display_tz)
    assert last_local.day == 7  # crossed midnight locally
    assert last_local.hour == 2
    assert checkpoints[-1].eta.tzinfo == UTC


# --- 036/037/038 Open-Meteo parsing + conversion ---

def test_parse_hourly_converts_units_from_hourly_units():
    payload = _hourly_payload(
        datetime(2026, 12, 6, 0, 0), hours=3,
        wind_kmh=16.09344, rain_mm=25.4, showers_mm=12.7, snowfall_cm=2.54,
    )
    series = parse_hourly(payload)
    assert series.wind_mph[0] == pytest.approx(10.0)  # 16.09344 km/h = 10 mph
    assert series.wind_gusts_mph[0] == pytest.approx(20.0)
    assert series.rain_in_hr[0] == pytest.approx(1.5)  # (25.4 + 12.7) mm = 1.5 in
    assert series.snow_in_hr[0] == pytest.approx(1.0)  # 2.54 cm = 1 in
    assert series.times[0] == datetime(2026, 12, 6, 0, 0, tzinfo=UTC)


def test_parse_hourly_imperial_units_passthrough():
    payload = _hourly_payload(datetime(2026, 12, 6, 0, 0), hours=1)
    payload['hourly_units'].update(
        {'wind_speed_10m': 'mph', 'wind_gusts_10m': 'mph', 'rain': 'inch',
         'showers': 'inch', 'snowfall': 'inch'}
    )
    payload['hourly'].update(
        {'wind_speed_10m': [12.0], 'rain': [0.2], 'showers': [0.05], 'snowfall': [0.3]}
    )
    series = parse_hourly(payload)
    assert series.wind_mph[0] == 12.0
    assert series.rain_in_hr[0] == pytest.approx(0.25)
    assert series.snow_in_hr[0] == pytest.approx(0.3)


def test_parse_hourly_missing_values_stay_unknown():
    payload = _hourly_payload(datetime(2026, 12, 6, 0, 0), hours=2)
    payload['hourly']['wind_speed_10m'][0] = None
    payload['hourly']['rain'][0] = None
    payload['hourly']['showers'][0] = None
    series = parse_hourly(payload)
    assert series.wind_mph[0] is None
    assert series.rain_in_hr[0] is None
    assert weather_at(series, series.times[0]) is None  # Unknown, never 0


# --- 039 ETA matching ---

def _series_with_hourly_wind():
    start = datetime(2026, 12, 6, 0, 0, tzinfo=UTC)
    series = HourlySeries()
    for h in range(48):
        series.times.append(start + timedelta(hours=h))
        series.wind_mph.append(float(h))  # wind == hour index, easy to verify
        series.wind_gusts_mph.append(float(h) + 5)
        series.rain_in_hr.append(0.01 * h)
        series.snow_in_hr.append(0.0)
        series.weather_code.append(h)
    return series


def test_weather_at_interpolates_wind_and_uses_preceding_hour_rain():
    series = _series_with_hourly_wind()
    moment = datetime(2026, 12, 6, 14, 30, tzinfo=UTC)
    weather = weather_at(series, moment)
    assert weather['wind_mph'] == pytest.approx(14.5)  # interpolated 14 -> 15
    assert weather['wind_gusts_mph'] == pytest.approx(19.5)
    # Rain stamped 15:00 covers (14:00, 15:00], so 14:30 uses hour 15.
    assert weather['rain_in_hr'] == pytest.approx(0.15)
    assert weather['weather_code'] == 15  # nearest hour (tie -> later)


def test_weather_at_outside_range_is_unknown():
    series = _series_with_hourly_wind()
    assert weather_at(series, datetime(2026, 12, 5, 0, 0, tzinfo=UTC)) is None
    assert weather_at(series, datetime(2026, 12, 9, 0, 0, tzinfo=UTC)) is None
    assert weather_at(None, DEPARTURE) is None


def test_changing_departure_changes_matched_weather():
    series = _series_with_hourly_wind()
    morning = weather_at(series, datetime(2026, 12, 6, 8, 0, tzinfo=UTC))
    evening = weather_at(series, datetime(2026, 12, 6, 20, 0, tzinfo=UTC))
    assert morning['wind_mph'] == 8.0
    assert evening['wind_mph'] == 20.0


def test_timezone_does_not_shift_weather_matching():
    series = _series_with_hourly_wind()
    # Same instant written in Chicago time and in UTC.
    chicago_instant = datetime(2026, 12, 6, 8, 0, tzinfo=ZoneInfo('America/Chicago'))
    utc_instant = datetime(2026, 12, 6, 14, 0, tzinfo=UTC)
    assert weather_at(series, chicago_instant) == weather_at(series, utc_instant)


# --- 040 batching / dedupe / cache / coverage ---

def test_client_batches_and_dedupes_locations():
    client = OpenMeteoClient()
    payload = _hourly_payload(datetime(2026, 12, 6, 0, 0), hours=4)
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response([payload, payload])
    ) as mock_get:
        result = client.fetch(
            [(0.0, 0.0), (0.00001, 0.00001), (1.0, 1.0)],  # first two dedupe
            datetime(2026, 12, 6, tzinfo=UTC),
            datetime(2026, 12, 7, tzinfo=UTC),
        )
    assert mock_get.call_count == 1  # one batched request
    assert len(result) == 2
    params = mock_get.call_args.kwargs['params']
    assert params['latitude'] == '0.0000,1.0000'
    assert 'wind_speed_10m' in params['hourly']
    assert 'weather_code' in params['hourly']


def test_client_cache_avoids_second_request():
    client = OpenMeteoClient()
    payload = _hourly_payload(datetime(2026, 12, 6, 0, 0), hours=4)
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response(payload)
    ) as mock_get:
        client.fetch([(0.0, 0.0)], datetime(2026, 12, 6, tzinfo=UTC),
                     datetime(2026, 12, 7, tzinfo=UTC))
        client.fetch([(0.0, 0.0)], datetime(2026, 12, 6, tzinfo=UTC),
                     datetime(2026, 12, 7, tzinfo=UTC))
    assert mock_get.call_count == 1


def test_client_chunks_large_batches(monkeypatch):
    monkeypatch.setattr(open_meteo, 'MAX_LOCATIONS_PER_REQUEST', 2)
    client = OpenMeteoClient()
    payload = _hourly_payload(datetime(2026, 12, 6, 0, 0), hours=2)
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response([payload, payload])
    ) as mock_get:
        client.fetch(
            [(float(i), 0.0) for i in range(3)],
            datetime(2026, 12, 6, tzinfo=UTC),
            datetime(2026, 12, 7, tzinfo=UTC),
        )
    assert mock_get.call_count == 2


def test_client_rate_limit_raises_weather_error():
    client = OpenMeteoClient()
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response({}, status_code=429)
    ), pytest.raises(WeatherError):
        client.fetch([(0.0, 0.0)], datetime(2026, 12, 6, tzinfo=UTC),
                     datetime(2026, 12, 7, tzinfo=UTC))


def test_attach_weather_failure_leaves_unknown_with_warning():
    route = _straight_route(110.0)
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    failing = Mock()
    failing.fetch.side_effect = WeatherError('boom')
    frames, reference, coverage, warnings = attach_weather(
        [(route, checkpoints)], DEPARTURE, UTC, client=failing
    )
    assert all(cp.weather is None for cp in checkpoints)
    assert coverage == {'known': 0, 'total': 6, 'ratio': 0.0}
    assert len(frames) == 49
    assert all(value is None for value in frames[0]['values'])  # F09 compact values
    assert any('Unknown' in w for w in warnings)
    assert reference == '2026-12-06T08:00:00+00:00'


def test_attach_weather_success_and_frames():
    route = _straight_route(110.0, duration=7200.0)
    checkpoints = sample_checkpoints(route, 25, DEPARTURE)
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0), hours=96)
    client = OpenMeteoClient()
    with patch(
        'planner.http_utils.requests.request',
        return_value=_mock_response([payload] * 6),
    ):
        frames, _ref, coverage, warnings = attach_weather(
            [(route, checkpoints)], DEPARTURE, ZoneInfo('America/Chicago'),
            client=client,
        )
    assert coverage['known'] == 6
    assert checkpoints[0].weather['wind_mph'] == pytest.approx(10.0)
    assert len(frames) == 49
    assert frames[0]['hour_offset'] == 0 and frames[-1]['hour_offset'] == 48
    assert frames[0]['time_local'].endswith('-06:00')  # Chicago winter offset
    assert warnings == []


# --- API wiring ---

@pytest.fixture
def client():
    return APIClient()


VALID_PAYLOAD = {
    'origin': {'lat': 0.0, 'lon': 0.0},
    'destination': {'lat': 0.0, 'lon': 1.59},
    'departure_at': '2026-12-06T08:00:00',
    'departure_timezone': 'America/Chicago',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


def test_plan_returns_checkpoints_with_weather(client):
    route = _straight_route(110.0, duration=7200.0)
    payload = _hourly_payload(datetime(2026, 12, 5, 0, 0), hours=120)
    with (
        patch('planner.services.planning.get_routes', return_value=([route], [])),
        patch(
            'planner.http_utils.requests.request',
            return_value=_mock_response([payload] * 6),
        ),
    ):
        response = client.post('/api/v1/plan/', VALID_PAYLOAD, format='json')
    assert response.status_code == 200
    body = response.json()
    assert body['departure_timezone'] == 'America/Chicago'
    assert body['departure_at'] == '2026-12-06T14:00:00+00:00'  # 08:00 CST
    assert body['departure_at_local'] == '2026-12-06T08:00:00-06:00'
    checkpoints = body['routes'][0]['checkpoints']
    assert [cp['distance_miles'] for cp in checkpoints] == [0, 25, 50, 75, 100, 110]
    assert checkpoints[0]['weather']['wind_mph'] == pytest.approx(10.0)
    assert checkpoints[0]['weather_unknown'] is False
    assert checkpoints[0]['eta_local'].endswith('-06:00')
    # Phase 5/6: 10 mph wind, no rain/snow -> Low risk, full coverage,
    # eligible, and recommended (only route).
    assert checkpoints[0]['risk']['level'] == 'low'
    assert checkpoints[0]['risk']['score'] == 0
    assert checkpoints[0]['risk']['reasons']
    assert body['routes'][0]['risk_miles']['low'] == pytest.approx(110.0)
    assert body['routes'][0]['average_risk'] == pytest.approx(0.0)
    assert body['routes'][0]['eligible'] is True
    assert body['recommended_route_id'] == 'route-1'
    assert 'Route A is recommended' in body['recommendation_reason']
    assert body['routes'][0]['weather_coverage']['ratio'] == 1.0
    assert len(body['forecast_frames']) == 49
    # F09: frame values are [wind, gusts, rain, snow, code, risk_score]
    # aligned with forecast_locations; score 0 == Low.
    assert body['forecast_frames'][0]['values'][0][5] == 0
    assert body['forecast_locations'][0]['route_id'] == 'route-1'
    assert body['data_sources']['weather'] == 'open-meteo'
    assert not any('Phases 5-6' in w for w in body['warnings'])


def test_plan_weather_failure_still_200_with_unknown(client):
    open_meteo.default_client.clear_cache()  # isolate from earlier API test
    route = _straight_route(110.0)
    import requests as requests_lib

    with (
        patch('planner.services.planning.get_routes', return_value=([route], [])),
        patch(
            'planner.http_utils.requests.request',
            side_effect=requests_lib.ConnectionError('down'),
        ),
    ):
        response = client.post('/api/v1/plan/', VALID_PAYLOAD, format='json')
    assert response.status_code == 200
    body = response.json()
    assert body['weather_coverage']['known'] == 0
    assert body['routes'][0]['checkpoints'][0]['weather'] is None
    assert body['routes'][0]['checkpoints'][0]['weather_unknown'] is True
    # Phase 5/6: Unknown weather -> Unknown risk, ineligible, no recommendation.
    assert body['routes'][0]['checkpoints'][0]['risk']['level'] == 'unknown'
    assert body['routes'][0]['eligible'] is False
    assert body['recommended_route_id'] is None


def test_plan_rejects_invalid_timezone(client):
    payload = dict(VALID_PAYLOAD)
    payload['departure_timezone'] = 'Mars/Olympus'
    response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 400
    assert 'departure_timezone' in response.json()['error']['fields']
