"""Task 078 gap-fill: malformed JSON and network failures at the
provider boundary (routing + geocoding). Timeout/429/auth/retry cases
already live in test_planning.py; weather failures in test_weather.py.
"""

from unittest.mock import Mock, patch

import pytest
import requests as requests_lib

from planner.routing import geocoding, providers


def _bad_json_response():
    response = Mock()
    response.status_code = 200
    response.headers = {}
    response.json.side_effect = ValueError('No JSON object could be decoded')
    return response


def test_routing_invalid_json_is_provider_error():
    with patch(
        'planner.routing.providers.request_with_retries',
        return_value=_bad_json_response(),
    ):
        with pytest.raises(providers.ProviderError) as excinfo:
            providers.OSRMProvider().get_routes((32.77, -96.79), (39.74, -104.99))
    assert excinfo.value.code == 'provider_error'
    assert 'invalid JSON' in str(excinfo.value)


def test_routing_connection_error_is_provider_error():
    with patch(
        'planner.routing.providers.request_with_retries',
        side_effect=requests_lib.ConnectionError('network down'),
    ):
        with pytest.raises(providers.ProviderError) as excinfo:
            providers.OSRMProvider().get_routes((32.77, -96.79), (39.74, -104.99))
    assert excinfo.value.code == 'provider_error'


def test_geocoding_invalid_json_is_geocoding_error():
    with patch(
        'planner.routing.geocoding.request_with_retries',
        return_value=_bad_json_response(),
    ):
        with pytest.raises(geocoding.GeocodingError) as excinfo:
            geocoding.geocode('Dallas')
    assert 'invalid JSON' in str(excinfo.value)


def test_geocoding_skips_malformed_candidates():
    response = Mock()
    response.status_code = 200
    response.headers = {}
    response.json.return_value = [
        {'display_name': 'Broken', 'lat': 'not-a-number', 'lon': '0'},
        {
            'display_name': 'Dallas, Texas, United States',
            'lat': '32.7762719',
            'lon': '-96.7968559',
            'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
        },
    ]
    with patch('planner.routing.geocoding.request_with_retries', return_value=response):
        candidates = geocoding.geocode('Dallas')
    assert len(candidates) == 1
    assert candidates[0]['city'] == 'Dallas'
