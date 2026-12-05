"""Normalize keyed HeiGIT Pelias and optional Nominatim place search.

The deployed app uses its existing HeiGIT key for Pelias. Public
Nominatim is reserved for local/single-process use: an in-memory
gate cannot enforce its application-wide limit across Vercel workers.
Provider failures never silently switch a deployed request to it.

Search remains explicit. Cached results and the per-attempt local
gate reduce traffic; provider quota responses use the shared deadline
and Retry-After handling. They are not a distributed rate limiter.
"""

import math
import os
import threading
import time
from urllib.parse import urlparse

import requests

from planner.http_utils import DeadlineExceededError, request_with_retries

NOMINATIM_URL = os.environ.get(
    'NOMINATIM_URL', 'https://nominatim.openstreetmap.org/search'
)
ORS_GEOCODING_URL = os.environ.get(
    'ORS_GEOCODING_URL', 'https://api.heigit.org/pelias/v1/search'
)
USER_AGENT = 'RouteShield/0.1 (Spotter assessment; contact: project owner)'
REQUEST_TIMEOUT = 15
MIN_UPSTREAM_INTERVAL_SECONDS = float(
    os.environ.get('GEOCODING_MIN_INTERVAL_SECONDS', '1.0')
)
CACHE_TTL_SECONDS = float(os.environ.get('GEOCODING_CACHE_TTL_SECONDS', '3600'))

_cache = {}  # (provider, query_casefold, limit) -> (expiry_monotonic, candidates)
_cache_lock = threading.Lock()
_rate_lock = threading.Lock()
_last_upstream_at = 0.0


class GeocodingError(Exception):
    def __init__(self, message, code='geocoding_error', retry_after_seconds=None):
        super().__init__(message)
        self.code = code
        self.retry_after_seconds = retry_after_seconds


def _api_key():
    return (
        os.environ.get('GEOCODING_API_KEY', '').strip()
        or os.environ.get('ROUTING_API_KEY', '').strip()
    )


def geocoding_provider():
    """Resolve provider configuration without sending any request."""
    provider = os.environ.get('GEOCODING_PROVIDER', 'auto').strip().lower()
    if provider == 'auto':
        provider = 'ors' if _api_key() else 'nominatim'
    if provider not in ('ors', 'nominatim'):
        raise GeocodingError('The place-search provider is not configured correctly.')
    if provider == 'ors' and not _api_key():
        raise GeocodingError('Place search is unavailable: its API key is not configured.')
    if (
        provider == 'nominatim'
        and os.environ.get('VERCEL') == '1'
        and urlparse(NOMINATIM_URL).hostname == 'nominatim.openstreetmap.org'
    ):
        raise GeocodingError(
            'Place search is unavailable: this deployment needs a keyed '
            'geocoding provider or a separately hosted search service.'
        )
    return provider


def geocoding_source():
    return 'ors-pelias' if geocoding_provider() == 'ors' else 'nominatim'


def clear_geocode_cache():
    """Drop cached results and reset rate control (tests / ops)."""
    global _last_upstream_at
    with _cache_lock:
        _cache.clear()
    with _rate_lock:
        _last_upstream_at = 0.0


def _coordinates(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        raise ValueError('Invalid coordinates')
    lat, lon = float(lat), float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon):
        raise ValueError('Invalid coordinates')
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError('Coordinates out of range')
    return lat, lon


def _text(value):
    return value if isinstance(value, str) else ''


