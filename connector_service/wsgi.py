"""Entry point for gunicorn in production:

    gunicorn connector_service.wsgi:app

Same wiring as `python -m connector_service.app`, without Flask's dev server.
"""

from __future__ import annotations

from connector_service.app import create_app
from connector_service.config.settings import load_settings
from connector_service.config.wiring import build_services

settings = load_settings()
store, secrets, queue = build_services(settings)
app = create_app(settings, store=store, secrets=secrets, queue=queue)
