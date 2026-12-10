"""The HubSpot and Salesforce endpoints: signed requests in, events queued."""

import asyncio
import base64
import hashlib
import hmac
import json
import time

from connector_service.application.crm_webhooks import salesforce_secret
from connector_service.application.events import sign
from connector_service.tests.test_slack_webhook import World as SlackWorld

PUBLIC = "https://tunnel.example"
MASTER = "m" * 40


class World(SlackWorld):
    def __init__(self):
        super().__init__(extra={
            "PUBLIC_BASE_URL": PUBLIC, "HUBSPOT_CLIENT_SECRET": "hs-secret",
            "SALESFORCE_WEBHOOK_SECRET": MASTER,
        })

    def hubspot(self, items, secret="hs-secret"):
        raw = json.dumps(items).encode()
        stamp = str(int(time.time() * 1000))
        message = f"POST{PUBLIC}/v1/webhooks/hubspot".encode() + raw + stamp.encode()
        signature = base64.b64encode(hmac.new(secret.encode(), message, hashlib.sha256).digest()).decode()
        return self.client.post("/v1/webhooks/hubspot", data=raw, headers={
            "X-HubSpot-Request-Timestamp": stamp, "X-HubSpot-Signature-v3": signature,
        })

    def salesforce(self, org, signed_for=None):
        raw = json.dumps({"orgId": org, "records": [{
            "type": "deal", "action": "created", "id": "006x", "updatedAt": "t", "fields": {"name": "R"},
        }]}).encode()
        header = sign(salesforce_secret(MASTER, signed_for or org), raw)
        return self.client.post("/v1/webhooks/salesforce", data=raw, headers={"Connector-Signature": header})


def test_hubspot_changes_become_events_once():
    world = World()
    mine = world.connect(team="123", connector="hubspot")
    item = {"subscriptionType": "contact.propertyChange", "portalId": 123, "objectId": 5,
            "occurredAt": 1, "propertyName": "email", "propertyValue": "a@b.test"}
    assert world.hubspot([item]).status_code == 200
    assert world.hubspot([item]).status_code == 200
    [job] = world.queued()
    assert (job["event"]["type"], job["event"]["connectionId"]) == ("contact.updated", mine.id)
    assert world.hubspot([item], secret="wrong").status_code == 401


def test_a_salesforce_org_can_only_speak_for_itself():
    world = World()
    world.connect(team="00Dmine", connector="salesforce")
    assert world.salesforce("00Dmine", signed_for="00Dother").status_code == 401
    assert world.queued() == []
    assert world.salesforce("00Dmine").status_code == 200
    [job] = world.queued()
    assert (job["event"]["type"], job["event"]["data"]) == ("deal.created", {"name": "R", "id": "006x"})
