"""Normalized route model, geometry helpers, and timing (tasks 027-030).

Provider JSON (OSRM / OpenRouteService) is converted into the internal
`Route` dataclass here, so the rest of the app (checkpoints, weather,
risk) never depends on a provider's wire format.

Geometry convention: providers return GeoJSON coordinates as
[longitude, latitude]; internally (and in API responses for Leaflet)
points are (latitude, longitude) tuples.
"""

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

EARTH_RADIUS_MILES = 3958.7613
METERS_PER_MILE = 1609.344


def meters_to_miles(meters):
    return meters / METERS_PER_MILE


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance between two (lat, lon) points, in miles."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def geojson_to_latlon(coordinates):
    """Convert GeoJSON [lon, lat] pairs to (lat, lon), dropping
    consecutive duplicate points (task 028)."""
    points = []
    for coord in coordinates or []:
        if not isinstance(coord, (list, tuple)) or len(coord) < 2:
            continue
        lon, lat = coord[0], coord[1]
        point = (float(lat), float(lon))
        if not points or points[-1] != point:
            points.append(point)
    return points


def cumulative_distances_miles(points):
    """Cumulative haversine distance at each point (task 029).

    Starts at 0.0, monotonically non-decreasing, ends at the haversine
    length of the polyline. This can differ slightly from the provider's
    reported distance (provider uses road-network lengths); callers
    reconcile with `Route.distance_miles` (provider total) and treat the
    difference as approximation, documented in docs/DECISIONS.md.
    """
    cumulative = []
    total = 0.0
    previous = None
    for point in points:
        if previous is not None:
            total += haversine_miles(previous[0], previous[1], point[0], point[1])
        cumulative.append(total)
        previous = point
    return cumulative


@dataclass
class Route:
    """Provider-independent route (task 027).

    ``vehicle_profile`` records which vehicle model produced the
    route (F04): ``'truck (driving-hgv)'`` for OpenRouteService,
    ``'car'`` for the OSRM demo. The conservative default is
    ``'car'`` — a route is never presented as truck-verified unless
    a truck profile actually produced it.
    """

    id: str
    geometry: list  # [(lat, lon), ...]
    distance_miles: float  # provider-reported total, converted to miles
    duration_seconds: float
    provider: str
    limitations: list = field(default_factory=list)
    vehicle_profile: str = 'car'
    # Per-point elapsed seconds from the provider, when available.
    # None means timing must be estimated proportionally (task 030).
    point_elapsed_seconds: list = None

    @property
    def cumulative_miles(self):
        return cumulative_distances_miles(self.geometry)

    @property
    def timing_is_estimate(self):
        return self.point_elapsed_seconds is None

    def eta_at_point(self, index, departure_at):
        """ETA at geometry point `index` (task 030).

        Uses provider per-point elapsed times when present; otherwise
        estimates proportionally to cumulative distance and the caller
        must flag the result as an estimate (`timing_is_estimate`).
        """
        if self.point_elapsed_seconds is not None:
            return departure_at + timedelta(seconds=self.point_elapsed_seconds[index])
        cumulative = self.cumulative_miles
        total = cumulative[-1] if cumulative else 0.0
        if total <= 0:
            return departure_at
        fraction = cumulative[index] / total
        return departure_at + timedelta(seconds=self.duration_seconds * fraction)

    def arrival_at(self, departure_at):
        return departure_at + timedelta(seconds=self.duration_seconds)

# F06 — geometry deduplication. The old signature (start, middle
# *array element*, end, rounded distance) both kept the same road
# twice when vertex density differed and dropped genuinely
# different corridors that happened to share those three picks.
# R1 replaced it with a symmetric comparison (every point of each
# route within tolerance of the other route's polyline, both
# directions — the earlier zip(strict=False) pairing silently
# discarded the longer route's tail).
# T2 (third review): R1 compared 1-mile *resamples* of both routes,
# which can erase a detour apex that falls between sample marks
# before the comparison ever sees it (0.75 mi apex → 0.40 mi max
# sampled offset → wrongly merged). The comparison now runs against
# the ORIGINAL polylines: each route is densified (original vertices
# kept, long segments subdivided so no gap exceeds
# COMPARE_SPACING_MILES) and every densified point must lie within
# DEDUPE_TOLERANCE_MILES - COMPARE_SPACING_MILES / 2 of the other
# route's original segments. Distance-to-polyline is 1-Lipschitz
# along a segment, so that sample bound guarantees the whole
# original polyline is within DEDUPE_TOLERANCE_MILES — an explicit
# geometric error bound (spacing / 2) below the tolerance, in the
# conservative direction: routes between the sample bound and the
# tolerance apart are kept as distinct rather than merged.
RESAMPLE_INTERVAL_MILES = 1.0
# Densification spacing for the dedupe comparison (T2).
COMPARE_SPACING_MILES = 0.1
# Two routes farther apart than this (Hausdorff, original geometry)
# are different roads.
DEDUPE_TOLERANCE_MILES = 0.5
# Provider totals for the same road can differ slightly; routes
# whose totals differ by more than this are never duplicates.
DEDUPE_DISTANCE_TOLERANCE_MILES = 2.0
DEDUPE_DISTANCE_TOLERANCE_RATIO = 0.02


