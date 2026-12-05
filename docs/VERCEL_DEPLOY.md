# Deploying RouteShield on Vercel (Hobby — free, no credit card)

Why this path: Render requires a credit card for identity
verification (verified 2026-12-05), and Hugging Face Docker Spaces
now require a paid PRO plan. Vercel's Hobby tier is free with **no
credit card**, and one deployment serves everything from this repo:

- React frontend → static output (`frontend/dist`), CDN-served.
- Django API → Python serverless function (`api/index.py` exposes
  the WSGI app; `vercel.json` rewrites `/api/*` to it).
- Same origin: the frontend is built with `VITE_API_BASE_URL=""`,
  so it calls `/api/v1/...` on its own domain. No CORS setup needed.

## Owner steps

1. Create a free Vercel account at https://vercel.com — **sign up
   with GitHub** (account `cybershield00000`). Hobby plan, no
   payment method.
2. Dashboard → **Add New → Project** → Import the GitHub repo
   `cybershield00000/spotter-weather-routing` (grant Vercel access
   to this repo if prompted).
3. Framework preset: **Other**. The repo-root `vercel.json` already
   sets the build command (frontend build with empty API base),
   output directory (`frontend/dist`), and the `/api/*` rewrite —
   leave the defaults it fills in.
4. **Environment Variables** (Production; add to Preview too if you
   want previews to work):
   - `DJANGO_SECRET_KEY` (required) — generate a long random value,
     e.g. `python -c "import secrets; print(secrets.token_urlsafe(50))"`.
     Django refuses to start in production without it.
   - `DJANGO_DEBUG` = `false`
   - `DJANGO_ALLOWED_HOSTS` = `.vercel.app`
   - `CSRF_TRUSTED_ORIGINS` = `https://*.vercel.app`
   - `ROUTING_API_KEY` (optional) — your free OpenRouteService key
     enables the truck (driving-hgv) profile. It does **not**
     guarantee three alternatives: ORS caps alternative routes at
     ~100 km route distance, so long trips return one truck route
     supplemented by OSRM options, and the actual count varies by
     trip (shortfalls are warned in the response). Without it the
     app runs on the OSRM demo fallback (car profile, 1–2
     alternatives, honestly warned). Never commit the key.
5. Click **Deploy**. First build installs Python deps from the
   repo-root `requirements.txt` (a full copy of
   `backend/requirements.txt` — Vercel's Python runtime rejects
   `-r` include lines with `PYTHON_REQUIREMENTS_PARSE_ERROR`, so the
   root file must list every pinned package itself; keep the two
   files in sync) and builds the frontend.
6. Open the assigned URL, e.g.
   `https://spotter-weather-routing.vercel.app`.

## Verify (task 090 checklist)

- `curl https://<your-project>.vercel.app/api/v1/health/`
  → `{"status":"ok"}`
- Open the URL in a private/incognito window; header shows
  "Backend: connected" (first hit may cold-start for a few seconds).
- Run the Dallas→Denver demo (`docs/DEMO.md`): routes, cards,
  checkpoint popups, heatmap, slider all work from the public URL.
- Record the final URL in `docs/DELIVERY.md` and the tracking
  space's "hosted" deliverable.

## Serverless notes / limitations

- **Database:** the trip-planning flow is stateless. On Vercel the
  app uses sqlite in `/tmp` (the only writable path; ephemeral per
  instance) unless `DATABASE_URL` is set (`sqlite:///...` or
  `postgres://...` are parsed in `settings.py`). Django admin/auth
  data would not persist — not needed for this app.
- **Function duration:** `vercel.json` sets `maxDuration: 60` for
  the API function. That is this project's configuration, not a
  universal Hobby-plan maximum — Vercel's actual limits depend on
  runtime/plan settings (see https://vercel.com/docs/functions/limitations).
  The app's own 50 s plan budget (D17) sits under it either way.
  A plan request makes a few provider calls (routing + weather)
  and normally finishes in a few seconds; very long routes with
  many checkpoints are capped by `MAX_CHECKPOINTS_PER_ROUTE`
  (default 500).
- **Cold starts:** the first request after idle can take a few
  seconds while the Python function spins up. The frontend shows
  observable connecting/elapsed-time states with health retries
  (it does not claim a cause for the delay).
- **No background jobs / cron** — none are used by this app.
- **Static admin assets** are not served on Vercel (no
  collectstatic step); the JSON API and the React app don't need
  them. Use the Docker/Render paths if you need Django admin.
- Preview deployments get their own `*.vercel.app` URLs and need
  the same env vars set for the Preview environment.

## Files

- `vercel.json` — build/output/rewrites/function config.
- `api/index.py` — WSGI entrypoint (`app`).
- `requirements.txt` (root) — full copy of `backend/requirements.txt`
  (Vercel does not accept `-r` includes; keep the two in sync).
- `backend/config/settings.py` — `_database_config()` handles
  `DATABASE_URL` / Vercel `/tmp` sqlite / local default.
