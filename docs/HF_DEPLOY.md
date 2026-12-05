# Deploying RouteShield on Hugging Face Spaces (no credit card)

Why this path: Render requires a credit card for identity
verification before creating any service (verified 2026-12-05).
Hugging Face Spaces' free CPU tier needs **no credit card**, and the
repo-root `Dockerfile` runs the whole app (React frontend + Django
API, same origin) in one container on port 7860.

## Owner steps

1. Create a free Hugging Face account at https://huggingface.co
   (email or GitHub sign-up; no payment method).
2. Go to https://huggingface.co/new-space and create a Space:
   - **Space name:** e.g. `routeshield`
   - **License:** MIT (or your choice)
   - **Space SDK:** Docker
   - **Hardware:** CPU basic (free)
   - **Visibility:** Public (assessors must open it without login)
3. Push this repository to the Space's git remote. The Space page
   shows its clone URL, e.g.
   `https://huggingface.co/spaces/<your-username>/routeshield`.
   From a local clone of this repo:

   ```bash
   git remote add space https://huggingface.co/spaces/<your-username>/routeshield
   git push space main
   ```

   (Authenticate with a Hugging Face access token when prompted:
   HF Settings → Access Tokens → create a token with write access.
   Never commit the token.)
4. In the Space's **Settings → Variables and secrets**, add:
   - `DJANGO_SECRET_KEY` (secret, required) — generate a long random
     value, e.g. `python -c "import secrets; print(secrets.token_urlsafe(50))"`.
     Django refuses to start in production without it.
   - `ROUTING_API_KEY` (secret, optional) — your free
     OpenRouteService key for truck-profile routes and reliable
     3 alternatives. Without it the app runs on the OSRM demo
     fallback (car profile, 1–2 alternatives, honestly warned).
   - Optionally `DJANGO_ALLOWED_HOSTS` if you use a custom domain;
     the image already allows `.hf.space`.
5. Wait for the build (Space page → Logs). First build takes a few
   minutes (frontend build + Python install).
6. Open the app at `https://<your-username>-routeshield.hf.space`
   (HF converts the Space name to lowercase with dashes).

## Verify (task 090 checklist)

- `curl https://<your-username>-routeshield.hf.space/api/v1/health/`
  → `{"status":"ok"}`
- Open the URL in a private/incognito window; header shows
  "Backend: connected".
- Run the Dallas→Denver demo (`docs/DEMO.md`): routes, cards,
  checkpoint popups, heatmap, slider all work from the public URL.
- Record the final URL in `docs/DELIVERY.md` and the tracking
  space's "hosted" deliverable.

## Notes

- Free Spaces sleep after inactivity and wake on first request
  (build/start can take a minute or two).
- The database is sqlite inside the container (ephemeral) — the app
  is stateless per request, so this is fine for the assessment.
- The YAML block at the top of `README.md` is the Space metadata
  (`sdk: docker`, `app_port: 7860`); keep it when pushing to HF.
- No secrets are baked into the image; `.env` is dockerignored and
  gitignored.
