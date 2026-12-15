# Connector Service: implementation plan

**Date:** 4 December 2026. **Updated:** 6 December 2026 (scope change, see section 0)
**Branch:** `connector-layer`
**Architecture reference:** `docs/Connector-Layer-Architecture.pdf`
**People:** **Dev A** (Slack, Keka, HubSpot, Salesforce) and **Dev B** (Gmail, Google Calendar, Google Drive, Outlook)

**Goal:** one service that connects Slack, Keka, HubSpot, Salesforce, Gmail, Google Calendar, Google Drive and Outlook behind a single `/v1` API. It is its own product, called over HTTP by other apps (VoiceLink is only one caller).

**4 December target (done):** Slack connects through real OAuth, the token is stored encrypted, and `message.send` posts a real message.

---

## 0. Scope change, 6 December

Our seniors widened the tool list. The split by tool is fixed and does not change.

| | Before | Now |
|---|---|---|
| Dev A | Slack, Darwinbox | Slack (done), **Keka**, **HubSpot**, **Salesforce** |
| Dev B | Gmail, Outlook | Gmail, Outlook, **Google Calendar**, **Google Drive** |

- **Darwinbox is dropped** (its access and documentation never arrived). Keka replaces it on the existing HR port.
- **Keka is fake-only for now.** API access is a paid add-on, so a real account is not available. The real adapter waits for access (task A14).
- HubSpot and Salesforce share one new CRM port, designed from both vendors' data.
- Calendar and Drive each need a new port, designed by Dev B.
- Dev B's tasks B1 to B10 are unchanged. Dev B's new tasks are B11 to B14.
- Vendor facts in this plan come from vendor documentation read on 6 December. Re-check each against the account when access arrives.

---

**7 December: Keka is dropped.** The fake adapter, the HR port and the HR actions are removed. A10 is undone, A14 and the Keka half of A15 are cancelled, and every other mention of Keka or HR below is out of date. Focus is Salesforce, HubSpot and Slack.

---

## 1. Agreed decisions

