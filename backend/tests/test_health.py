import pytest
from rest_framework.test import APIClient


@pytest.fixture
def client():
    return APIClient()


def test_health_returns_ok(client):
    response = client.get('/api/v1/health/')
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}


def test_plan_rejects_invalid_payload(client):
    response = client.post('/api/v1/plan/', {}, format='json')
    assert response.status_code == 400
    fields = response.json()['error']['fields']
    assert 'origin' in fields
    assert 'load_lb' in fields


def test_plan_valid_payload_no_longer_returns_501(client):
    # Phase 3: plan is implemented; full behavior is covered in
    # test_routing.py with mocked providers. Here we only assert the
    # old Phase 2 stub response is gone (live providers may 502 in CI
    # sandboxes without network, which is still not a 501).
    payload = {
        'origin': {'lat': 32.7767, 'lon': -96.7970},
        'destination': {'lat': 29.7604, 'lon': -95.3698},
        'departure_at': '2026-12-06T08:00:00Z',
        'load_lb': 20000,
        'sampling_interval_miles': 25,
    }
    from unittest.mock import patch

    from planner.routing.providers import OSRMProvider

    routes = OSRMProvider.parse_response(
        {
            'code': 'Ok',
            'routes': [
                {
                    'distance': 362000.0,
                    'duration': 12600.0,
                    'geometry': {
                        'type': 'LineString',
                        'coordinates': [[-96.7970, 32.7767], [-95.3698, 29.7604]],
                    },
                }
            ],
        }
    )
    def _no_weather(routes_checkpoints, departure_at, display_tz, client=None, deadline=None):
        total = sum(len(cps) for _r, cps in routes_checkpoints)
        return [], departure_at.isoformat(), {'known': 0, 'total': total, 'ratio': 0.0}, []

    with (
        patch('planner.services.planning.get_routes', return_value=(routes, [])),
        patch('planner.services.planning.attach_weather', side_effect=_no_weather),
    ):
        response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 200
    assert len(response.json()['routes']) == 1
