# WhatsApp (mautrix) Connector Implementation Plan

> **For agentic workers:** Implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add WhatsApp to the Connector Service as a mautrix bridge connector any product can use. A product connects several phone numbers over HTTP, sends messages, and receives signed events for live text, images, files, and voice notes. The product stores what it wants. The service does not. The Meta Cloud API is not used.

**Architecture:** One Synapse homeserver and one mautrix-whatsapp process sit beside the service. Each connection is one WhatsApp linked-device login, owned by the product whose secret created it. Pairing uses the mautrix provisioning HTTP API. The worker syncs Matrix, resolves phone numbers from ghost ids or `fi.mau.receiver`, and publishes `message.received` through the existing `publish_event` path. That path already addresses `WEBHOOK_URL_<PRODUCT>` for whichever product owns the connection. Nothing in the WhatsApp code names a product, a company, a user, or a memory.

**Tech Stack:** Python 3.13, Flask, httpx, MongoDB, pytest. Bridge: `matrixdotorg/synapse` and `dock.mau.dev/mautrix/whatsapp`. No Meta SDK. No product repository is part of this pipeline.

**Repos:** This repo only (`Connector-layer`): the service, the bridge compose, and the CelerisBridge allow list. A product integrates by configuration and by calling `/v1`. It does not gain Matrix, mautrix, or provisioning code.

## This plan is not foolproof

Followed in order, the tasks make the connector behavior deterministic and covered by tests. They do not remove the risks below. Do not describe the result as foolproof.

| Residual risk | Why code cannot close it |
|---|---|
| WhatsApp disconnects or bans a linked device | mautrix speaks the WhatsApp Web protocol. A ban takes that number offline. Status becomes `needs_attention`. Other numbers stay up. |
| Synapse holds plaintext rooms and media | End-to-bridge encryption stays off. Anyone with the bot token or database can read bridged rooms. Registration on Synapse stays closed. This buffer is not a Memory and is not a product API. |
| Delivery jobs contain message text for 7 days | `publish_event` stores the event on the existing `jobs` collection. Finished jobs expire after 7 days (`KEEP_DONE_SECONDS`). This plan does not add a message collection and does not change retention for every connector. |
| The service trusts the product | A product secret can act on any connection that product owns. The product decides which of its own callers may pass a connection id. |
| Who may keep a chat is the product's rule | The service delivers every live message for that login, including every participant phone it could resolve. Filtering by tenant, user, or allow-list happens in the product's receiver, not in this service. |

## Invariants

These are the acceptance bar. A task that breaks one is not done.

1. **No memories in the connector database.** No message archive collection. Stored rows are connections, encrypted credentials, audit (action name and outcome only), idempotency hashes and send results for 24 hours, locks, and delivery jobs.
2. **No Meta Cloud API.** Do not port `whatsappService.js`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, or `WHATSAPP_VERIFY_TOKEN`.
3. **No `!wa` control plane.** Pairing, status, and logout call the provisioning API only. The management room is not read or written.
4. **One connection, one login.** `connection.account_id` is the mautrix login id. `account_label` is the digits of that phone. Logout of one connection does not log out another.
5. **Several numbers.** A product may hold many `whatsapp` connections. Events route by login id, so number A is never delivered on number B's connection.
6. **Phone identity.** `@whatsapp_<digits>:` is the number. `@whatsapp_lid-…` uses `fi.mau.receiver` on `m.bridge` / `uk.half-shot.bridge` only when the channel id is that LID. A display name is never a phone number. An unresolved sender is dropped and not published.
7. **Live traffic only.** Bridge history sync does not import old chats (`request_full_sync: false`, `max_initial_conversations: 0`). The worker does not publish events marked as backfill.
8. **Documents.** Image, file, and audio events carry an opaque `mediaId`. Bytes move only through `media.get`. Video and stickers are not published. The service does not write file bytes into Mongo.
9. **The product owns storage.** The service does not write memories, tickets, transcripts, or any other product record. Deduping what it keeps, and who inside the product may see it, is the receiver's job. The event key is `eventId`, so a replay is not delivered twice.
10. **Access is per product.** Routes require that product's Bearer secret. Another product's secret gets `NOT_FOUND` for the connection. `reference` is an opaque string the product sent at pairing. The service stores it and copies it onto the event. It does not parse it as a company, a user, or a tenant. Two products may each pair the same phone digits. Those are two logins and two event streams.