| Topic | Decision |
|---|---|
| Location | `connector_service/` inside the VoiceLink repository |
| Independence | Own process, `.env` and Atlas database. Imports nothing from `server/` or `client/`; a test enforces it (A9). `PRODUCTS` has no default. VoiceLink calls the service over HTTP like any other product. |
| Language | Python 3.13, Flask (`flask[async]`) |
| Database | MongoDB. A local server is allowed (senior's approval, 4 December; the Atlas cluster is at its collection limit). Own database, `connector_service`. Where this plan says Atlas, it means this database. |
| Structure | Ports and adapters. This wins where the PDF differs: one hand-written adapter per tool, no YAML engine. |
| Everything else | As in the PDF |
| Tools | Slack, Keka, HubSpot, Salesforce (Dev A). Gmail, Google Calendar, Google Drive, Outlook mail (Dev B). Outlook calendar only if the seniors ask. |
| Google sign-in | Gmail, Google Calendar and Google Drive are three connector keys (`gmail`, `gcalendar`, `gdrive`) that share one Google OAuth class. Each is connected separately. The registry stays one key per tool. |
| CRM | One `CRMService` port, two adapters (HubSpot, Salesforce). **Read-only first.** Create and update come only when the seniors ask. |
| Keka | Uses the existing `HRService`. Fake data now. Real version signs in with keys, not a consent screen (A14). |
| Key-based tools | The customer's admin pastes keys into a form **hosted by this service**, so the keys never pass through the calling product. Needs a route not in the original plan (A14). |
| Existing VoiceLink connections | Not moved in this round |
| Later, not in this plan | Workflow Builder, `/mcp`, VoiceLink SDK, VoiceLink migration, CRM writes |

## 2. Folder structure

```
connector_service/
├── app.py                      starts Flask, nothing more
├── api/                        /v1 routes
├── application/                steps for each request
├── core/                       shared data shapes and errors
├── config/                     settings and adapter selection
├── ports/
│   ├── chat_service.py         A
│   ├── hr_service.py           A
│   ├── crm_service.py          A
│   ├── calendar_service.py     B
│   ├── file_service.py         B
│   ├── email_service.py        B
│   ├── oauth_service.py        A
│   ├── secret_resolver_service.py   A
│   ├── metadata_store_service.py    A
│   └── task_queue_service.py        B
├── adapters/
│   ├── chat/                   slack_chat.py, slack_oauth.py, fake_chat.py        A
│   ├── hr/                     fake_hr.py (also serves Keka), keka_hr.py (A14)   A
│   ├── crm/                    fake_crm.py, hubspot_crm.py, hubspot_oauth.py,
│   │                           salesforce_crm.py, salesforce_oauth.py           A
│   ├── email/                  gmail_email.py, outlook_email.py, *_oauth.py, fake_email.py   B
│   ├── calendar/               google_calendar.py, fake_calendar.py              B
│   ├── files/                  google_drive.py, fake_files.py                    B
│   ├── google_oauth.py         one OAuth class shared by Gmail, Calendar, Drive  B
│   ├── secret_resolver/        encrypted_secret_resolver.py                       A
│   ├── metadata_store/         atlas_metadata_store.py, memory_metadata_store.py  A
│   └── task_queue/             atlas_task_queue.py, memory_task_queue.py          B
├── tests/
├── requirements.txt   .env.example   .gitignore   README.md
```

Every package folder has an `__init__.py`. Run from the repository root: `python -m connector_service.app` and `pytest connector_service/tests`. Imports start with `connector_service.`.

## 3. Shared rules

### 3.1 Replies and errors

```json
{ "ok": true, "data": {} }
{ "ok": false, "error": { "code": "RATE_LIMITED", "message": "Try again shortly", "retryable": true } }
```

| Code | HTTP | Retryable |
|---|---|---|
| `INVALID_INPUT` | 400 | no |
| `UNAUTHORIZED` | 401 | no |
| `FORBIDDEN` | 403 | no |
| `NOT_FOUND` | 404 | no |
| `NEEDS_RECONNECT` | 409 | no |
| `IDEMPOTENCY_CONFLICT` | 409 | no |
| `REQUEST_IN_PROGRESS` | 409 | yes |
| `CURSOR_EXPIRED` | 409 | no |
| `RATE_LIMITED` | 429 | yes |
| `PROVIDER_ERROR` | 502 | depends |
| `OUTCOME_UNKNOWN` | 502 | no |
| `INTERNAL_ERROR` | 500 | no |

Adapters raise `ConnectorError(code, message, retryable)`. Vendor responses and tokens never reach the caller or the logs.

### 3.2 Authentication and tenancy

- Each calling product has an id and a secret. `PRODUCTS` lists `id:sha256` pairs. Only the SHA-256 hash is configured. Compare every hash in constant time. The matching secret chooses the product. Any number of products can be added.
- The product is the tenant. There is no `X-Tenant-Id`, `X-Owner-Type`, or `X-Owner-Id`. The service does not store the customers onboarded inside a product.
- A connection is usable only if its `productId` matches the secret. Otherwise `NOT_FOUND`.
- `FORBIDDEN` is only for a visible connection asked to do something it isn't allowed.
- The service trusts the product about who the user is. The product checks its own user's permissions and sends only a connection id that user may use.

### 3.3 Credentials, OAuth and refresh

- Encrypted with AES-256-GCM, value prefixed `v1:`, bound to the connection ID.
- Adapters receive a ready credential. They never read the database.
- OAuth `state` is random, single use, expires in 10 minutes and carries the product id and return URL.
- Return URLs must be on the `ALLOWED_RETURN_URLS` list.
- PKCE (S256) is used where the provider adapter sets `uses_pkce = True`. **Slack starts with it off** (client secret only). This differs from the PDF; revisit after reading Slack's PKCE rules.
- **HubSpot** also has PKCE off: its OAuth documentation (read 6 December) does not mention PKCE, so the client secret is the protection. Re-check when the app is created.
- **Salesforce uses PKCE (S256), switched on** (A13). Search results from Salesforce's own pages (6 December; the documentation pages themselves could not be fetched) say S256 is supported, that PKCE is mandatory for partner-distributed connected apps and external client apps used in more than two customer production orgs, that new apps (from 9 June 2026) are expected to have it selected, and that an app requiring it rejects a sign-in without a code challenge. Sending it is harmless where it isn't required. The client secret is also sent. Re-check against the real connected app, including 'Require Proof Key for Code Exchange'.
- **Salesforce gives no token lifetime** in its token response, so the adapter assumes 15 minutes (the shortest an org allows) and refreshes early. This means a refresh about every 15 minutes while in use.
- Refresh happens in `application/`, under a lock kept in Atlas with an expiry. After taking the lock, re-read the credential. Save only while still holding it.

### 3.4 Idempotency

- Required for `message.send`, `email.send`, `email.reply` (header `Idempotency-Key`).
- Unique per connection and action, kept 24 hours.
- Same key, same request: return the saved result. Different request: `IDEMPOTENCY_CONFLICT`. Still running: `REQUEST_IN_PROGRESS`.
- Timeout after the vendor may have received it: record `OUTCOME_UNKNOWN`. Never resend automatically.
- **Until task B7 is merged the header is not enforced**, so today's demo can send duplicates if repeated.

### 3.5 Fake adapters

Real adapters are the default. Fakes need `USE_FAKE_ADAPTERS=true`. The service refuses to start if `APP_ENV` is missing, or if fakes are on with `APP_ENV=production`.

### 3.6 Adapter selection

One table in `config/registry.py`, keyed `slack`, `keka`, `hubspot`, `salesforce`, `gmail`, `gcalendar`, `gdrive`, `outlook`. No `if connector == ...` anywhere else. `darwinbox` is removed from `CONNECTORS` in A10. `CONNECTORS` maps each key to its kind: `chat`, `hr`, `crm`, `email`, `calendar` or `files`.

### 3.7 Async

Port methods are `async`. Blocking calls (pymongo, vendor SDKs) go through `asyncio.to_thread`. Do not reuse async clients between requests.

### 3.8 Vendor addresses

Adapters call only their own vendor's address. Where the address differs per customer (Salesforce `instance_url`; Keka's address, if it turns out to be per customer in A14), it must be HTTPS, on an allow list of that vendor's domains, and not a local or private address. The allow list is tested in A13 (and A14).

