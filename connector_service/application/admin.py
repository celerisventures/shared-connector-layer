"""Cross-product admin views for CelerisBridge. No tenant/reference fields."""

from __future__ import annotations

from connector_service.config.registry import CONNECTORS
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.ports.metadata_store_service import MetadataStoreService

CONNECTOR_NAMES = {
    "slack": "Slack",
    "teams": "Microsoft Teams",
    "gmail": "Gmail",
    "outlook": "Outlook",
    "hubspot": "HubSpot",
    "salesforce": "Salesforce",
    "gcalendar": "Google Calendar",
    "gdrive": "Google Drive",
    "jira": "Jira",
    "whatsapp": "WhatsApp",
}


async def usage_summary(*, settings: Settings, store: MetadataStoreService) -> dict:
    """Products with ≥1 live connection per catalog connector. No references.

    Includes both `connected` and `needs_attention` so Bridge can surface
    accounts that exist but require reconnect. `disconnected` is omitted.
    """
    connected: dict[str, dict[str, int]] = {cid: {} for cid in CONNECTORS}
    attention: dict[str, dict[str, int]] = {cid: {} for cid in CONNECTORS}
    for product_id, _ in settings.products:
        for connection in await store.list_connections(Scope(product_id)):
            if connection.connector not in connected:
                continue
            if connection.status == "connected":
                by_product = connected[connection.connector]
                by_product[product_id] = by_product.get(product_id, 0) + 1
            elif connection.status == "needs_attention":
                by_product = attention[connection.connector]
                by_product[product_id] = by_product.get(product_id, 0) + 1

    connectors = []
    for connector_id in CONNECTORS:
        product_ids = sorted(
            set(connected[connector_id]) | set(attention[connector_id])
        )
        products = [
            {
                "id": product_id,
                "connectedCount": connected[connector_id].get(product_id, 0),
                "needsAttentionCount": attention[connector_id].get(product_id, 0),
            }
            for product_id in product_ids
        ]
        connectors.append(
            {
                "id": connector_id,
                "name": CONNECTOR_NAMES.get(connector_id, connector_id),
                "products": products,
            }
        )
    return {"connectors": connectors}


def list_products(settings: Settings) -> dict:
    return {"products": [{"id": product_id} for product_id, _ in settings.products]}


def integration_status(settings: Settings) -> dict:
    """Whether OAuth/app credentials are present — never the values."""

    def both(client_id: str, client_secret: str) -> bool:
        return bool(client_id.strip()) and bool(client_secret.strip())

    integrations = [
        {"id": "slack", "configured": both(settings.slack_client_id, settings.slack_client_secret)},
        {"id": "jira", "configured": both(settings.jira_client_id, settings.jira_client_secret)},
        {"id": "google", "configured": both(settings.google_client_id, settings.google_client_secret)},
        {
            "id": "microsoft",
            "configured": both(settings.microsoft_client_id, settings.microsoft_client_secret),
        },
        {
            "id": "hubspot",
            "configured": both(settings.hubspot_client_id, settings.hubspot_client_secret),
        },
        {
            "id": "salesforce",
            "configured": both(settings.salesforce_client_id, settings.salesforce_client_secret),
        },
        {
            "id": "whatsapp",
            "configured": bool(settings.matrix_homeserver_url.strip())
            and bool(settings.matrix_bot_access_token.strip())
            and bool(settings.mautrix_provisioning_secret.strip()),
        },
    ]
    return {"integrations": integrations}


def public_variables(settings: Settings) -> dict:
    webhook_urls = {
        product_id: bool(settings.webhook_for(product_id))
        for product_id, _ in settings.products
    }
    return {
        "APP_ENV": settings.app_env,
        "PUBLIC_BASE_URL": settings.public_base_url,
        "USE_FAKE_ADAPTERS": settings.use_fake_adapters,
        "ALLOWED_RETURN_URLS": list(settings.allowed_return_urls),
        "WEBHOOK_URL_SET": webhook_urls,
    }