## What a product does

| Step | Call |
|---|---|
| See the tool | `GET /v1/connectors` → `whatsapp`, `type: messaging`, `auth: bridge` |
| Start pairing | `POST /v1/connections/session` with `connector`, `returnUrl`, `reference`, `phone` → `{ connectionId, pairingCode }`. Status is `needs_attention`. |
| Wait | Poll `GET /v1/connections` until that id is `connected`. |
| Receive | Signed `POST` to `WEBHOOK_URL_<PRODUCT>` (`Connector-Signature`), type `message.received`. |
| Fetch a file | `POST /v1/connections/<id>/actions/media.get` with `{ "mediaId" }`. |
| Reply | `POST /v1/connections/<id>/actions/message.send` with `{ "to", "text" }` and `Idempotency-Key`. |
| Disconnect | `DELETE /v1/connections/<id>` logs out that mautrix login. |

`returnUrl` stays on `ALLOWED_RETURN_URLS`. Bridge pairing does not redirect the browser. `reference` is whatever id the product wants echoed back (a tenant, a workspace, a user, or nothing). The service stores it and copies it onto the event. It does not interpret it.

Onboarding a product is configuration, the same as Slack or Jira. No WhatsApp code change per product.

| Setting | Example for a product named `acme` |
|---|---|
| `PRODUCTS` | `acme:<sha256 of the product secret>` |
| `ALLOWED_RETURN_URLS` | the product's return URL |
| `WEBHOOK_URL_ACME` | where signed events are posted |
| `WEBHOOK_SECRET_ACME` | the HMAC secret the product uses to verify `Connector-Signature` |

The product calls `/v1` with `Authorization: Bearer <its secret>`. Events for its connections go only to its webhook. A second product with its own secret and its own webhook never sees those events. CelerisBridge lists how many connections each product has. It does not show message contents or the product's internal ids beyond `reference`.

`auth: bridge` is a third catalog value beside `oauth` and `key`, chosen in `application/catalog.py` when a bridge adapter is registered. The session route branches on that auth kind once. No other file branches on `connector == "whatsapp"`.

## Event and actions

`message.received` data:

```json
{
  "eventId": "<matrix event id>",
  "senderPhone": "919800000000",
  "participantPhones": ["919800000000"],
  "msgtype": "text",
  "text": "hello",
  "mediaId": null,
  "mimeType": null,
  "filename": null
}
```

`msgtype` is `text`, `image`, `file`, or `audio`. `mediaId` is set for the last three. The delivery key is `eventId`, so a Matrix replay does not enqueue a second delivery.

| Action | Required | Writes | Result |
|---|---|---|---|
| `message.send` | `to`, `text` | yes | `{ "messageId", "to", "sentAt" }` |
| `media.get` | `mediaId` | no | `{ "mimeType", "filename", "contentBase64" }` |

`to` is digits, length 10 to 15. `text` is a non-empty string with a maximum of 4096 characters. `mediaId` is the opaque id from an event for this connection. Anything else is `INVALID_INPUT`. A send that times out after the bridge may have accepted it raises `OUTCOME_UNKNOWN`.

## Global constraints

- Work in this repo. Do not import a product's models, routes, or user tables. Tests use two made-up product ids (`acme` and `other`) rather than a real product name.
- Tests from the repo root: `connector_service\.venv\Scripts\python -m pytest connector_service/tests`.
- Errors are `ConnectorError` with the existing codes only. No token, provisioning secret, `mxc://` URI, homeserver host, or vendor body in a reply, log, or audit entry.
- Append lines in `config/registry.py`. Do not reorder.
- The provisioning secret and the bot token are environment variables with `repr=False`. If a provisioning secret is already committed in a bridge `config.yaml`, rotate it and remove the literal. Do not copy that value into this plan, into tests, or into a new file.
- Fake mode (`USE_FAKE_ADAPTERS=true`) never calls Synapse or mautrix.
- Bridge HTTP calls use `httpx` with a pinned base URL from settings. Tests use `httpx.MockTransport`.

