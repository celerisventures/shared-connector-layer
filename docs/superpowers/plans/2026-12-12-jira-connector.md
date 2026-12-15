# Jira Connector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Jira Cloud to the Connector Service so any platform can use it over HTTP only: connect, read and write issues, and receive events.

**Architecture:** A new `issues` kind following the service's ports and adapters. Events arrive through one Jira dynamic webhook per connection; the route only verifies and queues, and the worker re-reads each issue with that connection's token before publishing.

**Tech Stack:** Python 3.13, Flask, httpx, MongoDB, pytest. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-12-jira-connector-design.md`

## Global Constraints

- Work in `C:\Users\saraj\Desktop\LuronAI\shared-connector-layer`, branch `jira-connector`. Paths below are under `connector_service/` unless they start with `platform/` or `docs/`.
- Tests run from the repository root: `<python> -m pytest connector_service/tests`, where `<python>` is a venv with `connector_service/requirements.txt` installed.
- Errors are `ConnectorError` with the existing codes only. No token, secret or Jira response body in a reply, log or audit entry.
- Jira calls go to `credential.instance_url` (`https://api.atlassian.com/ex/jira/<cloudId>`) and never follow redirects. Tests use `httpx.MockTransport`.
- Caller values are validated before they reach a URL or JQL. Keys are upper-cased, then matched: project `^[A-Z][A-Z0-9_]+$`, issue `^[A-Z][A-Z0-9_]+-[1-9][0-9]*$`; transition and comment IDs are digits.
- Writes (`issue.create`, `issue.update`, `issue.transition`, `comment.add`) are registered with `writes=True`. A write with no confirmed answer raises `OUTCOME_UNKNOWN`.
- Nothing outside `adapters/issues/` knows a Jira URL or field shape, except the webhook body in `application/jira_events.py`.
- Each task: failing test, implement, full test run passes, commit. End commit messages with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. An issue with no assignee, priority or description: fields are `null`, nothing fails (Task 3).
2. A description with mentions, lists, tables or code blocks: readable plain text, unknown blocks keep their text (Task 3).
3. A lower-case key such as `sup-12`: works as `SUP-12` (Task 1).
4. A webhook for a project the connection no longer watches: nothing is sent (Task 5).
5. Jira delivering the same webhook again: one event (Task 5).

---

### Task 1: Types, ports, fake adapter and actions

**Files:**
- Create: `core/issues.py`, `ports/issue_service.py`, `adapters/issues/__init__.py`, `adapters/issues/fake_issues.py`, `application/issue_actions.py`, `tests/test_fake_issue_actions.py`
- Modify: `config/registry.py` (`CONNECTORS["jira"] = "issues"`, register the fake; add lines at the end), `app.py` (import `issue_actions`), `application/connections.py`, `tests/test_skeleton.py:121` and `tests/test_fake_actions.py:106` (use `"trello"` in place of `"jira"`)

**Interfaces produced** (all dataclasses frozen):

```python
# core/issues.py
Project(id: str, key: str, name: str)
ProjectPage(projects: list[Project], next_page_token: str | None = None)
IssueType(id: str, name: str, subtask: bool)
Issue(id: str, key: str, project_key: str, summary: str, status: str, issue_type: str,
      assignee_id: str | None, priority: str | None, labels: list[str],
      description: str | None, created_at: datetime, updated_at: datetime, url: str | None = None)
IssuePage(issues: list[Issue], next_page_token: str | None = None)
CreatedIssue(id: str, key: str, url: str | None = None)
Transition(id: str, name: str, to_status: str)
Comment(id: str, issue_key: str, author_id: str, author_name: str, text: str, created_at: datetime)
CommentPage(comments: list[Comment], next_page_token: str | None = None)
IssueUser(id: str, name: str, email: str | None)

# ports/issue_service.py, class IssueService(ABC); all async, credential first
list_projects(credential, page_token=None, limit=50) -> ProjectPage
get_project(credential, project_key) -> Project
list_issue_types(credential, project_key) -> list[IssueType]
search_issues(credential, jql, page_token=None, limit=50) -> IssuePage
get_issue(credential, issue_key) -> Issue
create_issue(credential, project_key, issue_type, changes: dict) -> CreatedIssue
update_issue(credential, issue_key, changes: dict) -> None
list_transitions(credential, issue_key) -> list[Transition]
transition_issue(credential, issue_key, transition_id) -> None
add_comment(credential, issue_key, text) -> Comment
get_comment(credential, issue_key, comment_id) -> Comment
list_comments(credential, issue_key, page_token=None, limit=50) -> CommentPage
search_users(credential, query, project_key=None) -> list[IssueUser]
me(credential) -> IssueUser
```

