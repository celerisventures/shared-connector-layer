# CelerisBridge

A **product** on the Connector Service, like Memry or VoiceLink: people connect Slack, Gmail and the other
tools here. It also has the overview of which **products** use each tool, and manages platform **API Keys**,
**Credentials** status and **Variables**.

Bridge's product ID is `platform`; on screen it reads **Celeris Bridge**. A person sees and manages only their own
accounts. Other products show counts only, never their tenants or accounts.

See also [docs/MEMRY_CONNECTOR_API.md](docs/MEMRY_CONNECTOR_API.md), and
[../DEPLOY.md](../DEPLOY.md) for how this ships to production (the server runs
as a container, the client as static files under `/app/` on the connector host).

## Layout

```
shared-connector-layer\
  connector_service\         Connector Service (port 5100)
  platform\                  this app
    client\                  React + Vite (port 5174)
    server\                  Node/Express (port 5300)
    scripts\                 Safe service .env helpers
    docs\
  docs\                      Connector Service designs and plans
```

## Ports

| Process | Port |
|---|---|
| Connector Service | 5100 |
| Platform server | 5300 |
| Platform client (Vite; proxies `/api` → 5300) | 5174 |

Browse **http://localhost:5174**.

## What each page does

| Page | Source |
|---|---|
| Connected Apps → a tool | `GET /api/admin/usage` → products + connected counts per tool |
| Connected Apps → a tool → Manage your accounts | `/api/connections` (connect, disconnect, run actions). Jira and Teams connect only, no actions yet |
| Credentials | `GET /api/admin/integrations` → OAuth apps configured? (no secrets) |
| Variables | `GET /api/admin/variables` → non-secret service config |
| API Keys | Bridge Mongo: create secret+hash once; paste `productId:hash` into service `PRODUCTS` |

Admin service routes require the **platform** product Bearer (`CONNECTOR_PRODUCT_SECRET`).

## Setup

### 1. Platform server `.env`

```
PORT=5300
CLIENT_ORIGIN=http://localhost:5174
MONGODB_URI=mongodb://127.0.0.1:27017/connector_platform
CONNECTOR_SERVICE_URL=http://127.0.0.1:5100
CONNECTOR_PRODUCT_SECRET=   # platform product secret; never commit
CONNECTOR_WEBHOOK_SECRET=   # optional; legacy webhook path
```

### 2. Register `platform` in Connector Service `PRODUCTS`

```powershell
cd platform
node scripts/service-env.mjs --file ..\connector_service\.env check
node scripts/service-env.mjs --file ..\connector_service\.env append PRODUCTS platform:<hash>
```

`memry` and `voicelink` may already be listed. New product keys: use **API Keys** in the UI, copy `productsEntry`, append to `PRODUCTS`, restart the service.

### 3. Client sample vs live

`client\.env.development`:

- `VITE_SAMPLE_DATA=true` — offline sample admin data  
- `VITE_SAMPLE_DATA=false` — real platform server  

## Run

```powershell
# repository root
connector_service\.venv\Scripts\python -m connector_service.app
connector_service\.venv\Scripts\python -m connector_service.worker

# platform\server
npm run dev

# platform\client
npm run dev
```

MongoDB on `127.0.0.1:27017`.

## Workflows demo (Gmail)

**Workflows** in the sidebar is a drag-and-drop builder. A flow is a **Trigger (new email)**, **Condition** boxes
that look for a keyword, **Action** boxes that call a connector skill (for example `email.reply`), and **End**
boxes. **Run** sends an email through the flow and shows every step and the path taken. With a real account it takes the newest email you received, shows it, and waits for your confirmation; with a practice account you type a sample. "New from
template" gives a ready flow: reply about pricing, reply to a complaint, or do nothing.

Design: [../docs/superpowers/specs/2026-12-17-workflow-builder-demo-design.md](../docs/superpowers/specs/2026-12-17-workflow-builder-demo-design.md).
Code: `server/src/workflows/` (references, validation, node types, engine), `server/src/routes/flows.js`,
`client/src/pages/WorkflowEditor.jsx`, `client/src/workflows/`.

**Run it with made-up data.** Fake mode is refused in production, so this runs on your machine:

1. Connector Service with `USE_FAKE_ADAPTERS=true`, `APP_ENV=development` and a `PRODUCTS` entry for `platform`
   (steps 1 and 2 under Setup), then `python -m connector_service.app` from the repository root.
2. Platform server and client as under Run, with `VITE_SAMPLE_DATA=false`.
3. Sign in at http://localhost:5174, then **Connected Apps** and connect Gmail (it is fake).
4. **Workflows**, **New from template**, pick that Gmail connection in both reply boxes, **Save**, **Run**.
   The sample email's message id defaults to `FAKE-M3`; fake mode only knows `FAKE-M1` to `FAKE-M3`.

**Safety.** A Run that would send through a real (non-fake) connection is refused with `CONFIRMATION_REQUIRED`
until the person confirms. A flow with an empty keyword, a cycle, a second trigger, or a reference to a node
that does not exist (or runs later) is refused on save.

**Not in this demo.** AI and Agent boxes, queue and workers, approvals, sub-flows, HTTP and Code boxes, versions
and publishing, an API for other products, and the live "new email arrives" trigger (the platform already
stores incoming connector events per user, which is where that trigger would start). Gmail has so far been tried
here only in fake mode, not against a real mailbox.

## Tests

```powershell
cd server; npm test
cd client; npm test
node --test scripts/service-env.test.mjs
# Connector Service admin:
# from the repository root: connector_service\.venv\Scripts\python -m pytest connector_service/tests/test_admin.py -q
```
