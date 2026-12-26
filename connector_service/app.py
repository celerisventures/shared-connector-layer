"""Starts Flask, nothing more. Run from the repository root:

    python -m connector_service.app
"""

from __future__ import annotations

from flask import Flask, request

from connector_service.api.admin_routes import admin_blueprint
from connector_service.api.chat.webhooks import chat_webhook_blueprint
from connector_service.api.crm.webhooks import crm_webhook_blueprint
from connector_service.api.issues.webhooks import issues_webhook_blueprint
from connector_service.api.oauth_routes import keep_query_strings_out_of_the_log, oauth_blueprint
from connector_service.api.responses import ok, register_error_handlers
from connector_service.api.routes import v1_blueprint
from connector_service.application import (  # noqa: F401  (registers)
    calendar_actions,
    chat_actions,
    crm_actions,
    drive_actions,
    email_actions,
    issue_actions,
    llm_actions,
    whatsapp_actions,
)
from connector_service.application.actions import ActionRegistry
from connector_service.application.actions import actions as default_actions
from connector_service.config.registry import AdapterRegistry
from connector_service.config.registry import adapters as default_adapters
from connector_service.config.registry import oauth_adapters as default_oauth_adapters
from connector_service.config.registry import bridge_adapters as default_bridge_adapters
from connector_service.config.registry import raw_adapters as default_raw_adapters
from connector_service.config.settings import Settings, load_settings
from connector_service.config.wiring import build_services
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService
from connector_service.ports.task_queue_service import TaskQueueService


def create_app(
    settings: Settings,
    *,
    store: MetadataStoreService | None = None,
    secrets: SecretResolverService | None = None,
    adapters: AdapterRegistry = default_adapters,
    oauth_adapters: AdapterRegistry = default_oauth_adapters,
    actions: ActionRegistry = default_actions,
    raw_adapters: AdapterRegistry = default_raw_adapters,
    bridge_adapters: AdapterRegistry = default_bridge_adapters,
    queue: TaskQueueService | None = None,
) -> Flask:
    app = Flask(__name__)
    register_error_handlers(app)
    keep_query_strings_out_of_the_log()

    @app.get("/health")
    def health():
        return ok({"status": "up"})

    @app.get("/oauth-return")
    def oauth_return():
        """Plain landing after Google OAuth — not the VoiceLink UI. Copy connectionId for API calls."""
        status = request.args.get("status", "")
        connection_id = request.args.get("connectionId", "")
        error = request.args.get("error", "")
        if status == "connected" and connection_id:
            body = (
                "<!doctype html><title>Gmail connected</title>"
                "<h1>Gmail connected</h1>"
                f"<p>connectionId: <code>{connection_id}</code></p>"
                "<p>Use this id with connector_service <code>/v1</code> email actions. "
                "This page is not VoiceLink.</p>"
            )
        else:
            body = (
                "<!doctype html><title>Gmail connect failed</title>"
                "<h1>Gmail connect failed</h1>"
                f"<p>status={status or 'unknown'} error={error or 'none'}</p>"
            )
        return body, 200, {"Content-Type": "text/html; charset=utf-8"}

    app.register_blueprint(
        v1_blueprint(
            settings,
            store=store,
            secrets=secrets,
            adapters=adapters,
            oauth_adapters=oauth_adapters,
            actions=actions,
            raw_adapters=raw_adapters,
            bridge_adapters=bridge_adapters,
        )
    )
    app.register_blueprint(
        oauth_blueprint(settings, store=store, secrets=secrets, oauth_adapters=oauth_adapters)
    )
    app.register_blueprint(chat_webhook_blueprint(settings, store=store, queue=queue))
    app.register_blueprint(crm_webhook_blueprint(settings, store=store, queue=queue))
    app.register_blueprint(issues_webhook_blueprint(settings, store=store, queue=queue))
    app.register_blueprint(admin_blueprint(settings, store=store))
    return app


def main() -> None:
    settings = load_settings()
    # Only this machine: a tunnel connects locally. load_dotenv=False stops Flask
    # picking up an .env from the folder it was started in.
    store, secrets, queue = build_services(settings)
    app = create_app(settings, store=store, secrets=secrets, queue=queue)
    app.run(host="127.0.0.1", port=settings.port, load_dotenv=False)


if __name__ == "__main__":
    main()
