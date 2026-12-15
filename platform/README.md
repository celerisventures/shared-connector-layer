# CelerisBridge

**Control plane** for the Connector Service: see which **products** (Memry, VoiceLink, platform, …) use each tool, and manage platform **API Keys**, **Credentials** status, and **Variables**.

End users connect Slack/Gmail/etc. inside **Memry** (or VoiceLink) by calling Connector Service `/v1` APIs — not on this UI. Bridge does **not** show Memry tenants.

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
| Connected Apps | `GET /api/admin/usage` → products + connected counts per tool |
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

## Tests

```powershell
cd server; npm test
cd client; npm test
node --test scripts/service-env.test.mjs
# Connector Service admin:
# from the repository root: connector_service\.venv\Scripts\python -m pytest connector_service/tests/test_admin.py -q
```