`changes` keys are the payload's: `summary`, `description`, `assigneeId`, `priority`, `labels`, `fields`.

`application/issue_actions.py` produces `project_key(payload, name="projectKey") -> str`, `issue_key(payload) -> str` and `build_jql(payload, *, now: datetime) -> str`.

| Action | Required | Replies with |
|---|---|---|
| `project.list` | | `ProjectPage` |
| `issueType.list` | `projectKey` | `{"issueTypes": [...]}` |
| `issue.search` | | `IssuePage` |
| `issue.get` | `issueKey` | `Issue` |
| `issue.create` | `projectKey`, `issueType`, `summary` | `CreatedIssue` |
| `issue.update` | `issueKey` | `{"issueKey": ..., "updated": true}` |
| `issue.transitions` | `issueKey` | `{"transitions": [...]}` |
| `issue.transition` | `issueKey`, `transitionId` | `{"issueKey": ..., "transitioned": true}` |
| `comment.add` | `issueKey`, `text` | `Comment` |
| `comment.list` | `issueKey` | `CommentPage` |
| `user.search` | `query` | `{"users": [...]}` |
| `user.findByEmail` | `email` | `IssueUser` |

- `issue.get`, `issue.search` and `issue.create` use `needs_context=True` and set `url` to `https://<connection.account_label>/browse/<key>` with `dataclasses.replace`.
- `build_jql`: either `jql` alone, or one or more of `projectKey`, `status`, `assigneeId`, `text`, `updatedAfter`; both or neither is `INVALID_INPUT`. Strings are quoted with `\` and `"` escaped. `updatedAfter` (read with `payload.optional_time`) becomes `updated >= -<minutes>m`, rounded up, at least 1, so no time zone is involved. Built queries end with ` ORDER BY updated DESC`.
- `issue.update` with no change key is `INVALID_INPUT`. `labels` is a list of strings without spaces. `fields` is an object; containing `project` or `issuetype` is `INVALID_INPUT`.
- `user.findByEmail` returns the `search_users` result whose email matches ignoring case, else `NOT_FOUND`.
- `FakeIssues`: projects `FAKE` and `DEMO`, issue `FAKE-1` with `assignee_id=None`, `priority=None`, `description=None`; any other key is `NOT_FOUND`.
- `create_fake_connection` treats `jira` like `teams`: `OAuthCredential("fake-jira-token", instance_url="https://api.atlassian.com/ex/jira/fake-site", account_id="fake-site")`, `account_id="fake-site"`, label `fake.atlassian.net`.

- [ ] **Step 1: Write the failing tests** (reuse the helpers in `tests/test_fake_actions.py`)

