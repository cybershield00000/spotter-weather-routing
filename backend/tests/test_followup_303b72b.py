"""Third-review follow-up regressions (commit 303b72b): T2 dedupe
geometry preservation, T1 total transport cancellation covering
headers and compressed bodies. Each test fails on the reviewed
revision and passes after the fix. All provider HTTP is served by
local loopback servers; no live quota used.
"""

import gzip
import json
import shutil
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from planner import http_utils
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


# --- T1: cancellation covers headers and compressed bodies ---
#
# Real loopback servers + the real requests/urllib3 stack, budget
# 0.30 s throughout. Cancellation must land within budget + 0.15 s
# scheduling margin (the old `elapsed < 1.0` assertion passed both
# remaining failures: slow headers at 0.77 s, slow gzip at 0.55 s).

_BUDGET = 0.30
_MARGIN_LIMIT = _BUDGET + 0.15
_JSON_BODY = json.dumps(
    [{'display_name': 'Dallas', 'lat': '32.7', 'lon': '-96.8'}]
).encode('utf-8')
_GZIP_BODY = gzip.compress(_JSON_BODY)


def _serve(handler_class, tls_context=None):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_class)
    if tls_context is not None:
        server.socket = tls_context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    scheme = 'https' if tls_context is not None else 'http'
    return server, f'{scheme}://127.0.0.1:{server.server_address[1]}'


class _SlowHeadersHandler(BaseHTTPRequestHandler):
    """Valid response whose headers drip one byte every 40 ms."""

    def do_GET(self):
        raw = (
            b'HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n'
            b'Content-Length: 2\r\n\r\nok'
        )
        try:
            for byte in raw:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.04)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

    def log_message(self, *args):
        pass


class _SlowGzipHandler(BaseHTTPRequestHandler):
    """Ordinary gzip body dripping one byte every 50 ms."""

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(_GZIP_BODY)))
        self.end_headers()
        try:
            for byte in _GZIP_BODY:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

    def log_message(self, *args):
        pass


class _NormalGzipHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(_GZIP_BODY)))
        self.end_headers()
        self.wfile.write(_GZIP_BODY)

    def log_message(self, *args):
        pass


class _ChunkedGzipHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Transfer-Encoding', 'chunked')
        self.end_headers()
        for i in range(0, len(_GZIP_BODY), 16):
            chunk = _GZIP_BODY[i:i + 16]
            self.wfile.write(f'{len(chunk):X}\r\n'.encode() + chunk + b'\r\n')
        self.wfile.write(b'0\r\n\r\n')

    def log_message(self, *args):
        pass


class _PlainDripHandler(BaseHTTPRequestHandler):
    """Uncompressed body dripping one byte every 50 ms."""

    def do_GET(self):
        body = b'x' * 40
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            for byte in body:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
            pass

    def log_message(self, *args):
        pass


def _timed_request(base, **kwargs):
    started = time.monotonic()
    try:
        response = http_utils.request_with_retries(
            'GET', f'{base}/', max_retries=0, **kwargs
        )
        return response, time.monotonic() - started, None
    except Exception as exc:
        return None, time.monotonic() - started, exc


def _assert_cancelled(response, elapsed, exc):
    # Timed out at the budget — never a late success, never an
    # unrelated instant failure.
    assert response is None
    assert isinstance(
        exc, (http_utils.DeadlineExceededError, requests.Timeout)
    ), f'unexpected exception: {exc!r}'
    assert elapsed < _MARGIN_LIMIT


def test_t1_plain_slow_body_small_attempt_cap():
    server, base = _serve(_PlainDripHandler)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=0.15, deadline=http_utils.Deadline(_BUDGET)
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


def test_t1_plain_slow_body_large_attempt_cap():
    server, base = _serve(_PlainDripHandler)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=5, deadline=http_utils.Deadline(_BUDGET)
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


def test_t1_normal_gzip_still_decodes():
    server, base = _serve(_NormalGzipHandler)
    try:
        response, elapsed, exc = _timed_request(base, timeout=5)
    finally:
        server.shutdown()
    assert response is not None
    assert response.status_code == 200
    assert response.content == _JSON_BODY
    assert elapsed < _MARGIN_LIMIT


def test_t1_chunked_gzip_still_decodes():
    server, base = _serve(_ChunkedGzipHandler)
    try:
        response, elapsed, exc = _timed_request(base, timeout=5)
    finally:
        server.shutdown()
    assert response is not None
    assert response.status_code == 200
    assert response.content == _JSON_BODY
    assert elapsed < _MARGIN_LIMIT


def test_t1_slow_headers_cancelled_at_budget():
    server, base = _serve(_SlowHeadersHandler)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=5, deadline=http_utils.Deadline(_BUDGET)
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


def test_t1_slow_gzip_cancelled_at_budget():
    server, base = _serve(_SlowGzipHandler)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=5, deadline=http_utils.Deadline(_BUDGET)
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


@pytest.fixture(scope='module')
def _tls_context(tmp_path_factory):
    """Throwaway self-signed loopback cert (generated, never stored)."""
    if shutil.which('openssl') is None:
        pytest.skip('openssl not available for TLS loopback tests')
    tmp = tmp_path_factory.mktemp('tls')
    cert = tmp / 'cert.pem'
    key = tmp / 'key.pem'
    subprocess.run(
        [
            'openssl', 'req', '-x509', '-newkey', 'rsa:2048',
            '-keyout', str(key), '-out', str(cert), '-days', '2',
            '-nodes', '-subj', '/CN=127.0.0.1',
            '-addext', 'subjectAltName=IP:127.0.0.1',
        ],
        check=True, capture_output=True,
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(cert), str(key))
    return context


def test_t1_https_slow_headers_cancelled_at_budget(_tls_context):
    server, base = _serve(_SlowHeadersHandler, tls_context=_tls_context)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=5, deadline=http_utils.Deadline(_BUDGET),
            verify=False,
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


def test_t1_https_slow_gzip_cancelled_at_budget(_tls_context):
    server, base = _serve(_SlowGzipHandler, tls_context=_tls_context)
    try:
        response, elapsed, exc = _timed_request(
            base, timeout=5, deadline=http_utils.Deadline(_BUDGET),
            verify=False,
        )
    finally:
        server.shutdown()
    _assert_cancelled(response, elapsed, exc)


def test_t1_https_normal_gzip_still_decodes(_tls_context):
    server, base = _serve(_NormalGzipHandler, tls_context=_tls_context)
    try:
        response, elapsed, exc = _timed_request(base, timeout=5, verify=False)
    finally:
        server.shutdown()
    assert response is not None
    assert response.status_code == 200
    assert response.content == _JSON_BODY
    assert elapsed < _MARGIN_LIMIT
