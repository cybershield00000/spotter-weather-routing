# RouteShield — single-container deployment (Hugging Face Spaces, Docker SDK)
#
# One container serves BOTH the React frontend and the Django API from
# the same origin (WhiteNoise serves the built frontend), so no CORS
# or separate frontend host is needed. HF Spaces free CPU needs no
# credit card. See docs/HF_DEPLOY.md for the exact owner steps.
#
# Secrets: NO real secret values are baked into this image.
# DJANGO_SECRET_KEY (required) and ROUTING_API_KEY (optional) come
# from the Space's Secrets settings at runtime. Django refuses to
# start in production without a real DJANGO_SECRET_KEY.

# ---- Stage 1: build the React frontend ----
FROM node:24-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
# Empty base URL = same-origin relative API calls (/api/v1/...).
ENV VITE_API_BASE_URL=""
RUN npm run build

# ---- Stage 2: Python runtime ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Non-root user (uid 1000, as Hugging Face Spaces expects).
RUN useradd -m -u 1000 user
USER user
WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --user -r /app/backend/requirements.txt
ENV PATH="/home/user/.local/bin:$PATH"

COPY backend/ /app/backend/
# Built frontend; Django/WhiteNoise serves it from FRONTEND_DIST.
COPY --from=frontend-build /build/frontend/dist /app/backend/frontend_dist

WORKDIR /app/backend
ENV DJANGO_DEBUG=false \
    DJANGO_ALLOWED_HOSTS=.hf.space,localhost,127.0.0.1 \
    CSRF_TRUSTED_ORIGINS=https://*.hf.space \
    FRONTEND_DIST=/app/backend/frontend_dist

# Collect Django static assets (admin etc.) at build time. No secret
# needed: collectstatic runs with DEBUG=false only if a key exists,
# so use a throwaway build-only key that never ships at runtime.
RUN DJANGO_SECRET_KEY=build-only-not-a-real-secret python manage.py collectstatic --noinput

EXPOSE 7860
# Migrate (sqlite, ephemeral) then serve on the HF Spaces port.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:7860 --workers 2 --timeout 120"]
