# Connector Service

Standalone service for Slack, HubSpot, Salesforce, Gmail, Outlook and Jira. It imports nothing
from `server/` or `client/`. Plan: `docs/CONNECTOR_SERVICE_PLAN.md`.

Status: tasks A1 to A13, plus B2 to B6, B7 and B8. A8 has not been tried live. Slack sign-in, channel list and message send have been tried against a real
workspace (4 December). HubSpot and Salesforce sign-in and `contact.list` have been
tried against real test accounts (6 December); their other actions have not. Gmail is implemented against recorded responses. Outlook Microsoft OAuth and Graph mail (send/reply/get/list/list_new) are wired; live Entra mailbox not tried yet.

Write actions (`message.send`, `email.send`, `email.reply`, and Jira's `issue.create`,
`issue.update`, `issue.transition`, `comment.add`) require an
`Idempotency-Key` header. The same key with the same body returns the saved
result; a different body is `IDEMPOTENCY_CONFLICT`; a request still running is
`REQUEST_IN_PROGRESS`.

## Setup (from the repository root, Python 3.13)

```
python -m venv connector_service/.venv
connector_service/.venv/Scripts/activate        # Windows
source connector_service/.venv/bin/activate     # macOS / Linux
pip install -r connector_service/requirements-dev.txt
pytest connector_service/tests
```

Settings: copy `connector_service/.env.example` to `connector_service/.env`.

## Run (from the repository root)

```
python -m connector_service.app
```

It listens on `127.0.0.1:5100` (`PORT`) (production runs gunicorn in Docker
instead: see `DEPLOY.md` at the repository root) and needs `APP_ENV`,
`PRODUCTS`, `TOKEN_ENCRYPTION_KEY` and `MONGODB_URI`. It stops at
startup if the database can't be set up. `GET /health` needs no secret.

Calls under `/v1` need this header:

```
Authorization: Bearer <that product's secret>
```

`PRODUCTS` lists every caller, for example `voicelink:<sha256>,memry:<sha256>`.
The secret selects the product. A product sees only its own connections. The
service does not store the customers onboarded inside a product.

## Catalog, disconnect, passthrough, audit

`GET /v1/connectors` lists what works in the current mode: `id`, `type`, `auth`
(`oauth`, `key`, `bridge` or `fake`), `passthrough` and `actions`. While fake
mode is on, every listed connector reports `auth: fake`.

`DELETE /v1/connections/<id>` deletes the credential and marks the connection
`disconnected`. `revoked` in the reply is `true` (revoked at the provider), `false`
(the attempt failed: the user should remove the app at the provider) or `null`
(nothing to revoke, or another connection of this product uses the same token).
Other products connected to the same Slack workspace are **not** detected,
so revoking may break their connection.

`GET /v1/connections/<id>/raw/<path>?...` reads from the vendor's own API, for the
paths listed in the adapter (`adapters/chat/slack_raw.py`). It answers
`{status, body}` with the vendor's body, the one exception to plan 3.1. Failures
become the usual error codes. Not available in fake mode.

The audit log records actions, connects, disconnects and passthrough calls: the
action name and `ok` or an error code only. Requests refused before reaching a
known action are not recorded. If an entry can't be written, the call still succeeds.

## Adding actions

Register them in `application/<tool>_actions.py` with
`register_action(connector, name, handler, required, writes)` from
`application/actions.py`, where `async handler(adapter, credential, payload)`
returns the reply data. The module has to be imported at startup.

## Metadata store

`adapters/metadata_store/` has an in-memory store for tests and an Atlas store.
The store tests run against Atlas too when `MONGODB_URI` and `MONGODB_TEST_DB`
are set; otherwise those tests show as skipped.

`reserve_idempotency` and `finish_idempotency` are used by write actions (B7).
A key can be finished as `done` or `unknown`; the port has no way to release a
key early.

## Task queue

`adapters/task_queue/` has in-memory and MongoDB queues (`enqueue`, `claim`,
`complete`, `fail`). A claimed job has a lease; if the worker dies, another
worker can claim it again after the lease ends. `fail(..., retry_in_seconds=N)`
reschedules; `retry_in_seconds=None` stops (dead). `application/scheduler.py`
`run_once` runs one handler and applies backoff. The worker looks for new mail, calendar
events and files (`mail.received`, `calendar.updated`, `drive.fileChanged`) and checks account
health on its own timer; events are delivered as described under Events. Mail recovers an
expired sync cursor with an overlap search. Calendar and Drive start from their first look.

## Credentials

Stored encrypted (AES-256-GCM, prefix `v1:`), each bound to its connection ID.
Changing `TOKEN_ENCRYPTION_KEY` makes every stored credential unreadable, so
accounts have to be connected again. There is no key rotation yet.

## Fake mode

