"""The one error type adapters and the application raise, and the agreed codes."""

from __future__ import annotations

# code -> (HTTP status, retryable by default)
ERROR_CODES: dict[str, tuple[int, bool]] = {
    "INVALID_INPUT": (400, False),
    "UNAUTHORIZED": (401, False),
    "FORBIDDEN": (403, False),
    "NOT_FOUND": (404, False),
    "NEEDS_RECONNECT": (409, False),
    "IDEMPOTENCY_CONFLICT": (409, False),
    "REQUEST_IN_PROGRESS": (409, True),
    "CURSOR_EXPIRED": (409, False),
    "RATE_LIMITED": (429, True),
    "PROVIDER_ERROR": (502, False),  # "depends": the raiser says
    "OUTCOME_UNKNOWN": (502, False),
    "INTERNAL_ERROR": (500, False),
}


class ConnectorError(Exception):
    """`message` is shown to the caller: never put a token or a vendor body in it."""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool | None = None,
        *,
        retry_after_seconds: int | None = None,
    ) -> None:
        status, default_retryable = ERROR_CODES[code]
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retryable = default_retryable if retryable is None else retryable
        # Seconds to wait before trying again (RATE_LIMITED). None = use default backoff.
        self.retry_after_seconds = retry_after_seconds
