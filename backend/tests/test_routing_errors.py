"""Structured routing failures survive the HTTP boundary without live traffic."""

from unittest.mock import Mock, patch

import pytest
from rest_framework.test import APIClient

from planner.http_utils import Deadline
from planner.routing import providers

ORIGIN = (31.030974, -98.326329)
DESTINATION = (32.132392, 35.262925)
PAYLOAD = {
    'origin': {'lat': ORIGIN[0], 'lon': ORIGIN[1]},
    'destination': {'lat': DESTINATION[0], 'lon': DESTINATION[1]},
    'departure_at': '2026-12-07T08:00:00Z',
    'load_lb': 20000,
    'sampling_interval_miles': 25,
}


def response(payload, status=400):
    result = Mock(status_code=status)
    result.json.return_value = payload
    return result


@pytest.mark.parametrize('provider_code, expected_code, guidance', [
    ('NoRoute', 'no_route_found', 'Check the places you selected'),
    ('NoSegment', 'point_not_routable', 'Move the point closer to a road'),
])
def test_plan_preserves_known_osrm_routing_failure(
    monkeypatch, provider_code, expected_code, guidance,
):
    monkeypatch.delenv('ROUTING_API_KEY', raising=False)
    # NoRoute matches the observed OSRM HTTP 400 response for the coordinates
    # selected in the reported Texas -> Palestine failure.
    body = {'code': provider_code, 'message': 'Impossible route between points'}
    with (
        patch.object(providers, 'request_with_retries', return_value=response(body)) as request,
        patch('planner.services.planning.attach_weather') as weather,
    ):
        result = APIClient().post('/api/v1/plan/', PAYLOAD, format='json')
    assert result.status_code == 404
    assert result.json()['error']['code'] == expected_code
    assert guidance in result.json()['error']['message']
    assert 'HTTP 400' not in result.json()['error']['message']
    assert request.call_count == 1
    weather.assert_not_called()


@pytest.mark.parametrize('provider_code, expected_code', [
    ('NoRoute', 'no_route_found'), ('NoSegment', 'point_not_routable'),
])
def test_osrm_known_errors_preserve_metadata_and_work_in_direct_parser(
    provider_code, expected_code,
):
    body = {'code': provider_code}
    with patch.object(providers, 'request_with_retries', return_value=response(body)):
        with pytest.raises(providers.NoRouteError) as error:
            providers.OSRMProvider().get_routes(ORIGIN, DESTINATION)
    assert error.value.code == expected_code
    assert error.value.provider_code == provider_code
    assert error.value.status_code == 400
    with pytest.raises(providers.NoRouteError) as parsed_error:
        providers.OSRMProvider.parse_response(body)
    assert parsed_error.value.code == expected_code


@pytest.mark.parametrize('provider_code, expected_code, guidance', [
    (2009, 'no_route_found', 'Check the places you selected'),
    (2010, 'point_not_routable', 'Move the point closer to a road'),
])
@pytest.mark.parametrize('status', [400, 404])
def test_ors_route_and_point_errors_preserve_codes_and_actionable_messages(
    provider_code, expected_code, guidance, status,
):
    body = {'error': {'code': provider_code, 'message': 'provider diagnostic'}}
    with patch.object(providers, 'request_with_retries', return_value=response(body, status)):
        with pytest.raises(providers.ProviderError) as error:
            providers.OpenRouteServiceProvider('unit-test-only').get_routes(ORIGIN, DESTINATION)
    assert error.value.code == expected_code
    assert error.value.provider_code == provider_code
    assert error.value.status_code == status
    assert guidance in str(error.value)


@pytest.mark.parametrize('provider_code', [2009, 2010])
def test_ors_semantic_http_failure_keeps_existing_osrm_fallback(monkeypatch, provider_code):
    monkeypatch.setenv('ROUTING_API_KEY', 'unit-test-only')
    rejected = response({'error': {'code': provider_code}}, 404)
    success = response({'code': 'Ok', 'routes': [{
        'distance': 2000, 'duration': 120,
        'geometry': {'coordinates': [[0.0, 0.0], [0.01, 0.01]]},
    }]}, 200)
    deadline = Deadline(20)
    with patch.object(
        providers, 'request_with_retries', side_effect=[rejected, success],
    ) as request:
        routes, warnings = providers.get_routes(
            (0.0, 0.0), (0.01, 0.01), max_routes=1, deadline=deadline,
        )
    assert [call.args[0] for call in request.call_args_list] == ['POST', 'GET']
    assert all(call.kwargs['deadline'] is deadline for call in request.call_args_list)
    assert len(routes) == 1
    assert routes[0].provider == 'osrm'
    assert routes[0].vehicle_profile == 'car'
    assert any('fell back to OSRM demo (car profile)' in warning for warning in warnings)


@pytest.mark.parametrize('code', ['no_route_found', 'point_not_routable'])
def test_final_semantic_provider_error_maps_to_not_found(code):
    with patch(
        'planner.services.planning.get_routes',
        side_effect=providers.ProviderError('Choose a nearby road location.', code=code),
    ):
        result = APIClient().post('/api/v1/plan/', PAYLOAD, format='json')
    assert result.status_code == 404
    assert result.json()['error']['code'] == code


@pytest.mark.parametrize('provider, payload, expected_provider_code', [
    ('osrm', {'code': 'InvalidQuery', 'message': 'NoRoute'}, 'InvalidQuery'),
    ('osrm', ['NoRoute'], None),
    ('ors', {'error': {'code': 2003, 'message': 'Invalid parameter'}}, 2003),
])
def test_unrecognized_http_400_is_not_relabelled_as_no_route(
    provider, payload, expected_provider_code,
):
    with patch.object(providers, 'request_with_retries', return_value=response(payload)):
        with pytest.raises(providers.ProviderError) as error:
            if provider == 'ors':
                providers.OpenRouteServiceProvider('unit-test-only').get_routes(ORIGIN, DESTINATION)
            else:
                providers.OSRMProvider().get_routes(ORIGIN, DESTINATION)
    assert error.value.code == 'provider_error'
    assert error.value.provider_code == expected_provider_code
    assert not isinstance(error.value, providers.NoRouteError)


def test_osrm_non_json_http_400_remains_a_provider_error():
    rejected = response(None)
    rejected.json.side_effect = ValueError('not JSON')
    with patch.object(providers, 'request_with_retries', return_value=rejected):
        with pytest.raises(providers.ProviderError) as error:
            providers.OSRMProvider().get_routes(ORIGIN, DESTINATION)
    assert error.value.code == 'provider_error'
    assert error.value.status_code == 400


@pytest.mark.parametrize('provider', ['osrm', 'ors'])
@pytest.mark.parametrize('status, expected_code', [
    (401, 'auth_failed'), (403, 'auth_failed'), (429, 'rate_limited'), (503, 'provider_error'),
])
def test_access_quota_and_server_errors_take_precedence_over_route_body(
    provider, status, expected_code,
):
    body = {'code': 'NoRoute', 'error': {'code': 2009}}
    with patch.object(providers, 'request_with_retries', return_value=response(body, status)):
        with pytest.raises(providers.ProviderError) as error:
            if provider == 'ors':
                providers.OpenRouteServiceProvider('unit-test-only').get_routes(ORIGIN, DESTINATION)
            else:
                providers.OSRMProvider().get_routes(ORIGIN, DESTINATION)
    assert error.value.code == expected_code
    assert error.value.status_code == status
