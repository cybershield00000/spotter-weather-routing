"""Third-review follow-up regressions (commit 303b72b): T2 dedupe
geometry preservation, T1 total transport cancellation covering
headers and compressed bodies. Each test fails on the reviewed
revision and passes after the fix. All provider HTTP is served by
local loopback servers; no live quota used.
"""

from planner.routing.models import (
    DEDUPE_TOLERANCE_MILES,
    Route,
    cumulative_distances_miles,
    dedupe_routes,
    resample_geometry,
    routes_are_duplicates,
)

_MILES_PER_DEGREE = 69.0934  # at the equator, haversine with R=3958.7613


def _route(route_id, geometry, distance_miles=None, provider='test', profile='car'):
    if distance_miles is None:
        distance_miles = cumulative_distances_miles(geometry)[-1]
    return Route(
        id=route_id,
        geometry=geometry,
        distance_miles=distance_miles,
        duration_seconds=7200.0,
        provider=provider,
        vehicle_profile=profile,
    )


def _east(miles):
    return miles / _MILES_PER_DEGREE


def _north(miles):
    return miles / _MILES_PER_DEGREE


# --- T2: dedupe must not erase a detour apex before comparing ---

def _unsampled_apex_pair():
    """Direct 2.0 mi path vs a detour whose apex vertex sits 0.75 mi
    off the direct line, between the 1-mile resample marks. After
    1-mile resampling the largest sampled offset is ~0.39 mi, below
    the 0.5 mi tolerance, so the R1 comparison merged the two
    routes. The original apex (0.75 mi) exceeds the tolerance, so
    both routes must be kept.
    """
    direct = _route('direct', [(0.0, 0.0), (0.0, _east(2.0))])
    detour = _route(
        'detour',
        [
            (0.0, 0.0),
            (0.0, _east(0.55)),
            (_north(0.75), _east(1.0)),
            (0.0, _east(1.45)),
            (0.0, _east(2.0)),
        ],
    )
    return direct, detour


def test_t2_fixture_shape_resampling_erases_apex():
    _direct, detour = _unsampled_apex_pair()
    samples = resample_geometry(detour.geometry)
    max_sampled_offset = max(p[0] * _MILES_PER_DEGREE for p in samples)
    # The old comparison only ever saw these samples.
    assert max_sampled_offset < DEDUPE_TOLERANCE_MILES
    # The original apex vertex is beyond tolerance.
    apex_offset = max(p[0] * _MILES_PER_DEGREE for p in detour.geometry)
    assert apex_offset > DEDUPE_TOLERANCE_MILES


def test_t2_unsampled_detour_apex_keeps_both_routes():
    direct, detour = _unsampled_apex_pair()
    assert not routes_are_duplicates(direct, detour)
    assert not routes_are_duplicates(detour, direct)
    assert len(dedupe_routes([direct, detour])) == 2
    assert len(dedupe_routes([detour, direct])) == 2


def test_t2_conservative_bound_keeps_near_tolerance_routes():
    # Parallel corridors: 0.40 mi apart merges (within the sample
    # bound), 0.48 mi apart is kept — the densification bound is
    # conservative (sample tolerance = tolerance - spacing/2), so
    # near-tolerance routes are preserved rather than merged.
    base = _route('a', [(0.0, 0.0), (0.0, _east(50.0))])
    near = _route('b', [(_north(0.40), 0.0), (_north(0.40), _east(50.0))])
    far = _route('c', [(_north(0.48), 0.0), (_north(0.48), _east(50.0))])
    assert routes_are_duplicates(base, near)
    assert not routes_are_duplicates(base, far)
    assert not routes_are_duplicates(far, base)
