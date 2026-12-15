"""Settings come from connector_service/.env and the process environment only."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
APP_ENVS = ("development", "test", "production")
_PRODUCT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_SECRET_HASH = re.compile(r"[0-9a-f]{64}")


def _products(raw: str) -> tuple[tuple[str, str], ...]:
    """`id:sha256` entries, comma-separated. The hash is of that product's secret."""
    if not raw.strip():
        raise RuntimeError("PRODUCTS must list at least one product and its secret hash")
    found: list[tuple[str, str]] = []
    ids: set[str] = set()
    hashes: set[str] = set()
    for part in raw.split(","):
        item = part.strip()
        if not item:
            continue
        product_id, separator, digest = item.partition(":")
        product_id = product_id.strip()
        digest = digest.strip().lower()
        if not separator or not _PRODUCT_ID.fullmatch(product_id) or not _SECRET_HASH.fullmatch(digest):
            raise RuntimeError("PRODUCTS entries must look like product-id:sha256")
        if product_id in ids:
            raise RuntimeError(f"PRODUCTS lists {product_id} more than once")
        if digest in hashes:
            raise RuntimeError("PRODUCTS gives two products the same secret hash")
        ids.add(product_id)
        hashes.add(digest)
        found.append((product_id, digest))
    if not found:
        raise RuntimeError("PRODUCTS must list at least one product and its secret hash")
    return tuple(found)


@dataclass(frozen=True)
class Webhook:
    url: str
    secret: str = field(repr=False)


def _webhooks(value, product_ids, app_env: str) -> tuple[tuple[str, Webhook], ...]:
    """`WEBHOOK_URL_<ID>` and `WEBHOOK_SECRET_<ID>` for each product that takes events."""
    found = []
    for product_id in product_ids:
        suffix = product_id.upper().replace("-", "_")
        url_name, secret_name = f"WEBHOOK_URL_{suffix}", f"WEBHOOK_SECRET_{suffix}"
        url, secret = value(url_name), value(secret_name)
        if not url and not secret:
            continue
        if not url or not secret:
            raise RuntimeError(f"Set both {url_name} and {secret_name}, or neither")
        if len(secret) < 32:
            raise RuntimeError(f"{secret_name} must be at least 32 characters")
        allowed = ("https://",) if app_env == "production" else ("https://", "http://")
        if not url.startswith(allowed):
            raise RuntimeError(f"{url_name} must start with {' or '.join(allowed)}")
        found.append((product_id, Webhook(url, secret)))
    return tuple(found)


@dataclass(frozen=True)
class Settings:
    app_env: str
    port: int
    use_fake_adapters: bool
    # (product id, sha256 of that product's secret). The secret selects the product.
    products: tuple[tuple[str, str], ...] = field(repr=False)
    token_encryption_key: str = field(repr=False)
    mongodb_uri: str = field(repr=False)
    mongodb_db: str
    public_base_url: str
    allowed_return_urls: tuple[str, ...]
    slack_client_id: str
    slack_client_secret: str = field(repr=False)
    google_client_id: str
    google_client_secret: str = field(repr=False)
    microsoft_client_id: str = ""
    microsoft_client_secret: str = field(default="", repr=False)
    microsoft_tenant: str = "common"
    hubspot_client_id: str = ""
    hubspot_client_secret: str = field(default="", repr=False)
    salesforce_client_id: str = ""
    salesforce_client_secret: str = field(default="", repr=False)
    jira_client_id: str = ""
    jira_client_secret: str = field(default="", repr=False)
    matrix_homeserver_url: str = ""
    matrix_server_name: str = ""
    matrix_bot_localpart: str = "connectorbot"
    matrix_bot_access_token: str = field(default="", repr=False)
    mautrix_provisioning_url: str = ""
    mautrix_provisioning_secret: str = field(default="", repr=False)
    # B10: how often the worker sweeps connections for proactive health checks.
    connections_health_interval_seconds: int = 900
    connections_health_batch: int = 50
    mail_poll_interval_seconds: int = 60
    mail_overlap_seconds: int = 86400
    # BX1: calendar / drive change polls (same delivery pipeline as mail).
    calendar_poll_interval_seconds: int = 60
    calendar_poll_lookback_seconds: int = 86400
    drive_poll_interval_seconds: int = 60
    webhooks: tuple[tuple[str, Webhook], ...] = field(default=(), repr=False)
    slack_signing_secret: str = field(default="", repr=False)
    teams_webhook_secret: str = field(default="", repr=False)
    salesforce_webhook_secret: str = field(default="", repr=False)
    crm_polling: bool = False  # the fallback for CRMs without a webhook set up

    def webhook_for(self, product_id: str) -> Webhook | None:
        return dict(self.webhooks).get(product_id)


