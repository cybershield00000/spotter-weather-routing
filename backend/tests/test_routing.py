"""Phase 3 tests: providers, geometry, distance, timing, geocoding, plan.

All provider HTTP is mocked with recorded-style fixtures; no live
network calls are made in tests.
"""

import itertools
import json
from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pytest
from rest_framework.test import APIClient

from planner.routing import geocoding, providers
from planner.routing.models import (
    Route,
    cumulative_distances_miles,
    dedupe_routes,
    geojson_to_latlon,
    haversine_miles,
)

DEPARTURE = datetime(2026, 12, 6, 8, 0, tzinfo=UTC)

# Dallas (32.7767,-96.7970) -> Houston (29.7604,-95.3698), GeoJSON [lon, lat]
OSRM_ROUTE_A = {
    'distance': 362000.0,  # meters
    'duration': 12600.0,
    'geometry': {
        'type': 'LineString',
        'coordinates': [
            [-96.7970, 32.7767],
            [-96.7970, 32.7767],  # consecutive duplicate, must be dropped
            [-96.0, 31.5],
            [-95.3698, 29.7604],
        ],
    },
}
OSRM_ROUTE_B = {
    'distance': 380000.0,
    'duration': 13500.0,
    'geometry': {
        'type': 'LineString',
        'coordinates': [[-96.7970, 32.7767], [-95.8, 31.0], [-95.3698, 29.7604]],
    },
}
OSRM_RESPONSE = {'code': 'Ok', 'routes': [OSRM_ROUTE_A, OSRM_ROUTE_B, dict(OSRM_ROUTE_A)]}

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

NOMINATIM_RESPONSE = [
    {
        'display_name': 'Dallas, Dallas County, Texas, United States',
        'lat': '32.7767',
        'lon': '-96.7970',
        'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
    },
    {
        'display_name': 'Dallas, Polk County, Oregon, United States',
        'lat': '44.9198',
        'lon': '-123.3150',
        'address': {'city': 'Dallas', 'state': 'Oregon', 'country': 'United States'},
    },
]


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


# --- 028 geometry ---

def test_geojson_to_latlon_swaps_and_dedupes():
    points = geojson_to_latlon(OSRM_ROUTE_A['geometry']['coordinates'])
    assert points[0] == (32.7767, -96.7970)  # (lat, lon), not swapped back
    assert points[-1] == (29.7604, -95.3698)
    assert len(points) == 3  # consecutive duplicate dropped


# --- 029 cumulative distance ---

def test_cumulative_distance_monotonic():
    points = [(32.7767, -96.7970), (31.5, -96.0), (29.7604, -95.3698)]
    cumulative = cumulative_distances_miles(points)
    assert cumulative[0] == 0.0
    assert cumulative == sorted(cumulative)
    direct = haversine_miles(32.7767, -96.7970, 29.7604, -95.3698)
    assert cumulative[-1] > direct  # path via midpoint is longer than straight line
    assert 200 < cumulative[-1] < 280  # Dallas-Houston is ~225 mi straight


# --- 027/026 provider parsing + dedupe ---

def test_osrm_parse_and_dedupe():
    routes = providers.OSRMProvider.parse_response(OSRM_RESPONSE)
    assert len(routes) == 2  # duplicate of route A removed (task 026)
    first = routes[0]
    assert first.provider == 'osrm'
    assert first.distance_miles == pytest.approx(362000 / 1609.344, rel=1e-6)
    assert first.geometry[0] == (32.7767, -96.7970)


def test_osrm_single_route():
    routes = providers.OSRMProvider.parse_response({'code': 'Ok', 'routes': [OSRM_ROUTE_B]})
    assert len(routes) == 1


def test_osrm_no_route_raises():
    with pytest.raises(providers.NoRouteError):
        providers.OSRMProvider.parse_response({'code': 'NoRoute', 'routes': []})


def test_ors_parse():
    routes = providers.OpenRouteServiceProvider.parse_response(ORS_RESPONSE)
    assert len(routes) == 1
    assert routes[0].provider == 'openrouteservice'
    assert routes[0].duration_seconds == 12600.0


def test_dedupe_routes_direct():
    route = Route(
        id='a', geometry=[(1.0, 2.0), (3.0, 4.0)], distance_miles=10,
        duration_seconds=100, provider='osrm',
    )
    twin = Route(
        id='b', geometry=[(1.0, 2.0), (3.0, 4.0)], distance_miles=10,
        duration_seconds=100, provider='osrm',
    )
    assert len(dedupe_routes([route, twin])) == 1


# --- 030 timing ---

def test_eta_proportional_and_monotonic():
    route = providers.OSRMProvider.parse_response(OSRM_RESPONSE)[0]
    assert route.timing_is_estimate is True
    etas = [route.eta_at_point(i, DEPARTURE) for i in range(len(route.geometry))]
    assert etas == sorted(etas)
    assert etas[0] == DEPARTURE
    assert etas[-1] == route.arrival_at(DEPARTURE)