Salesforce allow list (A13, `adapters/crm/salesforce_api.py`): a real subdomain of `salesforce.com`, `force.com`, `cloudforce.com`, `salesforce-setup.com`, `salesforce.mil` or `crmforce.mil`; HTTPS only, no port, no user info, no path, query or fragment, no IP address. Checked when sign-in returns the address, when a refresh returns a new one, and again before every call. The list comes from memory and could not be checked against Salesforce's pages; add domains (for example China or other government clouds) if a customer's org needs one.

## 4. Contracts (agree before coding, change only together)

### 4.1 `core/` types (dataclasses; times are UTC `datetime`)

| Type | Fields |
|---|---|
| `Scope` | `product_id` |
| `Connection` | `id, scope, connector, status ('connected' / 'needs_attention' / 'disconnected'), account_label, created_at` |
| `OAuthCredential` | `access_token, refresh_token, expires_at, scopes, instance_url: str \| None = None` (new in A11; Salesforce only, defaults to `None` so nothing else changes) |
| `KeyCredential` | `values: dict[str, str]` |
| `SentMessage` | `message_id, channel_id, sent_at` |
| `ChannelPage` | `channels: list[Channel(id, name)], next_page_token` |
| `ChatUser` | `id, name, email` |
| `Employee` | `id, name, email, manager_id, department` |
| `LeaveRequest` | `id, employee_id, status, start_date, end_date, leave_type, updated_at` |
| `EmployeePage`, `LeavePage` | `items, next_page_token` |
| `Contact` | `id, name, email, phone, company_id, updated_at` (final, A11; only `id` and `name` are required) |
| `Company` | `id, name, domain, industry` (final, A11) |
| `Deal` | `id, name, stage, amount: Decimal, currency, close_date: date, contact_id, company_id` (final, A11). `stage` is the vendor's own value, passed through. `amount` travels as text in replies. `contact_id` is `None` for Salesforce (contact roles are not read). `currency` is `None` for Salesforce for now. Field mapping is in `core/crm.py`. |
| `ContactPage`, `CompanyPage`, `DealPage` | `items, next_page_token` |
| `CalendarEvent`, `FileItem` and their pages | **Dev B designs in B11 and B13** |
| `EmailDraft` | `to, cc, bcc, subject, text, html` |
| `ReplyDraft` | `text, html, reply_all` |
| `EmailFilter` | `sender, subject, after, before, unread` |
| `EmailMessage` | `id, thread_id, sender, to, cc, subject, text, html, received_at, unread, attachments: list[(name, content_type, size)]` |
| `EmailPage` | `items, next_page_token` |
| `SendResult` | `message_id, thread_id, sent_at` |
| `SyncPage` | `messages, deleted_ids, next_page_token, next_cursor` |

### 4.2 Ports (all methods `async`, except `OAuthService.authorization_url`, which only builds a string)

