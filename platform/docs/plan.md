# Connector Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Product name:** CelerisBridge (not Flowise / VoiceLink).

**Pivot (2026-12-09):** Bridge is the **control plane** — Connected Apps lists **products** using each tool (not Connect/Activity). Credentials / Variables / API Keys are live. Memry (and VoiceLink) connect accounts via Connector Service `/v1` only; see `docs/MEMRY_CONNECTOR_API.md`. Admin APIs live on the service under `/v1/admin/*` (platform Bearer).

**Change (2026-12-18):** Bridge is also a product on the Connector Service: people connect tools in Bridge, and it is listed as **Celeris Bridge** among the connected products. The admin pages stay. See [../../docs/superpowers/specs/2026-12-18-celeris-bridge-as-product-design.md](../../docs/superpowers/specs/2026-12-18-celeris-bridge-as-product-design.md).

**Goal (updated):** Flowise-style admin shell. Connected Apps = products-per-tool. API Keys / Credentials / Variables backed by admin APIs + Bridge Mongo for key metadata. Other sidebar modules remain placeholders.

**Architecture:** React client → Node/Express server → Connector Service. Platform product secret calls `/v1/admin/*`. Consumer connect/action routes may still exist on the server but are not the Bridge UX.

**Tech Stack:** Node 22, Express 5, Mongoose, local MongoDB (port 27017), React + Vite, plain JavaScript (ES modules), `node:test` + `supertest` for the server, Vitest + Testing Library for the client.

**Spec:** This file. The design is the "Design" section below.

---

## 0. Rules. Read before anything else

### Allowed
- Create and edit files inside `C:\Users\saraj\Desktop\LuronAI\VoiceLink-platform\` only.
- **Read** the Connector Service and VoiceLink code for reference, for example `git show connector-layer:connector_service/api/routes.py`.
- Create the one branch `platform` and commit to it.
- Use these npm packages without asking. Server: `express`, `mongoose`, `cookie-parser`, `supertest` (dev). Client: `react`, `react-dom`, `react-router-dom`, `vite`, `@vitejs/plugin-react`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/user-event` (dev). UI libraries only if the user's UI instructions ask for them.

