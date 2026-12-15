"""The two halves of connecting an account: start a session, handle the return."""

from __future__ import annotations

import base64
import hashlib
import secrets as random
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from connector_service.application.audit import record
from connector_service.config.registry import AdapterRegistry
from connector_service.config.settings import Settings
from connector_service.core.connections import Scope
from connector_service.core.errors import ConnectorError
from connector_service.ports.metadata_store_service import MetadataStoreService
from connector_service.ports.secret_resolver_service import SecretResolverService

STATE_LIFETIME_SECONDS = 600


def _redirect_uri(settings: Settings, connector: str) -> str:
    if not settings.public_base_url:
        raise ConnectorError("INTERNAL_ERROR", "PUBLIC_BASE_URL must be set")
    return f"{settings.public_base_url}/v1/oauth/{connector}/callback"


def _with_query(url: str, params: dict) -> str:
    parts = urlsplit(url)
    query = urlencode(parse_qsl(parts.query, keep_blank_values=True) + list(params.items()))
    return urlunsplit(parts._replace(query=query))


async def start_session(
    *,
    settings: Settings,
    store: MetadataStoreService,
    oauth_adapters: AdapterRegistry,
    scope: Scope,
    connector: str,
    return_url: str,
    reference: str | None = None,
    site_url: str | None = None,
) -> str:
    """Returns the address to send the user to."""
    # While fakes are on there is no sign-in: a real account would get made-up answers.
    oauth = oauth_adapters.get(connector, use_fake=settings.use_fake_adapters)
    if return_url not in settings.allowed_return_urls:  # exact match only
        raise ConnectorError("INVALID_INPUT", "returnUrl is not on the allowed list")
    redirect_uri = _redirect_uri(settings, connector)

    state = random.token_urlsafe(32)
    verifier = challenge = None
    if oauth.uses_pkce:
        verifier = random.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    await store.save_oauth_state(
        state,
        {
            "product_id": scope.product_id,
            "connector": connector,
            "return_url": return_url,
            "reference": reference,
            "site_url": site_url,
            "code_verifier": verifier,
        },
        STATE_LIFETIME_SECONDS,
    )
    return oauth.authorization_url(state, redirect_uri, challenge)


async def finish_session(
    *,
    settings: Settings,
    store: MetadataStoreService,
    secrets: SecretResolverService,
    oauth_adapters: AdapterRegistry,
    connector: str,
    state: str,
    code: str,
    provider_error: str,
) -> str:
    """Returns the product's address to send the user back to."""
    data = await store.consume_oauth_state(state) if state else None
    if data is None or data["connector"] != connector:
        # Without a good state there is no return address to trust.
        raise ConnectorError("INVALID_INPUT", "This sign-in link has expired or was already used")
    back = data["return_url"]

    if provider_error or not code:
        error = "access_denied" if provider_error == "access_denied" else "failed"
        return _with_query(back, {"status": "error", "error": error})

    try:
        oauth = oauth_adapters.get(connector, use_fake=settings.use_fake_adapters)
        site = {"site_url": data.get("site_url")} if oauth.takes_site else {}
        credential, label = await oauth.exchange_code(
            code, _redirect_uri(settings, connector), data["code_verifier"], **site
        )
    except ConnectorError as error:
        reason = getattr(error, "return_error", error.code)
        return _with_query(back, {"status": "error", "error": reason})

    scope = Scope(data["product_id"])
    connection = await store.create_connection(scope, connector, label, data.get("reference"), credential.account_id)
    try:
        await secrets.save(connection.id, credential)
    except Exception:
        await store.set_connection_status(connection.id, "disconnected", "credential not saved")
        raise
    await record(store, scope, connection.id, "connect", "ok")
    return _with_query(back, {"status": "connected", "connectionId": connection.id})