```python
class ChatService(ABC):
    send_message(credential, target: str, text: str) -> SentMessage
    list_channels(credential, page_token: str | None = None, limit: int = 100) -> ChannelPage
    find_user_by_email(credential, email: str) -> ChatUser

class HRService(ABC):
    list_employees(credential, page_token: str | None = None, limit: int = 50) -> EmployeePage
    get_employee(credential, employee_id: str) -> Employee
    list_leave_requests(credential, status: str | None = None, since: datetime | None = None,
                        page_token: str | None = None) -> LeavePage

class CRMService(ABC):            # final (A11), read-only
    list_contacts(credential, page_token: str | None = None, limit: int = 50) -> ContactPage
    get_contact(credential, contact_id: str) -> Contact
    search_contacts(credential, email: str | None = None, name: str | None = None,
                    page_token: str | None = None) -> ContactPage
    list_companies(credential, page_token: str | None = None, limit: int = 50) -> CompanyPage
    list_deals(credential, stage: str | None = None, page_token: str | None = None) -> DealPage

# CalendarService and FileService: Dev B designs them in B11 and B13, in the same style.

class EmailService(ABC):
    send(credential, draft: EmailDraft) -> SendResult
    reply(credential, message_id: str, draft: ReplyDraft) -> SendResult
    get_message(credential, message_id: str) -> EmailMessage
    list_messages(credential, filters: EmailFilter, page_token: str | None = None, limit: int = 50) -> EmailPage
    list_new(credential, cursor: str | None = None, page_token: str | None = None) -> SyncPage

class OAuthService(ABC):
    uses_pkce: bool
    authorization_url(state: str, redirect_uri: str, code_challenge: str | None) -> str
    exchange_code(code: str, redirect_uri: str, code_verifier: str | None) -> tuple[OAuthCredential, str]  # str = account label
    refresh(credential: OAuthCredential) -> OAuthCredential
    revoke(credential: OAuthCredential) -> None

class SecretResolverService(ABC):
    save(connection_id: str, credential) -> None
    get(connection_id: str) -> OAuthCredential | KeyCredential
    delete(connection_id: str) -> None

class MetadataStoreService(ABC):
    create_connection(scope, connector, account_label) -> Connection
    get_connection(scope, connection_id) -> Connection | None
    list_connections(scope) -> list[Connection]
    set_connection_status(connection_id, status, reason: str = "") -> None
    save_oauth_state(state, data: dict, ttl_seconds: int) -> None
    consume_oauth_state(state) -> dict | None            # works once only
    put_secret(connection_id, sealed: str) -> None
    get_secret(connection_id) -> str | None
    delete_secret(connection_id) -> None
    acquire_lock(name, ttl_seconds) -> str | None        # lock token
    release_lock(name, token) -> None
    add_audit(scope, connection_id, action, outcome) -> None
    reserve_idempotency(connection_id, action, key, fingerprint) -> IdempotencyRecord
    finish_idempotency(connection_id, action, key, status, result: dict | None) -> None
    get_cursor(connection_id, name) -> str | None
    set_cursor(connection_id, name, value) -> None

class TaskQueueService(ABC):
    enqueue(job_type, payload: dict, run_at: datetime | None = None, dedupe_key: str | None = None) -> str
    claim(job_types: list[str], lease_seconds: int) -> Job | None
    complete(job_id) -> None
    fail(job_id, error: str, retry_in_seconds: int | None) -> None
```

`IdempotencyRecord(state: 'new' | 'running' | 'done' | 'unknown' | 'conflict', result: dict | None)`. `Job(id, type, payload, attempts)`.

### 4.3 Routes

| Method and path | Purpose |
|---|---|
| `GET /health` | Is it running (no auth) |
| `POST /v1/connections/session` | Body `{connector, returnUrl}`, returns `{connectUrl}` |
| `GET /v1/oauth/<connector>/callback` | Provider returns here (no product secret; `state` protects it) |
| `GET` and `POST /v1/connect/key/<session>` | Key-based tools (Keka): a form hosted by the service where the customer's admin pastes keys. The product never sees them. Added in A14. |
| `GET /v1/connections` | List this owner's connections |
| `POST /v1/connections/fake` | Fake mode only: create a connection without OAuth |
| `POST /v1/connections/<id>/actions/<action>` | Run an action |
| `DELETE /v1/connections/<id>` | Disconnect |

Actions: `message.send {target, text}`, `channel.list`, `user.findByEmail {email}`, `employee.list`, `employee.get {employeeId}`, `leave.list {status?, since?}` (the three HR actions are registered for `keka`), `contact.list`, `contact.get {contactId}`, `contact.search {email?, name?}` (at least one is required), `company.list`, `deal.list {stage?}` (registered for `hubspot` and `salesforce`), calendar and file actions (**Dev B designs in B11 and B13**), `email.send`, `email.reply {messageId, ...}`, `email.get {messageId}`, `email.list`, `email.listNew {cursor?, pageToken?}`.

