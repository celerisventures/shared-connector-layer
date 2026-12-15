# CRM connectors (Twenty first)

VocaLink keeps leads, queues, and conversation state in Mongo. A workspace-scoped **CRM connector** can dual-write `create_lead` to an external CRM. The conversation engine never imports a vendor SDK.

Twenty is the first adapter. HubSpot, Salesforce, calendar, and helpdesk remain Later. Twenty is **not** a hub for all CRMs.

## Local Twenty

1. Run Twenty (cloud or [Docker / app-dev](https://docs.twenty.com/developers/extend/apps/getting-started)).
2. In Twenty: **Settings → API & Webhooks** → create an API key (copy once).
3. Create a webhook pointing at `https://YOUR_PUBLIC_URL/api/integrations/crm/twenty/webhook` and copy the HMAC secret.
4. In VocaLink: **Settings → Integrations**. Provider `Twenty`, paste base URL (e.g. `http://localhost:2020` or `https://api.twenty.com`), API key, webhook secret. Enable dual-write.

Stock mapping uses Twenty objects `people`, `companies`, `opportunities`. Override `mapping` on `PUT /api/integrations/crm` if the workspace schema uses different names.

## Behaviour

- After a VocaLink lead is saved, the Twenty adapter find-or-creates Company (if organization name), Person (email), then Opportunity.
- External ids are stored on `Lead.externalRefs` and Customer `identifiers` (`twenty_person`, `twenty_company`).
- If Twenty is down, times out (~5s), or returns 4xx/5xx, the VocaLink lead **still exists**. The failure is audited (`crm.sync`) and shown as `lastError` on the connector. No secrets are written to the audit log.
- Inbound `opportunity.updated` webhooks (HMAC `X-Twenty-Webhook-Signature` / `X-Twenty-Webhook-Timestamp`) map stage → lead status when the opportunity id matches `externalRefs`. Unknown records return 200 so Twenty does not retry. Bad HMAC on a known record returns 401.

## Secrets

API keys and webhook secrets are AES-256-GCM encrypted at rest (`CONNECTOR_ENCRYPTION_KEY`, falling back to `JWT_SECRET`). GET `/api/integrations/crm` returns `hasApiKey: true` and `baseUrl` only — never the key.

## API

| Method | Path | Auth |
|--------|------|------|
| GET | `/api/integrations/crm` | workspace read |
| PUT | `/api/integrations/crm` | workspace write |
| POST | `/api/integrations/crm/test` | workspace write |
| POST | `/api/integrations/crm/twenty/webhook` | HMAC (public) |