def _candidate(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid place')
    address = raw.get('address') or {}
    if not isinstance(address, dict):
        raise ValueError('Invalid address')
    city = (
        address.get('city')
        or address.get('town')
        or address.get('village')
        or address.get('county')
        or ''
    )
    lat, lon = _coordinates(raw['lat'], raw['lon'])
    return {
        'name': _text(raw.get('display_name', '')),
        'city': _text(city),
        'state': _text(address.get('state', '')),
        'country': _text(address.get('country', '')),
        'lat': lat,
        'lon': lon,
    }


def _pelias_candidate(raw):
    if not isinstance(raw, dict):
        raise ValueError('Invalid feature')
    geometry = raw.get('geometry')
    properties = raw.get('properties')
    if not isinstance(geometry, dict) or not isinstance(properties, dict):
        raise ValueError('Invalid feature geometry or properties')
    coordinates = geometry.get('coordinates')
    if (
        geometry.get('type') != 'Point'
        or not isinstance(coordinates, list)
        or len(coordinates) < 2
    ):
        raise ValueError('Invalid point')
    lat, lon = _coordinates(coordinates[1], coordinates[0])
    return {
        'name': _text(properties.get('label') or properties.get('name')),
        'city': _text(properties.get('locality') or properties.get('localadmin')),
        'state': _text(properties.get('region') or properties.get('macroregion')),
        'country': _text(properties.get('country')),
        'lat': lat,
        'lon': lon,
    }


def _rate_gate(deadline=None, public_nominatim=False):
    """Wait for the next permitted upstream attempt slot (R3).

    Passed to ``request_with_retries`` as ``attempt_gate`` so the
    minimum interval applies to EVERY actual HTTP attempt —
    including internal retries after 503/429, which previously
    bypassed the limiter because it wrapped the whole retry helper
    (attempts could start 0.5 s apart under a 1 s limit). Raises a
    retryable ``DeadlineExceededError`` instead of sleeping past
    the request deadline (F08); ``geocode`` maps it to a
    ``rate_limited`` GeocodingError.
    """
    global _last_upstream_at
    with _rate_lock:
        now = time.monotonic()
        interval = MIN_UPSTREAM_INTERVAL_SECONDS
        if public_nominatim:
            interval = max(1.0, interval)
        scheduled = max(now, _last_upstream_at + interval)
        wait = scheduled - now
        if wait > 0:
            if deadline is not None and wait > deadline.usable():
                raise DeadlineExceededError(
                    'Geocoding rate control would exceed the request '
                    'time budget; retry shortly.',
                    retry_after_seconds=wait,
                )
            time.sleep(wait)
        _last_upstream_at = time.monotonic()


def geocode(query, limit=5, deadline=None):
    """Return a list of candidate places for a text query.

    Repeat queries are served from the in-process cache without an
    upstream call; upstream calls are rate-controlled (F07).
    """
    query = (query or '').strip()
    if not query:
        raise GeocodingError('Geocoding query is empty.', code='validation_error')
    provider = geocoding_provider()
    cache_key = (provider, query.casefold(), int(limit))
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and cached[0] > now:
            return [dict(candidate) for candidate in cached[1]]

    headers = {'User-Agent': USER_AGENT}
    if provider == 'ors':
        url = ORS_GEOCODING_URL
        params = {'text': query, 'size': limit}
        headers['Authorization'] = _api_key()
    else:
        url = NOMINATIM_URL
        params = {
            'q': query, 'format': 'jsonv2', 'addressdetails': 1, 'limit': limit,
        }
    try:
        response = request_with_retries(
            'GET',
            url,
            params=params,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            deadline=deadline,
            # R3: rate control per attempt, retries included.
            attempt_gate=lambda: _rate_gate(
                deadline=deadline,
                public_nominatim=(
                    provider == 'nominatim'
                    and urlparse(url).hostname == 'nominatim.openstreetmap.org'
                ),
            ),
        )
    except DeadlineExceededError as exc:
        code = 'rate_limited' if exc.retry_after_seconds is not None else 'provider_timeout'
        raise GeocodingError(
            str(exc), code=code, retry_after_seconds=exc.retry_after_seconds
        ) from exc
    except requests.Timeout as exc:
        raise GeocodingError(
            'Geocoding provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise GeocodingError('The place-search provider is unreachable.') from exc
    if response.status_code == 429:
        raise GeocodingError('Geocoding rate limit reached.', code='rate_limited')
    if response.status_code in (401, 403):
        raise GeocodingError('Geocoding provider access was denied.', code='auth_failed')
    if response.status_code >= 400:
        raise GeocodingError(f'Geocoding provider returned HTTP {response.status_code}.')
    try:
        payload = response.json()
    except ValueError as exc:
        raise GeocodingError('Geocoding provider returned invalid JSON.') from exc
    if provider == 'ors':
        results = payload.get('features') if isinstance(payload, dict) else None
    else:
        results = payload
    if not isinstance(results, list):
        raise GeocodingError('Geocoding provider returned invalid place data.')
    candidates = []
    parse_candidate = _pelias_candidate if provider == 'ors' else _candidate
    for raw in results:
        try:
            candidates.append(parse_candidate(raw))
        except (KeyError, TypeError, ValueError):
            continue
        if len(candidates) == limit:
            break
    with _cache_lock:
        _cache[cache_key] = (
            time.monotonic() + CACHE_TTL_SECONDS,
            [dict(candidate) for candidate in candidates],
        )
    return candidates


def resolve_place(value, field_name, deadline=None):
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
    candidates = geocode(str(value), deadline=deadline)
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