Each tool registers its actions in its own file (`application/chat_actions.py`, `hr_actions.py`, `email_actions.py`) using `register_action(connector, name, handler, required: list[str], writes: bool)`, where `handler(adapter, credential, payload)` is async.

### 4.4 Environment (`connector_service/.env`, never committed)

```
APP_ENV=development
PORT=5100
USE_FAKE_ADAPTERS=false
PRODUCTS=voicelink:<sha256>,memry:<sha256>
TOKEN_ENCRYPTION_KEY=          # base64 of 32 random bytes
MONGODB_URI=                   # e.g. mongodb://127.0.0.1:27017/
MONGODB_DB=connector_service
PUBLIC_BASE_URL=               # public HTTPS address (tunnel to port 5100)
ALLOWED_RETURN_URLS=http://localhost:5100/health
SLACK_CLIENT_ID=
SLACK_CLIENT_SECRET=
HUBSPOT_CLIENT_ID=
HUBSPOT_CLIENT_SECRET=
SALESFORCE_CLIENT_ID=
SALESFORCE_CLIENT_SECRET=
```

`PRODUCTS` has no default, so it must be set. Add a product by appending `id:sha256`. Dev B adds Google and Microsoft names here. Keka needs no service-wide settings: its keys belong to each customer and are stored per connection.

## 5. Tasks

Size: S = 1, M = 2, L = 3 points. **Dev A: 29 done, 8 to go (A14, A15). Dev B: 22 before, about 32 now (B11 to B14 add 10).** Sizes are estimates; if one grows badly, tell the other and rebalance.

For every task: write the failing test, see it fail, implement, see all tests pass, commit. Tests use the in-memory adapters and fake vendor responses, never real vendors.

### Dev A

- [x] **A1 (M) Skeleton and contracts.** Folders, `requirements.txt` (`flask[async]`, `pymongo`, `cryptography`, `httpx`, `python-dotenv`, `pytest`), `.env.example`, `.gitignore`, `core/` types and errors, all ports, `config/` settings and registry.
  *Needs:* nothing.
  *Done when:* every port imports; startup fails when `APP_ENV` is missing, and when fakes are on in production.
- [x] **A2 (M) Flask app.** `app.py`, reply format, error mapping, product secret, `/health`, action registry and action route.
  *Needs:* A1.
  *Done when:* wrong secret gives 401; another product's connection gives 404; unknown action gives 404; an unexpected error gives `INTERNAL_ERROR` with no stack trace.
- [x] **A3 (M) Metadata store.** In-memory and Atlas adapters for every method in the port.
  *Needs:* A1.
  *Done when:* another product gets `None`; an OAuth state works once and not after expiry; a held lock can't be taken again until released or expired.
- [x] **A4 (S) Encrypted secret resolver.**
  *Needs:* A1, A3.
  *Done when:* the stored value contains no token text; it can't be opened under another connection ID or key.
- [x] **A5 (L) OAuth flow and Slack OAuth.** Session route, callback, `slack_oauth.py`, PKCE support, refresh under lock, `NEEDS_RECONNECT`. Slack bot scopes: `chat:write`, `channels:read`, `channels:history`, `users:read`, `users:read.email`. Keep Slack token rotation off.
  *Needs:* A2, A3, A4.
  *Done when:* a full connect works against fake responses; reused or expired state is refused; an unlisted return URL is refused; two requests refreshing together refresh once.
- [x] **A6 (M) Fake chat and HR adapters, and their actions.**
  *Needs:* A2, A3.
  *Done when:* all six actions answer in fake mode; missing input gives `INVALID_INPUT`.
- [x] **A7 (M) Real Slack adapter.** Slack answers HTTP 200 with `ok: false` on failure, so check `ok`.
  *Needs:* A5, A6.
  *Done when:* `ratelimited` maps to `RATE_LIMITED`, `invalid_auth` and `token_revoked` to `NEEDS_RECONNECT`, `channel_not_found` to `NOT_FOUND`; a real message arrives in the test workspace.
- [x] **A8 (L) Audit log, disconnect and revoke, `GET /v1/connectors` catalog, raw passthrough** (`/v1/connections/<id>/raw/<path>`).
  *Needs:* A5.
  *Done when:* audit entries hold no secrets or message text; disconnect revokes and deletes the credential; passthrough can't be pointed at another host.
- [x] **A9 (S) Separation guard.** A test that fails if any file under `connector_service/` (not `tests/`) imports from `server` or `client`; `PRODUCT_ID` has no default and startup fails without it; update the tests and `.env.example` that relied on the default.
  *Needs:* nothing.
  *Done when:* adding `import server` to any module fails the test; startup without `PRODUCT_ID` stops with a clear message.