```python
def test_jira_is_listed_with_its_actions(client):
    listed = data(client.get("/v1/connectors", headers=HEADERS))["connectors"]
    jira = next(c for c in listed if c["id"] == "jira")
    assert jira["type"] == "issues"
    assert {a["name"] for a in jira["actions"] if a["writes"]} == {
        "issue.create", "issue.update", "issue.transition", "comment.add"}

def test_every_jira_action_answers_in_fake_mode(client): ...  # parametrize over the 12 rows with valid payloads; 200

def test_a_lower_case_key_works(client):
    got = data(run(client, "jira", "issue.get", {"issueKey": "fake-1"}))
    assert (got["key"], got["assignee_id"], got["priority"]) == ("FAKE-1", None, None)
    assert got["url"] == "https://fake.atlassian.net/browse/FAKE-1"

@pytest.mark.parametrize("key", ["FAKE-1/../x", 'A" OR 1', "FAKE-0", ""])
def test_a_bad_key_is_refused(client, key):
    assert_error(run(client, "jira", "issue.get", {"issueKey": key}), 400, "INVALID_INPUT")

def test_jql_is_built_and_escaped():
    now = datetime(2026, 12, 12, 10, 0, tzinfo=timezone.utc)
    assert build_jql({"projectKey": "sup", "text": 'a"b', "updatedAfter": "2026-12-12T09:00:00Z"}, now=now) == (
        'project = "SUP" AND text ~ "a\\"b" AND updated >= -60m ORDER BY updated DESC')

@pytest.mark.parametrize("payload", [{}, {"jql": "project = X", "status": "Done"}])
def test_search_needs_one_way_of_asking(payload): ...  # INVALID_INPUT
```

Add the four write actions to the `Idempotency-Key` set used by the test's `run` helper.

- [ ] **Step 2:** Run `pytest connector_service/tests/test_fake_issue_actions.py`; expect FAIL (`jira` not found).
- [ ] **Step 3:** Implement the files above.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Add the jira connector's actions in fake mode`.

---

### Task 2: Sign-in and site choice

**Files:**
- Create: `adapters/issues/jira_oauth.py`, `tests/test_jira_oauth.py`
- Modify: `ports/oauth_service.py`, `application/oauth_flow.py`, `api/routes.py`, `config/settings.py` (`jira_client_id`, `jira_client_secret` with `repr=False`), `config/registry.py`, `.env.example`

**Interfaces produced:**
- `OAuthService.takes_site: bool = False`
- `JiraOAuth(client_id: str, client_secret: str, *, transport=None)` with `takes_site = True`, `uses_pkce = False`, `exchange_code(code, redirect_uri, code_verifier, site_url: str | None = None) -> tuple[OAuthCredential, str]`
- `class SiteRequired(ConnectorError)` in `jira_oauth.py`: code `INVALID_INPUT`, attribute `return_error = "site_required"`. `finish_session` redirects with `getattr(error, "return_error", error.code)`.
- `start_session(..., site_url: str | None = None)` saves `site_url` in the OAuth state; `finish_session` passes it only when `oauth.takes_site`.
- `POST /v1/connections/session` takes optional `siteUrl`: an `https://` string of up to 255 characters, else `INVALID_INPUT`.

**Values:**
- Authorize: `https://auth.atlassian.com/authorize` with `audience=api.atlassian.com`, `client_id`, `scope`, `redirect_uri`, `state`, `response_type=code`, `prompt=consent`.
- Token: `POST https://auth.atlassian.com/oauth/token`, JSON body, for both exchange and refresh. Keep the new `refresh_token`.
- `invalid_grant` (status 400 or 403) on refresh is `NEEDS_RECONNECT`. `invalid_client` / `unauthorized_client` is `INTERNAL_ERROR`. 429 is `RATE_LIMITED`; 5xx is retryable `PROVIDER_ERROR`.
- Sites: `GET https://api.atlassian.com/oauth/token/accessible-resources`; keep entries whose `scopes` include `read:jira-work`. None: `FORBIDDEN`. One: use it. Several: match `site_url`'s host against each entry's `url` host, else `SiteRequired`. A given `site_url` that matches nothing is also `SiteRequired`, even with one site.
- Credential: `instance_url="https://api.atlassian.com/ex/jira/<id>"`, `account_id=<id>`; label is the site's host.
- `revoke` raises `ConnectorError("PROVIDER_ERROR", "Jira has no way to revoke from here")`, so disconnect reports `revoked: false`.
- `SCOPES`: `read:jira-work write:jira-work read:jira-user manage:jira-webhook offline_access read:issue-details:jira read:comment:jira read:comment.property:jira read:epic:jira-software read:group:jira read:issue.property:jira read:issue-type:jira read:project:jira read:project-role:jira read:status:jira read:user:jira`

- [ ] **Step 1: Write the failing tests**

