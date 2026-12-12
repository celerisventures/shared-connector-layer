# Jira connector: design

**Date:** 12 December 2026. **Status:** awaiting approval.

## 1. Intent

Add Jira to the Connector Service as one more connector. Any platform uses it with HTTP calls to the service only: it holds no Jira code, tokens or webhook logic. It must work end to end against a real Jira Cloud site.

### Goals

- Connect a Jira account through Atlassian's sign-in.
- Read, create, update, move and comment on issues.
- Send signed events when issues and comments in watched projects change.
- Onboard a new platform by configuration only.

### Not included

- Jira Server or Data Center.
- Jira Service Management, boards, sprints, attachments, worklogs.
- Deleting issues or comments through an action.
- Raw passthrough.
- Changes to VoiceLink's server or screens.

### Failure even if it "works"

- A platform has to handle Jira's rich-text format, tokens or webhook renewal.
- One connection sees another's events, or events for issues its user cannot open.

## 2. What a platform does

| Step | Call |
|---|---|
| Start connecting | `POST /v1/connections/session` with `{"connector": "jira", "returnUrl": "...", "siteUrl?": "..."}`, then open `connectUrl` |
| Run an action | `POST /v1/connections/<id>/actions/<action>` |
| Receive events | Signed `POST` to its `WEBHOOK_URL_<ID>`, as for other connectors |
| Disconnect | `DELETE /v1/connections/<id>` |

Onboarding a platform: add its secret hash to `PRODUCTS`, its return address to `ALLOWED_RETURN_URLS`, and, for events, `WEBHOOK_URL_<ID>` and `WEBHOOK_SECRET_<ID>`.

## 3. Approaches

| Events | For | Against |
|---|---|---|
| **A. Jira webhooks (chosen)** | Arrives in seconds; reports deletions; behaves like Slack and Teams | Signature checks, renewal every 30 days, limit of 5 webhooks per app, user and site |
| B. Check every minute | Simpler, no watch setup | Slower, misses deletions, uses more requests |

For sign-in, only OAuth 2.0 (3LO) with one shareable app is considered. Atlassian says apps that collect users' API tokens do not meet its security requirements.

## 4. Sign-in

- Authorize at `https://auth.atlassian.com/authorize` (`audience=api.atlassian.com`, `prompt=consent`); exchange and refresh at `https://auth.atlassian.com/oauth/token`.
- Scopes: `read:jira-work`, `write:jira-work`, `read:jira-user`, `manage:jira-webhook`, `offline_access`, plus the granular scopes Atlassian lists for issue and comment webhook events. A test registration settles which granular ones are really needed.
- Settings: `JIRA_CLIENT_ID`, `JIRA_CLIENT_SECRET`.
- Refresh tokens rotate and expire after 90 days unused. The existing refresh step already saves the new one under a lock. A `403 invalid_grant` on refresh means `NEEDS_RECONNECT`.
- **One connection is one Jira site.** After sign-in, read `accessible-resources`. One Jira site: use it. Several: match `siteUrl`; without a match the connect fails with `error=site_required`.
- Stored: `instance_url = https://api.atlassian.com/ex/jira/<cloudId>`, `account_id = <cloudId>`, label = the site's host.
- No revoke endpoint is documented, so disconnect reports `revoked: false` (as Teams does). The user removes the app in their Atlassian account.

## 5. Actions

All text goes in and comes out as plain text. The adapter converts to and from Atlassian Document Format.

| Action | Required | Optional | Writes |
|---|---|---|---|
| `project.list` | | `pageToken`, `limit` | no |
| `issueType.list` | `projectKey` | | no |
| `issue.search` | at least one filter | `projectKey`, `status`, `assigneeId`, `text`, `updatedAfter`, `jql`, `pageToken`, `limit` | no |
| `issue.get` | `issueKey` | | no |
| `issue.create` | `projectKey`, `issueType`, `summary` | `description`, `assigneeId`, `priority`, `labels`, `fields` | yes |
| `issue.update` | `issueKey` and one change | `summary`, `description`, `assigneeId`, `priority`, `labels`, `fields` | yes |
| `issue.transitions` | `issueKey` | | no |
| `issue.transition` | `issueKey`, `transitionId` | | yes |
| `comment.add` | `issueKey`, `text` | | yes |
| `comment.list` | `issueKey` | `pageToken`, `limit` | no |
| `user.search` | `query` | `projectKey` | no |
| `user.findByEmail` | `email` | | no |
| `project.watch` | `projectKey` | | no (repeat-safe) |
| `project.unwatch` | `projectKey` | | no (repeat-safe) |
| `project.watched` | | | no |

- Writes need an `Idempotency-Key`, as today. A write with no confirmed answer is `OUTCOME_UNKNOWN` and is not repeated.
- `issueKey` and `projectKey` are pattern-checked before they reach a URL or a search query.
- `fields` is for a project's own required fields. It cannot override project or issue type.
- Search uses `/rest/api/3/search/jql` (the old search endpoint is gone) and is always bounded.
- A rejected request is `INVALID_INPUT` naming the refused fields, never Jira's response body.
- Jira often hides email addresses, so `user.findByEmail` can answer `NOT_FOUND` for a real user. `user.search` covers that.

## 6. Events

Types: `issue.created`, `issue.updated`, `issue.deleted`, `comment.created`, `comment.updated`, `comment.deleted`.