def _point_at_distance(points, cumulative, target_miles):
    """Interpolated point at a cumulative distance along a polyline."""
    if not points:
        return None
    if len(points) == 1 or target_miles <= 0:
        return points[0]
    if target_miles >= cumulative[-1]:
        return points[-1]
    for index in range(1, len(points)):
        if target_miles <= cumulative[index]:
            seg_len = cumulative[index] - cumulative[index - 1]
            if seg_len <= 0:
                return points[index]
            fraction = (target_miles - cumulative[index - 1]) / seg_len
            lat1, lon1 = points[index - 1]
            lat2, lon2 = points[index]
            return (lat1 + (lat2 - lat1) * fraction, lon1 + (lon2 - lon1) * fraction)
    return points[-1]


def resample_geometry(points, interval_miles=RESAMPLE_INTERVAL_MILES):
    """Points every ``interval_miles`` along the polyline, plus the end.

    Vertex density of the input does not affect the result (beyond
    interpolation on the same segments), which is what makes the
    duplicate comparison density-independent (F06).
    """
    if not points:
        return []
    cumulative = cumulative_distances_miles(points)
    total = cumulative[-1] if cumulative else 0.0
    if total <= 0:
        return [points[0]]
    resampled = []
    distance = 0.0
    while distance < total:
        resampled.append(_point_at_distance(points, cumulative, distance))
        distance += float(interval_miles)
    resampled.append(points[-1])
    return resampled


def _project_miles(points, reference_lat):
    """Local tangent-plane coordinates in miles for point/segment math.

    Distances in this projection agree with haversine to well under
    the dedupe tolerance for route-scale geometry; it exists so
    point-to-segment distance is plain Euclidean geometry.
    """
    cos_lat = math.cos(math.radians(reference_lat))
    return [
        (
            math.radians(lon) * EARTH_RADIUS_MILES * cos_lat,
            math.radians(lat) * EARTH_RADIUS_MILES,
        )
        for lat, lon in points
    ]


