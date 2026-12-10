"""One call to Slack's Web API, and Slack's errors as ours.

Slack answers HTTP 200 with `ok: false` when something fails. Nothing Slack
sends back is ever put in an error message.
"""

from __future__ import annotations

import httpx

from connector_service.core.errors import ConnectorError

BASE_URL = "https://slack.com/api/"
TIMEOUT_SECONDS = 15

# Slack error -> (our code, message). Anything else is PROVIDER_ERROR.
_ERRORS = {
    "ratelimited": ("RATE_LIMITED", "Slack is limiting requests. Try again shortly"),
    "invalid_auth": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "token_revoked": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "token_expired": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "account_inactive": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "invalid_refresh_token": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "invalid_code": ("INVALID_INPUT", "The Slack sign-in code was not accepted"),
    "code_already_used": ("INVALID_INPUT", "The Slack sign-in code was already used"),
    "bad_client_secret": ("INTERNAL_ERROR", "The Slack app settings are wrong"),
    "invalid_client_id": ("INTERNAL_ERROR", "The Slack app settings are wrong"),
    "bad_redirect_uri": ("INTERNAL_ERROR", "The Slack app settings are wrong"),
    "not_authed": ("NEEDS_RECONNECT", "Reconnect Slack"),
    "channel_not_found": ("NOT_FOUND", "Channel not found"),
    "users_not_found": ("NOT_FOUND", "User not found"),
    "not_in_channel": ("FORBIDDEN", "Invite the app to this channel first"),
    "is_archived": ("FORBIDDEN", "This channel is archived"),
    "missing_scope": ("FORBIDDEN", "The Slack app lacks a permission it needs"),
    "msg_too_long": ("INVALID_INPUT", "The message is too long"),
    "no_text": ("INVALID_INPUT", "The message is empty"),
    "invalid_cursor": ("INVALID_INPUT", "Unknown page token"),
    "invalid_limit": ("INVALID_INPUT", "limit was not accepted"),
}
# Slack's own faults: the request may or may not have been carried out.
_SLACK_FAULTS = ("internal_error", "fatal_error", "service_unavailable", "request_timeout")


def _unclear(writes: bool, message: str, retryable: bool) -> ConnectorError:
    """A failure after which we can't tell what Slack did."""
    if writes:
        return ConnectorError(
            "OUTCOME_UNKNOWN", f"{message}. It may have been sent: check before trying again"
        )
    return ConnectorError("PROVIDER_ERROR", message, retryable)


async def call_slack(
    method: str,
    *,
    data: dict | None = None,
    token: str | None = None,
    writes: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        # A new client each time: async clients are not reused between requests.
        async with httpx.AsyncClient(
            base_url=BASE_URL, timeout=TIMEOUT_SECONDS, transport=transport
        ) as client:
            response = await client.post(method, data=data or {}, headers=headers)
    except (httpx.ConnectError, httpx.ConnectTimeout):  # the request never left
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Slack", retryable=True) from None
    except httpx.HTTPError:
        raise _unclear(writes, "Slack did not answer", True) from None

    if response.status_code == 429:
        from connector_service.core.rate_limit import rate_limited

        raise rate_limited(_ERRORS["ratelimited"][1], response)
    server_fault = response.status_code >= 500
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise _unclear(writes, "Unexpected answer from Slack", server_fault)
    if body.get("ok") is not True:
        error = body.get("error")
        known = _ERRORS.get(error) if isinstance(error, str) else None
        if known:
            if known[0] == "RATE_LIMITED":
                from connector_service.core.rate_limit import rate_limited

                raise rate_limited(known[1], response)
            raise ConnectorError(*known)
        if server_fault or error in _SLACK_FAULTS:
            raise _unclear(writes, "Slack had a problem", True)
        raise ConnectorError("PROVIDER_ERROR", "Slack refused the request")
    return body
