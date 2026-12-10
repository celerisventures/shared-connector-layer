"""Where a provider sends the browser back. No product secret: `state` protects it."""

from __future__ import annotations

import logging
import re

from flask import Blueprint, redirect, request

from connector_service.application.oauth_flow import finish_session
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService


def _without_query_strings(record: logging.LogRecord) -> bool:
    """The server logs each request line, which would include sign-in codes."""
    # To the end of the request line: decoded quotes and spaces don't end the query.
    record.msg = re.sub(r"\?.*?(?= HTTP/\d|$)", "", record.getMessage(), flags=re.DOTALL)
    record.args = ()
    return True


def keep_query_strings_out_of_the_log() -> None:
    logging.getLogger("werkzeug").addFilter(_without_query_strings)  # added once only


def oauth_blueprint(
    settings: Settings,
    *,
    store: MetadataStoreService | None,
    secrets: SecretResolverService | None,
    oauth_adapters: AdapterRegistry,
) -> Blueprint:
    oauth = Blueprint("oauth", __name__, url_prefix="/v1/oauth")

    @oauth.get("/<connector>/callback")
    async def callback(connector: str):
        if store is None or secrets is None:
            raise RuntimeError("No metadata store or secret resolver is set up")
        back = await finish_session(
            settings=settings,
            store=store,
            secrets=secrets,
            oauth_adapters=oauth_adapters,
            connector=connector,
            state=request.args.get("state", ""),
            code=request.args.get("code", ""),
            provider_error=request.args.get("error", ""),
        )
        response = redirect(back)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return oauth