- [x] **A10 (S) Keka, fake.** Register `keka` as an HR connector backed by fake data with Keka-style names; the three HR actions are registered for `keka`; `darwinbox` is removed from `CONNECTORS`, the registry and the HR actions.
  *Needs:* A6.
  *Done when:* `employee.list`, `employee.get` and `leave.list` answer for `keka` in fake mode; `darwinbox` is refused as an unknown connector; `GET /v1/connectors` lists `keka` (with `auth: fake` in fake mode) and no `darwinbox`.
- [x] **A11 (M) CRM contract and fake CRM.** Finalize the CRM types and `CRMService` (section 4) from both vendors' documented fields; add `instance_url` to `OAuthCredential`; fake adapter and the five CRM actions in `application/crm_actions.py`. Approved by Dev B.
  *Needs:* A6.
  *Done when:* all five actions answer in fake mode for `hubspot` and `salesforce`; missing input gives `INVALID_INPUT`; the secret store round-trips an `OAuthCredential` with and without `instance_url`.
- [x] **A12 (L) HubSpot.** *(Status 6 December: tried live against a free HubSpot account. Sign-in worked and `contact.list` returned 2 contacts. The app is a private-app project made with the HubSpot CLI, because a new account can't create one in the browser; it needs the `oauth` scope as well as the three CRM read scopes. `company.list` and `deal.list` each returned 1 real record, so those conversions are proven (the deal's amount, currency and association fields were not inspected against the plan). `contact.search` for a name ran without error but matched 0 (neither contact had that name), so name matching is not proven by a hit. **Not tried live:** refresh (access tokens last 30 minutes), revoke, `contact.get`, a search that finds a record, and the `401`/`403`/`429` mappings. Property names such as `associatedcompanyid` and `deal_currency_code`, and the deal association shape, are still unconfirmed against a real response.)* `hubspot_oauth.py` (authorization code, refresh tokens, short-lived access tokens) and `hubspot_crm.py` against the HubSpot contacts, companies and deals APIs. Scopes: contacts, companies and deals read.
  *Needs:* A5, A11, **HubSpot developer app and test account**.
  *Done when:* a full connect works against fake responses; `RATE_LIMITED` and `NEEDS_RECONNECT` map correctly; responses become `core` types from recorded samples; one real contact is read from the test account. Vendor bodies never reach the caller.