## Settings

Add to `config/settings.py` and `.env.example`:

| Name | Purpose |
|---|---|
| `MATRIX_HOMESERVER_URL` | Synapse client API, for example `http://synapse:8008` |
| `MATRIX_SERVER_NAME` | Homeserver name, for example `connector.local`. Not a product name. |
| `MATRIX_BOT_ACCESS_TOKEN` | Sync and media download. `repr=False` |
| `MAUTRIX_PROVISIONING_URL` | `http://mautrix-whatsapp:29318` |
| `MAUTRIX_PROVISIONING_SECRET` | Bearer token for `/_matrix/provision`. `repr=False` |

`application/admin.py`: display name `WhatsApp`, and a Credentials row `configured` only when homeserver URL, bot token, and provisioning secret are all non-empty. Never return the values.

---

### Task 1: Types, ports, fake adapter, catalog

**Files:**

- Create: `connector_service/core/messaging.py`, `connector_service/ports/messaging_service.py`, `connector_service/ports/bridge_login_service.py`, `connector_service/adapters/whatsapp/__init__.py`, `connector_service/adapters/whatsapp/fake_whatsapp.py`, `connector_service/application/whatsapp_actions.py`, `connector_service/tests/test_fake_whatsapp_actions.py`
- Modify: `connector_service/config/registry.py`, `connector_service/app.py`, `connector_service/application/catalog.py`, `connector_service/application/connections.py`, `connector_service/application/admin.py`

**Interfaces:**

```python
# core/messaging.py
SentMessage(message_id: str, to: str, sent_at: datetime)
MediaFile(mime_type: str, filename: str, content: bytes)

# ports/messaging_service.py
class MessagingService(ABC):
    async def send_message(self, credential, to: str, text: str) -> SentMessage: ...
    async def get_media(self, credential, media_id: str) -> MediaFile: ...

# ports/bridge_login_service.py
class BridgeLoginService(ABC):
    async def start_pairing(self, phone: str) -> tuple[str, str]:
        """Returns (login_id, pairing_code)."""
    async def login_status(self, login_id: str) -> str:
        """connected, pending, or logged_out."""
    async def logout(self, login_id: str) -> None: ...
```

Register a bridge-adapter registry the same way `oauth_adapters` works. `catalog.list_connectors` returns `auth: "bridge"` when that registry has a real factory for the connector, including while fakes are off. While fakes are on, auth stays `fake`.

`FakeWhatsApp` implements both ports. `start_pairing` returns `("fake-login", "FAKE-CODE")`. `login_status` returns `connected`. `send_message` echoes a new id. `get_media` returns a tiny PNG for id `fake-media` and `NOT_FOUND` otherwise.

`create_fake_connection` for `whatsapp` stores `account_id="fake-login"`, label `919800000000`, and an `OAuthCredential` whose `account_id` is `fake-login`. The token string is `fake-whatsapp-token`.

Actions, registered for `whatsapp`:

- `message.send`, required `to` and `text`, `writes=True`
- `media.get`, required `mediaId`, `writes=False`

- [ ] **Step 1: Write failing tests.** `GET /v1/connectors` includes `whatsapp` with `type == "messaging"` and `auth == "fake"`. Both actions answer in fake mode. A bad `to` (`"++91"`, `"123"`, `""`) is `INVALID_INPUT`. `media.get` of an unknown id is `NOT_FOUND`.
- [ ] **Step 2: Implement until those tests pass.**
- [ ] **Step 3: Run the full connector test suite.**

### Task 2: Pairing session

**Files:**

- Modify: `connector_service/api/routes.py`, `connector_service/application/oauth_flow.py` or a new `connector_service/application/bridge_login.py`, `connector_service/tests/test_whatsapp_pairing.py`

`POST /v1/connections/session` when the connector's auth kind is `bridge`:

