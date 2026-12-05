"""Re-audit regressions (commit e2dcf2f): R1 complete geometry
comparison, R3 per-attempt geocoder rate control, R2 total
transport deadline, R4 malformed provider data. Each test fails on
the re-audited revision and passes after the fix. All provider HTTP
is mocked or served by a local loopback server; no live quota used.
"""

import itertools
import json
import threading
import time as real_time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock, patch

import pytest

from planner import http_utils
from planner.routing import geocoding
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


# --- R3: rate control on every geocoder attempt (F07) ---

NOMINATIM_RESPONSE = [
    {
        'display_name': 'Dallas, Texas, United States',
        'lat': '32.7767',
        'lon': '-96.7970',
        'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
    }
]


def _streaming_response(payload, status_code=200, headers=None):
    """Mock response that also survives the R2 streaming reader."""
    body = json.dumps(payload).encode('utf-8')
    response = Mock()
    response.status_code = status_code
    response.headers = headers or {}
    response.json.return_value = payload
    response.content = body
    response.iter_content = lambda chunk_size=8192: iter([body])
    reads = itertools.cycle([body, b''])
    response.raw.read1 = lambda amt=None: next(reads)
    response.close = Mock()
    return response


class _FakeTime:
    def __init__(self, start=1000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(float(seconds))
        self.now += float(seconds)


def _run_geocode_with_transport(fake_time, responses, queries):
    starts = []
    queue = list(responses)

    def fake_request(method, url, **kwargs):
        starts.append(fake_time.monotonic())
        return queue.pop(0) if len(queue) > 1 else queue[0]

    results = []
    with (
        patch.object(geocoding, 'time', fake_time),
        patch.object(http_utils, 'time', fake_time),
        patch('planner.http_utils.requests.request', side_effect=fake_request),
    ):
        for query in queries:
            results.append(geocoding.geocode(query))
    return results, starts


def test_r3_retry_after_503_is_rate_limited(monkeypatch):
    # Audit counterexample: first attempt 503 at t=0, internal retry
    # started at t=0.5 (backoff only), next search at t=1.0 — two
    # upstream attempts 0.5 s apart under a 1 s limit.
    monkeypatch.setattr(geocoding, 'MIN_UPSTREAM_INTERVAL_SECONDS', 1.0)
    fake_time = _FakeTime()
    responses = [
        _streaming_response({}, status_code=503),
        _streaming_response(NOMINATIM_RESPONSE),
        _streaming_response(NOMINATIM_RESPONSE),
    ]
    _results, starts = _run_geocode_with_transport(
        fake_time, responses, ['Dallas', 'Houston']
    )
    assert len(starts) == 3
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    assert all(gap >= 1.0 for gap in gaps), f'attempt starts: {starts}'


def test_r3_retry_after_429_respects_provider_delay_and_interval(monkeypatch):
    monkeypatch.setattr(geocoding, 'MIN_UPSTREAM_INTERVAL_SECONDS', 1.0)
    fake_time = _FakeTime()
    responses = [
        _streaming_response({}, status_code=429, headers={'Retry-After': '3'}),
        _streaming_response(NOMINATIM_RESPONSE),
    ]
    results, starts = _run_geocode_with_transport(fake_time, responses, ['Dallas'])
    assert results[0][0]['city'] == 'Dallas'
    assert len(starts) == 2
    # Retry-After (3 s) dominates the 1 s interval; never earlier.
    assert starts[1] - starts[0] >= 3.0


def test_r3_cached_repeat_makes_no_upstream_attempt(monkeypatch):
    monkeypatch.setattr(geocoding, 'MIN_UPSTREAM_INTERVAL_SECONDS', 1.0)
    fake_time = _FakeTime()
    results, starts = _run_geocode_with_transport(
        fake_time, [_streaming_response(NOMINATIM_RESPONSE)], ['Dallas', 'dallas']
    )
    assert len(starts) == 1
    assert results[0] == results[1]


# --- R2: total transport deadline (F08) ---

def test_r2_streamed_download_aborted_at_total_budget():
    # Deterministic: each chunk advances the fake clock 0.1 s; the
    # 0.30 s budget must abort the download instead of consuming
    # all 20 chunks (2.0 s of fake time).
    fake_time = _FakeTime()
    deadline = http_utils.Deadline(0.30, clock=fake_time.monotonic)
    closed = {'called': False}
    remaining = {'chunks': 20}

    def slow_read1(amt=None):
        if remaining['chunks'] <= 0:
            return b''
        remaining['chunks'] -= 1
        fake_time.now += 0.1
        return b'x'

    response = Mock()
    response.status_code = 200
    response.headers = {}
    response.raw.read1 = slow_read1
    response.close = Mock(side_effect=lambda: closed.__setitem__('called', True))

    with (
        patch.object(http_utils, 'time', fake_time),
        patch('planner.http_utils.requests.request', return_value=response),
        pytest.raises(http_utils.DeadlineExceededError),
    ):
        http_utils.request_with_retries(
            'GET', 'https://example.invalid', timeout=5, deadline=deadline
        )
    assert closed['called']  # socket torn down, not left blocked
    assert fake_time.now - 1000.0 <= 0.30 + 0.1  # budget + one chunk


def test_r2_fast_response_still_materializes_body():
    fake_time = _FakeTime()
    deadline = http_utils.Deadline(5.0, clock=fake_time.monotonic)
    response = _streaming_response({'ok': True})
    with (
        patch.object(http_utils, 'time', fake_time),
        patch('planner.http_utils.requests.request', return_value=response),
    ):
        result = http_utils.request_with_retries(
            'GET', 'https://example.invalid', timeout=5, deadline=deadline
        )
    assert result.status_code == 200
    assert result._content == json.dumps({'ok': True}).encode('utf-8')


def test_r2_plan_trip_checks_budget_between_stages():
    # Local work between provider stages is budget-checked: a
    # routing stage that consumes the whole budget must surface a
    # structured deadline error, not run on into serialization.
    from planner.services import planning

    fake_time = _FakeTime()
    deadline = http_utils.Deadline(10.0, reserve_seconds=1.0, clock=fake_time.monotonic)

    def slow_routes(*args, **kwargs):
        fake_time.now += 20.0  # routing consumed more than the budget
        return [], []

    payload = {
        'origin': {'lat': 0.0, 'lon': 0.0},
        'destination': {'lat': 0.0, 'lon': 1.0},
        'departure_at': '2026-12-06T08:00:00Z',
        'load_lb': 20000,
        'sampling_interval_miles': 25,
    }
    with (
        patch.object(planning, 'Deadline', lambda *a, **k: deadline),
        patch.object(planning, 'get_routes', side_effect=slow_routes),
        pytest.raises(planning.PlanError) as excinfo,
    ):
        planning.plan_trip(payload)
    assert excinfo.value.code == 'deadline_exceeded'
    assert excinfo.value.http_status == 504


class _DripHandler(BaseHTTPRequestHandler):
    """Sends one byte every 50 ms, 20 bytes total (audit repro)."""

    def do_GET(self):
        body = b'x' * 20
        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            for byte in body:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                real_time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client aborted at its deadline — expected

    def log_message(self, *args):
        pass


def test_r2_loopback_drip_server_cancelled_within_budget(monkeypatch):
    # Real loopback transport (no external traffic): the audited
    # code returned HTTP 200 after ~0.957 s under a 0.30 s deadline
    # because the scalar timeout never fired between drips.
    monkeypatch.setenv('NO_PROXY', '127.0.0.1,localhost')
    monkeypatch.setenv('no_proxy', '127.0.0.1,localhost')
    server = ThreadingHTTPServer(('127.0.0.1', 0), _DripHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f'http://127.0.0.1:{server.server_address[1]}/drip'
        deadline = http_utils.Deadline(0.30)
        started = real_time.monotonic()
        with pytest.raises(
            (http_utils.DeadlineExceededError, http_utils.requests.Timeout)
        ):
            http_utils.request_with_retries('GET', url, timeout=0.15, deadline=deadline)
        elapsed = real_time.monotonic() - started
    finally:
        server.shutdown()
        server.server_close()
    # Budget 0.30 s + documented scheduling tolerance; the broken
    # behavior took ~0.96 s and returned success.
    assert elapsed < 0.30 + 0.5, f'drip download ran {elapsed:.3f} s'
    assert elapsed < 0.9
