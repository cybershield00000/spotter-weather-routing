"""Checkpoint sampling engine (tasks 031-035).

Generates checkpoints every 10/25/50 miles along the actual route
geometry (cumulative distance, never straight-line distance between
cities), always including origin and destination, with coordinates
interpolated inside the geometry segment that contains each
cumulative distance, and an ETA per checkpoint derived from the
route's timing model (task 030).

Distance space: checkpoint distances are expressed in the provider's
distance scale (``Route.distance_miles`` is authoritative). A
checkpoint at distance ``d`` maps to geometry fraction
``d / route.distance_miles``, then to the point at that fraction of
the haversine polyline length. This keeps checkpoints exactly on the
geometry while reporting distances that sum to the provider total
(the haversine/provider difference is documented in
docs/DECISIONS.md D7).
"""

import math
from dataclasses import dataclass
from datetime import timedelta

from planner.routing.models import cumulative_distances_miles

ALLOWED_INTERVALS_MILES = (10, 25, 50)
# Distances within this many miles of the route end count as the end,
# so an exact-multiple route length never duplicates the destination
# (task 032).
END_EPSILON_MILES = 1e-6


@dataclass
class Checkpoint:
    """One sampled point along a route (weather/risk attached later)."""

    distance_miles: float
    lat: float
    lon: float
    eta: object = None  # aware datetime (UTC internally), set by sampler
    weather: object = None  # dict from weather service, or None = Unknown
    risk: object = None  # CheckpointRisk from risk engine (Phase 5)


def checkpoint_distances(total_miles, interval_miles):
    """Distances at which to sample (tasks 031-032).

    Origin (0) and destination (total) are always included. When the
    total is an exact multiple of the interval, the destination is
    not duplicated. Example: 110 mi at 25 mi -> [0, 25, 50, 75, 100, 110].
    """
    if interval_miles not in ALLOWED_INTERVALS_MILES:
        raise ValueError(
            f'sampling interval must be one of {ALLOWED_INTERVALS_MILES}, '
            f'got {interval_miles!r}'
        )
    total = float(total_miles)
    if total <= 0:
        return [0.0]
    distances = []
    step = 0.0
    while step < total - END_EPSILON_MILES:
        distances.append(step)
        step += float(interval_miles)
    distances.append(total)
    return distances


def interpolate_point(points, cumulative, target_miles):
    """Point at cumulative distance ``target_miles`` along the polyline.

    Finds the segment containing the target and linearly interpolates
    latitude/longitude within it (task 033). Segments are short road
    geometry pieces, so linear interpolation in lat/lon keeps the
    checkpoint on the segment to well under a meter.
    """
    if not points:
        raise ValueError('cannot interpolate an empty geometry')
    if len(points) == 1 or target_miles <= 0:
        return points[0]
    if target_miles >= cumulative[-1]:
        return points[-1]
    for index in range(1, len(points)):
        seg_end = cumulative[index]
        if target_miles <= seg_end:
            seg_start = cumulative[index - 1]
            seg_len = seg_end - seg_start
            if seg_len <= 0:
                return points[index]
            fraction = (target_miles - seg_start) / seg_len
            lat1, lon1 = points[index - 1]
            lat2, lon2 = points[index]
            return (
                lat1 + (lat2 - lat1) * fraction,
                lon1 + (lon2 - lon1) * fraction,
            )
    return points[-1]


def _elapsed_seconds_at(route, cumulative, haversine_target):
    """Elapsed travel seconds at a haversine distance along the route.

    Uses provider per-point elapsed times when present (interpolated
    by distance); otherwise estimates proportionally to distance
    (task 030 model, flagged via ``route.timing_is_estimate``).
    """
    total_haversine = cumulative[-1] if cumulative else 0.0
    if total_haversine <= 0:
        return 0.0
    if route.point_elapsed_seconds is not None:
        elapsed = route.point_elapsed_seconds
        if haversine_target <= 0:
            return float(elapsed[0])
        if haversine_target >= total_haversine:
            return float(elapsed[-1])
        for index in range(1, len(cumulative)):
            if haversine_target <= cumulative[index]:
                seg_len = cumulative[index] - cumulative[index - 1]
                if seg_len <= 0:
                    return float(elapsed[index])
                fraction = (haversine_target - cumulative[index - 1]) / seg_len
                return float(elapsed[index - 1]) + (
                    float(elapsed[index]) - float(elapsed[index - 1])
                ) * fraction
        return float(elapsed[-1])
    return route.duration_seconds * (haversine_target / total_haversine)


def sample_checkpoints(route, interval_miles, departure_at):
    """Sample checkpoints along ``route`` with ETAs (tasks 031-034).

    ``departure_at`` is an aware datetime. ETAs are monotonic and the
    last checkpoint's ETA equals the route arrival time.
    """
    if not route.geometry:
        return []
    cumulative = cumulative_distances_miles(route.geometry)
    haversine_total = cumulative[-1] if cumulative else 0.0
    provider_total = float(route.distance_miles)
    checkpoints = []
    for distance in checkpoint_distances(provider_total, interval_miles):
        if provider_total > 0 and haversine_total > 0:
            haversine_target = haversine_total * (distance / provider_total)
        else:
            haversine_target = 0.0
        lat, lon = interpolate_point(route.geometry, cumulative, haversine_target)
        eta = departure_at + timedelta(
            seconds=_elapsed_seconds_at(route, cumulative, haversine_target)
        )
        checkpoints.append(
            Checkpoint(distance_miles=round(distance, 2), lat=lat, lon=lon, eta=eta)
        )
    # Guard against float dust making ETAs non-monotonic.
    for index in range(1, len(checkpoints)):
        if checkpoints[index].eta < checkpoints[index - 1].eta:
            checkpoints[index].eta = checkpoints[index - 1].eta
    if checkpoints and not math.isclose(
        checkpoints[-1].distance_miles, provider_total, rel_tol=0, abs_tol=0.01
    ):
        checkpoints[-1].distance_miles = round(provider_total, 2)
    return checkpoints
