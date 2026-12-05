"""Regression tests for the post-R2 live geocoding outage.

Root cause: ``_request_once`` consumed the body with a bare
``response.raw.read1(65536)``. requests sets
``raw.decode_content = False`` (it decodes via
``iter_content``/``raw.stream`` instead), so ``read1`` returned
the *encoded* wire bytes. Every gzip body (Nominatim,
Open-Meteo, OSRM/ORS) arrived as ``\\x1f\\x8b...`` and
``response.json()`` failed — live: "Geocoding provider returned
invalid JSON." The mocked-``read1`` unit tests could not see
this, so these tests use a real loopback HTTP server and the
real requests/urllib3 stack.
"""

import gzip
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from planner import http_utils
from planner.routing import geocoding

NOMINATIM_PAYLOAD = [
    {
        'display_name': 'Dallas, Dallas County, Texas, United States',
        'lat': '32.7762719',
        'lon': '-96.7968559',
        'address': {'city': 'Dallas', 'state': 'Texas', 'country': 'United States'},
    }
]
JSON_BODY = json.dumps(NOMINATIM_PAYLOAD).encode('utf-8')
GZIP_BODY = gzip.compress(JSON_BODY)


def _serve(handler_class):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_class)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f'http://127.0.0.1:{server.server_address[1]}'


class _GzipHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Content-Length', str(len(GZIP_BODY)))
        self.end_headers()
        self.wfile.write(GZIP_BODY)

    def log_message(self, *args):
        pass


class _ChunkedGzipHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Encoding', 'gzip')
        self.send_header('Transfer-Encoding', 'chunked')
        self.end_headers()
        for i in range(0, len(GZIP_BODY), 16):
            chunk = GZIP_BODY[i:i + 16]
            self.wfile.write(f'{len(chunk):X}\r\n'.encode() + chunk + b'\r\n')
        self.wfile.write(b'0\r\n\r\n')

    def log_message(self, *args):
        pass


class _DripHandler(BaseHTTPRequestHandler):
    """One byte every 50 ms — defeats idle-gap timeouts (R2)."""

    def do_GET(self):
        body = b'x' * 40  # ~2 s of drip
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        try:
            for byte in body:
                self.wfile.write(bytes([byte]))
                self.wfile.flush()
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            pass  # client tore the socket down at the deadline

    def log_message(self, *args):
        pass


def test_gzip_json_decodes_through_real_helper():
    server, base = _serve(_GzipHandler)
    try:
        response = http_utils.request_with_retries(
            'GET', f'{base}/search', timeout=10
        )
    finally:
        server.shutdown()
    assert response.status_code == 200
    assert response.content == JSON_BODY
    assert response.json() == NOMINATIM_PAYLOAD


def test_chunked_gzip_json_decodes_through_real_helper():
    server, base = _serve(_ChunkedGzipHandler)
    try:
        response = http_utils.request_with_retries(
            'GET', f'{base}/search', timeout=10
        )
    finally:
        server.shutdown()
    assert response.status_code == 200
    assert response.content == JSON_BODY
    assert response.json() == NOMINATIM_PAYLOAD


def test_slow_drip_still_aborted_at_total_budget_real_transport():
    server, base = _serve(_DripHandler)
    deadline = http_utils.Deadline(0.30)
    started = time.monotonic()
    try:
        with pytest.raises(
            (http_utils.DeadlineExceededError, requests.Timeout)
        ):
            http_utils.request_with_retries(
                'GET', f'{base}/slow', timeout=5, max_retries=0,
                deadline=deadline,
            )
        # Measure before shutdown(): its 0.5 s poll interval is not
        # cancellation latency.
        elapsed = time.monotonic() - started
    finally:
        server.shutdown()
    # Full drip would take ~2 s; the total budget must cut it off
    # within budget + a small scheduling margin (T1 tightened this
    # from < 1.0, which passed late cancellations).
    assert elapsed < 0.45


def test_geocode_happy_path_returns_candidates(monkeypatch):
    server, base = _serve(_GzipHandler)
    monkeypatch.setattr(geocoding, 'NOMINATIM_URL', f'{base}/search')
    try:
        candidates = geocoding.geocode('Dallas', limit=3)
    finally:
        server.shutdown()
    assert len(candidates) == 1
    assert candidates[0]['city'] == 'Dallas'
    assert candidates[0]['lat'] == pytest.approx(32.7762719)
    assert candidates[0]['lon'] == pytest.approx(-96.7968559)
