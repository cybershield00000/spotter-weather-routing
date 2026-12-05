"""Vercel Python runtime entrypoint.

Exposes the Django WSGI application as `app` (Vercel's Python runtime
looks for a WSGI/ASGI callable named `app`, `application`, or
`handler`). The Django project lives in `backend/`, so add it to
sys.path before importing.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'backend'))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
# Use keyed place search in this serverless deployment. The local
# development default is resolved separately by the geocoding module.
os.environ.setdefault('GEOCODING_PROVIDER', 'ors')

from config.wsgi import application as app  # noqa: E402

__all__ = ['app']
