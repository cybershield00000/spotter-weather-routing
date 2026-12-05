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
    """Provider-independent route (task 027)."""

    id: str
    geometry: list  # [(lat, lon), ...]
    distance_miles: float  # provider-reported total, converted to miles
    duration_seconds: float
    provider: str
    limitations: list = field(default_factory=list)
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

    def signature(self):
        """Coarse identity used to drop near-duplicate routes (task 026)."""
        if not self.geometry:
            return (round(self.distance_miles, 1),)
        picks = [self.geometry[0], self.geometry[len(self.geometry) // 2], self.geometry[-1]]
        rounded = tuple((round(lat, 3), round(lon, 3)) for lat, lon in picks)
        return rounded + (round(self.distance_miles, 1),)


def dedupe_routes(routes):
    """Drop routes whose coarse signature matches an earlier route."""
    seen = set()
    unique = []
    for route in routes:
        sig = route.signature()
        if sig in seen:
            continue
        seen.add(sig)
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
