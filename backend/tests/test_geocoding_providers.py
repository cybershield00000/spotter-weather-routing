"""Provider selection and normalization without external traffic."""

from unittest.mock import Mock, patch

import pytest
import requests

from planner.routing import geocoding

FEATURE = {
    'type': 'Feature',
    'geometry': {'type': 'Point', 'coordinates': [-96.797, 32.7767]},
    'properties': {
        'label': 'Dallas, Texas, United States', 'locality': 'Dallas',
        'region': 'Texas', 'country': 'United States',
    },
}
NOMINATIM = [{
    'display_name': 'Dallas, Texas, United States',
    'lat': '32.7767', 'lon': '-96.797',
    'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
}]


@pytest.fixture(autouse=True)
def provider_environment(monkeypatch):
    for name in ('VERCEL', 'ROUTING_API_KEY', 'GEOCODING_API_KEY', 'GEOCODING_PROVIDER'):
        monkeypatch.delenv(name, raising=False)


def response(payload, status=200):
    result = Mock(status_code=status)
    result.json.return_value = payload
    return result


def test_existing_key_uses_pelias_and_preserves_candidate_contract(monkeypatch):
    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key-not-a-secret')
    with patch.object(
        geocoding, 'request_with_retries',
        return_value=response({'features': [FEATURE]}),
    ) as request:
        first = geocoding.geocode('Dallas', limit=3)
        second = geocoding.geocode('dallas', limit=3)
    assert first == second == [{
        'name': 'Dallas, Texas, United States', 'city': 'Dallas',
        'state': 'Texas', 'country': 'United States', 'lat': 32.7767, 'lon': -96.797,
    }]
    assert request.call_count == 1
    assert request.call_args.args == ('GET', 'https://api.heigit.org/pelias/v1/search')
    kwargs = request.call_args.kwargs
    assert kwargs['params'] == {'text': 'Dallas', 'size': 3}
    assert kwargs['headers']['Authorization'] == 'test-key-not-a-secret'
    assert 'api_key' not in kwargs['params']
    assert geocoding.geocoding_source() == 'ors-pelias'


def test_separate_geocoding_key_overrides_routing_key(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'routing-test-key')
    monkeypatch.setenv('GEOCODING_API_KEY', 'geocoding-test-key')
    with patch.object(
        geocoding, 'request_with_retries', return_value=response({'features': []}),
    ) as request:
        assert geocoding.geocode('Dallas') == []
    assert request.call_args.kwargs['headers']['Authorization'] == 'geocoding-test-key'


@pytest.mark.parametrize('provider', ['auto', 'nominatim', 'ors'])
def test_serverless_without_key_never_falls_back_to_public_nominatim(monkeypatch, provider):
    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.setenv('GEOCODING_PROVIDER', provider)
    with patch.object(geocoding, 'request_with_retries') as request:
        with pytest.raises(geocoding.GeocodingError):
            geocoding.geocode('Dallas')
    request.assert_not_called()


@pytest.mark.parametrize(
    'status, code', [(401, 'auth_failed'), (403, 'auth_failed'), (429, 'rate_limited')],
)
def test_keyed_provider_failure_keeps_its_error_without_public_fallback(monkeypatch, status, code):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key')
    with patch.object(
        geocoding, 'request_with_retries', return_value=response({}, status),
    ) as request:
        with pytest.raises(geocoding.GeocodingError) as error:
            geocoding.geocode('Dallas')
    assert error.value.code == code
    assert request.call_count == 1
    assert request.call_args.args[1] == geocoding.ORS_GEOCODING_URL


def test_connection_failure_does_not_echo_provider_details_or_key(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key')
    with patch.object(
        geocoding, 'request_with_retries',
        side_effect=requests.ConnectionError('internal provider diagnostic test-key'),
    ):
        with pytest.raises(geocoding.GeocodingError) as error:
            geocoding.geocode('Dallas')
    assert 'test-key' not in str(error.value)
    assert 'diagnostic' not in str(error.value)


def test_malformed_pelias_feature_does_not_discard_valid_candidates(monkeypatch):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key')
    features = [None, {'geometry': []}, {
        **FEATURE, 'geometry': {'type': 'Point', 'coordinates': [float('nan'), 90]},
    }, {**FEATURE, 'geometry': {'type': 'Point', 'coordinates': [1, 91]}}, FEATURE]
    with patch.object(
        geocoding, 'request_with_retries', return_value=response({'features': features}),
    ):
        places = geocoding.geocode('Dallas')
    assert len(places) == 1
    assert places[0]['city'] == 'Dallas'


@pytest.mark.parametrize(
    'payload', [None, {}, [], [FEATURE], {'features': {}}, {'error': 'upstream failure'}],
)
def test_invalid_pelias_envelope_is_a_provider_error(monkeypatch, payload):
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key')
    with patch.object(geocoding, 'request_with_retries', return_value=response(payload)):
        with pytest.raises(geocoding.GeocodingError, match='invalid place data'):
            geocoding.geocode('Dallas')


def test_local_no_key_keeps_explicit_nominatim_search():
    with patch.object(
        geocoding, 'request_with_retries', return_value=response(NOMINATIM),
    ) as request:
        assert geocoding.geocode('Dallas')[0]['city'] == 'Dallas'
    assert request.call_args.args[1] == geocoding.NOMINATIM_URL
    assert request.call_args.kwargs['params']['q'] == 'Dallas'
    assert geocoding.geocoding_source() == 'nominatim'


def test_explicit_self_hosted_nominatim_can_be_used_on_serverless(monkeypatch):
    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.setenv('GEOCODING_PROVIDER', 'nominatim')
    monkeypatch.setattr(geocoding, 'NOMINATIM_URL', 'https://search.example.test/search')
    with patch.object(
        geocoding, 'request_with_retries', return_value=response(NOMINATIM),
    ) as request:
        assert geocoding.geocode('Dallas')[0]['city'] == 'Dallas'
    assert request.call_args.args[1] == 'https://search.example.test/search'


def test_geocode_api_reports_source_without_exposing_credentials(monkeypatch, client):
    monkeypatch.setenv('VERCEL', '1')
    monkeypatch.setenv('ROUTING_API_KEY', 'test-key')
    with patch.object(
        geocoding, 'request_with_retries', return_value=response({'features': [FEATURE]}),
    ):
        result = client.get('/api/v1/geocode/', {'q': 'Dallas'})
    assert result.status_code == 200
    assert result.json()['provider'] == 'ors-pelias'
    assert b'test-key' not in result.content
