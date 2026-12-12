# Event delivery (first half of B9)

**Why:** products must hear about changes in connected tools. This is what Slack messages (A15) will use.

**Approach:** queue a job per event on the existing task queue; a worker delivers it. Sending directly
without a queue was rejected: events would be lost while a product is down.

- Settings per product: `WEBHOOK_URL_<ID>` and `WEBHOOK_SECRET_<ID>` (ID upper-case, `-` as `_`).
  Both or neither. Secret at least 32 characters. HTTPS required in production.
- Body: `{id, type, createdAt, connectionId, connector, reference, data}`. The id is the same
  whenever the same happening is queued again, so receivers can ignore repeats.
- Header: `Connector-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">`.
- Anything but a 2xx is a failure. Redirects are not followed. 12 attempts, then dead-letter.
- `python -m connector_service.worker` delivers. A test receiver and a test sender are included.

**Not included:** VoiceLink or memry receivers, mail or Slack events.