```python
def test_authorize_address_asks_for_offline_access():  # host, audience, prompt, state; "offline_access" in scope
def test_one_site_is_used():
    assert credential.instance_url == "https://api.atlassian.com/ex/jira/cloud-1"
    assert (credential.account_id, label) == ("cloud-1", "acme.atlassian.net")
def test_several_sites_need_a_site_url():  # raises SiteRequired; with site_url="https://beta.atlassian.net" picks cloud-2
def test_refresh_keeps_the_rotated_token():  # refresh_token == "r2"
def test_a_refused_refresh_needs_reconnect():  # 403 invalid_grant -> NEEDS_RECONNECT
def test_a_missing_site_returns_to_the_product():  # through the app: redirect has status=error&error=site_required
```

- [ ] **Step 2:** Run `pytest connector_service/tests/test_jira_oauth.py`; expect FAIL (no module).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Add Jira sign-in`.
- [ ] **Step 6 (needs the owner's Atlassian app):** connect a real account. If Atlassian refuses a granular scope, add it in the developer console or, if Task 5's registration works without it, remove it from `SCOPES`.

---

### Task 3: Real reads and writes

**Files:**
- Create: `adapters/issues/jira_api.py`, `adapters/issues/adf.py`, `adapters/issues/jira_issues.py`, `tests/test_jira_issues.py`
- Modify: `config/registry.py`

**Interfaces produced:**
- `to_adf(text: str) -> dict`, `from_adf(node: dict | None) -> str | None`
- `call_jira(method, path, *, credential, params=None, json=None, writes=False, transport=None) -> dict` (an empty 201/202/204 body gives `{}`)
- `JiraIssues(IssueService)` with `__init__(self, *, transport=None)`

**Errors** (in `jira_api.py`): 401 `NEEDS_RECONNECT`; 403 `FORBIDDEN`; 404 `NOT_FOUND`; 429 `RATE_LIMITED` with `Retry-After`; 400 `INVALID_INPUT`, message naming only the keys of Jira's `errors` object; 5xx and connection failures are retryable `PROVIDER_ERROR` for reads and `OUTCOME_UNKNOWN` when `writes=True`.

**Calls** (all under `/rest/api/3`):

| Method | Call |
|---|---|
| `list_projects` | `GET project/search?startAt&maxResults`; page token is `startAt` |
| `get_project`, `list_issue_types` | `GET project/{key}` (`issueTypes`) |
| `search_issues` | `POST search/jql` `{jql, maxResults, nextPageToken?, fields}` |
| `get_issue` | `GET issue/{key}?fields=summary,status,issuetype,assignee,priority,labels,description,created,updated,project` |
| `create_issue` | `POST issue` `{"fields": {...}}` |
| `update_issue` | `PUT issue/{key}` |
| `list_transitions`, `transition_issue` | `GET` / `POST issue/{key}/transitions` (`{"transition": {"id": ...}}`) |
| `add_comment`, `list_comments`, `get_comment` | `POST` / `GET issue/{key}/comment`, `GET issue/{key}/comment/{id}` |
| `search_users` | `GET user/search?query=`, or `GET user/assignable/search?project=&query=` |
| `me` | `GET myself` |

`fields` for create and update: start from `changes["fields"]`, then set `summary`, `description` (ADF), `assignee {"accountId"}`, `priority {"name"}`, `labels`; create adds `project {"key"}` and `issuetype {"name"}`.

`to_adf`: blank lines split paragraphs; single newlines become `hardBreak`. `from_adf`: walk the tree; join blocks with newlines; `hardBreak` is a newline; `mention` gives its `attrs.text`; list items start with `- `; table cells are separated by tabs; an unknown node gives the text of its children; an empty result is `None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_plain_text_survives_a_round_trip():
    assert from_adf(to_adf("one\ntwo\n\nthree")) == "one\ntwo\n\nthree"
