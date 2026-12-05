# Docker / Hugging Face deployment alternative

The active configuration is [Vercel](VERCEL_DEPLOY.md). This file
describes the repository's alternative Docker path; it is not evidence
that a current Hugging Face deployment exists. Account requirements,
hardware availability and prices must be checked in the hosting account.

The root `Dockerfile` builds React and serves its output through
Django/WhiteNoise in one container on port 7860. It starts two
Gunicorn workers and runs migrations before serving. Trips are not
persisted; default SQLite and process-local caches are ephemeral.

## Configuration if choosing this path

1. Create or select a Docker Space with resources and visibility
   appropriate for reviewer access.
2. Use a separate deployment copy of this repository. The current
   root README has **no Space metadata**. Add the Space's required
   metadata to that copy, including `sdk: docker` and
   `app_port: 7860`; do not assume the existing README already has it.
3. Configure the Space's Git remote and push the intended revision.
   Keep access tokens outside the repository.
4. Add server secrets: `DJANGO_SECRET_KEY` and a
   `ROUTING_API_KEY` or separate `GEOCODING_API_KEY`. The routing
   key enables ORS HGV routes and normally also Pelias place search.
   A separate geocoding key overrides it for search.
5. The image defaults to `DJANGO_DEBUG=false`, allows `.hf.space`
   and uses same-origin API calls. Configure actual allowed hosts
   and trusted origins if using a different domain.
6. Check the build and runtime logs, then open the URL assigned by
   the hosting service. Do not infer the final hostname from the
   Space name.

The Docker runtime has multiple workers. Public Nominatim's aggregate
application limit cannot be enforced by the per-process rate gate.
Use keyed Pelias or an explicitly configured separately hosted
Nominatim endpoint; the Vercel-specific public-endpoint guard does
not cover every possible Docker host.

No API key guarantees three routes. Native and bounded via-point
requests may return fewer distinct options, and OSRM fallback uses
a car profile with no verified truck restrictions.

## Verification

Check the deployed source revision, health endpoint, explicit place
search, and a complete future-dated plan. Follow [DEMO.md](DEMO.md)
for map selection, checkpoint popups, coverage, slider and stale-result
checks. Record the actual provider names, count and recommendation
in [E2E_EVIDENCE.md](E2E_EVIDENCE.md), with any failed checks.

Sleep behavior and resource limits depend on the selected hosting
plan. The UI reports observed waiting time; a slow request alone does
not establish its cause.
