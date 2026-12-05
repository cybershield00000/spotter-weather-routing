"""API views for the planner app.

Phase 4 scope: health check, geocoding candidates, real route
generation (OSRM/OpenRouteService), checkpoint sampling every
10/25/50 miles with ETAs, and ETA-matched Open-Meteo weather per
checkpoint plus 0-48 h forecast frames. Risk scoring and
recommendation land in Phases 5-6; until then those fields are
returned as null with an explicit warning — never faked.
"""

import uuid

from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from planner.routing.geocoding import GeocodingError, geocode, resolve_place
from planner.routing.models import parse_departure, route_to_dict
from planner.routing.providers import NoRouteError, ProviderError, get_routes
from planner.weather.checkpoints import sample_checkpoints
from planner.weather.service import attach_weather, checkpoint_to_dict
from planner.weather.times import (
    TimezoneError,
    format_in_timezone,
    parse_departure_with_timezone,
    resolve_timezone,
)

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

    tz_name = data.get('departure_timezone')
    if tz_name is not None:
        if not isinstance(tz_name, str) or not tz_name.strip():
            errors['departure_timezone'] = 'Must be an IANA timezone name.'
        else:
            try:
                resolve_timezone(tz_name)
            except TimezoneError:
                errors['departure_timezone'] = 'Must be an IANA timezone name.'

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
    """POST /api/v1/plan/ — routes + checkpoints + ETA-matched weather.

    Risk/recommendation are Phase 5-6 and returned as null with a
    warning until implemented. Departures are computed in UTC; the
    optional ``departure_timezone`` (IANA name) interprets a naive
    ``departure_at`` and drives the ``*_local`` display fields.
    """
    errors = _validate_plan_payload(request.data)
    if errors:
        return Response(
            {'error': {'code': 'validation_error', 'fields': errors}},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = request.data
    departure_at, display_tz, tz_name = parse_departure_with_timezone(
        data['departure_at'], data.get('departure_timezone')
    )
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

    routes_checkpoints = [
        (route, sample_checkpoints(route, interval, departure_at)) for route in routes
    ]
    forecast_frames, forecast_reference_time, coverage, weather_warnings = (
        attach_weather(routes_checkpoints, departure_at, display_tz)
    )

    route_dicts = []
    for route, checkpoints in routes_checkpoints:
        route_dict = route_to_dict(
            route,
            departure_at,
            checkpoints=[checkpoint_to_dict(cp, display_tz) for cp in checkpoints],
            display_tz=display_tz,
        )
        known = sum(1 for cp in checkpoints if cp.weather is not None)
        route_dict['weather_coverage'] = {
            'known': known,
            'total': len(checkpoints),
            'ratio': round(known / len(checkpoints), 4) if checkpoints else None,
        }
        route_dicts.append(route_dict)

    warnings = origin_warnings + dest_warnings + route_warnings + weather_warnings
    warnings.append(
        'Risk scoring and recommendation are not implemented yet '
        '(Phases 5-6); risk fields are null.'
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
            'departure_at_local': format_in_timezone(departure_at, display_tz),
            'departure_timezone': tz_name,
            'load_lb': data['load_lb'],
            'sampling_interval_miles': interval,
            'routes': route_dicts,
            'recommended_route_id': None,
            'recommendation_reason': (
                'Recommendation pending risk analysis (Phases 5-6).'
            ),
            'forecast_reference_time': forecast_reference_time,
            'forecast_frames': forecast_frames,
            'weather_coverage': coverage,
            'warnings': warnings,
            'data_sources': {
                'routing': routes[0].provider if routes else None,
                'geocoding': 'nominatim',
                'weather': 'open-meteo',
            },
        }
    )
