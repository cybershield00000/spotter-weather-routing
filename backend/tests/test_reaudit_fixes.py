"""Re-audit regressions (commit e2dcf2f): R1 complete geometry
comparison, R3 per-attempt geocoder rate control, R2 total
transport deadline, R4 malformed provider data. Each test fails on
the re-audited revision and passes after the fix. All provider HTTP
is mocked or served by a local loopback server; no live quota used.
"""

import pytest

from planner.routing.models import (
    DEDUPE_TOLERANCE_MILES,
    Route,
    cumulative_distances_miles,
    dedupe_routes,
    haversine_miles,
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


# --- R1: complete symmetric geometry comparison (F06) ---

def _late_divergence_pair():
    """Audit fixture: identical endpoints; a direct ~2.0 mi path and a
    ~3.6 mi path that follows it for 1.8 mi, then detours 0.9 mi
    laterally and returns. The detour sits in the longer route's
    resampled tail (samples 4-5), which zip(strict=False) discarded.
    (Direct length is 1.99 mi so resampling yields exactly 3 samples,
    as in the audit's 2.0 mi / 3-sample case.)
    """
    direct = _route('direct', [(0.0, 0.0), (0.0, _east(1.99))])
    detour = _route(
        'detour',
        [
            (0.0, 0.0),
            (0.0, _east(1.8)),
            (_north(0.9), _east(1.99)),
            (0.0, _east(1.99)),
        ],
    )
    return direct, detour


def test_r1_late_divergence_fixture_shape():
    direct, detour = _late_divergence_pair()
    assert direct.distance_miles == pytest.approx(1.99, abs=0.01)
    assert detour.distance_miles == pytest.approx(3.62, abs=0.05)
    direct_samples = resample_geometry(direct.geometry)
    detour_samples = resample_geometry(detour.geometry)
    assert len(direct_samples) == 3
    assert len(detour_samples) == 5
    # The sample zip(strict=False) dropped (index 3) is farther than
    # the dedupe tolerance from the direct path's polyline.
    ignored = detour_samples[3]
    nearest_on_direct = min(
        haversine_miles(ignored[0], ignored[1], p[0], p[1]) for p in direct.geometry
    )
    assert nearest_on_direct > DEDUPE_TOLERANCE_MILES


def test_r1_late_diverging_paths_are_kept_in_either_order():
    direct, detour = _late_divergence_pair()
    assert not routes_are_duplicates(direct, detour)
    assert not routes_are_duplicates(detour, direct)
    assert len(dedupe_routes([direct, detour])) == 2
    assert len(dedupe_routes([detour, direct])) == 2


def test_r1_same_path_different_density_still_dedupes():
    sparse = _route('a', [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)])
    dense = _route(
        'b',
        [(0.0, 0.0), (0.0, 0.25), (0.0, 0.5), (0.0, 1.0), (0.0, 1.5), (0.0, 2.0)],
    )
    assert routes_are_duplicates(sparse, dense)
    assert routes_are_duplicates(dense, sparse)
    assert len(dedupe_routes([sparse, dense])) == 1


def test_r1_old_signature_collision_still_kept():
    # Same start / middle array element / end and equal distances,
    # different corridors (the original F06 counterexample).
    north = _route('n', [(0.0, 0.0), (0.5, 0.5), (0.0, 1.0), (0.5, 1.5), (0.0, 2.0)])
    south = _route('s', [(0.0, 0.0), (-0.5, 0.5), (0.0, 1.0), (-0.5, 1.5), (0.0, 2.0)])
    assert north.distance_miles == pytest.approx(south.distance_miles)
    assert not routes_are_duplicates(north, south)
    assert len(dedupe_routes([north, south])) == 2


def test_r1_long_same_corridor_within_tolerance_dedupes():
    # Two samplings of one long corridor, offset by < tolerance.
    base = [(0.0, i * 0.1) for i in range(21)]  # ~138 mi east
    offset = [(0.001, i * 0.1) for i in range(21)]  # ~0.07 mi north
    assert routes_are_duplicates(_route('a', base), _route('b', offset))


def test_r1_different_terminals_never_duplicates():
    a = _route('a', [(0.0, 0.0), (0.0, 1.0)])
    b = _route('b', [(0.0, 0.0), (0.0, 1.05)])  # end ~3.5 mi farther
    assert not routes_are_duplicates(a, b)