- Require `phone` as a string of 10 to 15 digits. Otherwise `INVALID_INPUT`.
- Require `returnUrl` on the allow list, same as OAuth, even though the browser is not redirected.
- `reference`, when present, is 1 to 128 characters.
- Use `FORBIDDEN` when this product already has a `connected` or `needs_attention` whatsapp connection with the same digits. A second number for the same product is allowed. The same digits for a different product are allowed: that is a second login, owned by the second product.
- Call `start_pairing`. Create the connection with `status="needs_attention"`, `account_label` the digits, `account_id` the login id. Save the credential bound to the connection id.
- Reply `{ "connectionId", "pairingCode" }`. Do not reply with `connectUrl`.
- Hold the existing connection lock for that product and phone around start and insert, so two requests cannot create two logins.

In fake mode, `start_pairing` is the fake, and the new connection is created already `connected` so tests do not poll. The pairing code is still `FAKE-CODE`.

OAuth connectors keep today's `connectUrl` response. A test for Slack session still expects `connectUrl`.

- [ ] **Step 1: Failing tests for a valid phone, a short phone, a duplicate phone for the same product, the same phone accepted for a second product, and a Slack session still returning `connectUrl`.**
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Full suite.**

### Task 3: Provisioning adapter

**Files:**

- Create: `connector_service/adapters/whatsapp/mautrix_provisioning.py`, `connector_service/tests/test_whatsapp_provisioning.py`
- Modify: `connector_service/config/registry.py`, `connector_service/config/settings.py`, `.env.example`

Real `BridgeLoginService` against `MAUTRIX_PROVISIONING_URL`:

| Method | HTTP |
|---|---|
| `start_pairing` | `POST /_matrix/provision/v3/login/start/phone` with `{ "user_id": "@connectorbot:<MATRIX_SERVER_NAME>" }`, then `POST /_matrix/provision/v3/login/step` with the phone. Read the code from the `display_and_wait` step. |
| `login_status` | `GET /_matrix/provision/v3/logins` and match `login_id`. |
| `logout` | `POST /_matrix/provision/v3/logout/<login_id>`. A missing login is success. |

Header: `Authorization: Bearer <MAUTRIX_PROVISIONING_SECRET>`. Non-success becomes `PROVIDER_ERROR` with a fixed message, not the response body. The Matrix user is the single bridge bot. Isolation is the login id, not a Matrix user per phone. Do not cache rooms by phone alone. There is no fallback that sends `!wa`.

Status mapping: mautrix `CONNECTED` → `connected`. In-progress pairing → `pending`. Absent or logged out → `logged_out`.

- [ ] **Step 1: MockTransport tests for the three methods, a non-JSON error body, and logout of an unknown id.**
- [ ] **Step 2: Implement and register the real factory.**
- [ ] **Step 3: Full suite.**

### Task 4: Worker sync and `message.received`

**Files:**

- Create: `connector_service/application/whatsapp_events.py`, `connector_service/adapters/whatsapp/matrix_sync.py`, `connector_service/tests/test_whatsapp_events.py`
- Modify: `connector_service/worker.py`

The sync loop runs in the worker, not in the Flask process. It uses `MATRIX_HOMESERVER_URL` and `MATRIX_BOT_ACCESS_TOKEN`, joins invited rooms, and ignores the bot's own events and `m.notice`.

For a room event from a sender matching `@whatsapp_`:

1. Resolve the phone (invariant 6). Cache only a number taken from the user id or from `fi.mau.receiver`. Do not cache a miss as a number.
2. Read the login id from that room's bridge state. Load connections with `find_connections("whatsapp", login_id)` whose status is `connected`. None: drop. One: `publish_event` to that connection's product. More than one: publish once per connection, the same rule Slack uses when two products linked one account. Task 2 creates a new login per connection, so two products that paired the same phone do not share a login id and do not see each other's rooms.
3. Skip the event when it is marked as bridge backfill.
4. `msgtype` `m.text` → `text`. `m.image`, `m.file`, `m.audio` → store an opaque media pointer (Matrix content URI, mime, filename, connection id) with a 24 hour expiry, and put only the new id in the event. Other types: drop.
5. `publish_event` with `event_type="message.received"` and `key=eventId`.

