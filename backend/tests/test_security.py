"""Phase 9 security tests (task 081).

Covers the hardening added in Phase 9: non-finite load rejection,
place-name / geocode-query length caps, unknown-field handling (the
server never fetches user-supplied URLs — outbound provider URLs are
fixed env-configured bases), and production settings invariants.
"""

import math
from unittest.mock import patch

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from planner.routing import providers
from planner.services.planning import (
    MAX_CHECKPOINTS_PER_ROUTE,
    MAX_PLACE_NAME_LENGTH,
    validate_plan_payload,
)

VALID_PAYLOAD = {
    'origin': 'Dallas, TX',
    'destination': 'Houston, TX',
    'departure_at': '2026-12-06T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


@pytest.fixture
def client():
    return APIClient()


def _no_weather(routes_checkpoints, departure_at, display_tz, client=None, deadline=None):
    total = sum(len(cps) for _r, cps in routes_checkpoints)
    return [], departure_at.isoformat(), {'known': 0, 'total': total, 'ratio': 0.0}, []


def _fake_routes():
    return providers.OSRMProvider.parse_response(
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


@pytest.mark.parametrize('bad_load', [math.nan, math.inf, -math.inf])
def test_non_finite_load_rejected(bad_load):
    # JSON parsers accept NaN/Infinity literals; a non-finite load must
    # not slip past validation and silently disable the load rules.
    errors = validate_plan_payload(dict(VALID_PAYLOAD, load_lb=bad_load))
    assert 'load_lb' in errors


def test_overlong_place_name_rejected():
    errors = validate_plan_payload(
        dict(VALID_PAYLOAD, origin='x' * (MAX_PLACE_NAME_LENGTH + 1))
    )
    assert 'origin' in errors


def test_place_name_at_limit_accepted():
    errors = validate_plan_payload(
        dict(VALID_PAYLOAD, origin='x' * MAX_PLACE_NAME_LENGTH)
    )
    assert 'origin' not in errors


def test_overlong_geocode_query_rejected_without_provider_call(client):
    # Validation runs before any provider request, so no mock is needed:
    # an overlong query must 400 immediately.
    response = client.get('/api/v1/geocode/', {'q': 'x' * 201})
    assert response.status_code == 400
    assert 'q' in response.json()['error']['fields']


def test_unknown_payload_fields_ignored(client):
    # Extra fields (including URL-looking ones) are never read by the
    # orchestrator: outbound requests only ever go to the fixed,
    # env-configured provider base URLs (no SSRF surface).
    payload = dict(
        VALID_PAYLOAD,
        routing_url='http://169.254.169.254/latest/meta-data/',
        weather_url='http://example.invalid/',
    )
    with (
        patch('planner.services.planning.resolve_place', side_effect=[
            ({'name': 'Dallas, TX', 'lat': 32.7767, 'lon': -96.7970}, []),
            ({'name': 'Houston, TX', 'lat': 29.7604, 'lon': -95.3698}, []),
        ]),
        patch('planner.services.planning.get_routes', return_value=(_fake_routes(), [])),
        patch('planner.services.planning.attach_weather', side_effect=_no_weather),
    ):
        response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 200


def test_checkpoint_cap_is_500():
    # Task 059/081 work bound: at most 500 checkpoints per route.
    assert MAX_CHECKPOINTS_PER_ROUTE == 500


def test_cors_not_open_to_all_origins():
    assert settings.CORS_ALLOW_ALL_ORIGINS is False
    assert settings.CORS_ALLOWED_ORIGINS  # explicit allowlist, non-empty


def test_request_size_limit_configured():
    assert settings.DATA_UPLOAD_MAX_MEMORY_SIZE == 1 * 1024 * 1024