def test_eta_uses_provider_times_when_present():
    route = Route(
        id='x', geometry=[(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)],
        distance_miles=100, duration_seconds=3600, provider='test',
        point_elapsed_seconds=[0, 600, 3600],
    )
    assert route.timing_is_estimate is False
    assert (route.eta_at_point(1, DEPARTURE) - DEPARTURE).total_seconds() == 600


# --- 025 provider selection (mocked HTTP) ---

def test_get_routes_osrm_default_without_key(monkeypatch):
    monkeypatch.delenv('ROUTING_API_KEY', raising=False)
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response(OSRM_RESPONSE)
    ) as mock_get:
        routes, warnings = providers.get_routes((32.7767, -96.7970), (29.7604, -95.3698))
    assert mock_get.called
    assert len(routes) == 2
    assert any('returned 2 distinct' in w for w in warnings)  # task 026 warning


def test_get_routes_ors_when_key_set(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key-not-real')
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response(ORS_RESPONSE)
    ) as mock_post:
        routes, _ = providers.get_routes((32.7767, -96.7970), (29.7604, -95.3698))
    assert mock_post.called
    assert routes[0].provider == 'openrouteservice'


# --- ORS alternative_routes 100 km cap (error 2004) ---

def test_ors_payload_omits_alternatives_for_long_route():
    # Dallas -> Houston is ~360 km straight-line: ORS would reject
    # alternative_routes with HTTP 400, so it must be omitted.
    with patch(
        'planner.routing.providers._post_json', return_value=ORS_RESPONSE
    ) as mock_post:
        providers.OpenRouteServiceProvider('test-key-not-real').get_routes(
            (32.7767, -96.7970), (29.7604, -95.3698)
        )
    payload = mock_post.call_args.args[1]
    assert 'alternative_routes' not in payload


def test_ors_payload_keeps_alternatives_for_short_route():
    # ~15 km hop: safely under the 100 km ORS alternatives cap.
    with patch(
        'planner.routing.providers._post_json', return_value=ORS_RESPONSE
    ) as mock_post:
        providers.OpenRouteServiceProvider('test-key-not-real').get_routes(
            (32.7767, -96.7970), (32.9, -96.7)
        )
    payload = mock_post.call_args.args[1]
    assert payload['alternative_routes'] == {'target_count': 3, 'share_factor': 0.6}