- [x] **A13 (L) Salesforce.** *(Status 6 December: tried live against a Developer Edition org. Sign-in (with PKCE) and `contact.list` worked, returning 0 contacts and then 1 after one was added. The app is an **External Client App**, because new orgs no longer allow a Connected App. `contact.search` for a name found the saved contact. `company.list` and `deal.list` ran without error but the org had no companies or deals, so those queries are accepted by Salesforce but their conversions are not proven on real rows. **Not tried live:** refresh, revoke, `contact.get`, any real company or deal row, an email search, and the `401`/`403`/`429` mappings. Field names, error codes and the API version `v62.0` are still from memory; the unexercised queries may need fixing against the real org. `Deal.currency` and `Deal.contact_id` are always `None` for Salesforce for now: `CurrencyIsoCode` fails in single-currency orgs, and a deal's contacts live in contact roles.)* `salesforce_oauth.py` and `salesforce_crm.py`. The adapter calls the `instance_url` saved on the credential, which must be HTTPS and on the Salesforce domain allow list (3.8). Filters become Salesforce queries, with input escaped so a name or email cannot change the query.
  *Needs:* A5, A11, **Salesforce developer org and connected app**.
  *Done when:* same checks as A12; an `instance_url` that is HTTP, local, private or not Salesforce is refused; a search term containing quotes cannot alter the query; the instance address is updated when a refresh returns a new one. PKCE rules checked against Salesforce documentation and recorded in 3.3.
- [ ] ~~**A14**~~ *(cancelled 7 December)* **(L) Real Keka adapter and hosted key-entry form.** Sign in with `client_id`, `client_secret`, `api_key` and scope `kekaapi` (token request, bearer token); the form in 4.3; the form is reached through a single-use session that expires in 10 minutes, like OAuth `state`; the keys are tested before saving and stored as a `KeyCredential`. **Blocked until a Keka account with API access exists.**
  *Needs:* A10, access.
  *Done when:* the three HR actions return `core` types from recorded sample responses; bad keys are refused with a clear error and nothing saved; the keys never appear in replies, logs or the audit log; the address rules in 3.8 are tested.
- [ ] **A15 (M) Slack webhooks and Keka polling** (`message.received`, `leave.approved`).
  *Needs:* A7, B8, B9. The Keka half also needs A14.
  *Done when:* a bad or old Slack signature is refused; the same event twice is delivered once; the cursor moves only after events are queued.

### Dev B

- [ ] **B1 (S) Review the contracts** (sections 3 and 4), especially email types, and confirm in the A1 pull request.
  *Needs:* A1.
- [ ] **B2 (M) Fake email adapter and the five email actions.**
  *Needs:* A2.
  *Done when:* all five answer in fake mode with the shared types.
- [ ] **B3 (L) Google OAuth and Gmail `send`, `reply`.**
  *Needs:* A5.
  *Done when:* a reply stays in the same thread; header injection through subject or address is refused; a revoked grant gives `NEEDS_RECONNECT`.
- [ ] **B4 (L) Gmail `get_message`, `list_messages`, `list_new`.**
  *Needs:* B3.
  *Done when:* `cursor=None` imports no old mail; an expired history ID gives `CURSOR_EXPIRED`; pages don't repeat messages.
- [x] **B5 (L) Microsoft OAuth and Outlook `send`, `reply`.** Create a draft, then send it, so an ID is returned. Request immutable IDs.
  *Needs:* A5.
  *Done when:* same checks as B3.
- [x] **B6 (L) Outlook `get_message`, `list_messages`, `list_new`** (inbox only).
  *Needs:* B5.
  *Done when:* same checks as B4.
- [ ] **B7 (M) Idempotency** in the action route, following 3.4.
  *Needs:* A2, A3.
  *Done when:* all four outcomes in 3.4 are tested, including two identical requests at once.
- [ ] **B8 (M) Task queue and scheduler**, Atlas and in-memory.
  *Needs:* A1.
  *Done when:* one job can't be claimed twice; a crashed worker's job returns after its lease; failures retry then stop.
- [x] **B9 (M) Event delivery** (signed, retried, dead-letter) **and mail events** (`mail.received`), including recovery from `CURSOR_EXPIRED` with an overlap search.
  *Needs:* B4, B6, B8.
  *Done when:* the signature is checkable; a product that is down gets retries; the cursor is saved only after all pages are stored.
- [x] **B10 (S) Rate limiting and connection health checks.**
  *Needs:* B8.
  *Done when:* a vendor's retry-after is respected; a dead connection becomes `needs_attention`.
- [x] **B11 (M) Calendar port, types and fake adapter, and its actions.** Dev B designs `CalendarService` and the event types. Approved by Dev A.
  *Needs:* A2, B1.
  *Done when:* the calendar actions answer in fake mode for `gcalendar` with the shared types.
- [x] **B12 (L) Google Calendar.** On the shared Google OAuth class from B3, as connector key `gcalendar`.
  *Needs:* B3, B11.
  *Done when:* same checks as B3 for sign-in and revoked grants; events return as `core` types.
- [x] **B13 (M) File port, types and fake adapter, and its actions.** Dev B designs `FileService` and the file types. Approved by Dev A.
  *Needs:* A2, B1.
  *Done when:* the file actions answer in fake mode for `gdrive`.
- [x] **B14 (L) Google Drive.** As connector key `gdrive` on the shared Google OAuth class.
  *Needs:* B3, B13.
  *Done when:* same checks as B12; file content is never written to logs or the audit log.
- *(Not scheduled)* Outlook calendar, only if the seniors ask.

## 6. Implementation flow

```
Stage 1   A1 ──► merge point 1 ──► B1
Stage 2   A: A2, A3, A4          B: B8 (needs only A1)
Stage 3   A: A5, A6, A7          B: B2, B7        ◄── first demo (4 December, done)
Stage 4   A: A8 (done)           B: B3, B4, B5, B6
Stage 5   A: A9, A10, A11        B: B11, B13 (ports and fakes), B9, B10
Stage 6   A: A12, A13            B: B12, B14
Stage 7   A: A14 (when access)   
Stage 8   A: A15
```

**Now, Dev A:** A9 → A10 → A11 → A12 → A13. A12 and A13 wait for the vendor test accounts and credentials; until then, work on the fakes.
**Now, Dev B:** B8 or B2 first (neither depends on the new scope), then B3 onward.

**Demo UI (later, separate from these tasks).** A UI that shows all tools together comes after the code is done and is not part of A or B. It will need a small backend that holds the product secret, one shared service instance and database, and one demo tenant and owner that both of us use. Planned when the tasks above are done.

### Slack demo setup (Dev A, from 4 December)

1. Create a Slack test workspace and app, add the bot scopes from A5, and add the redirect URL `<PUBLIC_BASE_URL>/v1/oauth/slack/callback`.
2. Start a tunnel to port 5100 and fill in `.env`.
3. `POST /v1/connections/session`, open `connectUrl`, approve.
4. Invite the app to a channel in Slack (`/invite @app-name`), or sending to it fails.
5. `channel.list`, then `message.send`.
6. Fake mode (restart with `USE_FAKE_ADAPTERS=true`) for the Keka and CRM actions. Say clearly that this data is fake.

## 7. Merging

**Branches:** `connector-layer` is shared. Dev A now works on a new branch `connector/keka-crm` (the old `connector/slack-darwinbox` was deleted after merge point 3), Dev B on `connector/email`.

| Merge point | When | What goes in | Check before continuing |
|---|---|---|---|
| 1 | A1 done | Skeleton and contracts | Dev B has reviewed. **Dev B starts coding after this.** |
| 2 | A2, A3, A4 done | App, store, secrets | Tests pass; Dev B can run the app |
| 3 | A5, A6, A7 done (plus B2 if ready) | **Demo** | Live Slack message sent; fake actions answer |
| 4 | A8, B7, B8 done | Idempotency and queue | Both tools' tests pass; sends now require a key |
| 5 | B3 + B4 done, then again after B5 + B6 | One merge per mail provider | Real test mailbox tried |
| 5b | A9, A10, A11 done | Separation guard, Keka fake, CRM contract and fake | Tests pass |
| 5c | B11, B13 done | Calendar and file contracts and fakes | Tests pass |
| 6 | A12, A13 done | HubSpot and Salesforce | Tried against the real test accounts |
| 6b | B12, B14 done | Google Calendar and Drive | Real test account tried |
| 6c | A14 done | Keka real | Tried against a real Keka account (when access exists) |
| 7 | B9, B10, A15 done | Events | One event of each kind delivered end to end |

A1 comes first and alone. Merge points 5 and 6 don't depend on each other.

**At every merge point**

1. `git fetch origin`
2. On your branch: `git merge origin/connector-layer`
3. Fix conflicts, then run `pytest connector_service/tests`.
4. Push and open a pull request **into `connector-layer`** (not `main`).
5. The other person reviews and merges.
6. Both pull `connector-layer` into their branches before carrying on.

**Avoiding conflicts:** in `config/registry.py`, `requirements.txt` and `.env.example`, add lines and don't reorder. Keep each tool's code in its own files. Tell each other before changing anything in `ports/` or `core/`. Never commit `.env`.

## 8. Review focus

Check these in every review; each has a test in the task named.

1. A caller using another product's connection ID gets `NOT_FOUND` (A3, A2).
2. Tokens, secrets or vendor bodies never appear in replies, logs or audit entries (A2, A4, A8).
3. A send that times out is not sent again automatically (B7).
4. An expired mail cursor recovers without losing or duplicating mail (B4, B6, B9).
5. Two workers refreshing or claiming at once do the work once (A5, B8).
6. A search term with quotes or query syntax cannot change a Salesforce query, and an `instance_url` that isn't HTTPS on a Salesforce domain is refused (A13).
7. Keka keys, and any other pasted keys, never appear in replies, logs or the audit log, and the key form's session works once (A14).

## 9. Open items

| Item | Who | Effect |
|---|---|---|
| Keka account with API access (paid add-on; trial coverage unknown) | A, with senior | Blocks A14 and the Keka half of A15; HR types may change |
| HubSpot developer app and test account | A | Done 6 December |
| Whether a customer's admin must pre-approve the Salesforce app; production versus sandbox sign-in address | A | Developer org and External Client App done 6 December; sandbox sign-in is not supported |
| What the seniors want from CRM and HR (read-only now; writes later?) | A, with senior | The read-only set in A11 is Dev A's proposal |
| Fake mode is service-wide, so fake Keka data can't be shown beside real connections in one running instance | A | Decide before the demo whether a connection can be marked as demo data |
| Confirm HubSpot as a launch tool | A, with senior | Scope of A12 |
| Customer's Keka subdomain or address: per customer? | A | Whether A14's form collects an address and 3.8 applies |
| Outlook calendar wanted? | B, with senior | Adds a task |
| Enforcing Slack PKCE | A | Differs from the PDF until resolved |
| Salesforce sandbox sign-in (`test.salesforce.com`) and My Domain login addresses | A | The adapter signs in only at `login.salesforce.com` (production) |
| Darwinbox | closed | Dropped, replaced by Keka |
