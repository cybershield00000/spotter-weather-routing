"""Geocoding via Nominatim (OpenStreetMap) — task 023.

No API key required. Follows Nominatim usage policy: identifying
User-Agent, at most ~1 request/second, results suitable for user
selection when several places share a name.
"""

import os

import requests

from planner.http_utils import request_with_retries

NOMINATIM_URL = os.environ.get(
    'NOMINATIM_URL', 'https://nominatim.openstreetmap.org/search'
)
USER_AGENT = 'RouteShield/0.1 (Spotter assessment; contact: project owner)'
REQUEST_TIMEOUT = 15


class GeocodingError(Exception):
    def __init__(self, message, code='geocoding_error'):
        super().__init__(message)
        self.code = code


def _candidate(raw):
    address = raw.get('address') or {}
    city = (
        address.get('city')
        or address.get('town')
        or address.get('village')
        or address.get('county')
        or ''
    )
    return {
        'name': raw.get('display_name', ''),
        'city': city,
        'state': address.get('state', ''),
        'country': address.get('country', ''),
        'lat': float(raw['lat']),
        'lon': float(raw['lon']),
    }


def geocode(query, limit=5):
    """Return a list of candidate places for a text query."""
    query = (query or '').strip()
    if not query:
        raise GeocodingError('Geocoding query is empty.', code='validation_error')
    try:
        response = request_with_retries(
            'GET',
            NOMINATIM_URL,
            params={
                'q': query,
                'format': 'jsonv2',
                'addressdetails': 1,
                'limit': limit,
            },
            headers={'User-Agent': USER_AGENT},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise GeocodingError(
            'Geocoding provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise GeocodingError(f'Geocoding provider unreachable: {exc}') from exc
    if response.status_code == 429:
        raise GeocodingError('Geocoding rate limit reached.', code='rate_limited')
    if response.status_code >= 400:
        raise GeocodingError(f'Geocoding provider returned HTTP {response.status_code}.')
    try:
        results = response.json()
    except ValueError as exc:
        raise GeocodingError('Geocoding provider returned invalid JSON.') from exc
    candidates = []
    for raw in results or []:
        try:
            candidates.append(_candidate(raw))
        except (KeyError, TypeError, ValueError):
            continue
    return candidates


def resolve_place(value, field_name):
    """Resolve an origin/destination input to (name, lat, lon).

    Accepts either a place-name string (geocoded; first candidate wins,
    ambiguity is reported by the caller via /geocode/) or an explicit
    {"lat": ..., "lon": ...} object (already validated by the API).
    Returns (place_dict, warnings).
    """
    warnings = []
    if isinstance(value, dict):
        return {
            'name': value.get('name', ''),
            'lat': float(value['lat']),
            'lon': float(value['lon']),
        }, warnings
    candidates = geocode(str(value))
    if not candidates:
        raise GeocodingError(
            f'Could not find a place matching {field_name} "{value}".',
            code='place_not_found',
        )
    if len(candidates) > 1:
        warnings.append(
            f'{field_name} "{value}" matched {len(candidates)} places; '
            f'using "{candidates[0]["name"]}". Use /api/v1/geocode/ to pick another.'
        )
    first = candidates[0]
    return {'name': first['name'], 'lat': first['lat'], 'lon': first['lon']}, warnings
