# Connector Service: handover, 7 December 2026

Branch: `connector/multi-product`. Setup and API: `connector_service/README.md`. The older plan,
`docs/CONNECTOR_SERVICE_PLAN.md`, is out of date where this file differs.

## Changed today

- **Focus** is the service itself, starting with Slack, HubSpot and Salesforce. Google and Outlook come later.
- **Keka is removed**, with the HR port and actions. A14 is cancelled.
- **Events are wanted for every tool.**
- Connections carry two new fields: `reference` (the product's own note; VoiceLink puts the workspace
  id there and filters on it) and `account_id` (the provider's account, used to route webhooks).
- `MetadataStoreService.create_connection` takes both, and there is a new `find_connections`.
  `CRMService` has a new `list_changes`. Any new adapter or store has to follow.
- VoiceLink shows each workspace only its own connections.
- Salesforce now saves the rotated refresh token (before, the second refresh failed).
- Signed event delivery to each product, with a worker, retries and dead-letter (first half of B9).
- Inbound webhooks: Slack, HubSpot, Salesforce.

## Where each tool stands

| Tool | Actions | Events |
|---|---|---|
| Slack | Tried live | `message.received`, tried live end to end |
| HubSpot | Tried live | Built; **no real webhook has arrived yet** |
| Salesforce | Tried live (test org has no deal rows) | Built; **Apex not yet installed or compiled** |
| Gmail | Code and tests only, no Google keys | `mail.received` not built |
| Google Calendar, Drive | Not started | Not started |
| Outlook | Fake only, waiting for Azure | Not started |

## Still to do

1. Prove HubSpot events: upload the HubSpot app with its webhooks component, reconnect, create a contact.
2. Install `connector_service/salesforce_apex/` in the Salesforce org and add the Remote Site Setting.
3. Gmail live (B3, B4), then `mail.received` (rest of B9), reusing `application/inbound.py` or the polling
   pattern in `application/crm_events.py`.
4. Calendar (B11, B12) and Drive (B13, B14), with their events.
5. Rate limits and health checks (B10).
6. Revoke on disconnect, not yet tried live for HubSpot or Salesforce.
7. A webhook receiver in each product. Only the local test receiver exists.

## To run it

Copy `connector_service/.env.example` to `connector_service/.env` and use your own values; no secrets
are in the repository. Use the service's virtual environment, from the repository root:

```
python -m connector_service.app
python -m connector_service.worker
python -m connector_service.devtools.receiver voicelink 5201
pytest connector_service/tests
```

- **New settings:** `WEBHOOK_URL_<PRODUCT>` and `WEBHOOK_SECRET_<PRODUCT>`, `SLACK_SIGNING_SECRET`,
  `SALESFORCE_WEBHOOK_SECRET`, `CRM_POLLING` (leave `false` where webhooks are set up, or events double).
- **Reconnect** accounts connected before today: they have no `account_id`, and VoiceLink hides those
  with no `reference`.
- **Webhooks need a public HTTPS address** (a tunnel to port 5100), and the same one in `PUBLIC_BASE_URL`.
- **The HubSpot app project is not in this repository.** Its webhooks component targets
  `<PUBLIC_BASE_URL>/v1/webhooks/hubspot` and subscribes with `object.creation` and
  `object.propertyChange` for `contact` and `deal`.

## Test state

- Connector service: all tests pass.
- VoiceLink server: 1,616 of 1,620 passed on the last full run; 3 failed in `agentAdmin.test.js` and
  `agentTemplateAdmin.test.js`. They are outside the connector code; whether they failed before today
  has not been checked.

## Merge of 8 December (`connector/merge-dev-b`)

Dev B's Calendar, Drive, mail events, health checks and rate limits are merged. Where the table
and to-do list above say these are not started, they are now built but **not tried on a real
Google account**.

- There is one delivery system: `application/events.py` (`publish_event`), settings
  `WEBHOOK_URL_<PRODUCT>` / `WEBHOOK_SECRET_<PRODUCT>`, header `Connector-Signature`.
  `PRODUCT_EVENT_URLS`, `EVENT_SIGNING_SECRETS` and `events.deliver` are gone.
- Fixed: the repeating mail, Calendar, Drive and health jobs ran only once, because each queued
  its successor while still active. The worker now keeps the time.
- Left out: the VoiceLink Gmail pilot (`/api/v1/connectors/gmail`). Its `/status` and `/bind`
  let one workspace use another's Gmail. Anything similar must filter on `reference`, as
  `server/src/controllers/connectorController.js` does.
