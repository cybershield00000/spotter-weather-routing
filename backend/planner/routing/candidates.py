"""Bounded corridor waypoints for provider-calculated route options.

These points are only inputs to a routing API. They are never used as
display geometry or as estimated roads. Two intermediate points encourage
a continuous alternative corridor rather than an out-and-back midpoint spur.
"""

import math

from planner.routing.models import (
    COMPARE_SPACING_MILES,
    DEDUPE_TOLERANCE_MILES,
    EARTH_RADIUS_MILES,
    _densify_projected,
    _point_at_distance,
    _polyline_within_tolerance,
    _project_miles,
    cumulative_distances_miles,
    haversine_miles,
)

MIN_CORRIDOR_MILES = 10.0
MAX_DISTANCE_RATIO = 1.35
MAX_DURATION_RATIO = 1.50
MAX_ENDPOINT_OFFSET_MILES = 1.0


def _bearing(start, end):
    lat1, lat2 = math.radians(start[0]), math.radians(end[0])
    delta_lon = math.radians(end[1] - start[1])
    return math.atan2(
        math.sin(delta_lon) * math.cos(lat2),
        math.cos(lat1) * math.sin(lat2)
        - math.sin(lat1) * math.cos(lat2) * math.cos(delta_lon),
    )


def _offset(point, bearing, miles):
    """A spherical offset keeps latitude/longitude valid near map boundaries."""
    lat, lon = map(math.radians, point)
    angle = miles / EARTH_RADIUS_MILES
    target_lat = math.asin(
        math.sin(lat) * math.cos(angle)
        + math.cos(lat) * math.sin(angle) * math.cos(bearing)
    )
    target_lon = lon + math.atan2(
        math.sin(bearing) * math.sin(angle) * math.cos(lat),
        math.cos(angle) - math.sin(lat) * math.sin(target_lat),
    )
    return (math.degrees(target_lat), (math.degrees(target_lon) + 180) % 360 - 180)


def corridor_waypoints(route):
    """At most two candidate corridors, one on each side of an existing road.

    Anchors are at one-third and two-thirds of the actual polyline length;
    local course is measured on either side of each anchor. Lateral search
    distance is 6% of the route length, bounded to 2–18 miles. This is a
    candidate-search heuristic, not a claim that every waypoint is routable.
    """
    if len(route.geometry) < 2:
        return []
    if not all(
        math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180
        for lat, lon in route.geometry
    ):
        return []
    cumulative = cumulative_distances_miles(route.geometry)
    total = cumulative[-1]
    if total < MIN_CORRIDOR_MILES:
        return []
    lateral = min(18.0, max(2.0, total * 0.06))
    lookaround = min(10.0, total * 0.10)
    anchors = []
    for fraction in (1 / 3, 2 / 3):
        distance = total * fraction
        point = _point_at_distance(route.geometry, cumulative, distance)
        before = _point_at_distance(route.geometry, cumulative, distance - lookaround)
        after = _point_at_distance(route.geometry, cumulative, distance + lookaround)
        anchors.append((point, _bearing(before, after)))
    return [
        [_offset(point, course + side * math.pi / 2, lateral) for point, course in anchors]
        for side in (-1, 1)
    ]


def acceptable_candidate(candidate, reference):
    """Reject extreme detours or routes snapped to a different origin/end."""
    if len(candidate.geometry) < 2:
        return False
    if not all(
        math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180
        for lat, lon in candidate.geometry
    ):
        return False
    if not all(
        math.isfinite(value) and value > 0
        for value in (
            candidate.distance_miles, candidate.duration_seconds,
            reference.distance_miles, reference.duration_seconds,
        )
    ):
        return False
    if candidate.distance_miles > reference.distance_miles * MAX_DISTANCE_RATIO:
        return False
    if candidate.duration_seconds > reference.duration_seconds * MAX_DURATION_RATIO:
        return False
    return all(
        haversine_miles(*candidate.geometry[index], *reference.geometry[index])
        <= MAX_ENDPOINT_OFFSET_MILES
        for index in (0, -1)
    )


def repeats_existing_corridor(candidate, existing_routes):
    """Reject via options that add travel without replacing an existing road.

    A via point can make a provider repeat a stretch of road or visit a spur
    and return to the same junction. The added mileage can exceed the normal
    deduper's distance tolerance even though the full original corridor is
    still present. For optional candidates, reject that containment regardless
    of reported distance. A genuinely different corridor omits part of the
    original road and survives this check.

    This is intentionally a one-way check of each existing corridor against
    the candidate, using the same original vertices and conservative T2
    geometric bound as the main deduper. Native route dedupe is unchanged.
    """
    if len(candidate.geometry) < 2:
        return False
    for existing in existing_routes:
        if len(existing.geometry) < 2:
            continue
        reference_lat = (
            sum(point[0] for point in candidate.geometry)
            + sum(point[0] for point in existing.geometry)
        ) / (len(candidate.geometry) + len(existing.geometry))
        projected_candidate = _project_miles(candidate.geometry, reference_lat)
        projected_existing = _project_miles(existing.geometry, reference_lat)
        if _polyline_within_tolerance(
            _densify_projected(projected_existing, COMPARE_SPACING_MILES),
            projected_candidate,
            DEDUPE_TOLERANCE_MILES - COMPARE_SPACING_MILES / 2,
        ):
            return True
    return False
