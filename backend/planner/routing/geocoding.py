"""Geocoding via Nominatim (OpenStreetMap) — task 023, F07.

Nominatim's public usage policy prohibits autocomplete against the
public endpoint and limits aggregate application traffic to
1 request/second. The frontend therefore uses explicit search
(Enter / Search button) only — never search-as-you-type (F07) —
and this module adds:

- a result cache (same query served without an upstream call), and
- application-level rate control: every upstream attempt —
  including internal retries after 503/429 (R3) — passes a gate
  that serializes attempt starts with a lock and spaces them at
  least ``MIN_UPSTREAM_INTERVAL_SECONDS`` apart.

Serverless caveat (honest limit): both the cache and the rate
control are per-process. On Vercel each function instance has its
own memory, so N warm instances can collectively exceed 1 req/s
and do not share cache entries. A hard global limit would need a
shared store (e.g. Redis) or a self-hosted/paid geocoder; that is
out of scope for this assessment deployment and is documented in
docs/API.md rather than claimed away.
"""

import os
import threading
import time

import requests

from planner.http_utils import DeadlineExceededError, request_with_retries

NOMINATIM_URL = os.environ.get(
    'NOMINATIM_URL', 'https://nominatim.openstreetmap.org/search'
)
USER_AGENT = 'RouteShield/0.1 (Spotter assessment; contact: project owner)'
REQUEST_TIMEOUT = 15
MIN_UPSTREAM_INTERVAL_SECONDS = float(
    os.environ.get('GEOCODING_MIN_INTERVAL_SECONDS', '1.0')
)
CACHE_TTL_SECONDS = float(os.environ.get('GEOCODING_CACHE_TTL_SECONDS', '3600'))

_cache = {}  # (query_casefold, limit) -> (expiry_monotonic, candidates)
_cache_lock = threading.Lock()
_rate_lock = threading.Lock()
_last_upstream_at = 0.0


class GeocodingError(Exception):
    def __init__(self, message, code='geocoding_error', retry_after_seconds=None):
        super().__init__(message)
        self.code = code
        self.retry_after_seconds = retry_after_seconds


def clear_geocode_cache():
    """Drop cached results and reset rate control (tests / ops)."""
    global _last_upstream_at
    with _cache_lock:
        _cache.clear()
    with _rate_lock:
        _last_upstream_at = 0.0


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


def _rate_gate(deadline=None):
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
        scheduled = max(now, _last_upstream_at + MIN_UPSTREAM_INTERVAL_SECONDS)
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
    cache_key = (query.casefold(), int(limit))
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and cached[0] > now:
            return [dict(candidate) for candidate in cached[1]]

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
            deadline=deadline,
            # R3: rate control per attempt, retries included.
            attempt_gate=lambda: _rate_gate(deadline=deadline),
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
