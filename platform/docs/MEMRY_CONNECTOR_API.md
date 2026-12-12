# Memry ↔ Connector Service (API only)

Memry must use connectors **only through HTTP APIs**. No connector adapters, OAuth handlers, or webhook logic belong in the Memry codebase.

Register Memry in Connector Service `PRODUCTS` as `memry:<sha256(secret)>`. Call with:

```http
Authorization: Bearer <memry-product-secret>
```

Base URL: Connector Service (`PUBLIC_BASE_URL` in production; `http://127.0.0.1:5100` locally).

## Connect an account

1. `POST /v1/connections/session`  
   Body: `{ "connector": "slack"|"gmail"|…, "returnUrl": "<memry-https-return>", "reference": "<tenant-or-user-id>" }`  
   → `{ connectUrl }` — send the browser there.
2. After OAuth, Memry’s return URL receives `connectionId` (and status).  
3. `GET /v1/connections` — list this product’s connections (scoped by Memry’s secret).

Fake/dev: `POST /v1/connections/fake` with `{ "connector": "…" }` when `USE_FAKE_ADAPTERS=true`.

## Run actions

`POST /v1/connections/<id>/actions/<action>` with JSON `{ …fields }`  
Writes need `Idempotency-Key`. Catalog: `GET /v1/connectors`.

## Disconnect

`DELETE /v1/connections/<id>`

## Events (optional)

Configure `WEBHOOK_URL_MEMRY` + `WEBHOOK_SECRET_MEMRY` on the service. Slack/etc. webhooks hit the **service**; the worker delivers signed events to Memry’s URL. Tenant detail stays in Memry — CelerisBridge only sees that product `memry` has N connected accounts per tool.

## OAuth app setup

Redirect URIs and Event Subscriptions point at the **Connector Service** host (`PUBLIC_BASE_URL`), not Memry. Publish/distribute Slack/Google/Microsoft apps so other customers can authorize.

## Not for Memry

- `/v1/admin/*` — platform (CelerisBridge) only  
- Showing other products’ connections  
