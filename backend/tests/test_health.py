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


def test_plan_valid_payload_returns_not_implemented(client):
    payload = {
        'origin': 'Dallas, TX',
        'destination': 'Denver, CO',
        'departure_at': '2026-12-06T08:00:00Z',
        'load_lb': 20000,
        'sampling_interval_miles': 25,
    }
    response = client.post('/api/v1/plan/', payload, format='json')
    assert response.status_code == 501
    assert response.json()['error']['code'] == 'not_implemented'
