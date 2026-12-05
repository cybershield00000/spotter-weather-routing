# Security Review — RouteShield (Phase 9, tasks 081–082)

This document records the Phase 9 review on 2026-12-05 and the
subsequent controls in the implementation. The secret-scan results
below are historical results from that review, not a new scan of
every later revision. Current verification is recorded with its
scope in `docs/E2E_EVIDENCE.md`.

## Controls in the implementation

- **Secrets only from the environment.** `DJANGO_SECRET_KEY`,
  `ROUTING_API_KEY` and optional `GEOCODING_API_KEY` are read from
  environment variables (`backend/config/settings.py` and
  `backend/planner/routing/`).
  The real `.env` is gitignored; the recorded Phase 9 history scan
  found no committed environment secrets. Only the example file
  belongs in Git. Provider credentials remain on the server.
- **DEBUG / ALLOWED_HOSTS are env-driven** (`DJANGO_DEBUG`,
  `DJANGO_ALLOWED_HOSTS`), defaulting to localhost-only hosts.
- **Input validation before any provider call**
  (`planner/services/planning.py`): places must be non-empty names or
  `{lat, lon}` in range (−90…90, −180…180); load must be a number
  > 0; departure must parse as ISO 8601; `departure_timezone` must be
  a valid IANA name; sampling interval is allowlisted to {10, 25, 50}.
  Failures return per-field `validation_error` responses.
- **Work bounds.** At most 500 checkpoints per route
  (`MAX_CHECKPOINTS_PER_ROUTE`); exceeding it is an explicit
  `too_many_checkpoints` error, never a silent reduction. Weather
  requests are deduplicated (4-decimal coordinate keys), chunked to
  ≤100 locations, and cached for 15 minutes. All provider HTTP has
  per-attempt timeouts and at most two retries on transient failures;
  optional via-point calls have no retries and their own attempt cap.
  A 50-second application budget bounds plan stages, with a two-second
  response reserve. `Retry-After` is never shortened: a delay that
  exceeds the remaining budget ends the attempt. Registered response
  sockets are cancelled at expiry; connect/TLS-handshake phases remain
  subject to socket timeouts rather than the watchdog. The response
  has a 4,000,000-byte size limit (`planner/http_utils.py`,
  `planner/services/planning.py`).
- **Provider addresses are server-configured.** The server calls fixed,
  env-configured provider base URLs (OSRM, OpenRouteService,
  HeiGIT Pelias, Nominatim, Open-Meteo). User input is passed exclusively as
  coordinates or URL-encoded query parameters via `requests`;
  no user-supplied URL is ever fetched. Unknown JSON fields are
  ignored (covered by `tests/test_security.py`).
- **Public geocoder deployment guard.** Public Nominatim is blocked
  when `VERCEL=1`; keyed Pelias or a separately hosted search service
  is required. Provider failures do not bypass that restriction.
  The per-process cache/rate gate is not a distributed traffic limit.
- **No stack traces leak.** API views map every failure to a
  structured `{code, message}` error; unexpected exceptions return
  a generic `internal_error` (task 058).
- **Risk logic is server-side only.** The frontend renders backend
  results and holds no credentials; provider keys never reach the
  browser.

## Issues found and fixed in Phase 9

1. **CORS was hardcoded to the Vite dev server.** A hosted frontend
   would have been blocked. Fixed: `CORS_ALLOWED_ORIGINS` is now
   env-driven (comma-separated, localhost dev origins by default);
   `CORS_ALLOW_ALL_ORIGINS` stays `False`; no credentials allowed.
   `CSRF_TRUSTED_ORIGINS` is likewise env-driven.
2. **No explicit request-size limits.** Added
   `DATA_UPLOAD_MAX_MEMORY_SIZE = 1 MB`,
   `DATA_UPLOAD_MAX_NUMBER_FIELDS = 100`, and
   `FILE_UPLOAD_MAX_MEMORY_SIZE = 1 MB` (the API accepts only small
   JSON payloads).