Set `USE_FAKE_ADAPTERS=true` (refused in production) and restart. Everything
returned is made up and nothing is sent. Connections are still stored in the database.

| Call | Body |
|---|---|
| `POST /v1/connections/fake` | `{"connector": "slack"}`, `"hubspot"`, `"salesforce"`, `"gmail"`, `"outlook"` or `"whatsapp"` |
| `GET /v1/connections` | |
| `POST /v1/connections/<id>/actions/<action>` | see below |

| Action | Body (`?` = optional) |
|---|---|
| `message.send` | chat: `target` (channel ID, e.g. `FAKE-C1`), `text`. WhatsApp: `to` (10 to 15 digits), `text` |
| `media.get` | WhatsApp: `mediaId` from a `message.received` event |
| `channel.list` | `pageToken?`, `limit?` |
| `user.findByEmail` | `email` |
| `contact.list`, `company.list` | `pageToken?`, `limit?` (for `hubspot`, `salesforce`) |
| `contact.get` | `contactId` |
| `contact.search` | `email?`, `name?` (at least one), `pageToken?` |
| `deal.list` | `stage?`, `pageToken?` |
| `email.send` | `to` (list), `subject`, `text`, `cc?`, `bcc?`, `html?` |
| `email.reply` | `messageId`, `text`, `html?`, `replyAll?` |
| `email.get` | `messageId` |
| `email.list` | `sender?`, `subject?`, `after?`, `before?`, `unread?`, `pageToken?`, `limit?` |
| `email.listNew` | `cursor?`, `pageToken?` |

Fake mode applies to every connection: a real connection used while it is on
also gets made-up answers.

## Connecting Slack

Needs `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET`, `PUBLIC_BASE_URL` and the return
address in `ALLOWED_RETURN_URLS` (exact match). In the Slack app, add the redirect
URL `<PUBLIC_BASE_URL>/v1/oauth/slack/callback` and leave token rotation off.

1. `POST /v1/connections/session` with `{"connector": "slack", "returnUrl": "..."}`.
   An optional `reference` (up to 128 characters) comes back with the connection in
   `GET /v1/connections`. A product with several customers puts the customer's id there
   and checks it itself; the service only stores it.
2. Open the returned `connectUrl` and approve, within 10 minutes.
3. The browser returns to `returnUrl` with `status=connected&connectionId=...`,
   or `status=error&error=...`.

Connecting the same workspace again makes a second connection. Sign-in is refused
while fake mode is on.

## Events

A product that sets `WEBHOOK_URL_<ID>` and `WEBHOOK_SECRET_<ID>` gets events by `POST`.
Run the worker beside the app: `python -m connector_service.worker`.

The body is `{id, type, createdAt, connectionId, connector, reference, data}`. The header
`Connector-Signature: t=<unix seconds>,v1=<hex>` is HMAC-SHA256 of `<t>.<raw body>` with the
product's webhook secret. A receiver should check it against the raw bytes, refuse a `t` more
than five minutes old, answer 2xx quickly, and ignore an `id` it has already handled.
Anything but 2xx is retried, 12 attempts in about 19 minutes; the job is then kept with
status `dead` in the `jobs` collection.

`message.received` comes from Slack. `data` is `{channelId, userId, text, ts, threadTs}`; bot
messages and edits are left out. Set `SLACK_SIGNING_SECRET`, then in the Slack app turn on Event
Subscriptions with the URL `<PUBLIC_BASE_URL>/v1/webhooks/slack`, subscribe to the bot event
`message.channels`, and invite the app to a channel. Slack accounts connected before this must be
connected again, so their workspace is known.

CRM events are `contact.*`, `deal.*` (and `company.*` from HubSpot), with `created`, `updated`
or `deleted`. Accounts connected before this must be connected again.

- **HubSpot** calls `<PUBLIC_BASE_URL>/v1/webhooks/hubspot`, signed with the app's client secret.
  In the app's webhook settings give that URL and subscribe to contact and deal creation and
  property changes. `data` is `{id, property, value}`.
- **Salesforce** has no built-in webhooks: install the three files in `salesforce_apex/` in each
  org, set the address and that org's secret (`devtools.salesforce_secret <orgId>`) in the class,
  and add the address under Remote Site Settings. `data` is the record's fields. Deletes are not sent.
- Without either, `CRM_POLLING=true` makes the worker look once a minute instead.

To try delivery by hand:
`python -m connector_service.devtools.receiver <product> <port>` and
`python -m connector_service.devtools.send_test_event <product> <connectionId>`.

## Connecting Gmail (Google)

