"""Weather orchestration for trip planning (tasks 039-040).

Given routes with sampled checkpoints, fetch one batched Open-Meteo
forecast covering every checkpoint ETA plus the 0-48 h heatmap window,
attach ETA-matched weather to each checkpoint, and build the 49
forecast frames the Phase 7 slider consumes.

Frame reference: frame 0 is the departure hour (departure floored to
the hour, UTC); frame N is reference + N hours. Each frame lists every
checkpoint's weather at that hour (same matching rules as ETAs), so
the frontend heatmap can move through time without new API calls.
The recommendation (Phase 6) always uses ETA-matched weather, never
slider-hour weather.

F09 — normalized payload: checkpoint locations/metadata are sent
ONCE (``forecast_locations``, built by ``forecast_locations()`` in
the same flattened order used here) and each frame carries only a
compact ``values`` array aligned by index with those locations:
``[wind_mph, wind_gusts_mph, rain_in_hr, snow_in_hr, weather_code]``
at full precision, or ``None`` for Unknown. The planning
orchestrator appends the frame risk score as a 6th element and
rounds for serialization. Coordinates and reason strings are never
repeated 49 times.

Failure policy (F10): successful weather batches are kept; only
locations in failed batches become Unknown, with an accurate
warning. A total provider failure leaves every checkpoint Unknown.
Weather is never fabricated and never defaulted to 0.
"""

from datetime import timedelta

from planner.weather.open_meteo import (
    OpenMeteoClient,
    WeatherError,
    default_client,
    series_for,
    weather_at,
)
from planner.weather.times import format_in_timezone

FORECAST_HOURS = 48  # slider covers 0..48 inclusive -> 49 frames

# F09: field order of each compact frame value (the planning
# orchestrator appends 'risk_score' as the final element).
FORECAST_VALUE_FIELDS = [
    'wind_mph', 'wind_gusts_mph', 'rain_in_hr', 'snow_in_hr',
    'weather_code', 'risk_score',
]


def forecast_locations(routes_checkpoints):
    """Checkpoint locations/metadata, sent once (F09).

    Order is the flattened ``routes_checkpoints`` order — the same
    order ``attach_weather`` uses for every frame's ``values``.
    """
    locations = []
    for route, checkpoints in routes_checkpoints:
        for index, cp in enumerate(checkpoints):
            locations.append(
                {
                    'route_id': route.id,
                    'checkpoint_index': index,
                    'distance_miles': cp.distance_miles,
                    'lat': round(cp.lat, 6),
                    'lon': round(cp.lon, 6),
                }
            )
    return locations


def _compact_value(weather):
    """[wind, gusts, rain, snow, code] at full precision, or None."""
    if weather is None:
        return None
    return [
        weather['wind_mph'],
        weather['wind_gusts_mph'],
        weather['rain_in_hr'],
        weather['snow_in_hr'],
        weather['weather_code'],
    ]


def _floor_hour(moment):
    return moment.replace(minute=0, second=0, microsecond=0)


