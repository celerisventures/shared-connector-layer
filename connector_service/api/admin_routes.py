"""Admin routes for CelerisBridge. Platform product secret only."""

from __future__ import annotations

from flask import Blueprint, request

from connector_service.api.auth import authenticate
from connector_service.api.responses import ok
from connector_service.application.admin import (
    integration_status,
    list_products,
    public_variables,
    usage_summary,
)
from connector_service.config.settings import Settings
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService

ADMIN_PRODUCT = "platform"


def admin_blueprint(
    settings: Settings,
    *,
    store: MetadataStoreService | None,
) -> Blueprint:
    admin = Blueprint("admin", __name__, url_prefix="/v1/admin")

    @admin.before_request
    def platform_only():
        product_id = authenticate(request, settings)
        if product_id != ADMIN_PRODUCT:
            raise ConnectorError("FORBIDDEN", "Admin routes require the platform product secret")

    def require_store() -> MetadataStoreService:
        if store is None:
            raise RuntimeError("No metadata store is set up")
        return store

    @admin.get("/usage")
    async def usage():
        return ok(await usage_summary(settings=settings, store=require_store()))

    @admin.get("/products")
    def products():
        return ok(list_products(settings))

    @admin.get("/integrations")
    def integrations():
        return ok(integration_status(settings))

    @admin.get("/variables")
    def variables():
        return ok(public_variables(settings))

    return admin
