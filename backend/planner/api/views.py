"""API views for the planner app.

Phase 3 scope: health check, geocoding candidates, and real route
generation (3 routes via OSRM/OpenRouteService). Weather sampling,
risk scoring, and recommendation land in Phases 4-6; until then those
fields are returned as null with an explicit warning — never faked.
"""

import uuid

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from planner.routing.geocoding import GeocodingError, geocode, resolve_place
from planner.routing.models import parse_departure, route_to_dict
from planner.routing.providers import NoRouteError, ProviderError, get_routes

ALLOWED_SAMPLING_INTERVALS = (10, 25, 50)


@api_view(['GET'])
def health(request):
    """GET /api/v1/health/ — liveness probe."""
    return Response({'status': 'ok'})


@api_view(['GET'])
def geocode_view(request):
    """GET /api/v1/geocode/?q=Dallas — candidate places for a query."""
    query = request.query_params.get('q', '')
    if not query.strip():
        return Response(
            {'error': {'code': 'validation_error', 'fields': {'q': 'This field is required.'}}},
            status=status.HTTP_400_BAD_REQUEST,
        )
    try:
        candidates = geocode(query)
    except GeocodingError as exc:
        return Response(
            {'error': {'code': exc.code, 'message': str(exc)}},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    return Response({'query': query, 'candidates': candidates})


def _validate_place(value):
    """A place is a non-empty string or a {lat, lon} object in range."""
    if isinstance(value, str):
        return None if value.strip() else 'This field is required.'
    if isinstance(value, dict):
        lat, lon = value.get('lat'), value.get('lon')
        if not isinstance(lat, (int, float)) or isinstance(lat, bool):
            return 'lat must be a number between -90 and 90.'
        if not isinstance(lon, (int, float)) or isinstance(lon, bool):
            return 'lon must be a number between -180 and 180.'
        if not -90 <= lat <= 90:
            return 'lat must be between -90 and 90.'
        if not -180 <= lon <= 180:
            return 'lon must be between -180 and 180.'
        return None
    return 'Must be a place name or an object with lat/lon.'


def _validate_plan_payload(data):
    """Return a dict of field -> error message (empty when valid)."""
    errors = {}
    if not isinstance(data, dict):
        return {'body': 'JSON object expected.'}

    for field in ('origin', 'destination'):
        value = data.get(field)
        if value is None:
            errors[field] = 'This field is required.'
        else:
            problem = _validate_place(value)
            if problem:
                errors[field] = problem

    departure = data.get('departure_at')
    if departure is None or (isinstance(departure, str) and not departure.strip()):
        errors['departure_at'] = 'This field is required.'
    else:
        try:
            parse_departure(departure)
        except (TypeError, ValueError):
            errors['departure_at'] = 'Must be an ISO 8601 date/time.'

    load_lb = data.get('load_lb')
    if load_lb is None:
        errors['load_lb'] = 'This field is required.'
    elif not isinstance(load_lb, (int, float)) or isinstance(load_lb, bool):
        errors['load_lb'] = 'Must be a number (pounds).'
    elif load_lb <= 0:
        errors['load_lb'] = 'Must be greater than 0.'

    interval = data.get('sampling_interval_miles', 25)
    if interval not in ALLOWED_SAMPLING_INTERVALS:
        errors['sampling_interval_miles'] = 'Must be one of 10, 25, 50.'

    return errors


@api_view(['POST'])
def plan(request):
    """POST /api/v1/plan/ — geocode, fetch real routes, return them.

    Weather/risk/recommendation are Phase 4-6 and returned as null
    with a warning until implemented.
    """
    errors = _validate_plan_payload(request.data)
    if errors:
        return Response(
            {'error': {'code': 'validation_error', 'fields': errors}},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = request.data
    departure_at = parse_departure(data['departure_at'])
    interval = data.get('sampling_interval_miles', 25)

    try:
        origin, origin_warnings = resolve_place(data['origin'], 'origin')
        destination, dest_warnings = resolve_place(data['destination'], 'destination')
    except GeocodingError as exc:
        http_status = (
            status.HTTP_404_NOT_FOUND
            if exc.code == 'place_not_found'
            else status.HTTP_502_BAD_GATEWAY
        )
        return Response(
            {'error': {'code': exc.code, 'message': str(exc)}}, status=http_status
        )

    try:
        routes, route_warnings = get_routes(
            (origin['lat'], origin['lon']),
            (destination['lat'], destination['lon']),
            max_routes=3,
        )
    except NoRouteError as exc:
        return Response(
            {'error': {'code': exc.code, 'message': str(exc)}},
            status=status.HTTP_404_NOT_FOUND,
        )
    except ProviderError as exc:
        return Response(
            {'error': {'code': exc.code, 'message': str(exc)}},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    warnings = origin_warnings + dest_warnings + route_warnings
    warnings.append(
        'Weather sampling, risk scoring, and recommendation are not '
        'implemented yet (Phases 4-6); risk fields are null.'
    )
    if any(route.timing_is_estimate for route in routes):
        warnings.append(
            'Per-point ETAs are estimated proportionally to distance; '
            'the routing provider did not supply per-point travel times.'
        )

    return Response(
        {
            'request_id': uuid.uuid4().hex,
            'origin': origin,
            'destination': destination,
            'departure_at': departure_at.isoformat(),
            'load_lb': data['load_lb'],
            'sampling_interval_miles': interval,
            'routes': [route_to_dict(route, departure_at) for route in routes],
            'recommended_route_id': None,
            'recommendation_reason': (
                'Recommendation pending weather/risk analysis (Phases 4-6).'
            ),
            'forecast_reference_time': None,
            'forecast_frames': [],
            'warnings': warnings,
            'data_sources': {
                'routing': routes[0].provider if routes else None,
                'geocoding': 'nominatim',
                'weather': None,
            },
        }
    )
