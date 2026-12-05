"""Shared HTTP retry policy + end-to-end deadline (tasks 059, F08).

Limited retries on transient failures only: HTTP 429/500/502/503/504
and connection/timeout errors. Non-transient 4xx responses are
returned immediately. After retries are exhausted the last response
is returned (for status-based failures) or the last exception
re-raised (for network failures), so callers keep mapping failures
to structured error codes (task 058).

F08 — deadline + Retry-After:

- ``Deadline`` is a monotonic end-to-end budget for one plan
  request, propagated through geocoding, routing, fallback and
  weather. Each attempt's timeout and every backoff sleep are
  bounded by the remaining usable budget (total minus a reserve
  kept for serialization / sending the error response).
- ``Retry-After`` is respected in both forms (delay-seconds and
  HTTP-date, RFC 9110 §10.2.3) and is NEVER shortened. The previous
  2-second cap silently retried earlier than the provider allowed.
  If the required delay exceeds the remaining budget, a retryable
  ``DeadlineExceededError`` carrying ``retry_after_seconds`` is
  raised instead of retrying early or sleeping past the deadline.
- Negative, non-finite (inf/nan) or unparsable Retry-After values
  are rejected (treated as absent, falling back to exponential
  backoff) rather than producing a negative/zero busy-loop delay.

R2 — total transport deadline:

- A scalar ``requests`` timeout bounds connect and read *idle*
  gaps, not the whole download: a server dripping one byte every
  50 ms held a 0.30 s-budget call open for ~0.96 s in the re-audit.
  Each attempt therefore streams the body in chunks and checks a
  monotonic clock against an absolute per-attempt budget (the
  smaller of the caller's timeout cap and the deadline's usable
  budget); on expiry the response is closed immediately, which
  tears down the socket instead of leaving a blocked worker.
"""

import math
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import requests

MAX_RETRIES = 2  # 3 attempts total
BACKOFF_BASE_SECONDS = 0.5
TRANSIENT_STATUSES = frozenset({429, 500, 502, 503, 504})