### Not allowed
- **No changes** (apart from the service `.env` lines under "The service `.env`") to anything under `C:\Users\saraj\Desktop\LuronAI\VoiceLink\` (the service folder) or the other worktrees (`VoiceLink-merge`, `VoiceLink-phase3`). No branch switching there.
- No commits, merges, rebases or pushes to `merged-features`, `connector-layer`, `main`, `connector/*`, or any branch not listed above.
- No `git push`, pull request or remote change until the user says yes, each time.
- No force push, `reset --hard`, `clean -fd`, branch deletion or history rewriting.
- **Never see or write a secret.** Do not open, print, copy or search any `.env` file directly (no read tool, `cat`, `Get-Content` or grep). Use only the script described under "The service `.env`".
- Never commit a secret, `.env`, `node_modules`, or real account data (messages, contacts, emails) in fixtures.
- The product secret never reaches the browser: not in client code, `VITE_*` variables, replies or logs.
- The client never calls port 5100 or any vendor API directly. Only `/api/...` on the platform server.
- No imports from VoiceLink's `client/` or `server/`, or from `connector_service/`. Copying a small idea is fine; rewrite it here.
- No action outside the allow list (section "Action allow list"). All of the service's current actions are on it.
- No automatic retry of any action that writes.
- Do not log message text, email bodies, contact data, passwords, cookies, secrets or connect URLs.
- No `dangerouslySetInnerHTML`. Everything from a tool is untrusted text.
- No extra features: no password reset, teams, billing, deployment, Docker, TypeScript. **Exception:** store and return the two account roles below (`super_admin`, `client_admin`). Do not invent permission matrices beyond what this plan states.
- Do not run **any writing action** against a real account without the user naming the exact target (channel, recipient, event or file) and saying yes. Use test accounts, and only delete or cancel things you created for the test.

### The service `.env`
`VoiceLink\connector_service\.env` holds real secrets. You may add the platform's fields and check the setup, only through `scripts/service-env.mjs` (built in Task 8):

| Command | Does |
|---|---|
| `check` | For each key: name, and `set` or `empty`. Prints values only for `ALLOWED_RETURN_URLS`, `USE_FAKE_ADAPTERS`, `PUBLIC_BASE_URL`, `WEBHOOK_URL_PLATFORM` |
| `append PRODUCTS platform:<hash>` | Adds one comma-separated entry, keeping the others |
| `append ALLOWED_RETURN_URLS <url>` | Same |
| `add WEBHOOK_URL_PLATFORM <url>` | Adds the line if the key is absent |
| `add WEBHOOK_SECRET_PLATFORM` | Adds the key with an **empty** value, for the user to fill |

Any other key or command is refused. The script never prints another value and never makes a copy of the file. Secrets (including `CONNECTOR_PRODUCT_SECRET` and `CONNECTOR_WEBHOOK_SECRET` in the platform's own `server\.env`) are typed by the user. The SHA-256 hash of the product secret is not the secret; the user may give it to you. Ask before changing `USE_FAKE_ADAPTERS`: the user does that one.

### Stop and ask the user when
- The service behaves differently from this plan (do not patch the service; report it).
- A task needs a change outside `VoiceLink-platform\`, a new dependency, or a disallowed action.
- A test still fails after you have found no cause. Never delete or weaken a test to pass.
- The user's UI instructions conflict with a rule here.

### UI instructions
The shell look is fixed in this plan (CelerisBridge brand + Flowise-style layout below). The user may still give finer component details; they decide remaining **appearance**. This plan decides **data, behaviour, states and safety**. If shell or Connected Apps UI details are still missing when you reach Task 3, ask before implementing Task 3. Do not invent interiors for non–Connected Apps modules.

---

## Design

### Why
The senior wants **CelerisBridge**, a new platform separate from VoiceLink, with its own admin UI. It calls our Connector Service and surfaces our tools under **Connected Apps**. VoiceLink stays as it is in `merged-features`.

### Branding
- Display name: **CelerisBridge**.
- Logo: three ascending vertical bars (mark) + the wordmark "CelerisBridge". Retint the mark purple to match the shell accent; do not keep Flowise branding.
- Visible copy, page titles and README use CelerisBridge.

### Roles
- Two account types: `super_admin` and `client_admin`.
- **v1 access:** both roles can use every surface we ship in this plan (shell modules + Connected Apps). Finer permission differences are **out of scope** until the user defines them.
- Auth replies include `role` on the user object. Do not build role-gated UI or routes until then.

### App shell (appearance)
Copy the Flowise admin chrome (reference screenshot provided by the user), branded as CelerisBridge:

- Top bar: CelerisBridge logo + hamburger; user area on the right (name/role label as available).
- Left sidebar with the modules below; active item uses a light purple background and purple text.
- Main content area: page title, short subtitle where useful, light background, soft rounded cards, search / primary actions / view toggles when a screen needs them.
- Visual language: white / light-gray shell, soft borders, purple accent for active nav (aligned with the reference, not a new theme).

**Sidebar order (exact):**
1. Chatflows
2. Agentflows
3. **Connected Apps** ← new; placed directly under Agentflows
4. Executions
5. Assistants
6. Tools
7. Credentials
8. Variables
9. API Keys
10. Document Stores
11. Evaluations group label, then: Datasets, Evaluators, Evaluations

**Module interiors:** only **Connected Apps** is fully specified by this plan (connector catalog, connections, actions, activity). Every other sidebar module is a **shell**: route + empty / "Coming soon" placeholder until the user adds content later. Do not invent Chatflows/Agentflows/etc. behaviour.

### Connected Apps
Connected Apps is the connector platform surface: list tools from the Connector Service (merged with the allow list), connect / disconnect accounts, run allowed actions, handle OAuth return, and show activity/events. Behaviour, API and safety rules in the rest of this plan apply here.

### Layout on disk
```
LuronAI\
  VoiceLink\            branch connector-layer   runs the service (do not touch)
  VoiceLink-platform\   branch platform          this app
    client\   server\   docs\   README.md   .gitignore
```

### Ports
| Process | Port |
|---|---|
| Connector Service | 5100 |
| Platform server | 5300 |
| Platform client (Vite, proxies `/api` to 5300) | 5174 |

Always browse `http://localhost:5174` (not `127.0.0.1`), or the sign-in return and cookie will not match.

### Branch
All work happens on `platform`, with a commit after each task. No other branches. Stop at each gate for the user's yes before going on. Task 11 (Teams) waits for Developer B.

### Connector Service contract (verified in code, 8 December 2026)

Header on every `/v1` call: `Authorization: Bearer <platform secret>`.
Success: `{"ok":true,"data":...}`. Failure: `{"ok":false,"error":{"code","message","retryable"}}`.

| Call | Body | `data` |
|---|---|---|
| `GET /v1/connectors` | | `{connectors:[{id,type,auth,passthrough,actions:[{name,required,writes}]}]}`; `auth` is `oauth`, `key` or `fake` |
| `GET /v1/connections` | | `{connections:[{id,connector,status,account_label,created_at,reference}]}`; oldest first, **includes disconnected** |
| `POST /v1/connections/session` | `{connector,returnUrl,reference}` | `{connectUrl}`; link lasts 10 minutes; `reference` is 1-128 chars |
| `POST /v1/connections/fake` | `{connector}` | one connection (fake mode only, else `NOT_FOUND`). **Its `reference` is always null** |
| `DELETE /v1/connections/<id>` | | `{id,status:"disconnected",revoked:true\|false\|null}` |
| `POST /v1/connections/<id>/actions/<name>` | the action's fields | the action's result |

- `returnUrl` must exactly match an entry in the service's `ALLOWED_RETURN_URLS`.
- Return from sign-in: `<returnUrl>?status=connected&connectionId=...` or `?status=error&error=<access_denied|failed|CODE>`.
- Statuses: `connected`, `needs_attention`, `disconnected`.
- Writing actions require an `Idempotency-Key` header (max 256 chars). Same key and body returns the saved result.
- Error codes: `INVALID_INPUT` 400, `UNAUTHORIZED` 401, `FORBIDDEN` 403, `NOT_FOUND` 404, `NEEDS_RECONNECT` / `IDEMPOTENCY_CONFLICT` / `REQUEST_IN_PROGRESS` / `CURSOR_EXPIRED` 409, `RATE_LIMITED` 429 (may send `Retry-After`), `PROVIDER_ERROR` / `OUTCOME_UNKNOWN` 502, `INTERNAL_ERROR` 500.
- **Naming is mixed.** Request fields are camelCase (`pageToken`). Results are mostly snake_case (`next_page_token`, `account_label`). Pass results through unchanged.
- `limit` must be a JSON integer 1-1000; booleans must be real booleans; times are ISO 8601.

Connectors today: `slack` (chat), `gmail` and `outlook` (email), `hubspot` and `salesforce` (crm), `gcalendar` (calendar), `gdrive` (files). `teams` is not there yet.

### Action allow list
Enforced on the server. Everything else is refused, even if the catalog offers it.

| Connector | Action | Fields (`*` required) | Result |
|---|---|---|---|
| slack | `channel.list` | `pageToken`, `limit` | `{channels:[{id,name}],next_page_token}` |
| slack | `user.findByEmail` | `email*` | `{id,name,email}` |
| slack | `message.send` (**write**) | `target*` (channel id), `text*` | `{message_id,channel_id,sent_at}` |
| hubspot, salesforce | `contact.list` | `pageToken`, `limit` | `{items:[{id,name,email,phone,company_id,updated_at}],next_page_token}` |
| hubspot, salesforce | `contact.get` | `contactId*` | one contact |
| hubspot, salesforce | `contact.search` | `email`, `name` (at least one), `pageToken` | contact page |
| hubspot, salesforce | `company.list` | `pageToken`, `limit` | `{items:[{id,name,domain,industry}],next_page_token}` |
| hubspot, salesforce | `deal.list` | `stage`, `pageToken` | `{items:[{id,name,stage,amount,currency,close_date,contact_id,company_id}],next_page_token}`; `amount` is text |
| gmail, outlook | `email.list` | `sender`, `subject`, `unread`, `after`, `before`, `pageToken`, `limit` | `{items:[{id,thread_id,sender,to,subject,received_at,unread,text,html,cc,attachments}],next_page_token}` |
| gmail, outlook | `email.get` | `messageId*` | one message |
| gcalendar | `calendar.listCalendars` | | `{calendars:[{id,name,primary}]}` |
| gcalendar | `calendar.listEvents` | `calendarId`, `after`, `before`, `query`, `pageToken`, `limit` | `{items:[{id,calendar_id,title,description,location,start_at,end_at,all_day,attendees,status,updated_at}],next_page_token}` |
| gcalendar | `calendar.getEvent` | `eventId*`, `calendarId` | one event |
| gdrive | `drive.list` | `pageToken`, `limit`, `query` | `{items:[{id,name,mime_type,size,parent_id,modified_at,web_url}],next_page_token}` |
| gdrive | `drive.get` | `fileId*` | one file |

| gmail, outlook | `email.send` (**write**) | `to*` (list), `subject*`, `text*`, `cc` (list), `bcc` (list) | `{message_id,thread_id,sent_at}` |
| gmail, outlook | `email.reply` (**write**) | `messageId*`, `text*`, `replyAll` | `{message_id,thread_id,sent_at}` |
| gmail, outlook | `email.listNew` | `cursor`, `pageToken` | `{messages,deleted_ids,next_page_token,next_cursor}` |
| gcalendar | `calendar.createEvent` (**write**) | `title*`, `startAt*`, `endAt*`, `description`, `location`, `allDay`, `attendees` (list), `calendarId` | one event |
| gcalendar | `calendar.updateEvent` (**write**) | `eventId*` plus every createEvent field | one event |
| gcalendar | `calendar.cancelEvent` (**write**) | `eventId*`, `calendarId` | `{cancelled:true}` |
| gdrive | `drive.download` | `fileId*` | `{id,name,mime_type,contentBase64}` |
| gdrive | `drive.upload` (**write**) | `name*`, `mimeType*`, `contentBase64*`, `parentId` | one file |
| gdrive | `drive.delete` (**write**) | `fileId*` | `{deleted:true}` |

All actions the service offers today are enabled. An action the service adds later stays off until it is added to this table (the UI shows it as "Not enabled").

**Rules for particular actions**
- Every **write** needs a confirmation naming what will happen and to what. `drive.delete` and `calendar.cancelEvent` say "This cannot be undone". Drive delete is permanent, not a move to the bin.
- `calendar.updateEvent` **replaces the whole event**: a field left out is wiped. The form must first load the event with `calendar.getEvent`, fill every field with its current value, and send them all back.
- `drive.upload` is a file picker, not a text box: the client fills `name`, `mimeType` and `contentBase64`. Maximum file size 5 MB, checked in the client and the server.
- `drive.download` saves a file in the browser. Never display or render the content in the page.
- `html` is never sent for email; messages are plain text.
- The Google Drive sign-in asks only for `drive.file`, so Drive actions see **only files created through our app**. An empty list on a new account is correct, and the UI says so. Do not change the scope.

The server removes every `html` key from email results.

### Platform API (what the client uses)
Same reply envelope as the service. All routes except register, login and the event receiver need the session cookie. Every non-GET browser route needs the header `X-Requested-With: platform`.

| Route | Body | `data` |
|---|---|---|
| `POST /api/auth/register`, `POST /api/auth/login` | `{email,password}` (register may accept `role`: `super_admin` \| `client_admin`; default `client_admin` if omitted) | `{user:{id,email,role}}` |
| `POST /api/auth/logout` | | `{}` |
| `GET /api/auth/me` | | `{user:{id,email,role}}` |
| `GET /api/tools` | | `{mode:"live"\|"fake",tools:[{id,name,kind,available,actions:[{name,writes,enabled,fields:[{name,type,required}]}]}]}` |
| `GET /api/connections` | | `{connections:[{id,connector,status,accountLabel,createdAt}]}` |
| `POST /api/connections/session` | `{connector}` | `{connectUrl}` (live) or `{connection}` (fake) |
| `DELETE /api/connections/:id` | | `{revoked}` |
| `POST /api/connections/:id/actions/:action` | `{payload}` + `Idempotency-Key` for writes | `{result}` |
| `GET /api/events?before=<ISO>&limit=<1-100>` | | `{events:[{id,type,connector,connectionId,createdAt,data}],nextBefore}` |
| `POST /api/events/connector` | signed by the service | 204 |

`type` of a field is `text`, `longtext`, `number`, `boolean`, `datetime`, `list` (sent as an array of strings) or `file`.
Platform-only error codes: `ACTION_NOT_ALLOWED` 403, `CONNECTOR_UNREACHABLE` 503, `CONNECTOR_BAD_REPLY` 502, `EMAIL_TAKEN` 409.

### Screens (shell look from Branding / App shell; Connected Apps behaviour from this table)
| Route | Must have |
|---|---|
| `/login` | CelerisBridge branding; register and sign in; errors shown; role stored as above |
| `/` or default after login | app shell; land on Connected Apps or a neutral home inside the shell |
| Shell routes for Chatflows, Agentflows, Executions, Assistants, Tools, Credentials, Variables, API Keys, Document Stores, Datasets, Evaluators, Evaluations | sidebar entry works; placeholder content only ("Coming soon" or empty state). No invented features |
| `/connected-apps` (Connected Apps list; former `/tools`) | one card per connector tool with name, kind and status; Teams card marked "Coming soon" when `teams` is absent |
| `/connected-apps/:connector` | accounts (there can be several), connect, disconnect with confirmation, account picker, action forms, results |
| `/connected` | handles the sign-in return, then goes to that Connected Apps tool |
| `/activity` | events, newest first, with "load more" (reachable from Connected Apps / shell as appropriate) |

Every data view has loading, empty, error and success states. Sidebar highlights **Connected Apps** on Connected Apps routes.

---

## Review Focus
1. User B uses user A's connection id → `NOT_FOUND`, and the service is never called (Task 7).
2. Double-clicked or timed-out send → sent at most once; timeout says "may have been sent" (Tasks 4, 8).
3. Service not running → clear "service not reachable" message, app stays usable (Tasks 6, 4).
4. Service in fake mode → visible "Sample data" banner, and connect still works (Tasks 7, 4).
5. Forged, stale or repeated event → refused or stored once (Task 9).

---

## Tasks

Test commands: `npm test` in `server\` and in `client\`. A task is done when its tests pass and it is committed.

### Task 1: Branch, folder and skeleton

**Files:** Create `README.md`, `.gitignore`, `docs/plan.md` (a copy of this file).

- [ ] Check `C:\Users\saraj\Desktop\LuronAI\VoiceLink-platform` does not exist and no `platform` branch exists (`git branch -a`). If either does, stop and ask.
- [ ] From `VoiceLink\`: `git worktree add --orphan -b platform ../VoiceLink-platform`
- [ ] Add `.gitignore` covering `node_modules/`, `dist/`, `.env`, `.env.*`, `!.env.example`, `*.log`.
- [ ] Add `README.md` with the layout, ports and run commands (Task 10 completes it).
- [ ] Copy this plan to `docs/plan.md`.
- [ ] Verify: `git ls-files` after commit shows only these three files, and `git -C ../VoiceLink status` is unchanged from before.
- [ ] Commit: `chore: start the connector platform`

### Task 2: Client scaffold and sample data

**Files:** `client/package.json`, `client/vite.config.js` (port 5174, `strictPort`, proxy `/api` → `http://127.0.0.1:5300`), `client/src/{main.jsx,App.jsx}`, `client/src/api/{index.js,sample.js,http.js,errors.js}`, `client/src/api/sample.test.js`.

**Produces:** `api` with `register(email,password)`, `login(email,password)`, `logout()`, `me()`, `tools()`, `connections()`, `connect(connector)`, `disconnect(id)`, `runAction(id, action, payload, idempotencyKey?)`, `events({before,limit})`. Each resolves to the `data` shape in "Platform API", or throws `ApiError {code,message,retryable,status}`. `api/index.js` exports the sample version when `import.meta.env.VITE_SAMPLE_DATA === "true"`, else the HTTP one (`http.js` is written in Task 8).

- [ ] Tests: `tools()` returns the seven connectors; every action name and field matches the allow list table; every action in the table has `enabled:true`; `connect("slack")` then `connections()` includes a `connected` Slack account; `runAction` on an action not in the table throws `ACTION_NOT_ALLOWED`; result keys are snake_case as in the table.
- [ ] Run and see them fail, implement, run and see them pass.
- [ ] Use obviously made-up names and `example.com` addresses.
- [ ] Commit: `feat(client): scaffold with sample data`

### Task 3: Screens (CelerisBridge shell + Connected Apps)

**UI direction is in Branding / App shell above.** Ask the user only if a shell detail is still unclear; do not invent non–Connected Apps module interiors.
**Files:** `client/src/layout/*` (top bar, sidebar, shell), `client/src/pages/{Login,ConnectedApps,ToolDetail,Connected,Activity,Placeholder}.jsx`, `client/src/components/*`, `client/src/tools/meta.js` (display name and icon by connector id, with a fallback), CelerisBridge logo asset (retinted mark), tests beside each page / layout.

- [ ] Shell: CelerisBridge logo + wordmark; sidebar modules in the exact order under App shell, with **Connected Apps** directly under Agentflows; active nav styling; non–Connected Apps routes render placeholders only.
- [ ] Tests: Connected Apps lists every tool from `api.tools()` plus a "Coming soon" Teams card only when `teams` is absent; an unknown connector id from the API still renders with the fallback; a signed-out visit to `/connected-apps` goes to `/login`; a visible "Sample data" banner shows when sample data is on or `mode === "fake"`; sidebar shows Connected Apps under Agentflows; placeholder modules render without crashing.
- [ ] Implement from the "Screens" table. Build tool cards and action forms from `api.tools()`, never from a hardcoded action list.
- [ ] Commit: `feat(client): CelerisBridge shell and Connected Apps screens`

### Task 4: Behaviour: connect, run, errors

**Files:** `client/src/components/{ActionForm,ResultView,ConfirmDialog,ErrorNotice}.jsx` and tests.

- [ ] Tests: required fields block submit; `number` fields are sent as integers, `boolean` as booleans, empty optional fields are omitted; `list` fields are sent as arrays; the update-event form is prefilled from `calendar.getEvent` and sends unchanged values back; a file over 5 MB is refused before sending; download saves a file and renders none of it; delete and cancel show "This cannot be undone"; a write action shows a confirmation naming the target and does nothing on cancel; the button is disabled while running; one `Idempotency-Key` (`crypto.randomUUID()`) is made per confirmed send and reused if the user retries the same unchanged form after `REQUEST_IN_PROGRESS`, new after any edit or success; `OUTCOME_UNKNOWN` shows "It may have happened already. Check in the app before trying again." with no retry button; `NEEDS_RECONNECT` offers Reconnect; `CONNECTOR_UNREACHABLE` shows the message and the page stays usable; `<img onerror>` in a result appears as literal text; a `web_url` is a link only if it starts with `https://`.
- [ ] `/connected`: tests for `status=connected` (refresh connections, go to that tool), `access_denied` ("You did not approve access"), and any other error (generic message; never echo the raw query value).
- [ ] Next-page button passes `next_page_token` back as `pageToken`.
- [ ] Commit: `feat(client): actions, confirmation and errors`
- [ ] Gate: show the user the click-through with sample data. Go on only after their yes.

### Task 5: Server scaffold and login

**Files:** `server/package.json`, `server/.env.example`, `server/src/{server.js,app.js,config.js,respond.js}`, `server/src/models/{User.js,Session.js}`, `server/src/auth/{password.js,session.js,routes.js}`, `server/src/tests/auth.test.js`.

**Produces:** `createApp(config)`; `requireUser` middleware setting `req.user = {id,email,role}`; `ApiError(code,message,status,retryable)`. User model stores `role` as `super_admin` or `client_admin` (default `client_admin`). Both roles share the same access in v1.

`.env.example`:
```
PORT=5300
CLIENT_ORIGIN=http://localhost:5174
MONGODB_URI=mongodb://127.0.0.1:27017/connector_platform
CONNECTOR_SERVICE_URL=http://127.0.0.1:5100
CONNECTOR_PRODUCT_SECRET=
CONNECTOR_WEBHOOK_SECRET=
```
Scripts: `dev` = `node --watch --env-file=.env src/server.js`; `test` = `node --test`. Tests use the database `connector_platform_test` and refuse to run against a name not ending in `_test`. The server listens on `127.0.0.1`.

- [ ] Passwords: `crypto.scrypt` with a random salt, `timingSafeEqual`, minimum 10 characters. Sessions: random 32-byte token, only its SHA-256 stored, 7-day expiry; cookie `HttpOnly`, `SameSite=Lax`, `Secure` when `NODE_ENV=production`.
- [ ] Tests: register then `me` (includes `role`); register with `super_admin` / `client_admin`; omitted role defaults to `client_admin`; invalid role → `INVALID_INPUT`; duplicate email → `EMAIL_TAKEN`; wrong password and unknown email give the same `UNAUTHORIZED` message; logout ends the session; a POST without `X-Requested-With: platform` → `FORBIDDEN`; non-string `email` such as `{"$ne":null}` → `INVALID_INPUT`; no password hash in any reply.
- [ ] Commit: `feat(server): accounts and sessions`

### Task 6: Service client and tool catalog

**Files:** `server/src/connector/{client.js,policy.js}`, `server/src/routes/tools.js`, `server/src/tests/{stubService.js,client.test.js,tools.test.js}`.

**Produces:** `callService(method, path, {body, idempotencyKey, write})` → `data`; `ALLOWED_ACTIONS` (the table, as `connector → action → fields with type and required, writes`); `startStubService()` for tests (an in-process HTTP server with the service's envelope that records requests). Reference: `git show connector-layer:server/src/services/connectors/connectorServiceClient.js`.

- [ ] Tests: sends the Bearer secret; passes through the service's code, message, status and `retryable`; no server on the port → `CONNECTOR_UNREACHABLE`; non-JSON reply → `CONNECTOR_BAD_REPLY`; a write that times out (15 s, shortened in test) → `OUTCOME_UNKNOWN`, `retryable:false`, exactly one request made; the secret appears in no error or log.
- [ ] `/api/tools` tests: merges the catalog with the allow list; an unknown action is `enabled:false`; an unknown connector still appears; `mode` is `fake` when any catalog `auth` is `fake`.
- [ ] Commit: `feat(server): connector client and tool catalog`

### Task 7: Connections, per user

**Files:** `server/src/models/ConnectionOwner.js`, `server/src/connector/ownership.js`, `server/src/routes/connections.js`, `server/src/tests/connections.test.js`.

**Ownership rule:** a connection belongs to a user when `reference === user.id`, **or** (fake connections only, whose reference is null) a `ConnectionOwner {connectionId,userId}` row written by this server right after `POST /v1/connections/fake`. Anything else is invisible. The secret separates products, not users: this rule is the only thing separating our users.

**Produces:** `listOwned(userId)`; `getOwned(userId, id)` (throws `NOT_FOUND`).

- [ ] Tests: list shows only own, hides `disconnected` and ownerless ones, returns only the five public fields; session sends `reference = user.id` and `returnUrl = CLIENT_ORIGIN + "/connected"` and ignores any `reference` or `returnUrl` from the browser; unknown connector → `NOT_FOUND`; fake mode creates and records ownership, and user B cannot see it; user B deleting A's id → `NOT_FOUND` with **no** DELETE reaching the stub; ids not matching `^[A-Za-z0-9_.:-]{1,128}$` → `INVALID_INPUT`.
- [ ] Disconnect passes `revoked` through. On `false`, the client says "Remove the app in the provider's settings too."
- [ ] Commit: `feat(server): per-user connections`

### Task 8: Actions and real data in the client

**Files:** `scripts/service-env.mjs`, `scripts/service-env.test.mjs`, `server/src/routes/actions.js`, `server/src/tests/actions.test.js`, `client/src/api/http.js`, `client/src/api/http.test.js`.

- [ ] Server tests: an action not in the table → `ACTION_NOT_ALLOWED` and no request to the stub; every write in the table is marked `writes`; an action allowed for another connector is refused; fields not listed are dropped; write without a key matching `^[A-Za-z0-9-]{8,128}$` → `INVALID_INPUT` (the server never invents one); the key is forwarded unchanged; `html` keys are removed at any depth; another user's id → `NOT_FOUND`; request body over 100 KB is refused, except `drive.upload`, which allows a 5 MB file (7 MB body) and refuses a larger one; `contentBase64` is never logged.
- [ ] `http.js` implements the `api` interface with `credentials: "same-origin"` and the `X-Requested-With` header; tests assert both and the `ApiError` mapping. A 401 returns the user to `/login`.
- [ ] Commit: `feat: run actions through the platform server`
- [ ] Build `service-env.mjs` as described under "The service `.env`", taking `--file <path>`. Tests run on a made-up file only (`node --test scripts/`): `check` output contains no secret value; `append` keeps the `voicelink` entry and does not add a duplicate; `add` leaves an existing value alone; any other key is refused; all other lines are byte-for-byte unchanged.
- [ ] Live setup. The **user** makes the secret: `python -c "import secrets,hashlib;s=secrets.token_urlsafe(32);print(s);print(hashlib.sha256(s.encode()).hexdigest())"`, puts the secret in `VoiceLink-platform\server\.env`, and gives you the hash. You then run, with `--file ..\VoiceLink\connector_service\.env`: `check`, `append PRODUCTS platform:<hash>`, `append ALLOWED_RETURN_URLS http://localhost:5174/connected`, `check`. Report `USE_FAKE_ADAPTERS` (it affects every product, VoiceLink included). The user restarts the service.
- [ ] Gate, with the user: fake mode first (every tool connects, every action runs once), then live Slack, HubSpot, Salesforce. Warn first: disconnecting a Slack workspace here can break VoiceLink's connection to the same workspace. Go on only after their yes.

### Task 9: Receive events

**Files:** `server/src/models/Event.js`, `server/src/events/{verify.js,routes.js}`, `server/src/tests/events.test.js`.

The service POSTs `{id,type,createdAt,connectionId,connector,reference,data}` with header `Connector-Signature: t=<unix seconds>,v1=<hex>`, where `v1` = HMAC-SHA256(secret, `"<t>." + raw body`).

- [ ] `verifySignature(secret, rawBuffer, header, nowSeconds)`: constant-time compare, refuse `t` more than 300 s off. Mount the receiver with `express.raw({type:"application/json", limit:"1mb"})` **before** any JSON parser; no cookie and no `X-Requested-With` needed.
- [ ] Tests: good signature → 204 and stored; wrong secret, changed byte, stale `t`, missing header → 401 and nothing stored; same `id` twice (also concurrently) → 204 both, one row (unique index); owner found by `reference`, else `ConnectionOwner`; no known owner → 204, not stored; `GET /api/events` shows only own events, newest first, `limit` capped at 100; `html` keys removed before storing.
- [ ] Expire stored events after 30 days (TTL index).
- [ ] Commit: `feat(server): receive connector events`

### Task 10: Activity screen, docs, end-to-end

**Files:** `client/src/pages/Activity.jsx` and test, `README.md`.

- [x] Activity polls every 5 s while visible, de-duplicates by `id`. Show readable lines for `message.received` (`channelId,userId,text,ts`), `mail.received`, `calendar.updated`, `drive.fileChanged`, and `contact|deal|company.created|updated|deleted`; any other type shows its name. `data` shapes differ by source (HubSpot: `{id,property,value}`), so a missing field must not crash. Test each.
- [x] README: setup, `.env` keys, the four run commands, troubleshooting.
- [x] Run `add WEBHOOK_URL_PLATFORM http://127.0.0.1:5300/api/events/connector` and `add WEBHOOK_SECRET_PLATFORM`. Matching secrets set in service `WEBHOOK_SECRET_PLATFORM` and platform `CONNECTOR_WEBHOOK_SECRET`. Check with `check`, then restart service and worker.
- [x] Verify delivery: from `VoiceLink\`, `connector_service\.venv\Scripts\python -m connector_service.devtools.send_test_event platform <connectionId>` → it appears in Activity.
- [ ] Live Slack event (needs the user): public HTTPS tunnel to 5100 as `PUBLIC_BASE_URL`, Slack Event Subscriptions set, app invited to a channel, account connected from the platform.
- [x] Commit.

### Task 11: Teams (only after Developer B's work is in `connector-layer`)

- [ ] The **user** runs `git pull` in `VoiceLink\` and restarts the service and worker.
- [ ] Read the merged Teams code and `docs/CONNECTOR_TEAMS_GUIDE.md`; compare action names and results with what actually shipped.
- [ ] Add `teams` to `ALLOWED_ACTIONS` (expected: `message.send` (write), `channel.list`, `user.findByEmail`, `channel.watch`, `channel.unwatch`, `channel.watched`), to `meta.js` and the sample data, with the same tests as Slack. Ask the user whether `channel.watch`/`unwatch` should be enabled with confirmation.
- [ ] The "Coming soon" card disappears by itself once the catalog lists `teams`.

---

## Run everything
```powershell
# VoiceLink\
connector_service\.venv\Scripts\python -m connector_service.app
connector_service\.venv\Scripts\python -m connector_service.worker
# VoiceLink-platform\server
npm run dev
# VoiceLink-platform\client
npm run dev
```

## Done means
- `npm test` passes in `server\` and `client\`.
- App is branded CelerisBridge with the Flowise-style shell; sidebar includes Connected Apps under Agentflows; other modules are placeholders only.
- Users can be `super_admin` or `client_admin`; both can use the shipped surfaces (no further role gates unless the user adds them later).
- Two test users cannot see each other's connections or events.
- Searching the built client (`client\dist`) for the product secret finds nothing.
- `git -C ..\VoiceLink status` shows nothing new from this work except agreed plan/doc edits (`.env` is ignored by git).
- The user is told plainly which tools were tried live and which were only tried with sample or fake data. Gmail, Outlook, Calendar and Drive count as untried until tested on real accounts.
