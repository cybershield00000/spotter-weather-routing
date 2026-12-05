"""Shared HTTP retry policy for external providers (task 059).

Limited retries on transient failures only: HTTP 429/500/502/503/504
and connection/timeout errors. ``Retry-After`` is respected (capped so
a hostile or broken provider cannot stall a request indefinitely).
Non-transient 4xx responses are returned immediately. After retries
are exhausted the last response is returned (for status-based
failures) or the last exception re-raised (for network failures), so
callers keep mapping failures to structured error codes (task 058).
"""

import time

import requests

MAX_RETRIES = 2  # 3 attempts total
BACKOFF_BASE_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 2.0
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})


def _retry_delay(response, attempt):
    if response is not None:
        header = response.headers.get('Retry-After') if response.headers else None
        if header:
            try:
                return min(float(header), MAX_RETRY_AFTER_SECONDS)
            except (TypeError, ValueError):
                pass
    return BACKOFF_BASE_SECONDS * (2 ** attempt)


def request_with_retries(method, url, *, timeout, max_retries=MAX_RETRIES, **kwargs):
    """requests.request with the shared transient-retry policy."""
    last_response = None
    last_exc = None
    for attempt in range(max_retries + 1):
        try:
            response = requests.request(method, url, timeout=timeout, **kwargs)
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_exc = exc
            last_response = None
        else:
            if response.status_code not in TRANSIENT_STATUSES:
                return response
            last_response = response
            last_exc = None
        if attempt < max_retries:
            time.sleep(_retry_delay(last_response, attempt))
    if last_exc is not None:
        raise last_exc
    return last_response