class DeadlineExceededError(Exception):
    """The end-to-end budget cannot cover another attempt/delay.

    ``retry_after_seconds`` is set when a provider's Retry-After
    delay is what exceeds the budget, so callers can surface a
    retryable structured error with honest retry timing.
    """

    code = 'deadline_exceeded'

    def __init__(self, message, retry_after_seconds=None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class Deadline:
    """Monotonic budget for one request (F08).

    ``budget_seconds`` is the total wall-clock budget; the last
    ``reserve_seconds`` are kept for serialization and sending the
    response, so provider work only sees ``usable()`` time.
    """

    def __init__(self, budget_seconds, reserve_seconds=0.0, clock=None, _end=None):
        self._clock = clock
        self.reserve_seconds = float(reserve_seconds)
        self._end = _end if _end is not None else self._now() + float(budget_seconds)

    def _now(self):
        return self._clock() if self._clock is not None else time.monotonic()

    def now(self):
        """Current monotonic time on this deadline's clock."""
        return self._now()

    def remaining(self):
        """Seconds until the hard end (may be negative)."""
        return self._end - self._now()

    def usable(self):
        """Seconds available for provider work (end minus reserve)."""
        return self.remaining() - self.reserve_seconds

    def with_reserve(self, reserve_seconds):
        """Same hard end, different reserve (shares the clock)."""
        return Deadline(0, reserve_seconds=reserve_seconds, clock=self._clock, _end=self._end)

    def timeout_for(self, cap):
        """Per-attempt timeout bounded by the usable budget."""
        usable = self.usable()
        if usable <= 0:
            raise DeadlineExceededError(
                'Request deadline exceeded before the provider call could start.'
            )
        return min(float(cap), usable)

    def check(self):
        if self.usable() <= 0:
            raise DeadlineExceededError('Request deadline exceeded.')


def parse_retry_after(header, now=None):
    """Parse a Retry-After header into seconds, or None if invalid.

    Supports delay-seconds and HTTP-date. Negative, non-finite or
    unparsable values are rejected (None). An HTTP-date in the past
    means "retry now" (0.0).
    """
    if header is None:
        return None
    text = str(header).strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except (TypeError, ValueError):
        pass
    else:
        if not math.isfinite(seconds) or seconds < 0:
            return None
        return seconds
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    current = now if now is not None else datetime.now(UTC)
    delta = (moment - current).total_seconds()
    if not math.isfinite(delta):
        return None
    return max(delta, 0.0)


def _retry_delay(response, attempt):
    if response is not None:
        header = response.headers.get('Retry-After') if response.headers else None
        parsed = parse_retry_after(header)
        if parsed is not None:
            return parsed
    return BACKOFF_BASE_SECONDS * (2 ** attempt)


class _TransportDeadlineExceeded(Exception):
    """One attempt's total transport budget expired mid-download (R2)."""


def _request_once(method, url, *, total_seconds, clock, **kwargs):
    """One HTTP attempt bounded by a TOTAL transport deadline (R2).

    The scalar ``requests`` timeout still caps connect/idle gaps,
    but the binding limit is ``total_seconds`` of monotonic time
    covering connect AND body download. The body is consumed with
    ``raw.read1`` — one underlying socket read per call, so the
    clock check runs as data actually arrives instead of waiting
    for a fixed-size chunk to fill (``iter_content(8192)`` blocks
    until 8 KiB or EOF, which is exactly how a 1-byte-per-50 ms
    drip defeated the old timeout). The response is closed the
    moment the budget expires, tearing down the socket. The
    materialized body is stored on the response so
    ``.content``/``.json()`` keep working after the stream closes.

    ``decode_content=True`` is load-bearing: requests sets
    ``raw.decode_content = False`` (it decodes via
    ``iter_content``/``raw.stream`` instead), so a bare ``read1``
    returns the *encoded* wire bytes — gzip bodies from
    Nominatim/Open-Meteo/OSRM arrived as ``\\x1f\\x8b...`` and
    every ``.json()`` failed (post-R2 live regression). urllib3
    decode/transport errors are mapped to the same requests
    exceptions ``iter_content`` raises, so callers' structured
    error handling keeps working.
    """
    from urllib3.exceptions import DecodeError, ProtocolError, ReadTimeoutError

    started = clock()
    response = requests.request(
        method, url, timeout=total_seconds, stream=True, **kwargs
    )
    chunks = []
    try:
        while True:
            if clock() - started > total_seconds:
                raise _TransportDeadlineExceeded(
                    f'Provider response exceeded the {total_seconds:g} s '
                    'total transport budget during download.'
                )
            try:
                chunk = response.raw.read1(65536, decode_content=True)
            except DecodeError as exc:
                raise requests.exceptions.ContentDecodingError(exc) from exc
            except ProtocolError as exc:
                raise requests.exceptions.ChunkedEncodingError(exc) from exc
            except ReadTimeoutError as exc:
                raise requests.ConnectionError(exc) from exc
            if not chunk:
                break
            chunks.append(chunk)
        if clock() - started > total_seconds:
            raise _TransportDeadlineExceeded(
                f'Provider response exceeded the {total_seconds:g} s '
                'total transport budget during download.'
            )
    finally:
        response.close()
    response._content = b''.join(chunks)
    return response


def request_with_retries(
    method, url, *, timeout, max_retries=MAX_RETRIES, deadline=None,
    attempt_gate=None, **kwargs
):
    """requests.request with the shared transient-retry policy.

    When ``deadline`` (a ``Deadline``) is given, every attempt's
    timeout and every retry delay are bounded by its usable budget;
    a Retry-After longer than the budget raises
    ``DeadlineExceededError`` with ``retry_after_seconds`` instead
    of retrying early (F08).

    ``attempt_gate`` (R3) is an optional zero-argument callable run
    before EVERY upstream attempt — first tries and retries alike —
    so callers can enforce per-attempt controls such as a provider
    rate limit that internal retries must not bypass. The gate may
    sleep to space attempts and may raise ``DeadlineExceededError``
    to abort before an attempt that cannot be scheduled in budget.
    """
    last_response = None
    last_exc = None
    clock = deadline.now if deadline is not None else time.monotonic
    for attempt in range(max_retries + 1):
        if attempt_gate is not None:
            attempt_gate()
        effective_timeout = deadline.timeout_for(timeout) if deadline is not None else timeout
        try:
            response = _request_once(
                method, url, total_seconds=effective_timeout, clock=clock, **kwargs
            )
        except _TransportDeadlineExceeded as exc:
            # R2: the attempt's total transport budget expired. If
            # the end-to-end deadline is also exhausted there is no
            # room to retry — surface the structured deadline error.
            # Otherwise it is a retryable timeout like any other.
            if deadline is not None and deadline.usable() <= 0:
                raise DeadlineExceededError(str(exc)) from exc
            last_exc = requests.Timeout(str(exc))
            last_response = None
        except (requests.Timeout, requests.ConnectionError) as exc:
            last_exc = exc
            last_response = None
        else:
            if response.status_code not in TRANSIENT_STATUSES:
                return response
            last_response = response
            last_exc = None
        if attempt < max_retries:
            delay = _retry_delay(last_response, attempt)
            if deadline is not None:
                usable = deadline.usable()
                if delay > usable:
                    raise DeadlineExceededError(
                        'Provider asked to retry after '
                        f'{delay:g} s, which exceeds the remaining request '
                        'budget; not retrying early.',
                        retry_after_seconds=delay,
                    )
                if usable <= 0:
                    raise DeadlineExceededError('Request deadline exceeded.')
            time.sleep(delay)
    if last_exc is not None:
        raise last_exc
    return last_response
