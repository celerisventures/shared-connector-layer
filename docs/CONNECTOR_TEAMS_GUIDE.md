# Building the Microsoft Teams connector

**For:** Dev B. **Date:** 8 December 2026.
**Start from:** the latest `connector-layer`, on a new branch.

```bash
git fetch origin
git switch -c connector/teams origin/connector-layer
```

The architecture rules in `CONNECTOR_SERVICE_PLAN.md` sections 3, 4, 7 and 8 apply: ports and adapters, `ConnectorError` codes, no tokens or vendor bodies in replies or logs, one registry, real adapters by default. Keka and HR mentions there are out of date.

---

## 1. What we are building

A `teams` connector (kind `chat`) that a product can:

1. Connect with a Microsoft work account.
2. Use for `message.send`, `channel.list`, `user.findByEmail` (same actions as Slack).
3. Tell to `channel.watch` / `channel.unwatch` a channel, and list them with `channel.watched`.
4. Receive `message.received` events for watched channels, through the existing signed delivery.

**Not in this round:** private and group chats, sending replies, edit/delete events, catching up on messages missed during an outage, bots, passthrough, any product UI.

## 2. How it differs from Slack

| | Slack | Teams |
|---|---|---|
| Events | App-wide, set once in the dashboard | One Graph **subscription per channel**, created by our code |
| Expiry | None | At most 4,320 minutes (3 days). We renew |
| Notification content | The whole message | Only IDs. We fetch the message |
| Time to answer | 3 s | 3 s (10 s for the validation handshake) |
| Messages we send | Appear as the bot, filtered out | Appear as the **connected user** |

Read before coding: `application/slack_events.py`, `api/webhook_routes.py`, `adapters/email/microsoft_oauth.py`, `adapters/email/outlook_api.py`, `worker.py`, `application/run_action.py`.

## 3. Before coding: Microsoft setup

**You need a Microsoft 365 work tenant with Teams.** Personal accounts do not work for channel messages. Confirm you have one, with an admin, before starting.

In the Entra app already used for Outlook:

- Add the redirect URI `<PUBLIC_BASE_URL>/v1/oauth/teams/callback`.
- Add these **delegated** Graph permissions:

| Permission | For |
|---|---|
| `User.Read`, `offline_access`, `openid`, `profile`, `email` | Sign-in |
| `User.ReadBasic.All` | Find a user by email |
| `Team.ReadBasic.All`, `Channel.ReadBasic.All` | List channels |
| `ChannelMessage.Send` | Send |
| `ChannelMessage.Read.All` | Read messages and subscribe |

Check the "Admin consent required" column in the portal. Expect it for `ChannelMessage.Read.All`, and have the admin grant it.

New setting: `TEAMS_WEBHOOK_SECRET` (random, at least 32 characters). Add it to `config/settings.py` (`repr=False`) and `.env.example`. `PUBLIC_BASE_URL` must be a public HTTPS address (your own ngrok for local work).

## 4. Design

### 4.1 Channel IDs

A channel is a team ID plus a channel ID. `target` is `"<teamId>/<channelId>"` everywhere.

**Validate it before putting it in a URL:** exactly one `/`, team ID a GUID, channel ID matching `19:[A-Za-z0-9_\-]+@thread\.(tacv2|skype)`. Otherwise `INVALID_INPUT`. Widen the pattern only if a real channel ID fails it.

### 4.2 Sign-in