```json
{ "issueKey": "SUP-12", "issueId": "10012", "projectKey": "SUP", "summary": "...",
  "status": "In Progress", "assigneeId": "...", "actorId": "...",
  "changes": [{"field": "status", "from": "To Do", "to": "In Progress"}],
  "commentId": null, "text": null, "url": "https://<site>/browse/SUP-12",
  "fromConnectedUser": false }
```

`fromConnectedUser` is true when the connected user caused the event. A platform that reacts automatically must ignore these or it will loop.

**Watching.** One Jira webhook per connection, filtered to `project IN (...)`. `project.watch` first proves the caller can open the project, then registers a new webhook for the new list and removes the old one. At the limit of 5, leftover webhooks of ours with no record are removed; if there are none, the caller gets a clear error. A new store record holds connection, product, site, user, webhook ID, projects and expiry, in both the memory and MongoDB stores.

**Receiving** (`POST /v1/webhooks/jira`, one address for everyone):

1. Verify the bearer token in `Authorization` against the app's client secret. Refuse with 401 otherwise.
2. Match records by `matchedWebhookIds` **and** the site host in the payload, because IDs can repeat across sites.
3. Queue a job and answer at once. No Jira calls in this route.

**Delivering** (worker, with retries, like the Teams fetch job): for created and updated events, read the issue or comment with that connection's own token and drop the event if it cannot be read. Deletions carry IDs only.

**Renewing.** A regular sweep extends webhooks with less than 7 days left, and registers again if one has gone. Renewal also keeps the refresh token in use.

**Disconnect** removes the webhook and record. If the access token has already expired, the webhook may linger up to 30 days; its events are ignored. A reconnected account must watch its projects again.

## 7. Where it goes

This follows the layout of `celerisventures/shared-connector-layer`, where each kind of tool has its own `api/` folder. Jira's kind is `issues`. Paths are under `connector_service/`.

| Folder | New files | Holds |
|---|---|---|
| `api/issues/` | `__init__.py`, `routes.py`, `webhooks.py` | `issues_webhook_blueprint` with `POST /v1/webhooks/jira`; `routes.py` is a placeholder, as for the other kinds |
| `core/` | `issues.py` | Data classes |
| `ports/` | `issue_service.py`, `issue_watch_service.py` | What any issue tool must do |
| `adapters/issues/` | `__init__.py`, `jira_oauth.py`, `jira_api.py`, `jira_issues.py`, `adf.py`, `fake_issues.py` | Everything specific to Jira |
| `application/` | `issue_actions.py`, `issue_watches.py`, `jira_events.py` | Actions, watching, receiving and delivering |

| Changed file | Change |
|---|---|
| `app.py` | Register `issues_webhook_blueprint` beside the chat and CRM ones; import `issue_actions` |
| `api/routes.py`, `application/oauth_flow.py` | Optional `siteUrl` when connecting |
| `config/registry.py`, `config/settings.py` | `"jira": "issues"`; `JIRA_CLIENT_ID`, `JIRA_CLIENT_SECRET` |
| `worker.py`, `application/job_handlers.py` | Delivery job and renewal sweep |
| `adapters/metadata_store/` (both) and `ports/metadata_store_service.py` | Watch records |
| `application/connection_health.py`, `application/admin.py` | Health probe, name and setup status |
| `.env.example`, `README.md` | Setup |

- Replies and errors use `api/responses/`.
- The action calls stay on the shared route in `api/routes.py`; Jira needs no route of its own.
- Two existing tests use `jira` as an example of an unknown connector and need another name.
- `platform/` lists Jira from the service without changes, but shows it as `jira` with a placeholder icon until it is added to `client/src/tools/meta.js` and `TOOL_META` in `server/src/connector/policy.js`. Do that in task 7.

## 8. Build order

| # | Task | Done when |
|---|---|---|
| 1 | Settings, registry, fake adapter, actions | Every action answers in fake mode; `jira` is in `GET /v1/connectors` |
| 2 | Sign-in and site choice | A real account connects and its token refreshes |
| 3 | Real read and write actions | Tests pass against recorded responses; bad keys send no request |
| 4 | Watch records and watch actions | Watching two projects leaves one webhook |
| 5 | Webhook route and delivery job | A bad signature queues nothing; an unreadable issue sends nothing |
| 6 | Renewal, disconnect, health, admin | Unwatching the last project removes the webhook |
| 7 | README and live check | Section 9 passes |

Tests are written first. The work goes on a new branch from `main` of `shared-connector-layer`.

## 9. Live check

Using HTTP calls only, with the app, worker and test receiver running: connect; list projects; watch one; create an issue; move it; comment on it; see each event arrive; change it from another account and see `fromConnectedUser: false`; delete it in Jira and see `issue.deleted`; disconnect and see that nothing more arrives.

## 10. Needed from the owner

- A free Jira Cloud site, ideally with a second user.
- An OAuth 2.0 (3LO) app in the Atlassian developer console with callback `<PUBLIC_BASE_URL>/v1/oauth/jira/callback` and **Distribution > sharing enabled**. Users see an "unreviewed app" warning until Atlassian approves it.
- A public HTTPS `PUBLIC_BASE_URL` for the service.

## 11. Not yet confirmed

Atlassian's documentation does not settle these. Each is checked on the real site during the task that uses it.

- The claims and algorithm in the webhook token. Expected: HS256. The token does not sign the body, which is why delivery re-reads from Jira.
- Which granular scopes the webhook events need.
- The exact path and body of the renewal call.
- Whether a shared app delivers webhooks for other users' sites as it does for the owner's. This matters most: test it with the second user early, in task 4. If it does not, events fall back to approach B for those users, and we decide that together.
