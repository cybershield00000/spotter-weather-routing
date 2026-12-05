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

T1 — cancellation must also cover headers and compressed reads:

- The third review showed two gaps in the R2 mechanism:
  ``requests.request(stream=True)`` still blocks until response
  headers complete (a header dripping one byte per 40 ms returned
  at 0.77 s against a 0.30 s budget), and
  ``raw.read1(decode_content=True)`` can loop internally until the
  gzip decoder yields output (slow gzip returned at 0.55 s). Clock
  checks between reads cannot interrupt either blocked call.
- Each attempt now (a) registers its connected socket — via
  one-time wrappers on urllib3's ``HTTPConnection.connect`` /
  ``HTTPSConnection.connect``, active only while a per-attempt
  registry is set in a context variable — and starts a watchdog
  thread that ``shutdown()``s the registered sockets when the
  attempt budget expires, which interrupts a blocked header or
  body read in the calling thread; and (b) reads the *encoded*
  body with ``read1(decode_content=False)`` (one socket read per
  call, clock-checked) and decompresses gzip/deflate itself, so
  no decoder-internal loop can outrun the clock either. The
  watchdog is the backstop for every phase after connect;
  connect itself stays bounded by the socket timeout
  (= attempt budget). Retry-After handling is unchanged.
"""

import contextvars
import math
import socket
import threading
import time
import zlib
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


# --- T1: socket registration for watchdog cancellation ---
#
# The watchdog needs a handle on the attempt's socket while the
# calling thread is blocked inside requests/urllib3 (header parse
# or a decoder-internal read loop). urllib3 connection ``connect``
# methods are wrapped once: after a successful connect they add
# ``self.sock`` — the final socket, i.e. the SSLSocket for HTTPS,
# which owns the fd after TLS wrap (the pre-wrap socket object is
# detached and useless for shutdown) — to a per-attempt registry
# held in a context variable. With no registry set the wrappers
# are transparent, so unrelated urllib3 use is unaffected. The
# registry is per-attempt and set in the calling thread, which is
# the thread that runs the request, so concurrent attempts each
# register into their own set.

_socket_registry_var = contextvars.ContextVar(
    'http_utils_socket_registry', default=None
)
_socket_registration_lock = threading.Lock()
_socket_registration_installed = False


def _install_socket_registration():
    global _socket_registration_installed
    if _socket_registration_installed:
        return
    with _socket_registration_lock:
        if _socket_registration_installed:
            return
        _socket_registration_installed = True
        try:
            from urllib3.connection import HTTPConnection, HTTPSConnection
        except Exception:
            return

        def _wrap(original_connect):
            def connect(self):
                original_connect(self)
                registry = _socket_registry_var.get()
                sock = getattr(self, 'sock', None)
                if registry is not None and sock is not None:
                    registry.add(sock)

            return connect

        HTTPConnection.connect = _wrap(HTTPConnection.connect)
        HTTPSConnection.connect = _wrap(HTTPSConnection.connect)


def _start_watchdog(registry, total_seconds):
    """Daemon thread that shuts down registered sockets at budget.

    ``shutdown()`` (not ``close()``) is what interrupts a blocked
    recv in another thread: the read returns/raises immediately
    instead of waiting for more trickling bytes. Returns the stop
    event; setting it disarms the watchdog.
    """
    stop = threading.Event()
    if total_seconds is None or total_seconds <= 0:
        return stop

    def _watchdog():
        if not stop.wait(timeout=total_seconds):
            for sock in list(registry):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except (OSError, ValueError):
                    pass

    threading.Thread(
        target=_watchdog, daemon=True, name='http-deadline-watchdog'
    ).start()
    return stop


def _decompressor_for(response):
    """zlib decompressor for gzip/deflate bodies, else None (T1).

    ``wbits=47`` auto-detects the zlib/gzip header. Encodings we
    do not decompress ourselves (identity, or anything unexpected)
    return None and the caller falls back to urllib3 decoding —
    still bounded by the watchdog.
    """
    headers = getattr(response, 'headers', None) or {}
    encoding = str(headers.get('Content-Encoding') or 'identity').strip().lower()
    if encoding in ('gzip', 'deflate'):
        return zlib.decompressobj(47)
    return None


def _decompress_chunk(decompressor, chunk):
    """Decompress one encoded chunk, handling multi-member gzip."""
    try:
        output = decompressor.decompress(chunk)
        while decompressor.eof and decompressor.unused_data:
            rest = decompressor.unused_data
            decompressor = zlib.decompressobj(47)
            output += decompressor.decompress(rest)
        return output, decompressor
    except zlib.error as exc:
        raise requests.exceptions.ContentDecodingError(exc) from exc


def _request_once(method, url, *, total_seconds, clock, **kwargs):
    """One HTTP attempt bounded by a TOTAL transport deadline.

    The scalar ``requests`` timeout still caps connect/idle gaps,
    but the binding limit is ``total_seconds`` of monotonic time
    covering connect, headers AND body download (R2 + T1):

    - A watchdog thread shuts down the attempt's registered
      sockets when the budget expires, interrupting a read blocked
      in header parsing or inside urllib3 — phases the calling
      thread cannot clock-check because control has not returned.
    - The body is consumed with ``raw.read1(decode_content=False)``
      — one underlying socket read per call, clock-checked as data
      arrives — and gzip/deflate bodies are decompressed here, so
      no decoder-internal loop can outrun the clock either (the
      post-R2 live regression was the opposite bug: a bare
      ``read1`` returned *encoded* bytes because requests sets
      ``raw.decode_content = False``; decoding is now explicit).

    The materialized body is stored on the response so
    ``.content``/``.json()`` keep working after the stream closes.
    urllib3 decode/transport errors are mapped to the same
    requests exceptions ``iter_content`` raises, so callers'
    structured error handling keeps working. Any failure that
    surfaces after the budget is spent (e.g. the connection error
    a watchdog shutdown produces) is reported as the deadline
    error, not as transport noise.
    """
    from urllib3.exceptions import DecodeError, ProtocolError, ReadTimeoutError

    _install_socket_registration()
    started = clock()
    registry = set()
    token = _socket_registry_var.set(registry)
    stop = _start_watchdog(registry, total_seconds)
    response = None
    try:
        response = requests.request(
            method, url, timeout=total_seconds, stream=True, **kwargs
        )
        decompressor = _decompressor_for(response)
        # Bodies we do not decompress ourselves (identity handled by
        # decompressor=None; unexpected encodings) let urllib3
        # decode — the watchdog still bounds those reads.
        headers = getattr(response, 'headers', None) or {}
        encoding = str(headers.get('Content-Encoding') or 'identity').strip().lower()
        urllib3_decode = decompressor is None and encoding not in ('', 'identity')
        chunks = []
        try:
            while True:
                if clock() - started > total_seconds:
                    raise _TransportDeadlineExceeded(
                        f'Provider response exceeded the {total_seconds:g} s '
                        'total transport budget during download.'
                    )
                try:
                    chunk = response.raw.read1(
                        65536, decode_content=urllib3_decode
                    )
                except DecodeError as exc:
                    raise requests.exceptions.ContentDecodingError(exc) from exc
                except ProtocolError as exc:
                    raise requests.exceptions.ChunkedEncodingError(exc) from exc
                except ReadTimeoutError as exc:
                    raise requests.ConnectionError(exc) from exc
                if not chunk:
                    break
                if decompressor is not None:
                    output, decompressor = _decompress_chunk(decompressor, chunk)
                    chunks.append(output)
                else:
                    chunks.append(chunk)
            if decompressor is not None:
                try:
                    chunks.append(decompressor.flush())
                except zlib.error as exc:
                    raise requests.exceptions.ContentDecodingError(exc) from exc
            if clock() - started > total_seconds:
                raise _TransportDeadlineExceeded(
                    f'Provider response exceeded the {total_seconds:g} s '
                    'total transport budget during download.'
                )
        finally:
            response.close()
        response._content = b''.join(chunks)
        return response
    except _TransportDeadlineExceeded:
        raise
    except Exception as exc:
        if clock() - started > total_seconds:
            raise _TransportDeadlineExceeded(
                f'Provider response exceeded the {total_seconds:g} s '
                'total transport budget.'
            ) from exc
        raise
    finally:
        stop.set()
        _socket_registry_var.reset(token)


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