def load_settings(env: Mapping[str, str | None] | None = None) -> Settings:
    """Raises RuntimeError for a setup that must not start.

    Secrets may be empty here; whatever needs one checks it when it is built.
    """
    if env is None:
        env = {**dotenv_values(ENV_FILE), **os.environ}

    def value(name: str, default: str = "") -> str:
        return str(env.get(name) or "").strip() or default

    app_env = value("APP_ENV")
    if app_env not in APP_ENVS:
        raise RuntimeError(f"APP_ENV must be one of: {', '.join(APP_ENVS)}")

    fakes = value("USE_FAKE_ADAPTERS", "false").lower()
    if fakes not in ("true", "false"):
        raise RuntimeError("USE_FAKE_ADAPTERS must be true or false")
    if fakes == "true" and app_env == "production":
        raise RuntimeError("USE_FAKE_ADAPTERS cannot be true in production")

    products = _products(value("PRODUCTS"))

    public_base_url = value("PUBLIC_BASE_URL").rstrip("/")
    # Google, Microsoft, Slack, HubSpot and Salesforce all refuse a plain-http
    # redirect URL away from localhost, and a product's bearer secret would
    # travel in cleartext. Empty is still allowed here: whatever needs the
    # address (OAuth, Teams watches) says so when it runs.
    if public_base_url and app_env == "production" and not public_base_url.startswith("https://"):
        raise RuntimeError("PUBLIC_BASE_URL must start with https:// in production")

    return Settings(
        webhooks=_webhooks(value, [product_id for product_id, _ in products], app_env),
        app_env=app_env,
        port=int(value("PORT", "5100")),
        use_fake_adapters=fakes == "true",
        products=products,
        token_encryption_key=value("TOKEN_ENCRYPTION_KEY"),
        mongodb_uri=value("MONGODB_URI"),
        mongodb_db=value("MONGODB_DB", "connector_service"),
        public_base_url=public_base_url,
        allowed_return_urls=tuple(
            url.strip() for url in value("ALLOWED_RETURN_URLS").split(",") if url.strip()
        ),
        slack_client_id=value("SLACK_CLIENT_ID"),
        slack_client_secret=value("SLACK_CLIENT_SECRET"),
        slack_signing_secret=value("SLACK_SIGNING_SECRET"),
        teams_webhook_secret=value("TEAMS_WEBHOOK_SECRET"),
        salesforce_webhook_secret=value("SALESFORCE_WEBHOOK_SECRET"),
        crm_polling=value("CRM_POLLING").lower() == "true",
        google_client_id=value("GOOGLE_CLIENT_ID"),
        google_client_secret=value("GOOGLE_CLIENT_SECRET"),
        microsoft_client_id=value("MICROSOFT_CLIENT_ID"),
        microsoft_client_secret=value("MICROSOFT_CLIENT_SECRET"),
        microsoft_tenant=value("MICROSOFT_TENANT", "common"),
        hubspot_client_id=value("HUBSPOT_CLIENT_ID"),
        hubspot_client_secret=value("HUBSPOT_CLIENT_SECRET"),
        salesforce_client_id=value("SALESFORCE_CLIENT_ID"),
        salesforce_client_secret=value("SALESFORCE_CLIENT_SECRET"),
        jira_client_id=value("JIRA_CLIENT_ID"),
        jira_client_secret=value("JIRA_CLIENT_SECRET"),
        matrix_homeserver_url=value("MATRIX_HOMESERVER_URL").rstrip("/"),
        matrix_server_name=value("MATRIX_SERVER_NAME"),
        matrix_bot_localpart=value("MATRIX_BOT_LOCALPART", "connectorbot"),
        matrix_bot_access_token=value("MATRIX_BOT_ACCESS_TOKEN"),
        mautrix_provisioning_url=value("MAUTRIX_PROVISIONING_URL").rstrip("/"),
        mautrix_provisioning_secret=value("MAUTRIX_PROVISIONING_SECRET"),
        connections_health_interval_seconds=max(
            60, int(value("CONNECTIONS_HEALTH_INTERVAL_SECONDS", "900"))
        ),
        connections_health_batch=max(1, int(value("CONNECTIONS_HEALTH_BATCH", "50"))),
        mail_poll_interval_seconds=max(10, int(value("MAIL_POLL_INTERVAL_SECONDS", "60"))),
        mail_overlap_seconds=max(60, int(value("MAIL_OVERLAP_SECONDS", "86400"))),
        calendar_poll_interval_seconds=max(
            10, int(value("CALENDAR_POLL_INTERVAL_SECONDS", "60"))
        ),
        calendar_poll_lookback_seconds=max(
            60, int(value("CALENDAR_POLL_LOOKBACK_SECONDS", "86400"))
        ),
        drive_poll_interval_seconds=max(10, int(value("DRIVE_POLL_INTERVAL_SECONDS", "60"))),
    )
