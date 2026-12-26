"""HTTP calls to model providers, with their failures turned into ConnectorErrors.

A provider's 400 says what was wrong with the request (unknown model, a
setting the model does not take), and the person building the workflow needs
that to fix it. So, unlike the other adapters, the provider's own error
*message* is passed on: only that one field, shortened, with the key removed.
Nothing else from the body is.
"""

from __future__ import annotations

import re

import httpx

from connector_service.core.errors import ConnectorError

LIST_TIMEOUT_SECONDS = 20
# A model with tools and a long answer can take a while.
COMPLETE_TIMEOUT_SECONDS = 120
MAX_MESSAGE = 300

MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def check_model_id(model: str) -> str:
    """Model ids go into URLs (Gemini), so only plain ids are let through."""
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model) or ".." in model:
        raise ConnectorError("INVALID_INPUT", "model is not a valid model id")
    return model


def api_key(credential) -> str:
    key = getattr(credential, "values", {}).get("api_key")
    if not isinstance(key, str) or not key:
        raise ConnectorError("NEEDS_RECONNECT", "Add the API key again")
    return key


def _vendor_message(response: httpx.Response, key: str) -> str:
    try:
        body = response.json()
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, list) and error:  # Gemini sometimes sends a list
        error = error[0].get("error") if isinstance(error[0], dict) else None
    message = error.get("message") if isinstance(error, dict) else None
    if not isinstance(message, str):
        return ""
    message = message.replace(key, "[redacted]") if key else message
    message = " ".join(message.split())
    return message[:MAX_MESSAGE]


async def call_llm(
    provider: str,
    method: str,
    url: str,
    *,
    key: str,
    headers: dict[str, str],
    json_body: dict | None = None,
    params: dict | None = None,
    timeout: float = LIST_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            response = await client.request(
                method, url, headers=headers, json=json_body, params=params
            )
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise ConnectorError("PROVIDER_ERROR", f"Could not reach {provider}", retryable=True) from None
    except httpx.TimeoutException:
        raise ConnectorError(
            "PROVIDER_ERROR", f"{provider} took too long to answer", retryable=True
        ) from None
    except httpx.HTTPError:
        raise ConnectorError("PROVIDER_ERROR", f"{provider} did not answer", retryable=True) from None

    status = response.status_code
    if status in (401, 403) and "models" in url and json_body is None:
        # Listing models is how a key is checked: a refusal there is the key.
        raise ConnectorError("NEEDS_RECONNECT", f"{provider} refused the API key")
    if status == 401:
        raise ConnectorError("NEEDS_RECONNECT", f"{provider} refused the API key")
    if status == 429:
        from connector_service.core.rate_limit import rate_limited

        detail = _vendor_message(response, key)
        raise rate_limited(
            f"{provider} is limiting requests or the account is out of credit"
            + (f": {detail}" if detail else ""),
            response,
        )
    if status >= 500:
        raise ConnectorError("PROVIDER_ERROR", f"{provider} had a problem", retryable=True)
    if status >= 400:
        detail = _vendor_message(response, key)
        code = "NOT_FOUND" if status == 404 else "INVALID_INPUT" if status in (400, 422) else "PROVIDER_ERROR"
        raise ConnectorError(
            code, f"{provider} refused the request" + (f": {detail}" if detail else "")
        )
    try:
        body = response.json()
    except ValueError:
        raise ConnectorError("PROVIDER_ERROR", f"Unexpected answer from {provider}") from None
    if not isinstance(body, dict):
        raise ConnectorError("PROVIDER_ERROR", f"Unexpected answer from {provider}")
    return body
