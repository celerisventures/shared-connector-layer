"""Calls to the Gmail API. Vendor bodies never go into ConnectorError messages."""

from __future__ import annotations

import base64
import email.mime.multipart
import email.mime.text

import httpx

from connector_service.core.errors import ConnectorError

BASE_URL = "https://gmail.googleapis.com/gmail/v1/"
TIMEOUT_SECONDS = 20


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def refuse_header_injection(*parts: str) -> None:
    for part in parts:
        if "\n" in part or "\r" in part:
            raise ConnectorError("INVALID_INPUT", "Addresses and subject must not contain line breaks")


def build_raw_message(
    *,
    to: list[str],
    subject: str,
    text: str,
    cc: list[str] | None = None,
    bcc: list[str] | None = None,
    html: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
) -> str:
    refuse_header_injection(subject, *to, *(cc or ()), *(bcc or ()))
    if html:
        message = email.mime.multipart.MIMEMultipart("alternative")
        message.attach(email.mime.text.MIMEText(text, "plain", "utf-8"))
        message.attach(email.mime.text.MIMEText(html, "html", "utf-8"))
    else:
        message = email.mime.text.MIMEText(text, "plain", "utf-8")
    message["To"] = ", ".join(to)
    message["Subject"] = subject
    if cc:
        message["Cc"] = ", ".join(cc)
    if bcc:
        message["Bcc"] = ", ".join(bcc)
    if in_reply_to:
        refuse_header_injection(in_reply_to)
        message["In-Reply-To"] = in_reply_to
    if references:
        refuse_header_injection(references)
        message["References"] = references
    return _b64url(message.as_bytes())


async def call_gmail(
    method: str,
    *,
    token: str,
    json_body: dict | None = None,
    params: dict | None = None,
    writes: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(
            base_url=BASE_URL, timeout=TIMEOUT_SECONDS, transport=transport
        ) as client:
            if json_body is None:
                response = await client.get(method, headers=headers, params=params or {})
            else:
                response = await client.post(method, headers=headers, json=json_body, params=params)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise ConnectorError("PROVIDER_ERROR", "Could not reach Gmail", retryable=True) from None
    except httpx.HTTPError:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Gmail did not answer. It may have been sent: check before trying again",
            ) from None
        raise ConnectorError("PROVIDER_ERROR", "Gmail did not answer", retryable=True) from None

    if response.status_code == 401:
        raise ConnectorError("NEEDS_RECONNECT", "Reconnect Google")
    if response.status_code == 403:
        raise ConnectorError("FORBIDDEN", "Gmail refused this action")
    if response.status_code == 404:
        raise ConnectorError("NOT_FOUND", "Message not found")
    if response.status_code == 429:
        from connector_service.core.rate_limit import rate_limited

        raise rate_limited("Gmail is limiting requests. Try again shortly", response)
    if response.status_code >= 500:
        if writes:
            raise ConnectorError(
                "OUTCOME_UNKNOWN",
                "Gmail had a problem. It may have been sent: check before trying again",
            )
        raise ConnectorError("PROVIDER_ERROR", "Gmail had a problem", retryable=True)
    if response.status_code >= 400:
        raise ConnectorError("PROVIDER_ERROR", "Gmail refused the request")
    try:
        body = response.json()
    except ValueError:
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Gmail") from None
    if not isinstance(body, dict):
        raise ConnectorError("PROVIDER_ERROR", "Unexpected answer from Gmail")
    return body