def attach_weather(routes_checkpoints, departure_at, display_tz, client=None, deadline=None):
    """Attach weather to checkpoints and build forecast frames.

    ``routes_checkpoints`` is a list of (route, [Checkpoint]) pairs;
    checkpoints are mutated in place (``.weather`` set, or left None
    for Unknown). ``departure_at`` is aware UTC.

    Returns (forecast_frames, forecast_reference_time, coverage, warnings):
    - forecast_frames: 49 dicts {hour_offset, time, time_local,
      coverage {known, total, ratio}, values} where values align by
      index with ``forecast_locations(routes_checkpoints)`` (F09)
    - forecast_reference_time: frame-0 time (ISO UTC)
    - coverage: {known, total, ratio} of ETA-matched weather across
      all checkpoints (frame coverage is reported per frame, F11)
    - warnings: list of strings
    """
    client = client or default_client
    warnings = []
    all_checkpoints = [cp for _route, cps in routes_checkpoints for cp in cps]
    reference = _floor_hour(departure_at)
    frames_end = reference + timedelta(hours=FORECAST_HOURS)
    if not all_checkpoints:
        return [], reference.isoformat(), {'known': 0, 'total': 0, 'ratio': None}, warnings

    etas = [cp.eta for cp in all_checkpoints if cp.eta is not None]
    range_start = min([reference, *etas]) if etas else reference
    range_end = max([frames_end, *etas]) if etas else frames_end
    # One extra hour each side so interpolation/accumulation windows
    # at the edges have both neighbouring stamps available.
    range_start -= timedelta(hours=1)
    range_end += timedelta(hours=1)

    locations = [(cp.lat, cp.lon) for cp in all_checkpoints]
    batch_failures = []
    try:
        if isinstance(client, OpenMeteoClient):
            # F10: keep successful batches; record per-batch failures.
            series_by_key, batch_failures = client.fetch_detailed(
                locations, range_start, range_end, deadline=deadline
            )
        else:
            series_by_key = client.fetch(locations, range_start, range_end)
    except WeatherError as exc:
        warnings.append(
            f'Weather forecast unavailable ({exc}); all checkpoints are Unknown. '
            'No weather was fabricated.'
        )
        series_by_key = {}
    if batch_failures:
        failed_locations = sum(len(f['locations']) for f in batch_failures)
        unique_locations = len({(round(lat, 4), round(lon, 4)) for lat, lon in locations})
        first_error = batch_failures[0]['message']
        if series_by_key:
            warnings.append(
                f'Weather provider failed for {failed_locations} of '
                f'{unique_locations} locations ({first_error}); only those '
                'checkpoints are Unknown. Successful forecasts were kept; '
                'no weather was fabricated.'
            )
        else:
            warnings.append(
                f'Weather forecast unavailable ({first_error}); all '
                'checkpoints are Unknown. No weather was fabricated.'
            )

    known = 0
    for cp in all_checkpoints:
        series = series_for(series_by_key, cp.lat, cp.lon)
        cp.weather = weather_at(series, cp.eta) if cp.eta is not None else None
        if cp.weather is not None:
            known += 1
    total = len(all_checkpoints)
    coverage = {
        'known': known,
        'total': total,
        'ratio': round(known / total, 4) if total else None,
    }
    if series_by_key and known < total:
        warnings.append(
            f'Weather coverage is partial: {known} of {total} checkpoints have a '
            'forecast; the rest are Unknown (never treated as safe).'
        )

    frames = []
    for hour_offset in range(FORECAST_HOURS + 1):
        frame_time = reference + timedelta(hours=hour_offset)
        # F09: compact values aligned with forecast_locations()
        # order; locations themselves are sent only once.
        values = []
        for _route, checkpoints in routes_checkpoints:
            for cp in checkpoints:
                series = series_for(series_by_key, cp.lat, cp.lon)
                values.append(_compact_value(weather_at(series, frame_time)))
        # F11: per-frame coverage, distinct from the ETA coverage
        # above. A frame can have zero known points (e.g. +48 h beyond
        # the provider's horizon) while every checkpoint ETA is known;
        # the UI must be able to say so instead of showing an empty
        # heatmap that looks like Low risk everywhere.
        frame_known = sum(1 for value in values if value is not None)
        frame_total = len(values)
        frames.append(
            {
                'hour_offset': hour_offset,
                'time': frame_time.isoformat(),
                'time_local': format_in_timezone(frame_time, display_tz),
                'coverage': {
                    'known': frame_known,
                    'total': frame_total,
                    'ratio': round(frame_known / frame_total, 4) if frame_total else None,
                },
                'values': values,
            }
        )
    return frames, reference.isoformat(), coverage, warnings


def checkpoint_to_dict(checkpoint, display_tz):
    """Serialize one checkpoint for the API response.

    ``risk`` is the Phase 5 CheckpointRisk attached by the planning
    orchestrator; the Unknown fallback only guards direct callers that
    serialize a checkpoint before risk evaluation.
    """
    risk = checkpoint.risk
    risk_dict = (
        risk.to_dict()
        if risk is not None
        else {
            'level': 'unknown',
            'score': None,
            'reasons': ['Risk has not been evaluated for this checkpoint.'],
        }
    )
    return {
        'distance_miles': checkpoint.distance_miles,
        'lat': round(checkpoint.lat, 6),
        'lon': round(checkpoint.lon, 6),
        'eta': checkpoint.eta.isoformat() if checkpoint.eta else None,
        'eta_local': format_in_timezone(checkpoint.eta, display_tz),
        'weather': checkpoint.weather,
        'weather_unknown': checkpoint.weather is None,
        'risk': risk_dict,
    }