Needs `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `PUBLIC_BASE_URL` and an allowed
return URL. Enable the Gmail API in Google Cloud.
Add redirect URI `<PUBLIC_BASE_URL>/v1/oauth/gmail/callback`. The consent screen must
list your Google account as a test user while its status is Testing. Then connect as
for Slack, with `"connector": "gmail"`.

## Connecting Outlook (Microsoft)

Needs `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET`, `MICROSOFT_TENANT` (usually
`common`), `PUBLIC_BASE_URL` and an allowed return URL. In the Entra app registration,
add redirect URI `<PUBLIC_BASE_URL>/v1/oauth/outlook/callback` (Web platform) and
delegated Graph scopes for mail read/send. Then connect as for Slack, with
`"connector": "outlook"`. Mail actions use draft-then-send and Prefer ImmutableId;
`list_new` uses inbox delta sync.

## Connecting Teams (Microsoft)

Same Entra app as Outlook. Add redirect URI `<PUBLIC_BASE_URL>/v1/oauth/teams/callback`,
Teams Graph delegated permissions (see `docs/CONNECTOR_TEAMS_GUIDE.md` section 3; several
need admin consent), and `TEAMS_WEBHOOK_SECRET` (32+ characters). `PUBLIC_BASE_URL` must
be a public HTTPS URL so Graph can call `/v1/webhooks/teams`. Connect with
`"connector": "teams"`. Channel `target` is `teamId/channelId`. Actions: `message.send`,
`channel.list`, `user.findByEmail`, `channel.watch`, `channel.unwatch`, `channel.watched`.
Watched channels deliver `message.received` (same shape as Slack). Events from the
connected user set `fromConnectedUser: true` — products that auto-reply must ignore those
or they will loop.

## Connecting HubSpot (A12; sign-in and contact.list tried live)

Needs `HUBSPOT_CLIENT_ID`, `HUBSPOT_CLIENT_SECRET`, `PUBLIC_BASE_URL` and the return
address in `ALLOWED_RETURN_URLS`. In the HubSpot app, add the redirect URL
`<PUBLIC_BASE_URL>/v1/oauth/hubspot/callback` and the scopes
`crm.objects.contacts.read`, `crm.objects.companies.read`, `crm.objects.deals.read` and `oauth` (HubSpot requires the last one).
Then connect as for Slack. Access tokens last 30 minutes and are refreshed
automatically. Reads only: contacts, companies and deals. `contact.search` matches an
exact email and/or a name (one word: first or last name; two or more: first word in the
first name, last word in the last name). `deal.list` with `stage` takes HubSpot's stage
value (e.g. `closedwon`) and leaves the deal's contact and company IDs empty.
Disconnect uses HubSpot's legacy revoke call (ends 16 February 2027).

## Connecting Salesforce (A13; sign-in and contact.list tried live)

Needs `SALESFORCE_CLIENT_ID` (consumer key), `SALESFORCE_CLIENT_SECRET`, `PUBLIC_BASE_URL`
and the return address in `ALLOWED_RETURN_URLS`. In the External Client App (new orgs no longer allow a Connected App), add the callback
URL `<PUBLIC_BASE_URL>/v1/oauth/salesforce/callback` and the scopes `api` and
`refresh_token`. Sign-in uses PKCE. Production orgs only (`login.salesforce.com`).
Calls go to the org's own address from sign-in, which must be HTTPS on a Salesforce
domain (plan 3.8). Reads only. `deal.list` `stage` takes Salesforce's stage name.
Deals show no currency or contact yet. Pages are by record ID, at most 200 per page.

## Connecting Jira

Jira Cloud only. **Not yet tried against a real site:** built and tested against recorded
responses. Design: `docs/superpowers/specs/2026-12-12-jira-connector-design.md`.

In the Atlassian developer console create an **OAuth 2.0 (3LO)** app:

- Callback URL `<PUBLIC_BASE_URL>/v1/oauth/jira/callback` (public HTTPS).
- Permissions: the Jira API scopes `read:jira-work`, `write:jira-work`, `read:jira-user`,
  `manage:jira-webhook`, plus the webhook scopes listed in `adapters/issues/jira_oauth.py`.
- **Distribution: enable sharing**, or only your own account can connect. Atlassian shows
  other users an "unreviewed app" warning until it approves the app.

Set `JIRA_CLIENT_ID` and `JIRA_CLIENT_SECRET`, then connect as for Slack with
`"connector": "jira"`. One connection is one Jira site; if the sign-in covers several, add
`"siteUrl": "https://<name>.atlassian.net"`, or the return address gets `error=site_required`.
Disconnect answers `revoked: false`: Atlassian has no revoke call, so the user removes the app
in their Atlassian account.

Actions: `project.list`, `issueType.list`, `issue.search`, `issue.get`, `issue.create`,
`issue.update`, `issue.transitions`, `issue.transition`, `comment.add`, `comment.list`,
`user.search`, `user.findByEmail`, `project.watch`, `project.unwatch`, `project.watched`.
Text is plain text both ways. `issue.search` takes `jql`, or any of `projectKey`, `status`,
`assigneeId`, `text`, `updatedAfter`. A project's own required fields go in `fields`.
Jira hides many email addresses, so `user.findByEmail` can miss a real person; use `user.search`.

### Jira events

`project.watch` with `projectKey` makes Jira call `<PUBLIC_BASE_URL>/v1/webhooks/jira`; run the
worker to deliver. Types: `issue.created|updated|deleted`, `comment.created|updated|deleted`.
`data` is `{issueKey, issueId, projectKey, summary, status, assigneeId, actorId, changes,
commentId, text, url, fromConnectedUser}`. Deletions carry IDs only. Issues the connected
account cannot open are not sent. **Ignore `fromConnectedUser: true` if you reply automatically,
or you will loop.** Jira allows 5 webhooks per app, account and site, so at most 5 connections
of one account can watch projects. After reconnecting, watch the projects again.
Give each environment (development, production) its own Atlassian app: at the limit, the
service removes webhooks it has no record of.

## WhatsApp

WhatsApp is a bridge connector (`auth: bridge`). It does not use the Meta Cloud
API. One homeserver, `connector.local`, sits beside this service. A product never
receives that URL, the bot token, an `mxc://` URI, or the provisioning secret.