def _point_segment_distance_miles(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length_sq = dx * dx + dy * dy
    if length_sq <= 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _polyline_within_tolerance(points, polyline, tolerance_miles):
    """True when every point is within tolerance of the polyline.

    Segments are indexed in a uniform grid (cell = tolerance) keyed
    by their tolerance-expanded bounding boxes, so each point only
    measures distance to nearby segments. A point whose cell holds
    no segment is necessarily farther than the tolerance from every
    segment. This keeps the complete comparison fast on long routes
    without discarding any part of either geometry.
    """
    if not points or not polyline:
        return False
    if len(polyline) == 1:
        px, py = polyline[0]
        return all(
            math.hypot(x - px, y - py) <= tolerance_miles for x, y in points
        )
    cell = float(tolerance_miles)
    grid = {}
    segments = list(zip(polyline, polyline[1:], strict=False))
    for index, ((ax, ay), (bx, by)) in enumerate(segments):
        min_x = math.floor((min(ax, bx) - cell) / cell)
        max_x = math.floor((max(ax, bx) + cell) / cell)
        min_y = math.floor((min(ay, by) - cell) / cell)
        max_y = math.floor((max(ay, by) + cell) / cell)
        for cell_x in range(min_x, max_x + 1):
            for cell_y in range(min_y, max_y + 1):
                grid.setdefault((cell_x, cell_y), []).append(index)
    for px, py in points:
        candidates = grid.get((math.floor(px / cell), math.floor(py / cell)))
        if not candidates:
            return False
        nearest = min(
            _point_segment_distance_miles(px, py, *segments[i][0], *segments[i][1])
            for i in candidates
        )
        if nearest > tolerance_miles:
            return False
    return True


def _densify_projected(points, spacing_miles):
    """Projected points with long segments subdivided (T2).

    Every original vertex is kept; segments longer than
    ``spacing_miles`` gain evenly spaced interpolated points so no
    consecutive gap exceeds the spacing. Unlike resampling, this
    never removes geometry — a detour apex vertex survives into the
    comparison exactly where the provider put it.
    """
    if len(points) < 2:
        return list(points)
    densified = [points[0]]
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        length = math.hypot(bx - ax, by - ay)
        steps = max(1, math.ceil(length / spacing_miles))
        for step in range(1, steps + 1):
            fraction = step / steps
            densified.append((ax + (bx - ax) * fraction, ay + (by - ay) * fraction))
    return densified


def routes_are_duplicates(first, second):
    """True when two routes trace the same corridor (F06, R1, T2).

    The routes are duplicates only when their provider distances
    agree within tolerance, their terminals agree, AND each route's
    ORIGINAL polyline lies within ``DEDUPE_TOLERANCE_MILES`` of the
    other route's original polyline — checked in both directions,
    so no part of either geometry (including a longer route's tail
    or a detour apex between coarse sample marks) is ever skipped.
    The check densifies each original polyline at
    ``COMPARE_SPACING_MILES`` (vertices preserved) and requires
    every densified point within tolerance-minus-half-spacing of
    the other route's original segments; by the Lipschitz bound
    that guarantees the full original geometry is within tolerance.
    Routes that share terminals but take different corridors fail
    the comparison and are preserved.
    """
    if not first.geometry or not second.geometry:
        return False
    distance_gap = abs(float(first.distance_miles) - float(second.distance_miles))
    allowed_gap = max(
        DEDUPE_DISTANCE_TOLERANCE_MILES,
        DEDUPE_DISTANCE_TOLERANCE_RATIO
        * max(float(first.distance_miles), float(second.distance_miles)),
    )
    if distance_gap > allowed_gap:
        return False
    # Endpoints must agree (same terminals within tolerance).
    for point_a, point_b in (
        (first.geometry[0], second.geometry[0]),
        (first.geometry[-1], second.geometry[-1]),
    ):
        if haversine_miles(point_a[0], point_a[1], point_b[0], point_b[1]) > DEDUPE_TOLERANCE_MILES:
            return False
    reference_lat = (
        sum(p[0] for p in first.geometry) + sum(p[0] for p in second.geometry)
    ) / (len(first.geometry) + len(second.geometry))
    projected_first = _project_miles(first.geometry, reference_lat)
    projected_second = _project_miles(second.geometry, reference_lat)
    sample_tolerance = DEDUPE_TOLERANCE_MILES - COMPARE_SPACING_MILES / 2
    return _polyline_within_tolerance(
        _densify_projected(projected_first, COMPARE_SPACING_MILES),
        projected_second,
        sample_tolerance,
    ) and _polyline_within_tolerance(
        _densify_projected(projected_second, COMPARE_SPACING_MILES),
        projected_first,
        sample_tolerance,
    )


def dedupe_routes(routes):
    """Drop routes that duplicate an earlier route's corridor (F06)."""
    unique = []
    for route in routes:
        if any(routes_are_duplicates(route, kept) for kept in unique):
            continue
        unique.append(route)
    return unique


def route_to_dict(route, departure_at, checkpoints=None, display_tz=None, summary=None):
    """Serialize a Route for the API response.

    ``checkpoints`` is a pre-serialized list (weather service) and
    ``summary`` is the Phase 5/6 RouteSummary carrying risk miles,
    average risk, and eligibility; without a summary the risk fields
    stay null (direct/legacy callers only — the planning orchestrator
    always passes one). ``eta`` is UTC ISO 8601; ``eta_local`` renders
    the same instant in the display timezone.
    """
    arrival = route.arrival_at(departure_at) if departure_at else None
    return {
        'id': route.id,
        'geometry': [[lat, lon] for lat, lon in route.geometry],
        'distance_miles': round(route.distance_miles, 2),
        'duration_seconds': round(route.duration_seconds, 1),
        'eta': arrival.isoformat() if arrival else None,
        'eta_local': (
            arrival.astimezone(display_tz).isoformat() if arrival and display_tz else None
        ),
        'provider': route.provider,
        'vehicle_profile': route.vehicle_profile,
        'timing_is_estimate': route.timing_is_estimate,
        'limitations': route.limitations,
        'checkpoints': checkpoints if checkpoints is not None else [],
        'risk_miles': summary.risk_miles if summary is not None else None,
        'average_risk': summary.average_risk if summary is not None else None,
        'average_risk_known_miles': (
            summary.average_known_miles if summary is not None else None
        ),
        'average_risk_coverage_ratio': (
            summary.average_coverage_ratio if summary is not None else None
        ),
        'eligible': summary.eligible if summary is not None else None,
        'eligibility_reasons': (
            list(summary.eligibility_reasons) if summary is not None else []
        ),
    }


def parse_departure(value):
    """Parse an ISO-8601 departure string into an aware datetime."""
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if text.endswith('Z'):
        text = text[:-1] + '+00:00'
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:

        parsed = parsed.replace(tzinfo=UTC)
    return parsed
