"""Local fake-mode Jira smoke: connect, actions, watch, webhook, delivery.

Reads product secret from platform/server/.env and Jira webhook secret from the
process env (JIRA_CLIENT_SECRET). Does not print secrets.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLATFORM_ENV = ROOT / "platform" / "server" / ".env"
BASE = "http://127.0.0.1:5100"


def _env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def jira_bearer(secret: str) -> str:
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"exp": int(time.time()) + 300}).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"Bearer {head}.{body}.{_b64(sig)}"


def call(method: str, path: str, *, headers=None, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as err:
        raw = err.read().decode()
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = raw
        return err.code, payload


def ok(status, payload, label):
    if status != 200 or not isinstance(payload, dict) or not payload.get("ok"):
        print(f"FAIL {label}: HTTP {status} {payload}")
        sys.exit(1)
    print(f"OK   {label}")
    return payload.get("data")


def main() -> None:
    import os

    secret = _env_file(PLATFORM_ENV).get("CONNECTOR_PRODUCT_SECRET", "")
    jira_secret = os.environ.get("JIRA_CLIENT_SECRET", "")
    if not secret or not jira_secret:
        print("FAIL missing CONNECTOR_PRODUCT_SECRET or JIRA_CLIENT_SECRET")
        sys.exit(1)
    auth = {"Authorization": f"Bearer {secret}"}

    status, health = call("GET", "/health")
    if status != 200:
        print(f"FAIL health: HTTP {status}")
        sys.exit(1)
    print(f"OK   health status={health.get('status') if isinstance(health, dict) else health}")

    listed = ok(*call("GET", "/v1/connectors", headers=auth), "list connectors")
    jira = next(c for c in listed["connectors"] if c["id"] == "jira")
    print(f"     jira actions={len(jira['actions'])}")

    conn = ok(
        *call("POST", "/v1/connections/fake", headers=auth, body={"connector": "jira"}),
        "fake connect",
    )
    cid = conn["id"]
    print(f"     connection={cid} label={conn.get('accountLabel')}")

    steps = [
        ("project.list", {}),
        ("issueType.list", {"projectKey": "FAKE"}),
        ("issue.search", {"projectKey": "FAKE"}),
        ("issue.get", {"issueKey": "FAKE-1"}),
        ("issue.create", {"projectKey": "FAKE", "issueType": "Task", "summary": "local fake"}),
        ("issue.update", {"issueKey": "FAKE-1", "summary": "updated locally"}),
        ("issue.transitions", {"issueKey": "FAKE-1"}),
        ("issue.transition", {"issueKey": "FAKE-1", "transitionId": "31"}),
        ("comment.add", {"issueKey": "FAKE-1", "text": "hello from local fake"}),
        ("comment.list", {"issueKey": "FAKE-1"}),
        ("user.search", {"query": "fake"}),
        ("user.findByEmail", {"email": "FAKE.USER@example.com"}),
        ("project.watch", {"projectKey": "FAKE"}),
        ("project.watched", {}),
    ]
    writes = {"issue.create", "issue.update", "issue.transition", "comment.add"}
    for action, payload in steps:
        headers = dict(auth)
        if action in writes:
            headers["Idempotency-Key"] = f"local-fake-{action}-{cid}"
        data = ok(
            *call(
                "POST",
                f"/v1/connections/{cid}/actions/{action}",
                headers=headers,
                body=payload,
            ),
            action,
        )
        if action == "issue.get":
            print(f"     issue key={data.get('key')} summary={data.get('summary')!r}")
        if action == "project.watched":
            print(f"     watching={data.get('projects')}")

    # webhook id from the fake adapter is always "1" on a fresh instance; watches
    # are matched from the store by that id + host.
    body = {
        "webhookEvent": "jira:issue_updated",
        "matchedWebhookIds": [1],
        "user": {"accountId": "someone-else"},
        "issue": {
            "id": "1",
            "key": "FAKE-1",
            "self": "https://fake.atlassian.net/rest/api/2/issue/1",
        },
        "changelog": {
            "items": [{"field": "status", "fromString": "To Do", "toString": "Done"}]
        },
    }
    delivery_id = f"local-e2e-{int(time.time())}"
    status, payload = call(
        "POST",
        "/v1/webhooks/jira",
        headers={
            "Authorization": jira_bearer(jira_secret),
            "X-Atlassian-Webhook-Identifier": delivery_id,
        },
        body=body,
    )
    if status != 200:
        print(f"FAIL webhook: HTTP {status} {payload}")
        sys.exit(1)
    print("OK   webhook accepted")

    from pymongo import MongoClient

    db = MongoClient("mongodb://127.0.0.1:27017/", serverSelectionTimeoutMS=3000)[
        "connector_service"
    ]
    deadline = time.time() + 15
    delivered = None
    while time.time() < deadline:
        delivered = db.jobs.find_one(
            {
                "type": "event.deliver",
                "payload.event.type": "issue.updated",
                "payload.event.connectionId": cid,
                "status": "done",
            },
            {"_id": 0, "payload.event": 1, "status": 1},
        )
        if delivered:
            break
        time.sleep(0.5)
    if not delivered:
        print("FAIL event.deliver for issue.updated never completed")
        fetch = db.jobs.find_one(
            {"type": "jira.event.fetch", "payload.delivery_id": delivery_id},
            {"_id": 0, "status": 1, "attempts": 1},
        )
        print(f"     fetch job={fetch}")
        sys.exit(1)
    event = delivered["payload"]["event"]
    print(
        f"OK   event delivered type={event['type']} "
        f"issueKey={event['data'].get('issueKey')} "
        f"fromConnectedUser={event['data'].get('fromConnectedUser')}"
    )

    ok(
        *call(
            "POST",
            f"/v1/connections/{cid}/actions/project.unwatch",
            headers=auth,
            body={"projectKey": "FAKE"},
        ),
        "project.unwatch",
    )
    print("DONE local fake Jira e2e")


if __name__ == "__main__":
    main()