Example product id: `acme`. Onboarding is configuration, the same shape as Slack:

| Setting | Example |
|---|---|
| `PRODUCTS` | `acme:<sha256 of the product secret>` |
| `ALLOWED_RETURN_URLS` | the product's return URL |
| `WEBHOOK_URL_ACME` | where signed events are posted |
| `WEBHOOK_SECRET_ACME` | the HMAC secret `acme` uses to verify `Connector-Signature` |

`acme` calls `/v1` with `Authorization: Bearer <its secret>`. A second product,
`other`, has its own secret and its own webhook. `other` cannot read or delete
`acme`'s connection, and an event for `other` is not posted to `acme`.

Pairing does not redirect the browser. `returnUrl` must still be on
`ALLOWED_RETURN_URLS`.

1. `POST /v1/connections/session` with
   `{"connector": "whatsapp", "returnUrl": "...", "phone": "919800000000", "reference": "<opaque>"}`.
   The reply is `{connectionId, pairingCode}`. There is no `connectUrl`.
   `reference` is 1 to 128 characters. The service stores it and copies it onto
   each event. It does not parse it as a company, a user, or a tenant.
2. Poll `GET /v1/connections` until that id is `connected`.
3. `POST /v1/connections/<id>/actions/message.send` with `{"to", "text"}` and
   `Idempotency-Key`. `to` is 10 to 15 digits. `text` is at most 4096 characters.
4. `POST /v1/connections/<id>/actions/media.get` with `{"mediaId"}` returns
   `{mimeType, filename, contentBase64}`.
5. `DELETE /v1/connections/<id>` logs out that one login.

`message.received` data is `{eventId, senderPhone, participantPhones, msgtype,
text, mediaId, mimeType, filename}`. `msgtype` is `text`, `image`, `file` or
`audio`. `mediaId` is set for the last three. Video and stickers are not sent.
If a room member's number could not be resolved, the event also has
`participantsIncomplete: true` and is still delivered. History sync is off, and
backfilled messages are not published.

### What the product's receiver does

The same calls for every product. Products differ only in what they store after
the webhook and in which of their own callers may start a session.

- Accept `POST` of the JSON event on `WEBHOOK_URL_<ID>`.
- Verify `Connector-Signature` (`t=<unix>,v1=<hex>`, 300 second skew, SHA-256 of
  `timestamp + "." + body`) with `WEBHOOK_SECRET_<ID>`. The check in
  `application/events.py` (`verify_signature`) is the reference. A bad signature
  stores nothing.
- Read `connectionId`, `connector`, `reference`, and `data`. Map `reference` to
  the product's own tenant or user. This service never does.
- Dedupe on `data.eventId`.
- Apply the product's own access rules using `senderPhone`, `participantPhones`,
  and `participantsIncomplete`. The service has already delivered the event.
- Fetch bytes with `media.get` and send with `message.send`, using the product
  secret and that `connectionId`.

## Database

Any MongoDB server, local or Atlas, in its own database (`MONGODB_DB`). For a
local one: `MONGODB_URI=mongodb://127.0.0.1:27017/`. The adapter is still named
`atlas_metadata_store.py`.

## Real Slack actions

- `message.send` takes a channel ID from `channel.list`. Invite the app first
  (`/invite @app-name`), or it answers `FORBIDDEN`. Slack formatting in `text`
  is passed through, including mentions.
- `channel.list` shows public channels only.
- If Slack may have received a message but didn't confirm it, the answer is
  `OUTCOME_UNKNOWN`. Check the channel before sending again.