3. **No production HTTPS/cookie hardening.** When `DEBUG=False`:
   `SECURE_SSL_REDIRECT` (env-overridable via
   `DJANGO_SECURE_SSL_REDIRECT`), `SECURE_PROXY_SSL_HEADER` for
   the trusted hosting proxy's TLS termination, secure session/CSRF cookies, HSTS
   (1 year, subdomains, preload), `SECURE_CONTENT_TYPE_NOSNIFF`,
   `SECURE_REFERRER_POLICY=same-origin`. The health endpoint is
   exempt from the HTTPS redirect so platform health checks keep
   working; it returns only `{"status": "ok"}`.
   Verified: `manage.py check --deploy` under production-like env
   reports **no issues**; a local gunicorn smoke test confirmed
   health → 200 over HTTP, plan → 301 to HTTPS.
4. **Production could silently run with the known dev secret key.**
   Settings now raise `ImproperlyConfigured` when `DEBUG=False` and
   `DJANGO_SECRET_KEY` is empty or the development fallback value.
   Verified: the guard fires with the fallback key; production-like
   env with a real (locally generated, never printed) key passes.
5. **Non-finite load weight slipped past validation.** JSON parsers
   accept `NaN`/`Infinity` literals, and `NaN <= 0` is false, so a
   `NaN` load would have passed and silently disabled the load
   rules. Fixed: non-finite loads are rejected (the risk engine
   already treated them as Unknown — defense in depth).
6. **Unbounded place-name / geocode-query length.** Both are now
   capped at 200 characters before any provider request.
7. **Static files under gunicorn.** Added WhiteNoise (pinned in
   `requirements.txt`) + `STATIC_ROOT` so `collectstatic` output is
   served in production. The JSON API needs no static files; this
   covers Django admin assets. `backend/staticfiles/` is gitignored.

The Phase 9 security regressions are in `backend/tests/test_security.py`.
Recorded suite totals were **164 passed** after Phase 9 and 168 after
the subsequent ORS-alternatives fix. These are historical counts;
use the release's CI output for the current total.

## Repository secret scan (task 082)

Method: `git ls-files` inventory, `git check-ignore` verification,
pattern greps over tracked files and over the full history
(`git log --all -p`), filename-history checks. `gitleaks` is not
installed in this environment, so the scan is grep-based; patterns
covered private-key headers, AWS access keys, GitHub tokens,
OpenAI-style keys, Google API keys, Slack tokens, and literal
secret assignments. Only filenames/counts were inspected — no
matched values were printed.

Recorded Phase 9 result: **clean within this pattern-based scan.**

- `.env`, `*.pem`, `*.key`, `id_rsa*`, `credentials*`, `*.sqlite3`
  have **never been committed** (`git log --all` for those paths is
  empty) and none are tracked today.
- High-confidence secret patterns: **0 matches** in tracked files
  and **0 matches** across full history.
- Literal secret assignments in history: **0** (excluding the
  documented `dev-only-insecure-key` fallback string in
  `settings.py`, which is now guarded — see fix 4).
- Every `api_key` reference in code is an environment read or a
  parameter pass-through; the one test fixture uses an obvious
  dummy value.
- `.env`, `backend/.venv`, `frontend/node_modules`,
  `frontend/dist`, `backend/db.sqlite3`, `backend/staticfiles`
  are all gitignored and untracked.
- Frontend production bundle: 0 occurrences of key/secret patterns
  (three `sk-` substring hits are CSS class fragments —
  `mask-type`, `route-risk-miles`, `risk-legend` — verified in
  context).

No real secret was found by that scan. This does not establish that
later changes are free of credentials. If a credential is exposed,
revoke or rotate it before cleaning its copies from history.

## Accepted limitations (documented, not hidden)

- **Django admin is installed but unused** (scaffold default; no
  superuser exists, no business data in the database — planning is
  stateless). A real production deployment should remove the admin
  or protect it; for this assessment it exposes only a login page.
- **No application-level rate limiting.** Consumption is bounded by
  input validation, the 500-checkpoint cap, provider timeouts,
  caching, and provider-side quotas. These controls limit individual
  requests; they do not impose a global traffic limit on this public
  endpoint. Platform/API-gateway rate limiting would be needed for
  sustained or untrusted production traffic.
- **Load weight has no upper bound** beyond finiteness: it only
  feeds threshold comparisons, so large values are harmless.
- **Route distance** is provider-reported; total work per request
  is bounded by the checkpoint cap (distance ÷ interval), which
  fails loudly instead of degrading silently.
- The OSRM public demo is a fair-use service; production load
  should use OpenRouteService (task 022 key) or a self-hosted
  router. See `docs/LIMITATIONS.md`.