def test_rich_content_reads_as_text():  # mention, bulletList, table, codeBlock, unknown "panel": all their words appear
def test_an_issue_with_empty_fields():  # assignee/priority/description null in the reply -> None
def test_create_sends_adf_and_the_fields():  # assert the exact request body
def test_search_uses_the_new_endpoint():  # POST .../rest/api/3/search/jql; nextPageToken passed both ways
def test_a_refused_field_is_named_not_quoted():  # 400 {"errors":{"priority":"SECRET-DETAIL"}} -> "priority" in message, "SECRET-DETAIL" not
def test_a_write_that_times_out_is_outcome_unknown():
```

- [ ] **Step 2:** Run `pytest connector_service/tests/test_jira_issues.py`; expect FAIL.
- [ ] **Step 3:** Implement; register `jira` real adapter and OAuth factory in `config/registry.py`.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Add real Jira reads and writes`.

---

### Task 4: Watch records and watching projects

**Files:**
- Create: `ports/issue_watch_service.py`, `application/issue_watches.py`, `tests/test_issue_watches.py`
- Modify: `core/issues.py`, `ports/metadata_store_service.py`, both metadata stores (collection `issue_watches`, `_id` = connection ID; add to `COLLECTIONS` and index `webhook_id`), `adapters/issues/jira_issues.py`, `adapters/issues/fake_issues.py`, `application/issue_actions.py`, `tests/test_metadata_store.py`

**Interfaces produced:**

```python
IssueWebhook(id: str, expires_at: datetime)
IssueWatch(connection_id: str, product_id: str, site_id: str, site_host: str, user_id: str,
           webhook_id: str, projects: tuple[str, ...], expires_at: datetime)

# IssueWatchService(ABC), implemented by JiraIssues and FakeIssues
register_webhook(credential, url: str, projects: tuple[str, ...]) -> IssueWebhook
refresh_webhook(credential, webhook_id: str) -> datetime
delete_webhook(credential, webhook_id: str) -> None
list_webhooks(credential) -> list[str]

# MetadataStoreService
get_issue_watch(connection_id) -> IssueWatch | None
find_issue_watches(webhook_id, site_host) -> list[IssueWatch]
save_issue_watch(watch) -> None
delete_issue_watch(connection_id) -> None
list_issue_watches() -> list[IssueWatch]

# application/issue_watches.py
watch_project(*, store, settings, connection, credential, adapter, key) -> {"projectKey", "watching": True}
unwatch_project(*, store, settings, connection, credential, adapter, key) -> {"projectKey", "watching": False}
list_watched(*, store, connection) -> {"projects": sorted list}
```

- Actions `project.watch`, `project.unwatch` (`projectKey`), `project.watched`: `needs_context=True`, `writes=False`.
- Lock `jira-watch:<site_id>:<user_id>` with `wait_for_lock`.
- Webhook URL: `<PUBLIC_BASE_URL>/v1/webhooks/jira`. Without `PUBLIC_BASE_URL`: `INTERNAL_ERROR`.
- Calls: `POST webhook` `{url, webhooks: [{jqlFilter: 'project IN ("A","B")', events}]}` returning `webhookRegistrationResult[0].createdWebhookId` (an `errors` entry is `PROVIDER_ERROR`); `GET webhook`; `PUT webhook/refresh` and `DELETE webhook` with `{"webhookIds": [n]}`.
- Events: `jira:issue_created`, `jira:issue_updated`, `jira:issue_deleted`, `comment_created`, `comment_updated`, `comment_deleted`. A new webhook expires in 30 days.

**`watch_project`:**
1. `get_project` with the caller's token (proves access).
2. Already watched: return without calling Jira further.
3. `list_webhooks`; delete those with no record for this site and user (leftovers).
4. If 5 remain: with an own webhook, delete it first; without one, raise `ConnectorError("FORBIDDEN", "This Jira account already has as many webhooks as Jira allows")`.
5. Register for the new project set, save, then delete the old webhook; a failed delete is logged, not raised.

`unwatch_project`: not watched is a no-op; last project deletes webhook and record; otherwise step 5.

- [ ] **Step 1: Write the failing tests** (register one shared `FakeIssues` instance in a test `AdapterRegistry`)

