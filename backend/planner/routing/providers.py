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

F04: every route carries its ``vehicle_profile`` ('truck
(driving-hgv)' vs 'car') so mixed-provider comparisons are labeled
per route and never imply verified truck suitability for car routes.

F05: ORS structured error codes are preserved (``provider_code``).
Only the specific alternatives-distance rejection (ORS error 2004)
triggers a retry as a single HGV route without
``alternative_routes``; other HTTP 400s are not blind-retried.

F08: an optional ``Deadline`` bounds every attempt and fallback.
"""

import os

import requests

from planner.http_utils import (
    MAX_RETRIES,
    Deadline,
    DeadlineExceededError,
    request_with_retries,
)
from planner.routing.candidates import (
    acceptable_candidate,
    corridor_waypoints,
    repeats_existing_corridor,
)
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

OSRM_VEHICLE_PROFILE = 'car'
ORS_VEHICLE_PROFILE = 'truck (driving-hgv)'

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
ORS_ERROR_ALTERNATIVES_TOO_LONG = 2004
ORS_ERROR_ROUTE_NOT_FOUND = 2009
ORS_ERROR_POINT_NOT_FOUND = 2010

NO_ROUTE_MESSAGE = (
    'The routing provider could not find a road route between the selected locations. '
    'Check the places you selected and try points on connected roads.'
)
POINT_NOT_ROUTABLE_MESSAGE = (
    'The routing provider could not match one or more selected locations to a drivable road. '
    'Move the point closer to a road or choose a nearby address.'
)

# Optional route exploration must leave time to fetch checkpoint weather.
VIA_SEARCH_SECONDS = 12.0
VIA_ATTEMPT_SECONDS = 4.0
NATIVE_SUPPLEMENT_SECONDS = 8.0
WEATHER_RESERVE_SECONDS = 12.0
MAX_VIA_ATTEMPTS = 4
ORS_VIA_SNAP_METERS = 350
OSRM_VIA_SNAP_METERS = 5000
VIA_LIMITATION = (
    'Via-route option through two intermediate road locations; '
    'the provider calculated the road geometry and travel time, with no stop time included.'
)


class ProviderError(Exception):
    """Routing provider failure (network, auth, or bad response).

    ``provider_code`` preserves the provider's structured error code
    (e.g. ORS 2004) when the provider sent one (F05);
    ``retry_after_seconds`` carries honest retry timing when a
    provider's Retry-After exceeded the request budget (F08).
    """

    def __init__(
        self, message, code='provider_error', provider_code=None,
        status_code=None, retry_after_seconds=None,
    ):
        super().__init__(message)
        self.code = code
        self.provider_code = provider_code
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class NoRouteError(ProviderError):
    def __init__(
        self, message=NO_ROUTE_MESSAGE, *, code='no_route_found',
        provider_code=None, status_code=None,
    ):
        super().__init__(
            message, code=code, provider_code=provider_code, status_code=status_code,
        )


def _deadline_error(exc):
    code = 'rate_limited' if exc.retry_after_seconds is not None else 'provider_timeout'
    return ProviderError(str(exc), code=code, retry_after_seconds=exc.retry_after_seconds)


def _ors_error_details(response):
    """(provider_code, message) from an ORS error body, or (None, None)."""
    try:
        body = response.json()
    except (ValueError, TypeError):
        return None, None
    if not isinstance(body, dict):
        return None, None
    error = body.get('error')
    if not isinstance(error, dict):
        return None, None
    code = error.get('code')
    if not isinstance(code, int) or isinstance(code, bool):
        code = None
    message = error.get('message')
    return code, message if isinstance(message, str) and message else None


def _raise_osrm_route_error(data, status_code=None):
    """Recognize documented routing failures, including HTTP 400 bodies.

    Unknown codes stay provider errors: a malformed request or server failure
    is not evidence that the selected places lack a connecting road.
    """
    provider_code = data.get('code') if isinstance(data, dict) else None
    if provider_code == 'NoRoute':
        raise NoRouteError(provider_code=provider_code, status_code=status_code)
    if provider_code == 'NoSegment':
        raise NoRouteError(
            POINT_NOT_ROUTABLE_MESSAGE, code='point_not_routable',
            provider_code=provider_code, status_code=status_code,
        )
    return provider_code if isinstance(provider_code, str) else None


def _get_json(url, params=None, headers=None, deadline=None, *, max_retries=MAX_RETRIES):
    try:
        response = request_with_retries(
            'GET', url, params=params, headers=headers or {},
            timeout=REQUEST_TIMEOUT, deadline=deadline, max_retries=max_retries,
        )
    except DeadlineExceededError as exc:
        raise _deadline_error(exc) from exc
    except requests.Timeout as exc:
        raise ProviderError(
            'Routing provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise ProviderError(f'Routing provider unreachable: {exc}') from exc
    if response.status_code == 429:
        raise ProviderError(
            'Routing provider rate limit reached.', code='rate_limited',
            status_code=429,
        )
    if response.status_code in (401, 403):
        raise ProviderError(
            'Routing provider access was denied.', code='auth_failed',
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        provider_code = None
        if response.status_code < 500:
            try:
                data = response.json()
            except (ValueError, TypeError):
                data = None
            provider_code = _raise_osrm_route_error(data, response.status_code)
        raise ProviderError(
            f'Routing provider returned HTTP {response.status_code}.',
            provider_code=provider_code, status_code=response.status_code,
        )
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError('Routing provider returned invalid JSON.') from exc


def _post_json(url, payload, headers=None, deadline=None, *, max_retries=MAX_RETRIES):
    try:
        response = request_with_retries(
            'POST', url, json=payload, headers=headers or {},
            timeout=REQUEST_TIMEOUT, deadline=deadline, max_retries=max_retries,
        )
    except DeadlineExceededError as exc:
        raise _deadline_error(exc) from exc
    except requests.Timeout as exc:
        raise ProviderError(
            'Routing provider timed out.', code='provider_timeout'
        ) from exc
    except requests.RequestException as exc:
        raise ProviderError(f'Routing provider unreachable: {exc}') from exc
    if response.status_code == 429:
        raise ProviderError(
            'Routing provider rate limit reached.', code='rate_limited',
            status_code=429,
        )
    if response.status_code in (401, 403):
        raise ProviderError(
            'Routing provider rejected the API key.', code='auth_failed',
            status_code=response.status_code,
        )
    if response.status_code >= 400:
        provider_code, provider_message = _ors_error_details(response)
        if response.status_code < 500 and provider_code in (
            ORS_ERROR_ROUTE_NOT_FOUND, ORS_ERROR_POINT_NOT_FOUND,
        ):
            point_not_found = provider_code == ORS_ERROR_POINT_NOT_FOUND
            # Keep HTTP failures eligible for the existing ORS -> OSRM
            # fallback: another provider/profile may be able to route here.
            raise ProviderError(
                POINT_NOT_ROUTABLE_MESSAGE if point_not_found else NO_ROUTE_MESSAGE,
                code='point_not_routable' if point_not_found else 'no_route_found',
                provider_code=provider_code, status_code=response.status_code,
            )
        if provider_code == ORS_ERROR_ALTERNATIVES_TOO_LONG:
            raise ProviderError(
                provider_message
                or 'OpenRouteService rejected alternative routes for this distance.',
                code='ors_alternatives_rejected',
                provider_code=provider_code,
                status_code=response.status_code,
            )
        raise ProviderError(
            provider_message
            or f'Routing provider returned HTTP {response.status_code}.',
            provider_code=provider_code,
            status_code=response.status_code,
        )
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderError('Routing provider returned invalid JSON.') from exc


class OSRMProvider:
    name = 'osrm'

    def get_routes(self, origin, destination, max_routes=3, deadline=None):
        """origin/destination: (lat, lon). Returns list[Route]."""
        coords = f'{origin[1]},{origin[0]};{destination[1]},{destination[0]}'
        url = f'{OSRM_BASE_URL}/route/v1/driving/{coords}'
        data = _get_json(
            url,
            params={
                # One buffer candidate beyond max_routes (the demo
                # rejects alternatives > 3 with HTTP 400): if dedupe
                # merges a near-duplicate, a genuine extra can still
                # fill the requested count. Capped after dedupe.
                'alternatives': min(3, max(0, max_routes)),
                'geometries': 'geojson',
                'overview': 'full',
                'steps': 'false',
            },
            headers={'User-Agent': USER_AGENT},
            deadline=deadline,
        )
        return self.parse_response(data)[:max_routes]

    def get_via_routes(self, origin, destination, via_points, deadline=None):
        points = [origin, *via_points, destination]
        coords = ';'.join(f'{lon},{lat}' for lat, lon in points)
        data = _get_json(
            f'{OSRM_BASE_URL}/route/v1/driving/{coords}',
            params={
                'alternatives': 'false',
                'geometries': 'geojson',
                'overview': 'full',
                'steps': 'false',
                'continue_straight': 'true',
                'radiuses': ';'.join(str(OSRM_VIA_SNAP_METERS) for _ in points),
            },
            headers={'User-Agent': USER_AGENT}, deadline=deadline, max_retries=0,
        )
        return self.parse_response(data)[:1]

    @staticmethod
    def parse_response(data):
        if not isinstance(data, dict) or data.get('code') not in (None, 'Ok'):
            code = _raise_osrm_route_error(data)
            raise ProviderError(
                f'OSRM error: {code or "unexpected response"}', provider_code=code,
            )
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
                    vehicle_profile=OSRM_VEHICLE_PROFILE,
                )
            )
        if not routes:
            raise NoRouteError()
        return dedupe_routes(routes)


class OpenRouteServiceProvider:
    name = 'openrouteservice'

    def __init__(self, api_key):
        self.api_key = api_key

    def get_routes(self, origin, destination, max_routes=3, deadline=None):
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
        headers = {'Authorization': self.api_key, 'User-Agent': USER_AGENT}
        try:
            data = _post_json(url, payload, headers=headers, deadline=deadline)
        except ProviderError as exc:
            # F05: only the specific alternatives-distance rejection
            # (ORS error 2004) is retried, once, as a single HGV
            # route without alternative_routes — and only while the
            # request deadline still has usable budget. Every other
            # HTTP 400 propagates unchanged (no blind retries).
            alternatives_rejected = (
                exc.provider_code == ORS_ERROR_ALTERNATIVES_TOO_LONG
                or exc.code == 'ors_alternatives_rejected'
            )
            if not (alternatives_rejected and 'alternative_routes' in payload):
                raise
            if deadline is not None and deadline.usable() <= 0:
                raise
            single_payload = {
                key: value for key, value in payload.items() if key != 'alternative_routes'
            }
            data = _post_json(url, single_payload, headers=headers, deadline=deadline)
        return self.parse_response(data)

    def get_via_routes(self, origin, destination, via_points, deadline=None):
        points = [origin, *via_points, destination]
        data = _post_json(
            f'{ORS_BASE_URL}/v2/directions/driving-hgv/geojson',
            {
                'coordinates': [[lon, lat] for lat, lon in points],
                'units': 'm',
                'radiuses': [ORS_VIA_SNAP_METERS] * len(points),
                # Driving profiles need flexible routing for continue_straight.
                'continue_straight': True,
                'optimized': False,
            },
            headers={'Authorization': self.api_key, 'User-Agent': USER_AGENT},
            deadline=deadline, max_retries=0,
        )
        return self.parse_response(data)[:1]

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
                    vehicle_profile=ORS_VEHICLE_PROFILE,
                )
            )
        if not routes:
            raise NoRouteError()
        return dedupe_routes(routes)


def get_routes(origin, destination, max_routes=3, deadline=None):
    """Return (routes, warnings) using ORS when a key is configured,
    otherwise OSRM. ORS failures fall back to OSRM with a warning so
    the app keeps working; the fallback is always disclosed. When ORS
    returns fewer routes than requested (its alternatives are limited
    to routes under ~100 km), OSRM alternatives supplement the list,
    ORS routes first, deduped by geometry (F06) and capped at
    max_routes; the mix is disclosed in a warning and labeled per
    route via ``vehicle_profile`` (F04). Fallbacks only run while
    the request deadline has usable budget (F08)."""
    api_key = os.environ.get('ROUTING_API_KEY', '').strip()
    warnings = []
    if api_key:
        try:
            routes = OpenRouteServiceProvider(api_key).get_routes(
                origin, destination, max_routes, deadline=deadline
            )
        except NoRouteError:
            raise
        except ProviderError as exc:
            if deadline is not None and deadline.usable() <= 0:
                raise
            warnings.append(
                f'OpenRouteService failed ({exc}); fell back to OSRM demo (car profile).'
            )
        else:
            if len(routes) < max_routes:
                routes = _supplement_with_osrm(
                    routes, origin, destination, max_routes, warnings, deadline=deadline
                )
            if len(routes) < max_routes:
                routes = _supplement_with_via_routes(
                    routes, origin, destination, max_routes, warnings,
                    api_key=api_key, deadline=deadline,
                )
            if len(routes) < max_routes:
                warnings.append(
                    f'Routing provider returned {len(routes)} distinct route(s); '
                    f'{max_routes} requested. No routes were fabricated.'
                )
            return routes, warnings
    routes = OSRMProvider().get_routes(origin, destination, max_routes, deadline=deadline)
    if len(routes) < max_routes:
        routes = _supplement_with_via_routes(
            routes, origin, destination, max_routes, warnings, deadline=deadline,
        )
    if len(routes) < max_routes:
        warnings.append(
            f'Routing provider returned {len(routes)} distinct route(s); '
            f'{max_routes} requested. No routes were fabricated.'
        )
    return routes, warnings


def _supplement_with_via_routes(
    routes, origin, destination, max_routes, warnings, *, api_key='', deadline=None,
):
    """Try two nearby corridors through real routing APIs; preserve good results.

    Each candidate has two intermediate points and must pass detour/endpoint
    checks, the retraced-corridor filter, and the existing geometry deduper.
    ORS is preferred when the primary
    ORS request succeeded; OSRM car routes can fill an unroutable corridor.
    Optional work has a separate 12-second phase budget, at most four HTTP
    attempts with no internal retries, and leaves 12 seconds of parent usable
    time for weather. No caller deadline means the phase still has its own cap.
    """
    if not routes or len(routes) >= max_routes:
        return routes
    reference = routes[0]
    candidates = corridor_waypoints(reference)
    if not candidates:
        return routes
    available = VIA_SEARCH_SECONDS
    if deadline is not None:
        available = min(available, deadline.usable() - WEATHER_RESERVE_SECONDS)
    if available <= 0:
        warnings.append('Additional route search skipped to leave time for weather.')
        return routes
    clock = deadline.now if deadline is not None else None
    search_deadline = Deadline(available, clock=clock)
    providers = ([OpenRouteServiceProvider(api_key)] if api_key else []) + [OSRMProvider()]
    blocked_providers = set()
    attempts = 0
    accepted = 0
    failures = False
    merged = list(routes)
    for via_points in candidates:
        for provider in providers:
            if provider.name in blocked_providers:
                continue
            if attempts >= MAX_VIA_ATTEMPTS or search_deadline.usable() <= 0:
                break
            attempt_deadline = Deadline(
                min(VIA_ATTEMPT_SECONDS, search_deadline.usable()), clock=search_deadline.now,
            )
            attempts += 1
            try:
                extra = provider.get_via_routes(
                    origin, destination, via_points, deadline=attempt_deadline,
                )
            except ProviderError as exc:
                failures = True
                if exc.code in ('auth_failed', 'rate_limited') or (
                    exc.status_code is not None and exc.status_code >= 500
                ):
                    blocked_providers.add(provider.name)
                continue
            except (AttributeError, KeyError, TypeError, ValueError):
                # A malformed optional response must not discard the primary
                # route that already parsed successfully.
                failures = True
                continue
            # A response after the optional phase budget cannot extend the
            # whole request. The transport normally cancels it before here.
            if search_deadline.usable() <= 0:
                break
            added_for_corridor = False
            for candidate in extra:
                if not acceptable_candidate(candidate, reference):
                    continue
                if repeats_existing_corridor(candidate, merged):
                    continue
                combined = dedupe_routes([*merged, candidate])
                if len(combined) == len(merged):
                    continue
                candidate.limitations.append(VIA_LIMITATION)
                merged = combined[:max_routes]
                accepted += 1
                added_for_corridor = True
                if len(merged) >= max_routes:
                    break
            if added_for_corridor or len(merged) >= max_routes:
                break
        if len(merged) >= max_routes:
            break
    for index, route in enumerate(merged):
        route.id = f'route-{index + 1}'
    if accepted:
        warnings.append(
            f'Added {accepted} provider-calculated via-route option(s) after native '
            'alternatives were insufficient; each is identified on its route card.'
        )
    if failures and len(merged) < max_routes:
        warnings.append(
            'Some additional route searches were unavailable; existing routes were kept.'
        )
    if len(merged) < max_routes and search_deadline.usable() <= 0:
        warnings.append(
            'Additional route search reached its time budget; existing routes were kept.'
        )
    return merged


def _supplement_with_osrm(routes, origin, destination, max_routes, warnings, deadline=None):
    """Top up an ORS result with OSRM alternatives (best-effort).

    ORS routes stay first; the merged list is deduped by geometry
    (F06) and capped at max_routes, with ids renumbered so they stay
    unique across providers. OSRM failures keep the ORS routes and
    are disclosed, never raised.
    """
    available = NATIVE_SUPPLEMENT_SECONDS
    if deadline is not None:
        available = min(available, deadline.usable() - WEATHER_RESERVE_SECONDS)
    if available <= 0:
        warnings.append(
            'Additional OSRM search skipped to leave time for weather; '
            'showing OpenRouteService routes only.'
        )
        return routes
    optional_deadline = Deadline(available, clock=deadline.now if deadline is not None else None)
    try:
        extra = OSRMProvider().get_routes(
            origin, destination, max_routes, deadline=optional_deadline,
        )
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
