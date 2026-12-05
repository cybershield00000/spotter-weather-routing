"""Routing providers (tasks 021, 025-027).

Decision (docs/DECISIONS.md D7): provider abstraction with the OSRM
public demo as the no-key working default, and OpenRouteService as the
primary provider when ROUTING_API_KEY is set in the environment.
TomTom was evaluated but needs a key/account and offers no free path
the project can use without user signup, so it is not implemented.

OSRM demo limitations: car profile only (truck restrictions such as
height/weight limits are NOT enforced), fair-use demo server, and
alternatives are best-effort. OpenRouteService driving-hgv supports a
truck profile and alternative routes, but needs a free API key.
"""

import os

import requests

from planner.http_utils import request_with_retries
from planner.routing.models import (
    METERS_PER_MILE,
    Route,
    dedupe_routes,
    geojson_to_latlon,
    haversine_miles,
    meters_to_miles,
)

OSRM_BASE_URL = os.environ.get('OSRM_BASE_URL', 'https://router.project-osrm.org')
ORS_BASE_URL = os.environ.get('ORS_BASE_URL', 'https://api.heigit.org/openrouteservice')
USER_AGENT = 'RouteShield/0.1 (Spotter assessment; contact: project owner)'
REQUEST_TIMEOUT = 20

OSRM_LIMITATIONS = [
    'OSRM public demo: car profile only; truck height/weight restrictions are not enforced.',
    'OSRM public demo is a fair-use demo server, not for production load.',
]
ORS_LIMITATIONS = [
    'OpenRouteService driving-hgv profile; load weight is not the vehicle gross weight.',
]

# ORS rejects `alternative_routes` with HTTP 400 (error 2004) when the
# approximated route distance exceeds 100,000 m. Road distance is
# longer than the straight line, so alternatives are only requested
# when the straight-line estimate is safely under that cap (90 km).
ORS_ALTERNATIVES_MAX_STRAIGHT_LINE_M = 90_000


class ProviderError(Exception):
    """Routing provider failure (network, auth, or bad response)."""

    def __init__(self, message, code='provider_error'):
        super().__init__(message)
        self.code = code


class NoRouteError(ProviderError):
    def __init__(self, message='No route found between origin and destination.'):
        super().__init__(message, code='no_route_found')


