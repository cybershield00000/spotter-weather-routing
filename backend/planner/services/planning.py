"""Planning orchestrator (Phase 6, task 056).

One service runs the full pipeline with separated concerns:

    Validate -> Geocode -> Routes -> Sample -> ETAs -> Weather
    -> Risk -> Rank -> Response

The API view stays a thin HTTP layer: it parses the request, calls
``plan_trip``, and maps ``PlanError`` to a structured JSON error
(task 058). No stack traces ever reach the response.

Performance guardrails (task 059): provider calls already carry
timeouts/retries/cache (planner/http_utils.py, weather client); this
service additionally caps checkpoints per route and fails loudly
instead of silently reducing the checkpoint count.
"""

import json
import math
import os
import uuid

from planner.http_utils import Deadline, DeadlineExceededError
from planner.risk.engine import evaluate_checkpoint
from planner.risk.recommendation import (
    build_recommendation_summary,
    recommend,
    summarize_route,
)
from planner.routing.geocoding import GeocodingError, geocoding_source, resolve_place
from planner.routing.models import parse_departure, route_to_dict
from planner.routing.providers import NoRouteError, ProviderError, get_routes
from planner.weather.checkpoints import checkpoint_distances, sample_checkpoints
from planner.weather.service import (
    FORECAST_VALUE_FIELDS,
    attach_weather,
    checkpoint_to_dict,
    forecast_locations,
)
from planner.weather.times import (
    TimezoneError,
    format_in_timezone,
    parse_departure_with_timezone,
    resolve_timezone,
)

ALLOWED_SAMPLING_INTERVALS = (10, 25, 50)
# Abuse bounds (task 081): place names are forwarded to the geocoder,
# so cap their length; the checkpoint cap below bounds total work.
MAX_PLACE_NAME_LENGTH = 200
# Hard cap per route (task 059). At the finest 10-mile interval this
# still covers a 5,000-mile route; exceeding it is an explicit error,
# never a silent reduction of the checkpoint count.
MAX_CHECKPOINTS_PER_ROUTE = int(os.environ.get('MAX_CHECKPOINTS_PER_ROUTE', '500'))
# F08: overall monotonic budget for one plan request, safely under
# this project's maxDuration: 60 Vercel configuration (a project
# setting, not a universal Hobby maximum). The last RESERVE
# seconds are kept for serialization / error responses.
PLAN_BUDGET_SECONDS = float(os.environ.get('PLAN_DEADLINE_SECONDS', '50'))
PLAN_RESERVE_SECONDS = float(os.environ.get('PLAN_DEADLINE_RESERVE_SECONDS', '2'))
# F09: documented response byte budget, safely under Vercel's
# 4.5 MB non-streaming response limit. Enforced on the compact
# JSON serialization; exceeding it is an explicit validation
# error — risk checkpoints are never silently dropped to fit.
MAX_RESPONSE_BYTES = int(os.environ.get('PLAN_MAX_RESPONSE_BYTES', '4000000'))