def test_get_routes_supplements_ors_with_osrm(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key-not-real')
    osrm_route_c = {
        'distance': 390000.0,
        'duration': 14000.0,
        'geometry': {
            'type': 'LineString',
            'coordinates': [[-96.7970, 32.7767], [-95.5, 31.8], [-95.3698, 29.7604]],
        },
    }
    # OSRM route A duplicates the ORS route (same signature) and must
    # be deduped away; B and C supplement to the full 3 options.
    osrm_routes = providers.OSRMProvider.parse_response(
        {'code': 'Ok', 'routes': [OSRM_ROUTE_A, OSRM_ROUTE_B, osrm_route_c]}
    )
    with (
        patch('planner.routing.providers._post_json', return_value=ORS_RESPONSE),
        patch.object(
            providers.OSRMProvider, 'get_routes', return_value=osrm_routes
        ),
    ):
        routes, warnings = providers.get_routes((32.7767, -96.7970), (29.7604, -95.3698))
    assert len(routes) == 3
    assert routes[0].provider == 'openrouteservice'  # ORS routes first
    assert [r.provider for r in routes[1:]] == ['osrm', 'osrm']
    assert [r.id for r in routes] == ['route-1', 'route-2', 'route-3']
    assert any('under 100 km' in w for w in warnings)


def test_get_routes_supplement_failure_keeps_ors(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key-not-real')
    with (
        patch('planner.routing.providers._post_json', return_value=ORS_RESPONSE),
        patch.object(
            providers.OSRMProvider,
            'get_routes',
            side_effect=providers.ProviderError('down'),
        ),
    ):
        routes, warnings = providers.get_routes((32.7767, -96.7970), (29.7604, -95.3698))
    assert len(routes) == 1
    assert routes[0].provider == 'openrouteservice'
    assert any('OpenRouteService routes only' in w for w in warnings)
    assert any('returned 1 distinct' in w for w in warnings)


# --- 023 geocoding ---

def test_geocode_candidates():
    with patch(
        'planner.http_utils.requests.request', return_value=_mock_response(NOMINATIM_RESPONSE)
    ):
        candidates = geocoding.geocode('Dallas')
    assert len(candidates) == 2
    assert candidates[0]['city'] == 'Dallas'
    assert candidates[0]['state'] == 'Texas'
    assert candidates[0]['lat'] == pytest.approx(32.7767)


def test_geocode_empty_query():
    with pytest.raises(geocoding.GeocodingError):
        geocoding.geocode('  ')


# --- API: geocode endpoint + plan (mocked services) ---

@pytest.fixture
def client():
    return APIClient()


def test_geocode_endpoint(client):
    candidate = {
        'name': 'Dallas, TX', 'lat': 32.7767, 'lon': -96.7970,
        'city': 'Dallas', 'state': 'Texas', 'country': 'United States',
    }
    with patch('planner.api.views.geocode', return_value=[candidate]):
        response = client.get('/api/v1/geocode/', {'q': 'Dallas'})
    assert response.status_code == 200
    assert response.json()['candidates'][0]['city'] == 'Dallas'


def test_geocode_endpoint_requires_q(client):
    assert client.get('/api/v1/geocode/').status_code == 400


VALID_PAYLOAD = {
    'origin': 'Dallas, TX',
    'destination': 'Houston, TX',
    'departure_at': '2026-12-06T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


def _fake_routes():
    return providers.OSRMProvider.parse_response(OSRM_RESPONSE)


def _no_weather(routes_checkpoints, departure_at, display_tz, client=None, deadline=None):
    """Phase 4 weather stub for routing tests: all Unknown, no HTTP."""
    total = sum(len(cps) for _r, cps in routes_checkpoints)
    return [], departure_at.isoformat(), {'known': 0, 'total': total, 'ratio': 0.0}, []


def test_plan_returns_real_routes(client):
    with (
        patch('planner.services.planning.resolve_place', side_effect=[
            ({'name': 'Dallas, TX', 'lat': 32.7767, 'lon': -96.7970}, []),
            ({'name': 'Houston, TX', 'lat': 29.7604, 'lon': -95.3698}, []),
        ]),
        patch('planner.services.planning.get_routes', return_value=(_fake_routes(), [])),
        patch('planner.services.planning.attach_weather', side_effect=_no_weather),
    ):
        response = client.post('/api/v1/plan/', VALID_PAYLOAD, format='json')
    assert response.status_code == 200
    body = response.json()
    assert len(body['routes']) == 2
    assert body['routes'][0]['geometry'][0] == [32.7767, -96.7970]
    assert body['routes'][0]['checkpoints']  # Phase 4 sampling wired in
    # Phase 5/6: weather stub is all-Unknown, so risk miles are Unknown
    # (never faked as Low) and no route is eligible.
    risk_miles = body['routes'][0]['risk_miles']
    assert risk_miles['unknown'] == pytest.approx(
        body['routes'][0]['distance_miles'], abs=0.05
    )
    assert body['routes'][0]['eligible'] is False
    assert body['routes'][0]['checkpoints'][0]['risk']['level'] == 'unknown'
    assert body['recommended_route_id'] is None
    assert 'Postpone' in body['recommendation_reason']
    assert body['data_sources']['routing'] == ['osrm']  # F04: all providers used
    assert not any('Phases 5-6' in w for w in body['warnings'])


def test_plan_accepts_coordinate_objects(client):
    payload = dict(VALID_PAYLOAD)
    payload['origin'] = {'lat': 32.7767, 'lon': -96.7970}
    payload['destination'] = {'lat': 29.7604, 'lon': -95.3698}
    with (
        patch('planner.services.planning.get_routes', return_value=(_fake_routes(), [])),
        patch('planner.services.planning.attach_weather', side_effect=_no_weather),
    ):
        response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 200


# --- 024 validation ---

@pytest.mark.parametrize(
    'patch_payload,field',
    [
        ({'load_lb': -5}, 'load_lb'),
        ({'load_lb': 'heavy'}, 'load_lb'),
        ({'departure_at': 'not-a-date'}, 'departure_at'),
        ({'sampling_interval_miles': 30}, 'sampling_interval_miles'),
        ({'origin': {'lat': 999, 'lon': 0}}, 'origin'),
        ({'destination': ''}, 'destination'),
    ],
)
def test_plan_validation(client, patch_payload, field):
    payload = dict(VALID_PAYLOAD)
    payload.update(patch_payload)
    response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 400
    assert field in response.json()['error']['fields']


def test_plan_no_route_returns_404(client):
    with (
        patch('planner.services.planning.resolve_place', side_effect=[
            ({'name': 'A', 'lat': 0.0, 'lon': 0.0}, []),
            ({'name': 'B', 'lat': 1.0, 'lon': 1.0}, []),
        ]),
        patch('planner.services.planning.get_routes', side_effect=providers.NoRouteError()),
    ):
        response = client.post('/api/v1/plan/', VALID_PAYLOAD, format='json')
    assert response.status_code == 404
    assert response.json()['error']['code'] == 'no_route_found'