def _get_json(url, params=None, headers=None):
    try:
        response = request_with_retries(
            'GET', url, params=params, headers=headers or {}, timeout=REQUEST_TIMEOUT
        )
    except requests.Timeout as exc:
        raise ProviderError(
            'Routing provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise ProviderError(f'Routing provider unreachable: {exc}') from exc
    if response.status_code == 429:
        raise ProviderError('Routing provider rate limit reached.', code='rate_limited')
    if response.status_code >= 400:
        raise ProviderError(f'Routing provider returned HTTP {response.status_code}.')
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError('Routing provider returned invalid JSON.') from exc


def _post_json(url, payload, headers=None):
    try:
        response = request_with_retries(
            'POST', url, json=payload, headers=headers or {}, timeout=REQUEST_TIMEOUT
        )
    except requests.Timeout as exc:
        raise ProviderError(
            'Routing provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise ProviderError(f'Routing provider unreachable: {exc}') from exc
    if response.status_code == 429:
        raise ProviderError('Routing provider rate limit reached.', code='rate_limited')
    if response.status_code in (401, 403):
        raise ProviderError('Routing provider rejected the API key.', code='auth_failed')
    if response.status_code >= 400:
        raise ProviderError(f'Routing provider returned HTTP {response.status_code}.')
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError('Routing provider returned invalid JSON.') from exc


class OSRMProvider:
    name = 'osrm'

    def get_routes(self, origin, destination, max_routes=3):
        """origin/destination: (lat, lon). Returns list[Route]."""
        coords = f'{origin[1]},{origin[0]};{destination[1]},{destination[0]}'
        url = f'{OSRM_BASE_URL}/route/v1/driving/{coords}'
        data = _get_json(
            url,
            params={
                'alternatives': max(0, max_routes - 1),
                'geometries': 'geojson',
                'overview': 'full',
                'steps': 'false',
            },
            headers={'User-Agent': USER_AGENT},
        )
        return self.parse_response(data)

    @staticmethod
    def parse_response(data):
        if not isinstance(data, dict) or data.get('code') not in (None, 'Ok'):
            code = data.get('code') if isinstance(data, dict) else None
            if code == 'NoRoute':
                raise NoRouteError()
            raise ProviderError(f'OSRM error: {code or "unexpected response"}')
        raw_routes = data.get('routes') or []
        if not raw_routes:
            raise NoRouteError()
        routes = []
        for index, raw in enumerate(raw_routes):
            geometry = geojson_to_latlon((raw.get('geometry') or {}).get('coordinates'))
            if len(geometry) < 2:
                continue
            routes.append(
                Route(
                    id=f'route-{index + 1}',
                    geometry=geometry,
                    distance_miles=meters_to_miles(float(raw.get('distance', 0))),
                    duration_seconds=float(raw.get('duration', 0)),
                    provider='osrm',
                    limitations=list(OSRM_LIMITATIONS),
                )
            )
        if not routes:
            raise NoRouteError()
        return dedupe_routes(routes)


class OpenRouteServiceProvider:
    name = 'openrouteservice'

    def __init__(self, api_key):
        self.api_key = api_key

    def get_routes(self, origin, destination, max_routes=3):
        url = f'{ORS_BASE_URL}/v2/directions/driving-hgv/geojson'
        payload = {
            'coordinates': [[origin[1], origin[0]], [destination[1], destination[0]]],
            'units': 'm',
        }
        # ORS only supports alternative routes under ~100 km of route
        # distance (HTTP 400 / error 2004 beyond that); long trips get
        # a single truck route and are supplemented by OSRM in
        # get_routes() below.
        straight_line_m = (
            haversine_miles(origin[0], origin[1], destination[0], destination[1])
            * METERS_PER_MILE
        )
        if max_routes > 1 and straight_line_m < ORS_ALTERNATIVES_MAX_STRAIGHT_LINE_M:
            payload['alternative_routes'] = {
                'target_count': max_routes,
                'share_factor': 0.6,
            }
        data = _post_json(
            url,
            payload,
            headers={'Authorization': self.api_key, 'User-Agent': USER_AGENT},
        )
        return self.parse_response(data)

    @staticmethod
    def parse_response(data):
        features = data.get('features') if isinstance(data, dict) else None
        if not features:
            raise NoRouteError()
        routes = []
        for index, feature in enumerate(features):
            summary = (feature.get('properties') or {}).get('summary') or {}
            geometry = geojson_to_latlon((feature.get('geometry') or {}).get('coordinates'))
            if len(geometry) < 2:
                continue
            routes.append(
                Route(
                    id=f'route-{index + 1}',
                    geometry=geometry,
                    distance_miles=meters_to_miles(float(summary.get('distance', 0))),
                    duration_seconds=float(summary.get('duration', 0)),
                    provider='openrouteservice',
                    limitations=list(ORS_LIMITATIONS),
                )
            )
        if not routes:
            raise NoRouteError()
        return dedupe_routes(routes)


def get_routes(origin, destination, max_routes=3):
    """Return (routes, warnings) using ORS when a key is configured,
    otherwise OSRM. ORS failures fall back to OSRM with a warning so
    the app keeps working; the fallback is always disclosed. When ORS
    returns fewer routes than requested (its alternatives are limited
    to routes under ~100 km), OSRM alternatives supplement the list,
    ORS routes first, deduped by signature and capped at max_routes;
    the mix is disclosed in a warning."""
    api_key = os.environ.get('ROUTING_API_KEY', '').strip()
    warnings = []
    if api_key:
        try:
            routes = OpenRouteServiceProvider(api_key).get_routes(
                origin, destination, max_routes
            )
        except NoRouteError:
            raise
        except ProviderError as exc:
            warnings.append(
                f'OpenRouteService failed ({exc}); fell back to OSRM demo (car profile).'
            )
        else:
            if len(routes) < max_routes:
                routes = _supplement_with_osrm(
                    routes, origin, destination, max_routes, warnings
                )
            if len(routes) < max_routes:
                warnings.append(
                    f'Routing provider returned {len(routes)} distinct route(s); '
                    f'{max_routes} requested. No routes were fabricated.'
                )
            return routes, warnings
    routes = OSRMProvider().get_routes(origin, destination, max_routes)
    if len(routes) < max_routes:
        warnings.append(
            f'Routing provider returned {len(routes)} distinct route(s); '
            f'{max_routes} requested. No routes were fabricated.'
        )
    return routes, warnings


def _supplement_with_osrm(routes, origin, destination, max_routes, warnings):
    """Top up an ORS result with OSRM alternatives (best-effort).

    ORS routes stay first; the merged list is deduped by the existing
    route signature and capped at max_routes, with ids renumbered so
    they stay unique across providers. OSRM failures keep the ORS
    routes and are disclosed, never raised.
    """
    try:
        extra = OSRMProvider().get_routes(origin, destination, max_routes)
    except ProviderError as exc:
        warnings.append(
            f'Could not fetch additional OSRM options ({exc}); '
            'showing OpenRouteService routes only.'
        )
        return routes
    merged = dedupe_routes(list(routes) + list(extra))[:max_routes]
    if len(merged) > len(routes):
        warnings.append(
            'OpenRouteService alternatives are limited to routes under '
            '100 km; additional options from OSRM demo (car profile).'
        )
    for index, route in enumerate(merged):
        route.id = f'route-{index + 1}'
    return merged