class PlanError(Exception):
    """Structured planning failure (task 058): code + message + status.

    ``retry_after_seconds`` (F08) is included when a provider's
    Retry-After exceeded the request budget, so clients know when a
    retry is worthwhile instead of retrying early.
    """

    def __init__(self, code, message, http_status=502, fields=None, retry_after_seconds=None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.fields = fields
        self.retry_after_seconds = retry_after_seconds

    def to_dict(self):
        error = {'code': self.code, 'message': str(self)}
        if self.fields:
            error['fields'] = self.fields
            error.pop('message')
        if self.retry_after_seconds is not None:
            error['retry_after_seconds'] = self.retry_after_seconds
        return {'error': error}


def _validate_place(value):
    """A place is a non-empty string or a {lat, lon} object in range."""
    if isinstance(value, str):
        if not value.strip():
            return 'This field is required.'
        if len(value) > MAX_PLACE_NAME_LENGTH:
            return f'Must be at most {MAX_PLACE_NAME_LENGTH} characters.'
        return None
    if isinstance(value, dict):
        if 'name' in value and (
            not isinstance(value['name'], str)
            or len(value['name']) > MAX_PLACE_NAME_LENGTH
        ):
            return f'name must be a string of at most {MAX_PLACE_NAME_LENGTH} characters.'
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


def validate_plan_payload(data):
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
    elif not math.isfinite(load_lb):
        # JSON parsers accept NaN/Infinity literals; a non-finite load
        # would slip past the <= 0 check and silently disable load rules.
        errors['load_lb'] = 'Must be a finite number (pounds).'
    elif load_lb <= 0:
        errors['load_lb'] = 'Must be greater than 0.'

    interval = data.get('sampling_interval_miles', 25)
    if interval not in ALLOWED_SAMPLING_INTERVALS:
        errors['sampling_interval_miles'] = 'Must be one of 10, 25, 50.'

    return errors


def _enrich_frames_with_risk(forecast_frames, load_lb):
    """Append the frame risk score to each compact frame value (F09).

    Frame values arrive as [wind, gusts, rain, snow, code] at full
    precision; the score is computed from those full-precision
    values (F02) and appended as the 6th element, after which the
    weather numbers are rounded for compact serialization. Frame
    risk is display data for the Phase 7 slider; the route
    recommendation always uses ETA-matched checkpoint risk, never
    slider-hour risk (docs/API.md). Reason strings are not repeated
    per frame — they live on the ETA checkpoints.
    """
    for frame in forecast_frames:
        enriched = []
        for value in frame['values']:
            if value is None:
                enriched.append(None)
                continue
            wind, gusts, rain, snow, code = value
            weather = {
                'wind_mph': wind,
                'wind_gusts_mph': gusts,
                'rain_in_hr': rain,
                'snow_in_hr': snow,
                'weather_code': code,
            }
            score = evaluate_checkpoint(weather, load_lb).score
            enriched.append(
                [
                    round(float(wind), 2),
                    round(float(gusts), 2) if gusts is not None else None,
                    round(float(rain), 4),
                    round(float(snow), 4),
                    code,
                    score,
                ]
            )
        frame['values'] = enriched
    return forecast_frames


def _check_deadline(deadline):
    """Fail with a structured error when the budget is exhausted (R2).

    Provider calls are individually bounded, but local work between
    them (sampling, risk, ranking, serialization) must not silently
    run past the end-to-end budget either — the hosting function
    would be killed mid-response with no structured error at all.
    """
    try:
        deadline.check()
    except DeadlineExceededError as exc:
        raise PlanError(
            'deadline_exceeded',
            'The plan request exceeded its time budget before '
            'completing; please retry.',
            http_status=504,
            retry_after_seconds=exc.retry_after_seconds,
        ) from exc


def plan_trip(data):
    """Run the full planning pipeline for a validated payload dict.

    Returns the response dict (task 057). Raises PlanError with a
    structured code for every expected failure (task 058).
    """
    errors = validate_plan_payload(data)
    if errors:
        raise PlanError(
            'validation_error', 'Invalid trip input.', http_status=400, fields=errors
        )

    departure_at, display_tz, tz_name = parse_departure_with_timezone(
        data['departure_at'], data.get('departure_timezone')
    )
    interval = data.get('sampling_interval_miles', 25)
    load_lb = data['load_lb']

    # F08: one monotonic deadline for the whole request, propagated
    # through geocoding, routing/fallback and weather.
    deadline = Deadline(PLAN_BUDGET_SECONDS, reserve_seconds=PLAN_RESERVE_SECONDS)

    # Geocode
    try:
        origin, origin_warnings = resolve_place(data['origin'], 'origin', deadline=deadline)
        destination, dest_warnings = resolve_place(
            data['destination'], 'destination', deadline=deadline
        )
    except GeocodingError as exc:
        http_status = 404 if exc.code == 'place_not_found' else 502
        raise PlanError(
            exc.code, str(exc), http_status=http_status,
            retry_after_seconds=exc.retry_after_seconds,
        ) from exc
    _check_deadline(deadline)

    # Routes
    try:
        routes, route_warnings = get_routes(
            (origin['lat'], origin['lon']),
            (destination['lat'], destination['lon']),
            max_routes=3,
            deadline=deadline,
        )
    except NoRouteError as exc:
        raise PlanError(exc.code, str(exc), http_status=404) from exc
    except ProviderError as exc:
        http_status = 404 if exc.code in ('no_route_found', 'point_not_routable') else 502
        raise PlanError(
            exc.code, str(exc), http_status=http_status,
            retry_after_seconds=exc.retry_after_seconds,
        ) from exc
    _check_deadline(deadline)

    # Sample + ETAs (checkpoint cap enforced loudly, task 059)
    routes_checkpoints = []
    for route in routes:
        count = len(checkpoint_distances(route.distance_miles, interval))
        if count > MAX_CHECKPOINTS_PER_ROUTE:
            raise PlanError(
                'too_many_checkpoints',
                f'Route {route.id} would need {count} checkpoints at a '
                f'{interval}-mile interval (limit {MAX_CHECKPOINTS_PER_ROUTE}). '
                'Choose a larger sampling interval; checkpoints are never '
                'silently reduced.',
                http_status=400,
                fields={
                    'sampling_interval_miles': (
                        f'{count} checkpoints exceed the limit of '
                        f'{MAX_CHECKPOINTS_PER_ROUTE}; use a larger interval.'
                    )
                },
            )
        routes_checkpoints.append(
            (route, sample_checkpoints(route, interval, departure_at))
        )

    # Weather (ETA-matched; failures degrade to Unknown + warnings, D4)
    forecast_frames, forecast_reference_time, coverage, weather_warnings = (
        attach_weather(routes_checkpoints, departure_at, display_tz, deadline=deadline)
    )
    _check_deadline(deadline)
    forecast_frames = _enrich_frames_with_risk(forecast_frames, load_lb)

    # Risk + summaries + ranking
    summaries = []
    route_dicts = []
    for route, checkpoints in routes_checkpoints:
        for cp in checkpoints:
            cp.risk = evaluate_checkpoint(cp.weather, load_lb)
        summary = summarize_route(
            route.id,
            route.distance_miles,
            route.duration_seconds,
            [(cp.distance_miles, cp.risk) for cp in checkpoints],
        )
        summaries.append(summary)
        route_dict = route_to_dict(
            route,
            departure_at,
            checkpoints=[checkpoint_to_dict(cp, display_tz) for cp in checkpoints],
            display_tz=display_tz,
            summary=summary,
        )
        known = sum(1 for cp in checkpoints if cp.weather is not None)
        route_dict['weather_coverage'] = {
            'known': known,
            'total': len(checkpoints),
            'ratio': round(known / len(checkpoints), 4) if checkpoints else None,
        }
        route_dicts.append(route_dict)

    recommended_route_id, recommendation_reason = recommend(summaries)

    # F04: honest recommendation wording. When any compared route is
    # a car-profile route, the recommendation is only a weather-based
    # preference; it must not imply verified truck suitability.
    has_car_profile_route = any(route.vehicle_profile == 'car' for route in routes)
    if has_car_profile_route:
        recommendation_reason = (
            f'{recommendation_reason} Note: this recommendation is a '
            'weather-based preference only; truck restrictions were not '
            'verified for car-profile routes, so physical/legal truck '
            'suitability is not guaranteed for those routes.'
        )

    warnings = origin_warnings + dest_warnings + route_warnings + weather_warnings
    if has_car_profile_route:
        warnings.append(
            'Some routes use a car profile (OSRM demo); truck restrictions '
            'were not verified for those routes. See each route card for '
            'its provider and vehicle profile.'
        )
    if any(route.timing_is_estimate for route in routes):
        warnings.append(
            'Per-point ETAs are estimated proportionally to distance; '
            'the routing provider did not supply per-point travel times.'
        )
    if routes and recommended_route_id is None:
        warnings.append(
            'No route is eligible for a safe recommendation '
            '(No Travel checkpoint and/or incomplete weather coverage).'
        )

    locations = forecast_locations(routes_checkpoints)
    # F09 alignment guard: every frame's values must line up with
    # the once-sent locations, or the heatmap would misplace data.
    for frame in forecast_frames:
        if len(frame['values']) != len(locations):
            raise PlanError(
                'internal_error',
                'Forecast frame does not align with checkpoint locations.',
                http_status=500,
            )

    # R2: provider work must finish inside the usable budget; the
    # reserve is for the serialization below, not for more work.
    _check_deadline(deadline)

    response = {
        'request_id': uuid.uuid4().hex,
        'origin': origin,
        'destination': destination,
        'departure_at': departure_at.isoformat(),
        'departure_at_local': format_in_timezone(departure_at, display_tz),
        'departure_timezone': tz_name,
        'load_lb': load_lb,
        'sampling_interval_miles': interval,
        'routes': route_dicts,
        'recommended_route_id': recommended_route_id,
        'recommendation_reason': recommendation_reason,
        'recommendation_summary': build_recommendation_summary(
            summaries, recommended_route_id
        ),
        'forecast_reference_time': forecast_reference_time,
        # F09: locations once + compact per-frame values.
        'forecast_locations': locations,
        'forecast_value_fields': list(FORECAST_VALUE_FIELDS),
        'forecast_frames': forecast_frames,
        'weather_coverage': coverage,
        'warnings': warnings,
        'data_sources': {
            # F04: ALL routing providers actually used, in route
            # order — not just the first route's provider.
            'routing': list(dict.fromkeys(route.provider for route in routes)),
            'geocoding': (
                geocoding_source()
                if isinstance(data['origin'], str) or isinstance(data['destination'], str)
                else 'provided-coordinates'
            ),
            'weather': 'open-meteo',
        },
    }

    # F09: enforce the documented byte budget on the production
    # (compact JSON) serialization. Over-budget is an explicit
    # validation error; checkpoints are never silently dropped.
    serialized = json.dumps(response, separators=(',', ':'), ensure_ascii=False)
    if len(serialized.encode('utf-8')) > MAX_RESPONSE_BYTES:
        raise PlanError(
            'response_too_large',
            'The plan response would exceed the '
            f'{MAX_RESPONSE_BYTES:,}-byte budget for this trip. '
            'Choose a larger sampling interval; checkpoints are '
            'never silently reduced.',
            http_status=400,
            fields={
                'sampling_interval_miles': (
                    'Response exceeds the byte budget; use a larger interval.'
                )
            },
        )
    return response