Reuse `MicrosoftOAuth` with a new `TEAMS_SCOPES` tuple. One change to that class: set `account_id` to the tenant ID, read from the `tid` claim of the `id_token` in the code-exchange response (it comes straight from Microsoft's token endpoint, so decoding it is enough). This also fills it for Outlook; run Outlook's tests.

If `MICROSOFT_TENANT` is `common`, use `organizations` for Teams.

`revoke` already raises, so disconnect reports `revoked: false`. That is expected.

### 4.3 Adapter and port

`adapters/chat/teams_chat.py` implements `ChatService`, plus a new port in `ports/chat_watch_service.py`:

```python
class ChatWatchService(ABC):
    async def subscribe(credential, target, notification_url, client_state, expires_at) -> Subscription
    async def renew(credential, subscription_id, expires_at) -> Subscription
    async def unsubscribe(credential, subscription_id) -> None
    async def get_message(credential, target, message_id, reply_id=None) -> ChatMessage
    async def me(credential) -> ChatUser
```

Add `Subscription(id, expires_at)` and `ChatMessage(id, user_id, user_name, text, sent_at, reply_to_id, from_app, kind)` to `core/chat.py`.

| Method | Graph call |
|---|---|
| `send_message` | `POST /teams/{t}/channels/{c}/messages` with `{"body":{"contentType":"text","content":...}}`, `writes=True` |
| `list_channels` | `GET /me/joinedTeams`, then `GET /teams/{t}/channels?$select=id,displayName` |
| `find_user_by_email` | `GET /users?$filter=mail eq '...' or userPrincipalName eq '...'` (double any `'`) |
| `subscribe` | `POST /subscriptions` (below) |
| `renew` | `PATCH /subscriptions/{id}` with `expirationDateTime` |
| `unsubscribe` | `DELETE /subscriptions/{id}`; "not found" counts as success |
| `get_message` | `GET /teams/{t}/channels/{c}/messages/{m}` (`/replies/{r}` for a reply) |
| `me` | `GET /me` |

```json
{ "changeType": "created",
  "resource": "/teams/{teamId}/channels/{channelId}/messages",
  "notificationUrl": "<PUBLIC_BASE_URL>/v1/webhooks/teams",
  "lifecycleNotificationUrl": "<PUBLIC_BASE_URL>/v1/webhooks/teams",
  "clientState": "<see 4.6>",
  "expirationDateTime": "<now + 4200 minutes>" }
```

- Do not send `includeResourceData`; we then need no certificate.
- `lifecycleNotificationUrl` is required for anything longer than 1 hour and cannot be added later.
- `channel.list`: one page is one team's channels, named `Team / Channel`. The page token is the team's position in the list, as a number. This keeps URLs out of caller input.
- Use `call_graph` from `outlook_api.py`. It needs two small changes: a "not found" message that is not about mail, and a way to recognise `409` (subscription already exists).
- **Never follow a URL that came from a caller** without `require_graph_url`. This was the Outlook blocker.

`adapters/chat/fake_teams.py`: extend `FakeChat` and implement the watch port with made-up values.

### 4.4 Watch records

A new thing to store. Microsoft refuses a second subscription for the same resource (`409`), so **one record per channel, shared by every connection watching it**:

```
ChannelWatch(tenant_id, target, subscription_id, expires_at, owner_connection_id,
             watchers: [(product_id, connection_id, user_id)])
```

The owner is the watcher whose token created the subscription.

Add to `MetadataStoreService`, in **both** the memory and Mongo adapters (collection `channel_watches`): `get_watch(tenant_id, target)`, `find_watch_by_subscription(id)`, `save_watch(watch)`, `delete_watch(tenant_id, target)`, `list_watches()`.

Put the logic in `application/chat_watches.py`. Change a record only while holding the lock `teams-watch:<tenant>:<target>` (`wait_for_lock`).

- **watch:** if a record exists, add the watcher. If not, subscribe, then save. On `409` with no record, find the old subscription with `GET /subscriptions`, delete it and subscribe again.
- **unwatch:** remove the watcher. No watchers left: unsubscribe and delete. Owner left: delete the subscription and create it with another watcher's token.
- Both are safe to repeat.

### 4.5 Actions (one shared change)

Today a handler gets only `(adapter, credential, payload)`. Watching needs the store, the connection and settings.

Add `needs_context: bool = False` to `register_action`. When true, `run_action` calls `handler(adapter, credential, payload, context)` with `context = (store, connection, settings)`; pass `settings` in from `api/routes.py`. Existing actions do not change.

Register in `chat_actions.py`:

| Action | Required | writes |
|---|---|---|
| `message.send` | `target`, `text` | yes |
| `channel.list` | | no |
| `user.findByEmail` | `email` | no |
| `channel.watch` | `target` | no (repeat-safe) |
| `channel.unwatch` | `target` | no (repeat-safe) |
| `channel.watched` | | no |

### 4.6 Webhook

Add `POST /v1/webhooks/teams` to `api/webhook_routes.py`. One URL for both notification kinds.

1. **Handshake:** if `?validationToken=` is present, return it as the body, `200`, `Content-Type: text/plain`, with `X-Content-Type-Options: nosniff`. Nothing else.
2. Otherwise read `{"value": [...]}`. For each entry:
   - Find the record by `subscriptionId`. Unknown: skip.
   - `clientState` must equal `HMAC-SHA256(TEAMS_WEBHOOK_SECRET, "<tenant>|<target>")` as hex, compared with `hmac.compare_digest`. Wrong: skip. Also check `tenantId`.
   - With `lifecycleEvent`: queue a `teams.watch.refresh` job.
   - Otherwise: take the message ID (and reply ID) from `resource`, which looks like `teams('..')/channels('..')/messages('..')` with an optional `/replies('..')`. Queue `teams.message.fetch` with `dedupe_key` = subscription + message + reply.
3. Answer `202`.

**Do not call Microsoft in this route.** Slow answers make Microsoft delay and then drop notifications.

**The service must handle two requests at once:** Microsoft calls the handshake while our `channel.watch` request is still waiting. The Flask development server does; check this for any production server.

### 4.7 Worker

**Fetching a message** (`teams.message.fetch`)

- **Give it its own `run_once` call in `run_forever` with several attempts** (use 8). Do not add it to `build_handlers`: those run with `max_attempts=1`, and nothing would look again, so a failed fetch would lose the message.
- Use a connected watcher's token (`get_credential` inside `marking_refusals`); try the next watcher if one needs reconnecting.
- Skip if `kind` is not `message` or `from_app` is true.
- Strip HTML from the body to plain text.
- Call `publish_event` once for each (product, reference) among the watchers. Do not use `fan_out`: it would send to every connection in the tenant, including ones that never asked.

Event, matching Slack's field names:

```json
{ "type": "message.received",
  "data": { "channelId": "<teamId>/<channelId>", "userId": "...", "userName": "...",
            "text": "...", "ts": "<message id>", "threadTs": "<root id or null>",
            "fromConnectedUser": false } }
```

Event key: `"<target>:<message id>"`.

`fromConnectedUser` is true when `userId` is that watcher's own user ID. **Products must ignore these if they auto-reply, or they will answer themselves in a loop.** Say so in the README.

**Renewing** (`teams.watch.refresh`)

- Add a sweep to `periodic()` every 600 s: queue a refresh for each record expiring within 24 hours. These can go in `build_handlers`, since the sweep repeats.
- Renew with the owner's token. If the owner is disconnected or needs reconnecting, move ownership to another watcher (delete and create).
- `subscriptionRemoved`, or "not found" on renew: create again.
- `reauthorizationRequired`: renew now.

### 4.8 Disconnect and health

- Disconnecting must remove the connection from all its watches **before** its token is deleted. Do this with a per-connector hook that `disconnect()` calls, not an `if connector ==`. It runs while `disconnect()` holds the refresh lock, so **do not call `get_credential` inside it** (it would wait on that lock). Read with `secrets.get`; a failed unsubscribe must not stop the disconnect.
- Add `teams` to `_probe` in `connection_health.py`: `GET /me`.

### 4.9 Registry

`config/registry.py`: add `"teams": "chat"` to `CONNECTORS`, then register the fake adapter, the real adapter and the OAuth factory at the bottom. Add lines; don't reorder.

## 5. Tasks, in order

Write the test first and keep it to the behaviour listed. Use `httpx.MockTransport` for Graph.

| # | Task | Done when |
|---|---|---|
| T1 | Settings, registry, fake adapter, three basic actions | All three answer in fake mode; `teams` is in `GET /v1/connectors` |
| T2 | Sign-in with `TEAMS_SCOPES` and tenant ID | Connecting stores `account_id`; Outlook tests still pass |
| T3 | Real `send_message`, `list_channels`, `find_user_by_email` | Bad `target` is refused with no request sent |
| T4 | Watch port, watch records in both stores | Store tests pass for memory and Mongo |
| T5 | `needs_context` and the three watch actions | Two connections, one channel: one subscription |
| T6 | Webhook route | Handshake echoes the token; wrong `clientState` queues nothing |
| T7 | Fetch job and event | One event per watching product; app messages skipped; a failed fetch retries |
| T8 | Renewal, lifecycle, disconnect, health | Last watcher leaving deletes the subscription |
| T9 | README, `.env.example`, live check | Section 6 passes |

**Shared files** (tell Dev A before pushing): `ports/`, `core/chat.py`, `application/actions.py`, `run_action.py`, `disconnect.py`, `worker.py`, both metadata stores, `microsoft_oauth.py`, `outlook_api.py`.

## 6. Live check

Run the app, the worker and a test receiver from the repository root:

```bash
python -m connector_service.app
python -m connector_service.worker
python -m connector_service.devtools.receiver voicelink 5201
```

`connector_service/.env` needs `WEBHOOK_URL_VOICELINK=http://127.0.0.1:5201/events` and its `WEBHOOK_SECRET_VOICELINK`.

1. Connect Teams; list channels.
2. Send a message; it appears in Teams. Repeating with the same `Idempotency-Key` does not send again.
3. Watch the channel. The handshake succeeds.
4. Post from **another** user: one `message.received` arrives.
5. Reply in that thread: an event with `threadTs`.
6. Send from the connector: the event has `fromConnectedUser: true`.
7. Set a record's `expires_at` close to now: it renews.
8. Unwatch, post again: nothing arrives.
9. Disconnect: the subscription is gone.

## 7. Review checklist

- Another product's connection ID gives `NOT_FOUND`.
- No token, secret or Graph response body in replies, logs or audit.
- Caller input cannot change the host or path of a Graph call.
- The webhook rejects wrong `clientState` and does no Graph calls.
- A product only gets events for channels its own connection watches.
- A send that times out is not repeated.
- `pytest connector_service/tests` passes, and no `.env` is committed.

When done, push `connector/teams` and ask Dev A to review into `connector-layer`.

## 8. Microsoft references

- Channel and chat message notifications: https://learn.microsoft.com/en-us/graph/teams-changenotifications-chatmessage
- Webhook delivery and validation: https://learn.microsoft.com/en-us/graph/change-notifications-delivery-webhooks
- Lifecycle notifications: https://learn.microsoft.com/en-us/graph/change-notifications-lifecycle-events
- Subscriptions: https://learn.microsoft.com/en-us/graph/api/subscription-post-subscriptions

Not confirmed from documentation, so check on the real tenant: admin consent, subscription limits per tenant, whether the `409` rule applies across different signed-in users, and the user search by email.