Participant phones are the resolved `@whatsapp_` members of the room. A member that does not resolve is omitted. Do not invent a number. If any `@whatsapp_` member was skipped, set `participantsIncomplete: true` on the event. The service still delivers the event. The product decides whether an incomplete room is stored.

The media pointer store is a new collection `media_pointers` (id, connection id, mxc, mime, filename, expires_at). It is not a message and not a file. Expired rows are deleted when read.

- [ ] **Step 1: Unit tests with a fake store and queue.** Cover: text event published once to the owning product's webhook payload, the same event id not published twice, a second product with a different login id not receiving it, LID with receiver published, LID with only a display name dropped, backfill dropped, image gets a `mediaId` and no `mxc://` in the payload, `reference` copied through unchanged, unrelated login id dropped.
- [ ] **Step 2: Implement and start the loop from `run_forever` only when the three Matrix settings are set and fakes are off.**
- [ ] **Step 3: Full suite.**

### Task 5: Send and media download

**Files:**

- Create: `connector_service/adapters/whatsapp/mautrix_messaging.py`
- Modify: `connector_service/application/whatsapp_actions.py`, `connector_service/tests/test_whatsapp_events.py`

`send_message` finds the portal for `(login_id, to)` from bridge state the worker already trusts, and sends `m.text` as the bot into that room. It does not create a room by guessing `@whatsapp_<phone>:server` when no portal exists. No portal is `NOT_FOUND`. The idempotency result is `SentMessage` only: no message text.

`get_media` loads the pointer for this connection, downloads `/_matrix/client/v1/media/download/<server>/<id>` with the bot token, and returns bytes. A pointer for another connection is `NOT_FOUND`. The HTTP URL is built from `MATRIX_HOMESERVER_URL` and the mxc parts. A caller-supplied URL is never fetched.

- [ ] **Step 1: Tests for send result shape, unknown recipient, media of another connection, and idempotent replay of `message.send`.**
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Full suite.**

### Task 6: Disconnect and health

**Files:**

- Modify: `connector_service/application/whatsapp_actions.py` (register the hook), `connector_service/application/connection_health.py`, `connector_service/application/disconnect.py` only if the hook is not already invoked, `connector_service/tests/test_whatsapp_pairing.py`

On `DELETE`, the disconnect hook calls `logout(login_id)` then the normal credential delete. A provisioning failure still deletes the local credential and returns `revoked: false`, matching Teams when revoke fails.

Health, inside the existing `_probe` path: for `whatsapp`, call `login_status`. `logged_out` raises `NEEDS_RECONNECT`. `pending` leaves status unchanged. Fake credentials return immediately, as `KeyCredential` already does.

- [ ] **Step 1: Tests.** Disconnect calls logout once. A second connection's login id is not passed. Health moves `connected` to `needs_attention` when status is `logged_out`.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Full suite.**

### Task 7: Homeserver compose

**Files:**

- Create the connector compose so the `whatsapp` profile runs Synapse on `127.0.0.1:8008` and `dock.mau.dev/mautrix/whatsapp`, with the bridge homeserver address `http://synapse:8008`.

Required bridge config:

- `request_full_sync: false`
- `max_initial_conversations: 0`
- Provisioning enabled, secret from the environment, not a committed literal
- Appservice bot `@connectorbot:<MATRIX_SERVER_NAME>`, the same user Task 3 sends to the provisioning API
- End-to-bridge encryption left off, documented in the compose comment
- Synapse registration closed

The homeserver is part of the connector deployment. Products are not given its URL, the bot token, or the provisioning secret. An older bridge stack that a product ran for itself is retired by that product when it switches to `/v1`. This plan does not edit that product's repository.

- [ ] **Step 1: Compose file and a comment that names the single homeserver.**
- [ ] **Step 2: Confirm `GET http://127.0.0.1:8008/health` from the Synapse container, and that the provisioning port answers `401` without the secret.**
- [ ] **Step 3: Rotate the provisioning secret. Confirm the old value is not in git after the change.**

### Task 8: CelerisBridge allow list

**Files:**

