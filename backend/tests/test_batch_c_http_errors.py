"""F15 regression tests: client request errors must keep their HTTP
status instead of collapsing into 500 internal_error.

Malformed JSON -> 400, unsupported media type -> 415, body over the
1 MiB DATA_UPLOAD_MAX_MEMORY_SIZE limit -> 413. None of these may
reach plan_trip (and therefore no routing/weather provider). A truly
unexpected error still returns the structured 500 with a request_id
and no traceback or request payload in the response.
"""

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient


@pytest.fixture
def client():
    return APIClient()


def test_malformed_json_returns_400_not_500(client):
    with patch('planner.api.views.plan_trip') as plan_trip:
        response = client.post(
            '/api/v1/plan/', data='{not json', content_type='application/json'
        )
    assert response.status_code == 400
    body = response.json()
    assert body['error']['code'] != 'internal_error'
    plan_trip.assert_not_called()


def test_unsupported_media_type_returns_415(client):
    with patch('planner.api.views.plan_trip') as plan_trip:
        response = client.post(
            '/api/v1/plan/',
            data='<plan><origin>Dallas</origin></plan>',
            content_type='application/xml',
        )
    assert response.status_code == 415
    body = response.json()
    assert body['error']['code'] != 'internal_error'
    plan_trip.assert_not_called()


def test_oversized_body_returns_413(client):
    oversized = '{"origin": "' + 'x' * (1024 * 1024 + 1024) + '"}'
    with patch('planner.api.views.plan_trip') as plan_trip:
        response = client.post(
            '/api/v1/plan/', data=oversized, content_type='application/json'
        )
    assert response.status_code == 413
    body = response.json()
    assert body['error']['code'] == 'request_too_large'
    plan_trip.assert_not_called()


def test_unexpected_error_returns_500_with_request_id_no_leak(client):
    secret_marker = 'sensitive-payload-marker'
    with patch(
        'planner.api.views.plan_trip',
        side_effect=RuntimeError(f'boom {secret_marker}'),
    ):
        response = client.post(
            '/api/v1/plan/',
            {
                'origin': 'Dallas, TX',
                'destination': 'Houston, TX',
                'departure_at': '2026-12-06T08:00:00Z',
                'load_lb': 20000,
                'sampling_interval_miles': 25,
            },
            format='json',
        )
    assert response.status_code == 500
    body = response.json()
    assert body['error']['code'] == 'internal_error'
    assert body['error']['request_id']
    assert secret_marker not in response.content.decode()
    assert 'Traceback' not in response.content.decode()