```python
def test_two_projects_share_one_webhook():  # watch FAKE, DEMO -> one webhook, projects ("DEMO","FAKE")
def test_watching_twice_changes_nothing():
def test_unwatching_the_last_project_removes_the_webhook():
def test_an_unknown_project_registers_nothing():  # NOT_FOUND
def test_leftover_webhooks_are_cleared_at_the_limit():
def test_a_sixth_connection_of_one_account_is_refused():  # FORBIDDEN
```

Plus, in `tests/test_metadata_store.py`, save / get / find by `(webhook_id, site_host)` / delete for `IssueWatch`; the same `webhook_id` on another host is not found.

- [ ] **Step 2:** Run `pytest connector_service/tests/test_issue_watches.py`; expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Add watching Jira projects`.

---

### Task 5: Webhook route and delivery

**Files:**
- Create: `api/issues/__init__.py`, `api/issues/routes.py` (placeholder `issues_blueprint()` like `api/hr/routes.py`), `api/issues/webhooks.py`, `application/jira_events.py`, `tests/test_jira_webhook.py`
- Modify: `app.py`, `worker.py`

**Interfaces produced:**
- `issues_webhook_blueprint(settings, *, store, queue) -> Blueprint`, `POST /v1/webhooks/jira`
- `signed_by_jira(secret: str, authorization: str, now: float | None = None) -> bool`
- `receive_jira(*, settings, store, queue, body: dict, delivery_id: str) -> None`
- `FETCH_JOB = "jira.event.fetch"`, `build_jira_fetch_handler(*, settings, store, secrets, adapters, oauth_adapters, queue)`

**`signed_by_jira`** (stdlib only): `Bearer <header>.<payload>.<signature>`; header `alg` must be `HS256`; signature is base64url HMAC-SHA256 of `<header>.<payload>` with `jira_client_secret`, compared with `hmac.compare_digest`; `exp`, if present, not older than 60 s. Any parse failure or empty secret is `False`.

**Route:** bad token is `UNAUTHORIZED`; otherwise queue and answer 200. No Jira calls. `delivery_id` is the `X-Atlassian-Webhook-Identifier` header, else the SHA-256 of the body.

**`receive_jira`:** map `webhookEvent` to `issue.created|updated|deleted`, `comment.created|updated|deleted`; skip others. Site host is the host of `issue.self`, else `comment.self`. For each ID in `matchedWebhookIds`, each `find_issue_watches(id, host)` whose `projects` holds the issue's project: enqueue with `dedupe_key=f"jira:{connection_id}:{delivery_id}"`. `actorId` is `user.accountId`, else the comment's `updateAuthor` or `author`. `changes` is `changelog.items` as `{field, from: fromString, to: toString}`.

**Fetch handler:** skip unless the connection is `connected`; `get_credential` inside `marking_refusals`. `issue.deleted`: publish IDs only. Otherwise `get_issue`, and `get_comment` for `comment.created|updated`; `NOT_FOUND` or `FORBIDDEN` drops the event; a retryable error is raised. `comment.deleted` carries IDs only, after `get_issue` succeeds. Publish with `publish_event(..., key=delivery_id)` and `data`:

```
issueKey, issueId, projectKey, summary, status, assigneeId, actorId, changes, commentId, text, url, fromConnectedUser
```

`fromConnectedUser` is `actorId == watch.user_id`. Fields not read are `null`.

**Worker:** add `FETCH_JOB` to the `fetch` handlers in `run_forever`, which already run with 8 attempts.

- [ ] **Step 1: Write the failing tests** (sign tokens in the test with the same HMAC)

```python
@pytest.mark.parametrize("auth", ["", "Bearer a.b.c", signed_with("wrong"), alg_none_token(), expired_token()])
def test_a_bad_token_is_refused_and_queues_nothing(auth):  # 401
def test_a_watched_change_is_delivered():  # one DELIVER_JOB; type "issue.updated"; changes; fromConnectedUser False
def test_the_connected_users_own_change_is_marked():
def test_an_unreadable_issue_sends_nothing():
def test_a_deletion_carries_ids_only():  # summary/status/text None
def test_the_same_id_on_another_site_is_ignored():
def test_an_unwatched_project_sends_nothing():
def test_a_repeated_delivery_makes_one_event():
def test_a_temporary_failure_is_retried():  # handler raises
```

- [ ] **Step 2:** Run `pytest connector_service/tests/test_jira_webhook.py`; expect FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Deliver Jira events`.
- [ ] **Step 6 (needs the real site, the owner's app shared, and a second Atlassian user) — do this before Task 6:**
  - Record the claims and `alg` of a real webhook token; adjust `signed_by_jira` if not as above.
  - Connect as the second user on a site the app owner is not on, watch a project, change an issue. **If nothing arrives, stop and take the decision back to the owner** (spec section 11).

---

### Task 6: Renewal, disconnect, health and admin

**Files:**
- Modify: `application/jira_events.py`, `application/issue_watches.py`, `application/job_handlers.py`, `worker.py`, `application/connection_health.py`, `application/admin.py`, `application/issue_actions.py` (register the disconnect hook)
- Test: `tests/test_issue_watches.py`, `tests/test_admin.py`, `tests/test_connection_health.py`

**Interfaces produced:**
- `REFRESH_JOB = "jira.watch.refresh"`, `issue_watch_sweep(*, settings, store, queue)`, `build_jira_refresh_handlers(...) -> dict` added to `build_handlers`
- `remove_issue_watch(**hook_kwargs)` registered with `register_disconnect_hook("jira", ...)`

- Sweep every 3600 s; queue records expiring within 7 days, `dedupe_key=f"jira.refresh:{webhook_id}"`.
- Refresh, under the watch lock: if the ID is not in `list_webhooks`, register again for the same projects; else `refresh_webhook`. Save the new expiry. A connection that is not `connected` is left alone.
- Disconnect hook: delete the webhook with the credential it is given (never `get_credential`), always delete the record; a Jira failure does not stop the disconnect.
- Health probe for `jira`: `GET {instance_url}/rest/api/3/myself` through `call_jira`.
- `CONNECTOR_NAMES["jira"] = "Jira"`; `integration_status` gains `{"id": "jira", "configured": ...}`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_webhook_near_expiry_is_extended():
def test_a_missing_webhook_is_registered_again():
def test_disconnect_removes_the_webhook_and_record():
def test_disconnect_still_works_when_jira_fails():
def test_admin_reports_jira_setup():  # configured True with both settings
def test_a_revoked_jira_account_is_marked():  # 401 -> needs_attention
```

- [ ] **Step 2:** Run those three test files; expect the new tests to FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the whole suite; expect PASS.
- [ ] **Step 5:** Commit `Renew and clean up Jira webhooks`.

---

### Task 7: Platform, README and live check

**Files:**
- Modify: `README.md`, `platform/client/src/tools/meta.js`, `platform/server/src/connector/policy.js`

- [ ] **Step 1:** Add `jira: { name: "Jira", kind: "issues", icon: "J" }` to `META`, and `jira: { name: "Jira", kind: "issues" }` to `TOOL_META`. No actions are added to the platform's allow list.
- [ ] **Step 2:** README section "Connecting Jira": developer console setup (callback `<PUBLIC_BASE_URL>/v1/oauth/jira/callback`, scopes, sharing), settings, `siteUrl`, actions, events, `fromConnectedUser` must be ignored by auto-replies, no revoke from our side, up to 5 watching connections per Jira account and site.
- [ ] **Step 3:** Run the service suite and `npm test` in `platform/server` and `platform/client` (`npm install` first); expect PASS.
- [ ] **Step 4:** Commit `Document Jira and name it in the platform`.
- [ ] **Step 5: Live check** (spec section 9), with `python -m connector_service.app`, `python -m connector_service.worker` and `python -m connector_service.devtools.receiver <product> <port>`, using HTTP calls only: connect; list projects; watch one; create an issue; transition it; comment; see each event; change it as the second user and see `fromConnectedUser: false`; delete it in Jira and see `issue.deleted`; disconnect and see nothing more.
- [ ] **Step 6:** Note in the README what was and was not tried live; commit.