- Modify: `platform/server/src/connector/policy.js`, `platform/server/src/tests/tools.test.js`, `platform/client/src/tools/meta.js`, `platform/client/src/tools/meta.test.js`

Add `whatsapp` to `ALLOWED_ACTIONS` with `message.send` (`to` text required, `text` longtext required, writes) and `media.get` (`mediaId` text required, no writes). Add `TOOL_META` and the client meta entry (`WhatsApp`, `messaging`).

An action missing from this list stays `enabled: false` in the Bridge UI even though the service catalog has it.

- [ ] **Step 1: Update the catalog tests.**
- [ ] **Step 2: Implement.**
- [ ] **Step 3: `npm test` in `platform/server` and `platform/client`.**

### Task 9: Product contract

No product source tree is modified in this task. The contract is what every product implements for itself. `connector_service/application/events.py` is the reference for the signature. Document it in `connector_service/README.md` with `acme` as the example product id. Do not add a product's mappings, memory types, or policy engine to the service, and do not document WhatsApp only inside a single product's guide.

A product's receiver:

- Accepts `POST` of the JSON event on the URL it configured.
- Verifies `Connector-Signature` (`t=<unix>,v1=<hex>`, 300 second skew, SHA-256 of `timestamp + "." + body`) with its own `WEBHOOK_SECRET_<ID>`. A bad signature stores nothing.
- Reads `connectionId`, `connector`, `reference`, and `data`. `reference` is the opaque value from pairing. The product maps it to its own tenant or user. The service never does.
- Dedupes on `data.eventId`.
- Applies its own access rules using `senderPhone`, `participantPhones`, and `participantsIncomplete`. The service has already delivered the event.
- Fetches bytes with `media.get` and sends with `message.send`, using its product secret and that `connectionId`.
- Does not receive a homeserver URL, an `mxc://` URI, or a provisioning secret.

Same calls for every product. VoiceLink, Memry, or a later product differ only in what they store after the webhook and in which callers they allow to start a session.

- [ ] **Step 1: Document the contract in `connector_service/README.md`, with `acme` as the example product id.**
- [ ] **Step 2: A test product fixture with two secrets shows product `acme` cannot `GET` or `DELETE` product `other`'s whatsapp connection, and an event for `other` is not delivered to `acme`'s webhook.**

### Task 10: End-to-end checks

Run these in order. Stop on the first failure.

- [ ] Fake: `GET /v1/connectors` lists `whatsapp`. Session with phone `919800000000` returns `FAKE-CODE` and a `connected` row. A second session with the same phone is `FORBIDDEN`. A session with `919800000001` is allowed.
- [ ] Fake: `message.send` twice with the same `Idempotency-Key` returns one result. A different body with that key is `IDEMPOTENCY_CONFLICT`.
- [ ] Live, one number: provisioning returns a real code, the phone links, status becomes `connected`, and no `!wa` line is sent to the management room.
- [ ] Live: a new text message produces one signed `message.received` on the owning product's webhook, with that connection's `reference` unchanged. Replaying the same Matrix event does not enqueue a second delivery.
- [ ] Live: an LID ghost with no `fi.mau.receiver` produces no event.
- [ ] Live: product `acme` and product `other` each pair a number. Each webhook receives only its own chats. Deleting `acme`'s connection leaves `other`'s connection `connected`.
- [ ] Live: an image event carries `mediaId` and no `mxc://`. `media.get` with `acme`'s secret returns bytes. The same `mediaId` with `other`'s secret is `NOT_FOUND`. `media_pointers` holds a pointer, not a product record. Mongo has no message collection.
- [ ] `participantsIncomplete: true` is still delivered. The service does not drop it.
- [ ] Audit rows for `message.send` contain the action name and `ok` or an error code, not the text.
- [ ] No product process is configured with the Matrix bot token or the provisioning secret.

## Order

Tasks 1 through 6 are the service. Task 7 can proceed in parallel after Task 3's settings exist. Task 8 can proceed after Task 1. Task 9 waits on Tasks 2 and 4. Task 10 is last. No task waits on a product repository.

Do not enable history sync to "see if old chats import." That violates invariant 7 and would deliver a backfilled message to whichever product owns the login.
